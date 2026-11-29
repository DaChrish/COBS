import dataclasses
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

import cobs.routes.drafts as drafts_routes
from cobs.logic.optimizer import OptimizerConfig
from cobs.models.tournament import Tournament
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


CUSTOM = {
    **EXPECTED_DEFAULTS,
    "score_want": 7.5,
    "repeat_avoid_multiplier": 3.0,
    "avoid_penalty_formula": "linear",
}


def _url(tid: str) -> str:
    return f"/tournaments/{tid}/optimizer-config"


def _spy_configs(monkeypatch) -> list:
    seen_configs = []
    original = drafts_routes.optimize_pods

    def spy(players, cubes, pod_sizes, round_number, config=None, **kwargs):
        seen_configs.append(config)
        return original(players, cubes, pod_sizes, round_number, config, **kwargs)

    monkeypatch.setattr(drafts_routes, "optimize_pods", spy)
    return seen_configs


class TestTournamentConfig:
    async def test_new_tournament_uses_defaults(self, client: AsyncClient):
        ah = await _admin(client)
        tid = await _test_tid(client, ah)
        r = await client.get(_url(tid), headers=ah)
        assert r.status_code == 200
        assert r.json() == {
            "values": EXPECTED_DEFAULTS,
            "is_default": True,
            "defaults": EXPECTED_DEFAULTS,
        }

    async def test_put_stores_custom_values(self, client: AsyncClient):
        ah = await _admin(client)
        tid = await _test_tid(client, ah)
        r = await client.put(_url(tid), json=CUSTOM, headers=ah)
        assert (r.status_code, r.json()["values"], r.json()["is_default"]) == (200, CUSTOM, False)
        assert r.json()["defaults"] == EXPECTED_DEFAULTS
        assert (await client.get(_url(tid), headers=ah)).json()["values"] == CUSTOM

    async def test_put_of_defaults_stores_null(self, client: AsyncClient, db_session):
        ah = await _admin(client)
        tid = await _test_tid(client, ah)
        await client.put(_url(tid), json=CUSTOM, headers=ah)
        r = await client.put(_url(tid), json=EXPECTED_DEFAULTS, headers=ah)
        assert r.status_code == 200
        assert r.json()["is_default"] is True
        nulls = await db_session.scalar(
            select(func.count())
            .select_from(Tournament)
            .where(Tournament.id == uuid.UUID(tid), Tournament.optimizer_config.is_(None))
        )
        assert nulls == 1  # SQL NULL, not JSON null (none_as_null=True)

    async def test_delete_resets(self, client: AsyncClient):
        ah = await _admin(client)
        tid = await _test_tid(client, ah)
        await client.put(_url(tid), json=CUSTOM, headers=ah)
        r = await client.delete(_url(tid), headers=ah)
        assert r.status_code == 200
        assert (r.json()["is_default"], r.json()["values"]) == (True, EXPECTED_DEFAULTS)
        g = await client.get(_url(tid), headers=ah)
        assert (g.json()["is_default"], g.json()["values"]) == (True, EXPECTED_DEFAULTS)

    async def test_put_missing_field(self, client: AsyncClient):
        ah = await _admin(client)
        tid = await _test_tid(client, ah)
        body = {k: v for k, v in CUSTOM.items() if k not in ("score_want", "avoid_penalty_formula")}
        r = await client.put(_url(tid), json=body, headers=ah)
        assert (r.status_code, r.json()["detail"]) == (
            422,
            "score_want: Field required; avoid_penalty_formula: Field required",
        )
        assert (await client.get(_url(tid), headers=ah)).json()["is_default"] is True

    async def test_put_unknown_field(self, client: AsyncClient):
        ah = await _admin(client)
        tid = await _test_tid(client, ah)
        r = await client.put(_url(tid), json={**CUSTOM, "foo": 1}, headers=ah)
        assert (r.status_code, r.json()["detail"]) == (422, "foo: Extra inputs are not permitted")
        assert (await client.get(_url(tid), headers=ah)).json()["is_default"] is True

    @pytest.mark.parametrize("field,value,detail", [
        ("score_want", -1, "score_want: Input should be greater than or equal to 0"),
        ("score_avoid", -10001, "score_avoid: Input should be greater than or equal to -10000"),
        ("lower_standing_bonus", 11, "lower_standing_bonus: Input should be less than or equal to 10"),
        ("avoid_penalty_scaling", 6, "avoid_penalty_scaling: Input should be less than or equal to 5"),
    ])
    async def test_put_out_of_bounds_changes_nothing(
        self, client: AsyncClient, field, value, detail
    ):
        ah = await _admin(client)
        tid = await _test_tid(client, ah)
        await client.put(_url(tid), json=CUSTOM, headers=ah)
        r = await client.put(_url(tid), json={**CUSTOM, field: value}, headers=ah)
        assert (r.status_code, r.json()["detail"]) == (422, detail)
        assert (await client.get(_url(tid), headers=ah)).json()["values"] == CUSTOM

    async def test_put_nan(self, client: AsyncClient):
        ah = await _admin(client)
        tid = await _test_tid(client, ah)
        await client.put(_url(tid), json=CUSTOM, headers=ah)
        raw = (
            '{"score_want": Infinity, "score_avoid": -200.0, "score_neutral": 0.0, '
            '"early_round_bonus": 3.0, "lower_standing_bonus": 0.3, '
            '"repeat_avoid_multiplier": 2.0, "avoid_penalty_scaling": 1.0, '
            '"avoid_penalty_formula": "arccot_norm"}'
        )
        r = await client.put(
            _url(tid), content=raw, headers={**ah, "Content-Type": "application/json"}
        )
        assert (r.status_code, r.json()["detail"]) == (
            422,
            "score_want: Input should be a finite number",
        )
        assert (await client.get(_url(tid), headers=ah)).json()["values"] == CUSTOM

    @pytest.mark.parametrize("formula", ["linear", "arccot", "arccot_norm", "cosine", "none"])
    async def test_put_accepts_known_formula(self, client: AsyncClient, formula):
        ah = await _admin(client)
        tid = await _test_tid(client, ah)
        r = await client.put(
            _url(tid), json={**CUSTOM, "avoid_penalty_formula": formula}, headers=ah
        )
        assert r.status_code == 200
        assert r.json()["values"]["avoid_penalty_formula"] == formula

    async def test_put_rejects_unknown_formula(self, client: AsyncClient):
        ah = await _admin(client)
        tid = await _test_tid(client, ah)
        r = await client.put(
            _url(tid), json={**CUSTOM, "avoid_penalty_formula": "bogus"}, headers=ah
        )
        assert r.status_code == 422
        assert r.json()["detail"].startswith("avoid_penalty_formula: ")
        assert (await client.get(_url(tid), headers=ah)).json()["is_default"] is True

    async def test_unknown_tournament_is_404(self, client: AsyncClient):
        ah = await _admin(client)
        url = _url(str(uuid.uuid4()))
        for r in (
            await client.get(url, headers=ah),
            await client.put(url, json=CUSTOM, headers=ah),
            await client.delete(url, headers=ah),
        ):
            assert (r.status_code, r.json()["detail"]) == (404, "Tournament not found")

    async def test_player_is_forbidden(self, client: AsyncClient):
        ah = await _admin(client)
        tid = await _test_tid(client, ah)
        login = await client.post(
            "/auth/login", json={"username": "Spieler 1", "password": "test"}
        )
        assert login.status_code == 200
        ph = _h(login)
        for r in (
            await client.get(_url(tid), headers=ph),
            await client.put(_url(tid), json=CUSTOM, headers=ph),
            await client.delete(_url(tid), headers=ph),
        ):
            assert r.status_code == 403
        assert (await client.get(_url(tid), headers=ah)).json()["is_default"] is True


