"""
OR-Tools CP-SAT optimizer for pod/cube assignment.
Port of optimizer/optimizer_service.py — runs as a direct function call.
"""

import logging
import math
from dataclasses import dataclass, field
from ortools.sat.python import cp_model

logger = logging.getLogger(__name__)


@dataclass
class PlayerInput:
    id: str
    match_points: int
    votes: dict[str, str]  # cube_id -> "DESIRED" | "NEUTRAL" | "AVOID"
    dropped: bool = False
    prior_avoid_count: int = 0


@dataclass
class CubeInput:
    id: str
    max_players: int | None = None


@dataclass
class OptimizerConfig:
    score_want: float = 5.0
    score_avoid: float = -200.0
    score_neutral: float = 0.0
    early_round_bonus: float = 3.0
    lower_standing_bonus: float = 0.3
    repeat_avoid_multiplier: float = 2.0
    avoid_penalty_scaling: float = 1.0  # 0=disabled, 1=linear, >1=aggressive (only for "linear")
    avoid_penalty_formula: str = "arccot_norm"  # "linear", "arccot", "arccot_norm", "cosine", "none"


@dataclass
class OptimizerResult:
    pods: list[list[str]]
    cube_ids: list[str | None]
    objective: float = 0.0
    status: str = ""
    wall_time: float = 0.0


def is_infeasible(status: str) -> bool:
    """True when the solver did not find a usable assignment.

    CP-SAT StatusName returns OPTIMAL / FEASIBLE / INFEASIBLE / MODEL_INVALID /
    UNKNOWN. Anything other than OPTIMAL/FEASIBLE means the result pods are empty
    and must NOT be treated as a valid draft.
    """
    return status not in ("OPTIMAL", "FEASIBLE")


def _compute_avoid_weight(
    formula: str, avoid_count: int, num_cubes: int, non_avoid_count: int, scaling: float
) -> float:
    """Compute avoid penalty weight (0-1) based on the chosen formula.

    - "none": always 1.0 (no penalty reduction)
    - "linear": min(1, (non_avoid/avoid) ^ scaling)
    - "arccot": 1 - arccot(((cubes/2 - avoids) / 3)) / pi
    - "arccot_norm": normalized arccot, weight = 1.0 at 0 avoids,
      sharp drop around 0.6 * cubes
    - "cosine": (cos(avoids/cubes * pi) + 1) / 2
    """
    if formula == "none" or avoid_count == 0:
        return 1.0

    if formula == "arccot":
        # arccot(x) = atan(1/x) for x != 0, pi/2 for x = 0
        x = (num_cubes / 2 - avoid_count) / 3
        if x == 0:
            arccot_val = math.pi / 2
        else:
            arccot_val = math.atan(1 / x)
            if arccot_val < 0:
                arccot_val += math.pi
        return max(0.0, min(1.0, 1 - arccot_val / math.pi))

    if formula == "arccot_norm":
        # Normalized arccot variant: threshold at 0.6 * cubes, steeper than
        # "arccot", and normalized so that 0 avoids yields exactly 1.0.
        threshold = num_cubes * 0.6
        if threshold == 0:
            return 1.0
        x = threshold - avoid_count
        if x == 0:
            # limit from both sides: atan(±inf)/pi resolves to 0.5
            arccot_val = 0.5
        elif x > 0:
            arccot_val = math.atan(1 / x) / math.pi
        else:
            arccot_val = (math.atan(1 / x) + math.pi) / math.pi
        denom = 1 - math.atan(1 / threshold) / math.pi
        if denom == 0:
            return 1.0
        return max(0.0, min(1.0, (1 - arccot_val) / denom))

    if formula == "cosine":
        if num_cubes == 0:
            return 1.0
        return max(0.0, min(1.0, (math.cos(avoid_count / num_cubes * math.pi) + 1) / 2))

    # Default: "linear"
    if avoid_count == 0 or scaling == 0:
        return 1.0
    ratio = non_avoid_count / avoid_count
    return min(1.0, ratio ** scaling)


