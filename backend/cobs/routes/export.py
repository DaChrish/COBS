import io
import os
import re
import uuid
import zipfile

from fastapi import APIRouter, Depends, HTTPException
from starlette.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from cobs.auth.dependencies import require_admin
from cobs.config import settings
from cobs.database import get_db
from cobs.logic.pdf import generate_pods_pdf, generate_results_pdf, generate_standings_pdf
from cobs.logic.standings import calculate_points, calculate_standings
from cobs.logic.swiss import MatchResult
from cobs.models.cube import TournamentCube
from cobs.models.draft import Draft, Pod, PodPlayer
from cobs.models.match import Match
from cobs.models.photo import DraftPhoto
from cobs.models.tournament import Tournament, TournamentPlayer, TournamentStatus
from cobs.models.user import User

router = APIRouter(tags=["export"])


def _safe_filename(name: str) -> str:
    """Replace special characters with underscores for filesystem safety."""
    return re.sub(r"[^\w\-.]", "_", name)


async def _build_standings_data(
    tournament: Tournament, db: AsyncSession
) -> tuple[list[dict], dict[uuid.UUID, int]]:
    """Calculate standings and return (standings list for PDF, rank map by tp id)."""
    tp_result = await db.execute(
        select(TournamentPlayer)
        .where(TournamentPlayer.tournament_id == tournament.id)
        .options(selectinload(TournamentPlayer.user))
    )
    tournament_players = tp_result.scalars().all()
    tp_map = {str(tp.id): tp for tp in tournament_players}

    match_result = await db.execute(
        select(Match)
        .join(Pod)
        .join(Draft)
        .where(Draft.tournament_id == tournament.id, Match.reported.is_(True))
    )
    matches = match_result.scalars().all()

    results = [
        MatchResult(
            player1_id=str(m.player1_id),
            player2_id=str(m.player2_id) if m.player2_id else None,
            player1_wins=m.player1_wins,
            player2_wins=m.player2_wins,
            is_bye=m.is_bye,
        )
        for m in matches
    ]

    dropped_ids = {str(tp.id) for tp in tournament_players if tp.dropped}
    player_ids = [str(tp.id) for tp in tournament_players]

    entries = calculate_standings(player_ids, results, dropped_ids)

    standings = []
    rank_map: dict[uuid.UUID, int] = {}
    for i, e in enumerate(entries):
        rank = i + 1
        tp = tp_map[e.player_id]
        rank_map[tp.id] = rank
        standings.append(
            {
                "rank": rank,
                "username": tp.user.username,
                "match_points": e.match_points,
                "record": f"{e.match_wins}-{e.match_losses}-{e.match_draws}",
                "omw": f"{e.omw_percent * 100:.2f}%",
                "gw": f"{e.gw_percent * 100:.2f}%",
                "ogw": f"{e.ogw_percent * 100:.2f}%",
                "dropped": e.dropped,
            }
        )

    return standings, rank_map


