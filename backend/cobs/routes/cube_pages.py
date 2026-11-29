import tempfile
import uuid
from collections.abc import Iterator
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse

from cobs.config import settings
from cobs.database import get_db
from cobs.logic.cube_overview import CubeOverviewData, build_cube_overview, write_overview_zip
from cobs.schemas.cube_overview import CubeOverview

router = APIRouter(prefix="/cubes", tags=["cube-pages"])

_ZIP_SPOOL_MAX = 32 * 1024 * 1024
_CHUNK = 64 * 1024


async def _overview_or_404(db: AsyncSession, cube_id: uuid.UUID) -> CubeOverviewData:
    data = await build_cube_overview(db, cube_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Cube not found")
    return data


def _content_disposition(filename: str) -> str:
    """ASCII fallback for old clients plus the exact UTF-8 name (RFC 6266)."""
    fallback = "".join(
        c if " " <= c <= "~" and c not in '"\\/' else "_" for c in filename
    )
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename, safe='')}"


def _chunks(spool) -> Iterator[bytes]:
    try:
        while chunk := spool.read(_CHUNK):
            yield chunk
    finally:
        spool.close()


@router.get("/{cube_id}/overview", response_model=CubeOverview)
async def get_cube_overview(cube_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Public: usages, votes and deck photos of a cube across finished tournaments."""
    return (await _overview_or_404(db, cube_id)).response()


@router.get("/{cube_id}/overview.zip")
async def get_cube_overview_zip(cube_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Public: the cube page's deck photos and statistics as a ZIP."""
    data = await _overview_or_404(db, cube_id)
    # A popular cube collects hundreds of photos; past 32 MiB the ZIP goes to disk.
    spool = tempfile.SpooledTemporaryFile(max_size=_ZIP_SPOOL_MAX)
    try:
        # Off the event loop: a big ZIP must not stall the live tournament.
        await run_in_threadpool(write_overview_zip, data, settings.upload_dir, spool)
        size = spool.seek(0, 2)
        spool.seek(0)
    except BaseException:
        spool.close()
        raise
    return StreamingResponse(
        _chunks(spool),
        media_type="application/zip",
        headers={
            "Content-Disposition": _content_disposition(f"{data.cube.name}.zip"),
            "Content-Length": str(size),
        },
    )