def optimize_pods(
    players: list[PlayerInput],
    cubes: list[CubeInput],
    pod_sizes: list[int],
    round_number: int,
    config: OptimizerConfig | None = None,
    seed: int = 0,
) -> OptimizerResult:
    if config is None:
        config = OptimizerConfig()

    active = [p for p in players if not p.dropped]
    P = len(active)
    K = len(pod_sizes)
    C = len(cubes)

    if P == 0 or K == 0 or C == 0:
        return OptimizerResult(pods=[[] for _ in range(K)], cube_ids=[None] * K)

    # Pre-assign players to allowed pods based on standings
    # Sort by match_points descending, slice into pod-sized groups
    # Players can only go into pods where their point group appears in the slice
    sorted_by_mp = sorted(range(P), key=lambda i: -active[i].match_points)
    allowed_pods: dict[int, set[int]] = {p: set() for p in range(P)}

    # Compute which pods each slot maps to
    slot_to_pod: list[int] = []
    slot = 0
    for k in range(K):
        for _ in range(pod_sizes[k]):
            slot_to_pod.append(k)
            slot += 1

    # Assign slots to sorted players
    player_base_pod: dict[int, int] = {}
    for slot_idx, p_idx in enumerate(sorted_by_mp):
        if slot_idx < len(slot_to_pod):
            player_base_pod[p_idx] = slot_to_pod[slot_idx]

    # For each player: find all pods that contain any player with the same match_points
    mp_to_pods: dict[int, set[int]] = {}
    for p_idx in range(P):
        mp = active[p_idx].match_points
        pod_k = player_base_pod.get(p_idx, 0)
        if mp not in mp_to_pods:
            mp_to_pods[mp] = set()
        mp_to_pods[mp].add(pod_k)

    for p_idx in range(P):
        mp = active[p_idx].match_points
        allowed_pods[p_idx] = mp_to_pods[mp]

    if K > 0:
        logger.info("  Standings pre-assignment: %s",
                     {f"Pod {k}": [active[p].match_points for p in range(P) if k in allowed_pods[p]] for k in range(K)})

    model = cp_model.CpModel()

    x = {}
    for p in range(P):
        for k in range(K):
            if k in allowed_pods[p]:
                x[p, k] = model.NewBoolVar(f"x_{p}_{k}")
            else:
                x[p, k] = model.NewIntVar(0, 0, f"x_{p}_{k}")  # fixed to 0

    y = {}
    for k in range(K):
        for c in range(C):
            y[k, c] = model.NewBoolVar(f"y_{k}_{c}")

    z = {}
    for p in range(P):
        for k in range(K):
            for c in range(C):
                z[p, k, c] = model.NewBoolVar(f"z_{p}_{k}_{c}")
                model.Add(z[p, k, c] <= x[p, k])
                model.Add(z[p, k, c] <= y[k, c])
                model.Add(z[p, k, c] >= x[p, k] + y[k, c] - 1)

    for p in range(P):
        model.Add(sum(x[p, k] for k in range(K)) == 1)

    for k in range(K):
        model.Add(sum(x[p, k] for p in range(P)) == pod_sizes[k])

    for k in range(K):
        model.Add(sum(y[k, c] for c in range(C)) == 1)

    for c in range(C):
        model.Add(sum(y[k, c] for k in range(K)) <= 1)

    for c in range(C):
        if cubes[c].max_players is not None:
            for k in range(K):
                if pod_sizes[k] > cubes[c].max_players:
                    model.Add(y[k, c] == 0)

    objective_terms = []

    # Compute per-player avoid weight based on voting balance
    avoid_weights: dict[str, float] = {}
    for player in active:
        avoid_count = sum(1 for v in player.votes.values() if v == "AVOID")
        num_cubes = len(player.votes)
        non_avoid_count = num_cubes - avoid_count
        weight = _compute_avoid_weight(
            config.avoid_penalty_formula, avoid_count, num_cubes, non_avoid_count, config.avoid_penalty_scaling
        )
        avoid_weights[player.id] = weight
        if weight < 1.0:
            logger.info("  Player %s: %d avoids/%d cubes → weight %.2f (%s)",
                        player.id, avoid_count, num_cubes, weight, config.avoid_penalty_formula)

    # Rank by DISTINCT match-point values, not by player position. Note the
    # inverted convention vs. everyday "rank 1 = best": here rank 0 is the
    # WORST (fewest points) and the highest rank is the BEST (most points).
    # max_rank = number of distinct point values - 1 (>= 1 to avoid div-by-zero
    # in round 1, where everyone is tied at 0 → a single rank).
    sorted_mps = sorted(set(p.match_points for p in active))
    mp_to_rank = {mp: i for i, mp in enumerate(sorted_mps)}
    max_rank = max(len(sorted_mps) - 1, 1)

    for p in range(P):
        player = active[p]
        rank = mp_to_rank[player.match_points]
        # (1 - rank/max_rank): 1.0 for the lowest-standing players (rank 0),
        # 0.0 for the highest. So worse-standing players get a larger DESIRED
        # bonus; the leader gets none (pref_mult = 1.0).
        pref_mult = 1.0 + config.lower_standing_bonus * (1.0 - rank / max_rank)

        for k in range(K):
            for c in range(C):
                cube_id = cubes[c].id
                vote = player.votes.get(cube_id, "NEUTRAL")

                score = config.score_neutral
                if vote == "DESIRED":
                    score = int(config.score_want * pref_mult)
                elif vote == "AVOID":
                    avoid_mult = config.repeat_avoid_multiplier ** player.prior_avoid_count
                    score = int(config.score_avoid * avoid_mult * avoid_weights[player.id])

                if score != 0:
                    objective_terms.append(score * z[p, k, c])

    if round_number == 1:
        for c in range(C):
            cube = cubes[c]
            bonus = 0
            if config.early_round_bonus > 0:
                avoid_count = sum(1 for p in active if p.votes.get(cube.id) == "AVOID")
                bonus += avoid_count * int(config.early_round_bonus)
            if cube.max_players is not None:
                bonus += int(config.early_round_bonus) * 10
            if bonus > 0:
                for k in range(K):
                    objective_terms.append(bonus * y[k, c])

    # Small tiebreaker: within allowed pods, still prefer tighter standings
    max_mp_val = max((p.match_points for p in active), default=0)
    min_mp_val = min((p.match_points for p in active), default=0)
    if max_mp_val > min_mp_val:
        max_mp = {}
        min_mp = {}
        for k in range(K):
            max_mp[k] = model.NewIntVar(min_mp_val, max_mp_val, f"max_mp_{k}")
            min_mp[k] = model.NewIntVar(min_mp_val, max_mp_val, f"min_mp_{k}")
            for p in range(P):
                if k in allowed_pods[p]:
                    model.Add(max_mp[k] >= active[p].match_points).OnlyEnforceIf(x[p, k])
                    model.Add(min_mp[k] <= active[p].match_points).OnlyEnforceIf(x[p, k])
            # Small penalty to prefer tighter pods (weight=1, much less than vote scores)
            objective_terms.append(min_mp[k] - max_mp[k])

    model.Maximize(sum(objective_terms))

    logger.info("Optimizer: %d players, %d pods %s, %d cubes, round %d, seed %d", P, K, pod_sizes, C, round_number, seed)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 300
    solver.parameters.random_seed = seed % (2**31)  # CP-SAT expects int32
    solver.parameters.num_workers = 0  # use all cores
    solver.parameters.interleave_search = True  # deterministic parallel search
    solver.parameters.log_search_progress = True
    solver.parameters.log_to_stdout = False
    solver.log_callback = lambda msg: logger.debug("[CP-SAT] %s", msg)

    status = solver.Solve(model)
    status_name = solver.StatusName(status)

    logger.info("Optimizer finished: status=%s, objective=%.1f, wall_time=%.2fs",
                status_name, solver.ObjectiveValue(), solver.WallTime())

    # On a non-OPTIMAL/FEASIBLE status the solver variable values are undefined
    # (may be stale/garbage from a previous solve). Return clean empty pods so
    # callers get a well-defined "no assignment" result alongside the status.
    if is_infeasible(status_name):
        logger.warning("Optimizer infeasible (%s): returning empty pods", status_name)
        return OptimizerResult(
            pods=[[] for _ in range(K)], cube_ids=[None] * K,
            objective=0.0, status=status_name, wall_time=solver.WallTime(),
        )

    pods: list[list[str]] = [[] for _ in range(K)]
    cube_assignments: list[str | None] = [None] * K

    for p in range(P):
        for k in range(K):
            if solver.Value(x[p, k]) == 1:
                pods[k].append(active[p].id)

    for k in range(K):
        for c in range(C):
            if solver.Value(y[k, c]) == 1:
                cube_assignments[k] = cubes[c].id

    # Log result summary
    player_map = {p.id: p for p in active}
    total_avoids = 0
    for k in range(K):
        cid = cube_assignments[k]
        pod_players = pods[k]
        votes = []
        for pid in pod_players:
            pl = player_map[pid]
            vote = pl.votes.get(cid, "NEUTRAL") if cid else "?"
            votes.append(vote)
            if vote == "AVOID":
                total_avoids += 1
        d = votes.count("DESIRED")
        n = votes.count("NEUTRAL")
        a = votes.count("AVOID")
        logger.info("  Pod %d: %d players, %dD/%dN/%dA", k + 1, len(pod_players), d, n, a)

    if total_avoids > 0:
        logger.warning("  %d AVOID assignment(s)!", total_avoids)
    else:
        logger.info("  No AVOID assignments")

    return OptimizerResult(
        pods=pods, cube_ids=cube_assignments, objective=solver.ObjectiveValue(),
        status=status_name, wall_time=solver.WallTime(),
    )
