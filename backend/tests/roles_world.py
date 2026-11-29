"""A small world with one user per role, built directly with the ORM.

- Areas "Bereich A" (A) and "Bereich B" (B, without tournaments).
- Tournament "T" (T) in A; its team is `to_team` and `helper`.
- Cube "Cube C" (C) owned by `owner`, not used in T.
- `player` and `guest` play in T (TP_P, TP_G); `guest` is a guest of T.
- `nutzer` (U) has nothing at all.

The default area is not created.
"""

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from cobs.auth.jwt import create_access_token, hash_password
from cobs.models.area import Area, AreaRole, AreaRoleType
from cobs.models.cube import Cube
from cobs.models.tournament import Tournament, TournamentPlayer, TournamentTeamMember
from cobs.models.user import User
from tests.conftest import PW

ROLES = ("sys", "lead_a", "lead_b", "to_team", "helper", "to_a", "owner", "player", "guest")


@dataclass
class World:
    ids: dict[str, str]
    headers: dict[str, dict[str, str]]


async def build_world(db: AsyncSession) -> World:
    password_hash = hash_password(PW)

    area_a = Area(name="Bereich A")
    area_b = Area(name="Bereich B")
    db.add_all([area_a, area_b])
    await db.flush()

    tournament = Tournament(name="T", join_code="WORLDT01", area_id=area_a.id)
    db.add(tournament)
    await db.flush()

    users: dict[str, User] = {}
    for role in (*ROLES, "nutzer"):
        user = User(
            username=role,
            password_hash=password_hash,
            is_sysadmin=role == "sys",
            is_guest=role == "guest",
            guest_tournament_id=tournament.id if role == "guest" else None,
        )
        db.add(user)
        users[role] = user
    await db.flush()

    cube = Cube(name="Cube C", owner_id=users["owner"].id)
    db.add(cube)

    db.add_all([
        AreaRole(area_id=area_a.id, user_id=users["lead_a"].id, role=AreaRoleType.LEAD),
        AreaRole(area_id=area_b.id, user_id=users["lead_b"].id, role=AreaRoleType.LEAD),
        AreaRole(area_id=area_a.id, user_id=users["to_team"].id, role=AreaRoleType.TO),
        AreaRole(area_id=area_a.id, user_id=users["to_a"].id, role=AreaRoleType.TO),
        TournamentTeamMember(tournament_id=tournament.id, user_id=users["to_team"].id),
        TournamentTeamMember(tournament_id=tournament.id, user_id=users["helper"].id),
    ])
    tp_player = TournamentPlayer(tournament_id=tournament.id, user_id=users["player"].id)
    tp_guest = TournamentPlayer(tournament_id=tournament.id, user_id=users["guest"].id)
    db.add_all([tp_player, tp_guest])
    await db.commit()

    ids = {
        "T": str(tournament.id),
        "A": str(area_a.id),
        "B": str(area_b.id),
        "C": str(cube.id),
        "U": str(users["nutzer"].id),
        "TP_P": str(tp_player.id),
        "TP_G": str(tp_guest.id),
    }
    headers: dict[str, dict[str, str]] = {}
    for role in ROLES:
        ids[role] = str(users[role].id)
        headers[role] = {"Authorization": f"Bearer {create_access_token(ids[role])}"}
    return World(ids=ids, headers=headers)