async def _build_draft_zip_content(
    tournament: Tournament,
    draft: Draft,
    standings_rank_map: dict[uuid.UUID, int],
    db: AsyncSession,
    prefix: str = "",
    photo_folder_suffix: str = "",
) -> list[tuple[str, bytes | str]]:
    """Build all ZIP entries for one draft.

    Returns list of (zip_path, content) where content is bytes (writestr)
    or str filepath on disk (write from disk).
    """
    entries: list[tuple[str, bytes | str]] = []

    # Load draft with pods, players, cubes
    draft_result = await db.execute(
        select(Draft)
        .where(Draft.id == draft.id)
        .options(
            selectinload(Draft.pods)
            .selectinload(Pod.players)
            .selectinload(PodPlayer.tournament_player)
            .selectinload(TournamentPlayer.user),
            selectinload(Draft.pods)
            .selectinload(Pod.tournament_cube)
            .selectinload(TournamentCube.cube),
        )
    )
    draft = draft_result.scalar_one()

    # --- Pods PDF ---
    pods_data = []
    for pod in sorted(draft.pods, key=lambda p: p.pod_number):
        cube_name = pod.tournament_cube.cube.name if pod.tournament_cube else "?"
        players = [
            {"seat": pp.seat_number, "username": pp.tournament_player.user.username}
            for pp in sorted(pod.players, key=lambda p: p.seat_number)
        ]
        pods_data.append(
            {
                "table": pod.pod_number,
                "pod_name": cube_name,
                "players": players,
            }
        )

    round_label = f"Runde {draft.round_number} - Pods"
    pods_pdf = generate_pods_pdf(tournament.name, round_label, pods_data)
    entries.append((f"{prefix}Pods.pdf", pods_pdf))

    # --- Results PDFs per swiss round ---
    matches_result = await db.execute(
        select(Match)
        .join(Pod)
        .where(Pod.draft_id == draft.id)
        .options(
            selectinload(Match.player1).selectinload(TournamentPlayer.user),
            selectinload(Match.player2).selectinload(TournamentPlayer.user),
        )
        .order_by(Match.pod_id, Match.swiss_round)
    )
    all_matches = matches_result.scalars().all()

    if all_matches:
        swiss_rounds = sorted({m.swiss_round for m in all_matches})
        for sr in swiss_rounds:
            round_matches = [m for m in all_matches if m.swiss_round == sr]
            round_label_r = f"Draft {draft.round_number} - Swiss {sr} Ergebnisse"

            results_pods_data = []
            table_number = 1
            for pod in sorted(draft.pods, key=lambda p: p.pod_number):
                pod_matches = [m for m in round_matches if m.pod_id == pod.id and not m.is_bye]
                pod_byes = [m for m in round_matches if m.pod_id == pod.id and m.is_bye]
                cube_name = pod.tournament_cube.cube.name
                matches_data = []
                for m in pod_matches:
                    if m.reported:
                        result_str = f"{m.player1_wins}-{m.player2_wins}"
                        status = "Fertig"
                    elif m.has_conflict:
                        result_str = "?"
                        status = "Konflikt"
                    else:
                        result_str = "-"
                        status = "Offen"
                    matches_data.append({
                        "table": table_number,
                        "player1": m.player1.user.username,
                        "result": result_str,
                        "player2": m.player2.user.username if m.player2 else "-",
                        "status": status,
                    })
                    table_number += 1
                byes_data = [m.player1.user.username for m in pod_byes]
                results_pods_data.append({
                    "pod_name": f"Pod {pod.pod_number} - {cube_name}",
                    "matches": matches_data,
                    "byes": byes_data,
                })

            results_pdf = generate_results_pdf(tournament.name, round_label_r, results_pods_data)
            entries.append((f"{prefix}Ergebnisse_Swiss{sr}.pdf", results_pdf))

    # --- Photos ---
    # Folder = cube name (of the player's pod), file = {type}_{W-L-D}_{name}.jpg
    # Map tp_id -> cube name for this draft's pod assignment.
    tp_cube: dict[uuid.UUID, str] = {}
    for pod in draft.pods:
        cube_name = pod.tournament_cube.cube.name if pod.tournament_cube else "Unknown"
        for pp in pod.players:
            tp_cube[pp.tournament_player_id] = cube_name

    # Per-player W-L-D within this draft only (matches were loaded above).
    draft_results = [
        MatchResult(
            player1_id=str(m.player1_id),
            player2_id=str(m.player2_id) if m.player2_id else None,
            player1_wins=m.player1_wins,
            player2_wins=m.player2_wins,
            is_bye=m.is_bye,
        )
        for m in all_matches
        if m.reported or m.is_bye
    ]
    player_stats = calculate_points(draft_results)

    def _record(tp_id: uuid.UUID) -> str:
        s = player_stats.get(str(tp_id))
        if s is None:
            return "0-0-0"
        return f"{s.match_wins}-{s.match_losses}-{s.match_draws}"

    # Load photos for this draft (oldest first so numbering is stable)
    photo_result = await db.execute(
        select(DraftPhoto)
        .where(DraftPhoto.draft_id == draft.id)
        .order_by(DraftPhoto.created_at)
        .options(
            selectinload(DraftPhoto.tournament_player).selectinload(TournamentPlayer.user)
        )
    )
    photos = photo_result.scalars().all()

    # Rename RETURNED → checkout in exports per Jacob's feedback.
    type_label = {"POOL": "pool", "DECK": "deck", "RETURNED": "checkout"}

    # Number duplicates per (player, type): first gets plain name, rest gets _2, _3, ...
    type_counts: dict[tuple[uuid.UUID, str], int] = {}
    for photo in photos:
        tp_id = photo.tournament_player_id
        username = _safe_filename(photo.tournament_player.user.username)
        cube_name = tp_cube.get(tp_id, "Unknown")
        ptype = type_label.get(photo.photo_type.value, photo.photo_type.value.lower())
        record = _record(tp_id)

        idx = type_counts.get((tp_id, photo.photo_type.value), 0) + 1
        type_counts[(tp_id, photo.photo_type.value)] = idx
        suffix = "" if idx == 1 else f"_{idx}"
        entry_name = f"{ptype}_{record}_{username}{suffix}.jpg"

        folder = f"{_safe_filename(cube_name)}{photo_folder_suffix}"
        filepath = os.path.join(settings.upload_dir, photo.filename)
        if os.path.exists(filepath):
            entries.append((f"{folder}/{entry_name}", filepath))

    return entries


