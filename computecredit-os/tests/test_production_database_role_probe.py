import asyncio

from tools import production_database_role_probe as probe_tool


def test_probe_uses_the_startup_guard_and_marks_acceptance_open(monkeypatch):
    called = False

    async def allow(*, session_factory):
        nonlocal called
        called = True

    monkeypatch.setattr(probe_tool, "validate_production_database_role", allow)
    report = asyncio.run(probe_tool.probe("postgresql+asyncpg://runtime:secret@db/credit"))

    assert called
    assert report["status"] == "PASS"
    assert report["institutional_acceptance"] is False
    assert "secret" not in str(report)


def test_probe_blocks_non_postgres_without_connecting(monkeypatch):
    def should_not_connect(*args, **kwargs):
        raise AssertionError("non-PostgreSQL URL reached connection setup")

    monkeypatch.setattr(probe_tool, "create_async_engine", should_not_connect)
    report = asyncio.run(probe_tool.probe("sqlite+aiosqlite:///tmp/demo.db"))

    assert report["status"] == "BLOCKED"
    assert report["institutional_acceptance"] is False


def test_probe_sanitizes_driver_errors(monkeypatch):
    class Engine:
        async def dispose(self):
            pass

    def engine(*args, **kwargs):
        return Engine()

    async def fail(*, session_factory):
        raise RuntimeError("password=secret connection detail")

    monkeypatch.setattr(probe_tool, "create_async_engine", engine)
    monkeypatch.setattr(probe_tool, "validate_production_database_role", fail)
    report = asyncio.run(probe_tool.probe("postgresql+asyncpg://runtime:secret@db/credit"))

    assert report["status"] == "UNAVAILABLE"
    assert "secret" not in str(report)
