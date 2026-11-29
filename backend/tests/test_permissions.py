"""Matrix endpoint x role from the design (table "Endpoint × Rolle").

Each row sends one request per role of the world (tests/roles_world.py). A role in
`allowed` must get past the permission check (any status but 401/403; a domain
4xx for a random `X` id counts as passed). Every other role gets 403.
"""

from dataclasses import dataclass
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.schemas.optimizer import OptimizerSettings
from tests.roles_world import ROLES, World, build_world

pytestmark = pytest.mark.asyncio

MANAGERS = frozenset({"sys", "lead_a", "to_team", "helper"})
ORGANIZERS = frozenset({"sys", "lead_a", "lead_b", "to_team", "to_a"})
STAFF = ORGANIZERS | {"helper"}
CUBE_EDITORS = ORGANIZERS | {"owner"}
SYS = frozenset({"sys"})


@dataclass(frozen=True)
class Row:
    key: str
    method: str
    template: str
    # path parameter -> World.ids key; "X" means a random id
    params: dict[str, str]
    allowed: frozenset[str]
    # JSON body; a string value "{KEY}" is replaced by World.ids[KEY]
    json: dict | None = None
    query: dict | None = None
    upload: bool = False


T = {"tournament_id": "T"}
TD = {"tournament_id": "T", "draft_id": "X"}
TDP = {"tournament_id": "T", "draft_id": "X", "pod_id": "X"}
TP = {"tournament_id": "T", "pod_id": "X"}
SCORE = {"player1_wins": 2, "player2_wins": 0}
OPTIMIZER = OptimizerSettings().model_dump()

MATRIX: list[Row] = [
    Row("r01", "PATCH", "/tournaments/{tournament_id}", T, MANAGERS, json={"name": "Neu"}),
    Row("r02", "POST", "/tournaments/{tournament_id}/cubes", T, MANAGERS, json={"cube_id": "{C}"}),
    Row("r03", "DELETE", "/tournaments/{tournament_id}/cubes/{cube_id}",
        {"tournament_id": "T", "cube_id": "C"}, MANAGERS),
    Row("r04", "GET", "/tournaments/{tournament_id}/votes/summary", T, MANAGERS),
    Row("r05", "POST", "/tournaments/{tournament_id}/drafts", T, MANAGERS, json={}),
    Row("r06", "GET", "/tournaments/{tournament_id}/drafts/{draft_id}/pods/pdf", TD, MANAGERS),
    Row("r07", "POST", "/tournaments/{tournament_id}/drafts/{draft_id}/pairings", TD, MANAGERS,
        json={}),
    Row("r08", "POST", "/tournaments/{tournament_id}/drafts/{draft_id}/pods/{pod_id}/pairings",
        TDP, MANAGERS, json={}),
    Row("r09", "POST", "/tournaments/{tournament_id}/drafts/{draft_id}/matches/{match_id}/resolve",
        {"tournament_id": "T", "draft_id": "X", "match_id": "X"}, MANAGERS, json=SCORE),
    Row("r10", "GET", "/tournaments/{tournament_id}/drafts/{draft_id}/pairings/pdf", TD, MANAGERS),
    Row("r11", "GET", "/tournaments/{tournament_id}/drafts/{draft_id}/photos/status", TD, MANAGERS),
    Row("r12", "POST", "/tournaments/{tournament_id}/drafts/{draft_id}/pods/{pod_id}/reset-round",
        TDP, MANAGERS, json={}),
    Row("r13", "POST", "/tournaments/{tournament_id}/drafts/{draft_id}/reset", TD, MANAGERS,
        json={}),
    Row("r14", "PATCH", "/tournaments/{tournament_id}/drafts/{draft_id}/pods/{pod_id}", TDP,
        MANAGERS, json={"cube_id": "{C}"}),
    Row("r15", "POST", "/tournaments/{tournament_id}/pods/{pod_id}/timer", TP, MANAGERS,
        json={"minutes": 50}),
    Row("r16", "POST", "/tournaments/{tournament_id}/pods/{pod_id}/timer/pause", TP, MANAGERS),
    Row("r17", "POST", "/tournaments/{tournament_id}/pods/{pod_id}/timer/resume", TP, MANAGERS),
    Row("r18", "POST", "/tournaments/{tournament_id}/pods/{pod_id}/timer/adjust", TP, MANAGERS,
        json={"minutes": 5}),
    Row("r19", "GET", "/tournaments/{tournament_id}/standings/pdf", T, MANAGERS),
    Row("r20", "GET", "/tournaments/{tournament_id}/drafts/{draft_id}/export", TD, MANAGERS),
    Row("r21", "GET", "/tournaments/{tournament_id}/export", T, MANAGERS),
    Row("r22", "POST", "/tournaments/{tournament_id}/simulate-draft", T, MANAGERS, json={}),
    Row("r23", "POST", "/tournaments/{tournament_id}/simulate-draft-multi", T, MANAGERS, json={}),
    Row("r24", "GET", "/tournaments/{tournament_id}/simulations", T, MANAGERS),
    Row("r25", "DELETE", "/tournaments/{tournament_id}/simulations/{simulation_id}",
        {"tournament_id": "T", "simulation_id": "X"}, MANAGERS),
    Row("r26", "GET", "/tournaments/{tournament_id}/join-link", T, MANAGERS),
    Row("r27", "POST", "/tournaments/{tournament_id}/join-link/rotate", T, MANAGERS),
    Row("r28", "GET", "/tournaments/{tournament_id}/optimizer-config", T, MANAGERS),
    Row("r29", "PUT", "/tournaments/{tournament_id}/optimizer-config", T, MANAGERS,
        json=OPTIMIZER),
    Row("r30", "DELETE", "/tournaments/{tournament_id}/optimizer-config", T, MANAGERS),
    Row("r34", "PATCH", "/tournaments/{tournament_id}/players/{tp_id}/drop",
        {"tournament_id": "T", "tp_id": "TP_P"}, MANAGERS | {"player"}),
    Row("r35", "PATCH", "/tournaments/{tournament_id}", T, SYS, json={"area_id": "{B}"}),
    Row("r36", "POST", "/tournaments", {}, frozenset({"sys", "lead_a", "to_team", "to_a"}),
        json={"name": "Neu", "area_id": "{A}"}),
    Row("r37", "GET", "/tournaments", {}, STAFF),
]


def _fill(value, w: World):
    if isinstance(value, dict):
        return {k: _fill(v, w) for k, v in value.items()}
    if isinstance(value, str) and value.startswith("{") and value.endswith("}"):
        return w.ids[value[1:-1]]
    return value


def _url(row: Row, w: World) -> str:
    values = {
        name: str(uuid4()) if key == "X" else w.ids[key] for name, key in row.params.items()
    }
    return row.template.format(**values)


async def _send(client: AsyncClient, row: Row, w: World, role: str):
    kwargs: dict = {"headers": w.headers[role]}
    if row.json is not None:
        kwargs["json"] = _fill(row.json, w)
    if row.query is not None:
        kwargs["params"] = _fill(row.query, w)
    if row.upload:
        kwargs["files"] = {"file": ("x.png", b"\x89PNG\r\n\x1a\n", "image/png")}
    return await client.request(row.method, _url(row, w), **kwargs)


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("row", MATRIX, ids=lambda r: r.key)
async def test_matrix(client: AsyncClient, db_session: AsyncSession, row: Row, role: str):
    w = await build_world(db_session)
    r = await _send(client, row, w, role)
    if role in row.allowed:
        assert r.status_code not in (401, 403), (r.status_code, r.text)
    else:
        assert r.status_code == 403, (r.status_code, r.text)