@router.get("/tournaments/{tournament_id}/drafts/{draft_id}/export")
async def export_draft(
    tournament_id: uuid.UUID,
    draft_id: uuid.UUID,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Export a single draft as a ZIP file with PDFs and photos."""
    t_result = await db.execute(
        select(Tournament).where(Tournament.id == tournament_id)
    )
    tournament = t_result.scalar_one_or_none()
    if not tournament:
        raise HTTPException(status_code=404, detail="Tournament not found")

    d_result = await db.execute(
        select(Draft).where(Draft.id == draft_id, Draft.tournament_id == tournament_id)
    )
    draft = d_result.scalar_one_or_none()
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found")

    standings, rank_map = await _build_standings_data(tournament, db)

    # Standings PDF
    latest_draft_result = await db.execute(
        select(Draft)
        .where(Draft.tournament_id == tournament_id)
        .order_by(Draft.round_number.desc())
    )
    latest_draft = latest_draft_result.scalars().first()
    standings_round_label = f"Runde {latest_draft.round_number}" if latest_draft else "Runde 0"
    standings_pdf = generate_standings_pdf(tournament.name, standings_round_label, standings)

    # Build draft content
    draft_entries = await _build_draft_zip_content(tournament, draft, rank_map, db)

    # Build ZIP
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Standings.pdf", standings_pdf)
        for zip_path, content in draft_entries:
            if isinstance(content, bytes):
                zf.writestr(zip_path, content)
            else:
                zf.write(content, zip_path)
    buf.seek(0)

    filename = f"Draft{draft.round_number}.zip"
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/tournaments/{tournament_id}/export")
async def export_tournament(
    tournament_id: uuid.UUID,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Export entire tournament as a ZIP file with all drafts, PDFs, and photos."""
    t_result = await db.execute(
        select(Tournament).where(Tournament.id == tournament_id)
    )
    tournament = t_result.scalar_one_or_none()
    if not tournament:
        raise HTTPException(status_code=404, detail="Tournament not found")

    standings, rank_map = await _build_standings_data(tournament, db)

    # Standings PDF (overall)
    latest_draft_result = await db.execute(
        select(Draft)
        .where(Draft.tournament_id == tournament_id)
        .order_by(Draft.round_number.desc())
    )
    latest_draft = latest_draft_result.scalars().first()
    standings_round_label = f"Runde {latest_draft.round_number}" if latest_draft else "Runde 0"
    standings_pdf = generate_standings_pdf(tournament.name, standings_round_label, standings)

    # Load all drafts
    drafts_result = await db.execute(
        select(Draft)
        .where(Draft.tournament_id == tournament_id)
        .order_by(Draft.round_number)
    )
    drafts = drafts_result.scalars().all()

    # Build ZIP
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Standings_Gesamt.pdf", standings_pdf)
        for draft in drafts:
            draft_prefix = f"Draft{draft.round_number}/"
            draft_entries = await _build_draft_zip_content(
                tournament,
                draft,
                rank_map,
                db,
                prefix=draft_prefix,
                photo_folder_suffix=f" - Draft{draft.round_number}",
            )
            for zip_path, content in draft_entries:
                if isinstance(content, bytes):
                    zf.writestr(zip_path, content)
                else:
                    zf.write(content, zip_path)
    buf.seek(0)

    filename = f"{_safe_filename(tournament.name)}.zip"
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# Rename RETURNED → checkout in player-facing output, matching the export.
_PHOTO_TYPE_LABEL = {"POOL": "pool", "DECK": "deck", "RETURNED": "checkout"}


async def _build_cube_photo_data(tournament: Tournament, cube_id: uuid.UUID, db: AsyncSession):
    """Gather all photos of a single cube in a tournament, grouped by player.

    Returns a dict {"cube": Cube, "players": [...]} or None if the cube is not
    part of this tournament. Each player entry has username, record (W-L-D of
    the draft they used this cube in) and a list of {type, filename, url}.
    """
    tc = (
        await db.execute(
            select(TournamentCube)
            .where(
                TournamentCube.tournament_id == tournament.id,
                TournamentCube.cube_id == cube_id,
            )
            .options(selectinload(TournamentCube.cube))
        )
    ).scalar_one_or_none()
    if not tc:
        return None

    # All pods that used this cube (a cube can appear in more than one round).
    pods = (
        await db.execute(
            select(Pod)
            .where(Pod.tournament_cube_id == tc.id)
            .options(
                selectinload(Pod.players)
                .selectinload(PodPlayer.tournament_player)
                .selectinload(TournamentPlayer.user)
            )
        )
    ).scalars().all()

    # Map each player to the draft they used this cube in (first wins on the
    # rare reuse-across-rounds case), preserving pod/seat order.
    tp_to_draft: dict[uuid.UUID, uuid.UUID] = {}
    tp_to_user: dict[uuid.UUID, str] = {}
    ordered_tp_ids: list[uuid.UUID] = []
    for pod in pods:
        for pp in sorted(pod.players, key=lambda p: p.seat_number):
            tp_id = pp.tournament_player_id
            if tp_id not in tp_to_draft:
                tp_to_draft[tp_id] = pod.draft_id
                tp_to_user[tp_id] = pp.tournament_player.user.username
                ordered_tp_ids.append(tp_id)

    # Per-draft W-L-D records (same basis as the export).
    draft_stats: dict[uuid.UUID, dict] = {}
    for did in set(tp_to_draft.values()):
        ms = (
            await db.execute(select(Match).join(Pod).where(Pod.draft_id == did))
        ).scalars().all()
        results = [
            MatchResult(
                player1_id=str(m.player1_id),
                player2_id=str(m.player2_id) if m.player2_id else None,
                player1_wins=m.player1_wins,
                player2_wins=m.player2_wins,
                is_bye=m.is_bye,
            )
            for m in ms
            if m.reported or m.is_bye
        ]
        draft_stats[did] = calculate_points(results)

    def _record(tp_id: uuid.UUID) -> str:
        s = draft_stats.get(tp_to_draft[tp_id], {}).get(str(tp_id))
        return f"{s.match_wins}-{s.match_losses}-{s.match_draws}" if s else "0-0-0"

    # Photos for those players, oldest first so numbering is stable.
    photos = (
        await db.execute(
            select(DraftPhoto)
            .where(DraftPhoto.tournament_player_id.in_(ordered_tp_ids or [uuid.uuid4()]))
            .order_by(DraftPhoto.created_at)
        )
    ).scalars().all()

    photos_by_tp: dict[uuid.UUID, list[dict]] = {tp_id: [] for tp_id in ordered_tp_ids}
    for p in photos:
        # Only photos from the draft where the player actually used this cube.
        if p.draft_id != tp_to_draft.get(p.tournament_player_id):
            continue
        ptype = _PHOTO_TYPE_LABEL.get(p.photo_type.value, p.photo_type.value.lower())
        photos_by_tp[p.tournament_player_id].append(
            {"type": ptype, "filename": p.filename, "url": f"/uploads/{p.filename}"}
        )

    players = [
        {
            "username": tp_to_user[tp_id],
            "record": _record(tp_id),
            "photos": photos_by_tp.get(tp_id, []),
        }
        for tp_id in ordered_tp_ids
    ]

    return {"cube": tc.cube, "players": players}


async def _get_finished_tournament(tournament_id: uuid.UUID, db: AsyncSession) -> Tournament:
    """Load a tournament; 404 unless it exists AND is FINISHED (public access)."""
    tournament = (
        await db.execute(select(Tournament).where(Tournament.id == tournament_id))
    ).scalar_one_or_none()
    # Same 404 for "missing" and "not finished" so the public endpoint doesn't
    # leak whether an unfinished tournament exists.
    if not tournament or tournament.status != TournamentStatus.FINISHED:
        raise HTTPException(status_code=404, detail="Cube photos not available")
    return tournament


@router.get("/tournaments/{tournament_id}/cubes/{cube_id}/photos")
async def get_cube_photos(
    tournament_id: uuid.UUID,
    cube_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Public: list a single cube's photos (grouped by player) for a finished
    tournament. No authentication — reachable only via the unguessable UUIDs."""
    tournament = await _get_finished_tournament(tournament_id, db)
    data = await _build_cube_photo_data(tournament, cube_id, db)
    if data is None:
        raise HTTPException(status_code=404, detail="Cube not found in tournament")
    cube = data["cube"]
    return {
        "cube": {
            "id": str(cube.id),
            "name": cube.name,
            "image_url": cube.image_url,
            "artist": cube.artist,
            "notes": cube.notes,
            "description": cube.description,
        },
        "players": data["players"],
    }


@router.get("/tournaments/{tournament_id}/cubes/{cube_id}/photos.zip")
async def get_cube_photos_zip(
    tournament_id: uuid.UUID,
    cube_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Public: download all of a single cube's photos as a ZIP (finished only)."""
    tournament = await _get_finished_tournament(tournament_id, db)
    data = await _build_cube_photo_data(tournament, cube_id, db)
    if data is None:
        raise HTTPException(status_code=404, detail="Cube not found in tournament")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        type_counts: dict[tuple[str, str], int] = {}
        for pl in data["players"]:
            uname = _safe_filename(pl["username"])
            for ph in pl["photos"]:
                key = (pl["username"], ph["type"])
                idx = type_counts.get(key, 0) + 1
                type_counts[key] = idx
                suffix = "" if idx == 1 else f"_{idx}"
                entry_name = f"{ph['type']}_{pl['record']}_{uname}{suffix}.jpg"
                filepath = os.path.join(settings.upload_dir, ph["filename"])
                if os.path.exists(filepath):
                    zf.write(filepath, entry_name)
    buf.seek(0)

    filename = f"{_safe_filename(data['cube'].name)}.zip"
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
