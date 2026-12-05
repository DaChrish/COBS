"""Swiss pairing algorithm with seat-distance tiebreaker for cube draft."""

from dataclasses import dataclass


@dataclass
class SwissPairing:
    player1_id: str
    player2_id: str | None
    is_bye: bool


@dataclass
class SwissResult:
    pairings: list[SwissPairing]
    warnings: list[str]


@dataclass
class MatchResult:
    player1_id: str
    player2_id: str | None
    player1_wins: int
    player2_wins: int
    is_bye: bool


def _circular_distance(seat_a: int, seat_b: int, pod_size: int) -> int:
    """Calculate circular distance between two seats."""
    diff = abs(seat_a - seat_b)
    return min(diff, pod_size - diff)


def _pair_key(id_a: str, id_b: str) -> str:
    return "-".join(sorted([id_a, id_b]))


def generate_swiss_pairings(
    players: list[dict],
    previous_matches: list[dict],
    previous_byes: list[str],
) -> SwissResult:
    """Generate Swiss pairings.

    players: list of {id, match_points, seat_number}
    Round 1: crosspod pairings by seat (N vs N + pod_size/2).
    Round 2+: the best pairing by these rules, most important first:
      1. nobody gets a second bye while someone has had none
      2. as few rematches as possible
      3. the bye goes to a player with as few points as possible
      4. point gaps as small as possible
      5. opponents sat as far apart as possible in the draft
    """
    warnings: list[str] = []
    pairings: list[SwissPairing] = []

    if not players:
        return SwissResult(pairings=[], warnings=["No players for pairings."])

    pod_size = max((p.get("seat_number", 0) for p in players), default=len(players))

    played_pairs = {
        _pair_key(m["player1_id"], m["player2_id"])
        for m in previous_matches
        if m.get("player2_id")
    }

    # Sort by match points descending, then seat number ascending
    sorted_players = sorted(players, key=lambda p: (-p["match_points"], p.get("seat_number", 0)))

    is_first_round = not previous_matches
    if is_first_round and all(p.get("seat_number") for p in sorted_players):
        bye_player = None
        if len(sorted_players) % 2 != 0:
            without_bye = [p for p in sorted_players if p["id"] not in previous_byes]
            bye_player = without_bye[-1] if without_bye else sorted_players[-1]
        seat_sorted = sorted(
            (p for p in sorted_players if p is not bye_player),
            key=lambda p: p["seat_number"],
        )
        half = len(seat_sorted) // 2
        pairs = [(seat_sorted[i], seat_sorted[i + half]) for i in range(half)]
    else:
        bye_player, pairs = _best_pairing(
            sorted_players, played_pairs, set(previous_byes), pod_size
        )

    if bye_player is not None:
        if bye_player["id"] in previous_byes:
            warnings.append(f"All players had a bye. {bye_player['id']} gets another.")
        pairings.append(SwissPairing(player1_id=bye_player["id"], player2_id=None, is_bye=True))

    for p1, p2 in pairs:
        if _pair_key(p1["id"], p2["id"]) in played_pairs:
            warnings.append(f"Repeat pairing: {p1['id']} vs {p2['id']}")
        pairings.append(SwissPairing(player1_id=p1["id"], player2_id=p2["id"], is_bye=False))

    return SwissResult(pairings=pairings, warnings=warnings)


def _best_pairing(
    players: list[dict],
    played_pairs: set[str],
    previous_byes: set[str],
    pod_size: int,
) -> tuple[dict | None, list[tuple[dict, dict]]]:
    """Search every pairing and return the cheapest as (bye player, pairs).

    Players are already sorted by match points desc. A pairing costs
    (repeated bye, rematches, points of the bye player, point gaps, seat
    closeness), compared left to right. Gaps and closeness are summed as
    squares, so one wide gap is worse than two narrow ones and one pair of
    neighbours is worse than two pairs sitting two seats apart.

    Taking the first pairing that works is not enough: pairing a point group
    by seat can leave two players who already met, and they would then be
    paired down although another split of the group pairs everyone level.
    Every part of the cost only grows as pairs are added, so a branch is
    dropped as soon as it is no better than the best pairing found so far.
    """
    max_distance = pod_size // 2
    best_bye: dict | None = None
    best_pairs: list[tuple[dict, dict]] = []
    best_cost: tuple[int, ...] | None = None

    def pair_cost(p1: dict, p2: dict) -> tuple[int, int, int]:
        rematch = 1 if _pair_key(p1["id"], p2["id"]) in played_pairs else 0
        gap = p1["match_points"] - p2["match_points"]
        closeness = 0
        if p1.get("seat_number") and p2.get("seat_number"):
            closeness = max_distance - _circular_distance(
                p1["seat_number"], p2["seat_number"], pod_size
            )
        return rematch, gap * gap, closeness * closeness

    def search(
        remaining: list[dict],
        chosen: list[tuple[dict, dict]],
        cost: tuple[int, ...],
        bye: dict | None,
    ) -> None:
        nonlocal best_bye, best_pairs, best_cost
        if best_cost is not None and cost >= best_cost:
            return
        if not remaining:
            best_bye, best_pairs, best_cost = bye, list(chosen), cost
            return

        p1 = remaining[0]
        rest = remaining[1:]
        options = sorted(
            ((pair_cost(p1, p2), idx) for idx, p2 in enumerate(rest)),
        )
        for (rematch, gap, closeness), idx in options:
            chosen.append((p1, rest[idx]))
            search(
                rest[:idx] + rest[idx + 1 :],
                chosen,
                (cost[0], cost[1] + rematch, cost[2], cost[3] + gap, cost[4] + closeness),
                bye,
            )
            chosen.pop()

    if len(players) % 2 == 0:
        search(players, [], (0, 0, 0, 0, 0), None)
    else:
        # Lowest-ranked first, so that player keeps the bye when nothing else decides.
        for i in range(len(players) - 1, -1, -1):
            bye = players[i]
            repeated = 1 if bye["id"] in previous_byes else 0
            search(
                players[:i] + players[i + 1 :],
                [],
                (repeated, 0, bye["match_points"], 0, 0),
                bye,
            )

    return best_bye, best_pairs