class TestDraftUsesTournamentConfig:
    async def test_draft_runs_with_stored_values(self, client: AsyncClient, monkeypatch):
        ah = await _admin(client)
        tid = await _test_tid(client, ah)
        await client.put(_url(tid), json=CUSTOM, headers=ah)
        seen_configs = _spy_configs(monkeypatch)
        r = await client.post(f"/tournaments/{tid}/drafts", json={}, headers=ah)
        assert r.status_code == 201
        assert seen_configs == [OptimizerConfig(**CUSTOM)]

    async def test_config_is_per_tournament(self, client: AsyncClient, monkeypatch):
        ah = await _admin(client)
        tid_a = await _test_tid(client, ah)
        tid_b = await _test_tid(client, ah)
        await client.put(_url(tid_a), json=CUSTOM, headers=ah)
        seen_configs = _spy_configs(monkeypatch)
        r = await client.post(f"/tournaments/{tid_b}/drafts", json={}, headers=ah)
        assert r.status_code == 201
        assert seen_configs == [OptimizerConfig()]

    async def test_stored_value_from_other_version(
        self, client: AsyncClient, db_session, monkeypatch
    ):
        ah = await _admin(client)
        tid = await _test_tid(client, ah)
        tournament = await db_session.get(Tournament, uuid.UUID(tid))
        # Written by another code version: one known key, one unknown, the rest missing
        tournament.optimizer_config = {"score_want": 9.0, "obsolete_weight": 1}
        await db_session.commit()

        r = await client.get(_url(tid), headers=ah)
        assert r.status_code == 200
        assert r.json()["values"] == {**EXPECTED_DEFAULTS, "score_want": 9.0}
        assert r.json()["is_default"] is False

        seen_configs = _spy_configs(monkeypatch)
        d = await client.post(f"/tournaments/{tid}/drafts", json={}, headers=ah)
        assert d.status_code == 201
        assert seen_configs == [OptimizerConfig(**{**EXPECTED_DEFAULTS, "score_want": 9.0})]
