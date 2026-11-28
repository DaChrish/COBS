import uuid
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.models.match import Match
from cobs.models.tournament import TournamentPlayer


async def reaggregate_player_points(player_id: uuid.UUID, db: AsyncSession) -> None:
    """Re-aggregate all match/game points for a player from their match records."""
    tp_result = await db.execute(
        select(TournamentPlayer).where(TournamentPlayer.id == player_id)
    )
    tp = tp_result.scalar_one()

    # Find all reported matches involving this player
    matches_result = await db.execute(
        select(Match).where(
            Match.reported.is_(True),
            (Match.player1_id == player_id) | (Match.player2_id == player_id),
        )
    )
    matches = matches_result.scalars().all()

    match_points = 0
    game_wins = 0
    game_losses = 0

    for m in matches:
        is_p1 = m.player1_id == player_id
        if m.is_bye:
            match_points += 3
            game_wins += 2
        elif is_p1:
            game_wins += m.player1_wins
            game_losses += m.player2_wins
            if m.player1_wins > m.player2_wins:
                match_points += 3
            elif m.player1_wins == m.player2_wins:
                match_points += 1
        else:
            game_wins += m.player2_wins
            game_losses += m.player1_wins
            if m.player2_wins > m.player1_wins:
                match_points += 3
            elif m.player1_wins == m.player2_wins:
                match_points += 1

    tp.match_points = match_points
    tp.game_wins = game_wins
    tp.game_losses = game_losses


async def reaggregate_players(player_ids: Iterable[uuid.UUID], db: AsyncSession) -> None:
    """Re-aggregate the stored points of each distinct player."""
    for player_id in dict.fromkeys(player_ids):
        await reaggregate_player_points(player_id, db)


def count_reported(matches: Iterable[Match]) -> int:
    """Non-bye matches with a final result or at least one player's report."""
    return sum(
        1
        for m in matches
        if not m.is_bye
        and (
            m.reported
            or m.p1_reported_p1_wins is not None
            or m.p1_reported_p2_wins is not None
            or m.p2_reported_p1_wins is not None
            or m.p2_reported_p2_wins is not None
        )
    )
