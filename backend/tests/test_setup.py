import httpx
import pytest

from app import db, main
from app.config import Settings


def test_clean_dsn_removes_only_channel_binding():
    dsn = "postgresql://u:p%40ss@host.neon.tech/db?sslmode=require&channel_binding=require"
    assert db.clean_dsn(dsn) == "postgresql://u:p%40ss@host.neon.tech/db?sslmode=require"


def test_settings_never_print_secrets():
    settings = Settings(**{name: "top-secret" for name in Settings.model_fields})
    assert "top-secret" not in repr(settings) + str(settings)


@pytest.mark.parametrize("error, expected", [(db.DatabaseNotConfigured(), "not set up"), (OSError("host x"), "unreachable")])
async def test_health_reports_database_problems_without_details(monkeypatch, error, expected):
    async def broken_pool():
        raise error

    monkeypatch.setattr(main, "get_pool", broken_pool)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as client:
        response = await client.get("/api/health")
    assert response.json() == {"app": "ok", "database": expected}
