import os
from pathlib import Path
import tempfile

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

tmp = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or (
    "sqlite+aiosqlite:///" + (Path(tmp.name) / "test.db").as_posix()
)
from apps.api.main import app
from apps.api.seed import seed


@pytest.fixture(scope="session")
def client():
    import asyncio

    root = Path(__file__).resolve().parents[1]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    command.upgrade(cfg, "head")

    async def seed_and_disconnect():
        from apps.api.db import engine

        await seed()
        await engine.dispose()

    asyncio.run(seed_and_disconnect())
    with TestClient(app) as c:
        yield c
        from apps.api.db import engine

        c.portal.call(engine.dispose)
    tmp.cleanup()
