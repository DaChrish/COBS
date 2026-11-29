import dataclasses

from httpx import AsyncClient

import cobs.routes.drafts as drafts_routes
from cobs.logic.optimizer import OptimizerConfig
from cobs.schemas.batch_analysis import BatchAnalysisRequest
from cobs.schemas.draft import DraftCreate
from cobs.schemas.optimizer import OptimizerSettings
from cobs.schemas.simulation import SimulateDraftRequest, SimulateMultiRoundRequest
from tests.conftest import PW

EXPECTED_DEFAULTS = {
    "score_want": 5.0,
    "score_avoid": -200.0,
    "score_neutral": 0.0,
    "early_round_bonus": 3.0,
    "lower_standing_bonus": 0.3,
    "repeat_avoid_multiplier": 2.0,
    "avoid_penalty_scaling": 1.0,
    "avoid_penalty_formula": "arccot_norm",
}


def _h(resp) -> dict:
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


async def _admin(client: AsyncClient) -> dict:
    admin = await client.post(
        "/auth/admin/setup", json={"username": "admin", "password": PW}
    )
    return _h(admin)


async def _test_tid(client: AsyncClient, ah: dict) -> str:
    t = await client.post(
        "/test/tournament",
        json={"num_players": 4, "num_cubes": 2, "seed": 42},
        headers=ah,
    )
    assert t.status_code == 201
    return t.json()["tournament_id"]


class TestSingleSourceOfDefaults:
    def test_dataclass_holds_the_live_event_values(self):
        assert dataclasses.asdict(OptimizerConfig()) == EXPECTED_DEFAULTS

    def test_settings_default_to_dataclass(self):
        assert OptimizerSettings().to_config() == OptimizerConfig()

    def test_simulation_requests_share_defaults(self):
        assert SimulateDraftRequest().optimizer_values() == EXPECTED_DEFAULTS
        assert SimulateMultiRoundRequest().optimizer_values() == EXPECTED_DEFAULTS
        assert BatchAnalysisRequest().optimizer_config.optimizer_values() == EXPECTED_DEFAULTS

    def test_draft_create_has_no_weights(self):
        assert set(DraftCreate.model_fields) == {"skip_photo_check"}


class TestDefaultsEndpoint:
    async def test_admin_gets_defaults(self, client: AsyncClient):
        ah = await _admin(client)
        r = await client.get("/optimizer-config/defaults", headers=ah)
        assert (r.status_code, r.json()) == (200, EXPECTED_DEFAULTS)

    async def test_player_is_forbidden(self, client: AsyncClient):
        ah = await _admin(client)
        await _test_tid(client, ah)
        login = await client.post(
            "/auth/login", json={"username": "Spieler 1", "password": "test"}
        )
        assert login.status_code == 200
        r = await client.get("/optimizer-config/defaults", headers=_h(login))
        assert r.status_code == 403


class TestDraftUsesDefaults:
    async def test_draft_runs_with_shared_defaults(self, client: AsyncClient, monkeypatch):
        ah = await _admin(client)
        tid = await _test_tid(client, ah)
        seen_configs = []
        original = drafts_routes.optimize_pods

        def spy(players, cubes, pod_sizes, round_number, config=None, **kwargs):
            seen_configs.append(config)
            return original(players, cubes, pod_sizes, round_number, config, **kwargs)

        monkeypatch.setattr(drafts_routes, "optimize_pods", spy)
        r = await client.post(f"/tournaments/{tid}/drafts", json={}, headers=ah)
        assert r.status_code == 201
        assert seen_configs == [OptimizerConfig()]

    async def test_draft_rejects_weights_in_body(self, client: AsyncClient):
        ah = await _admin(client)
        tid = await _test_tid(client, ah)
        r = await client.post(
            f"/tournaments/{tid}/drafts", json={"score_want": 5.0}, headers=ah
        )
        assert r.status_code == 422
        assert r.json()["detail"] == "score_want: Extra inputs are not permitted"
        drafts = await client.get(f"/tournaments/{tid}/drafts", headers=ah)
        assert drafts.json() == []


class TestSimulationBounds:
    async def test_simulate_rejects_positive_avoid(self, client: AsyncClient):
        ah = await _admin(client)
        tid = await _test_tid(client, ah)
        r = await client.post(
            f"/tournaments/{tid}/simulate-draft", json={"score_avoid": 1}, headers=ah
        )
        assert (r.status_code, r.json()["detail"]) == (
            422,
            "score_avoid: Input should be less than or equal to 0",
        )

    async def test_simulate_rejects_unknown_formula(self, client: AsyncClient):
        ah = await _admin(client)
        tid = await _test_tid(client, ah)
        r = await client.post(
            f"/tournaments/{tid}/simulate-draft",
            json={"avoid_penalty_formula": "bogus"},
            headers=ah,
        )
        assert r.status_code == 422
        assert r.json()["detail"].startswith("avoid_penalty_formula: ")

    async def test_simulate_rejects_nan(self, client: AsyncClient):
        ah = await _admin(client)
        tid = await _test_tid(client, ah)
        r = await client.post(
            f"/tournaments/{tid}/simulate-draft",
            content='{"score_want": NaN}',
            headers={**ah, "Content-Type": "application/json"},
        )
        assert (r.status_code, r.json()["detail"]) == (
            422,
            "score_want: Input should be a finite number",
        )

    async def test_batch_rejects_low_repeat_multiplier(self, client: AsyncClient):
        ah = await _admin(client)
        r = await client.post(
            "/batch-analysis",
            json={"num_simulations": 1, "optimizer_config": {"repeat_avoid_multiplier": 0.5}},
            headers=ah,
        )
        assert (r.status_code, r.json()["detail"]) == (
            422,
            "optimizer_config.repeat_avoid_multiplier: Input should be greater than or equal to 1",
        )

    async def test_simulate_rejects_unknown_field(self, client: AsyncClient):
        # An old browser tab sending a field that no longer exists
        ah = await _admin(client)
        tid = await _test_tid(client, ah)
        r = await client.post(
            f"/tournaments/{tid}/simulate-draft",
            json={"match_point_penalty_weight": 1},
            headers=ah,
        )
        assert (r.status_code, r.json()["detail"]) == (
            422,
            "match_point_penalty_weight: Extra inputs are not permitted",
        )

    async def test_simulation_stores_full_config(self, client: AsyncClient):
        ah = await _admin(client)
        tid = await _test_tid(client, ah)
        r = await client.post(f"/tournaments/{tid}/simulate-draft", json={}, headers=ah)
        assert r.status_code == 201
        assert {k: r.json()["config"][k] for k in EXPECTED_DEFAULTS} == EXPECTED_DEFAULTS

    async def test_repeat_multiplier_upper_bound(self, client: AsyncClient):
        ah = await _admin(client)
        tid = await _test_tid(client, ah)
        url = f"/tournaments/{tid}/simulate-draft"
        r = await client.post(url, json={"repeat_avoid_multiplier": 5.01}, headers=ah)
        assert (r.status_code, r.json()["detail"]) == (
            422,
            "repeat_avoid_multiplier: Input should be less than or equal to 5",
        )
        r = await client.post(url, json={"repeat_avoid_multiplier": 5}, headers=ah)
        assert r.status_code == 201
