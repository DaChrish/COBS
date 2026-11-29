import asyncio
from collections.abc import AsyncGenerator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from cobs.app import create_app
from cobs.config import settings
from cobs.database import get_db
from cobs.models import Base

TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"

# Default password for test accounts; satisfies the 8-character minimum.
PW = "pw-12345"

# Names for test accounts that are created new (required since Paket 6).
NAMES = {"first_name": "Vor", "last_name": "Nach"}

engine = create_async_engine(TEST_DATABASE_URL, echo=False)
TestSession = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


@pytest.fixture(scope="session")
def event_loop():
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(autouse=True)
async def setup_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.fixture(autouse=True)
def upload_dir(tmp_path, monkeypatch):
    """Keep every test out of the real backend/uploads/ (it holds real tournament photos)."""
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    return tmp_path


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession]:
    async with TestSession() as session:
        yield session


async def override_get_db() -> AsyncGenerator[AsyncSession]:
    async with TestSession() as session:
        yield session


@pytest.fixture
async def client() -> AsyncGenerator[AsyncClient]:
    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c
