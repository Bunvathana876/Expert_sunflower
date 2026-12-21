"""Unit tests for deployment resilience, URL normalization, and health aliases."""

from __future__ import annotations

import ssl

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.db.session import (
    build_async_engine_kwargs,
    prepare_async_database_url_and_args,
    prepare_sync_database_url_and_args,
)
from app.main import create_app


def test_prepare_async_database_url_postgres_alias() -> None:
    raw = "postgres://sunflower_user:secret@db.render.internal:5432/sunflower_db"
    clean_url, connect_args = prepare_async_database_url_and_args(raw)
    assert clean_url.startswith("postgresql+asyncpg://")
    assert "sunflower_user:secret@db.render.internal:5432/sunflower_db" in clean_url
    assert connect_args == {}


def test_prepare_async_database_url_postgresql_alias() -> None:
    raw = "postgresql://sunflower_user:secret@localhost:5432/sunflower_db"
    clean_url, connect_args = prepare_async_database_url_and_args(raw)
    assert clean_url.startswith("postgresql+asyncpg://")
    assert connect_args == {}


def test_prepare_async_database_url_supabase_pooler_with_sslmode() -> None:
    raw = (
        "postgresql://postgres.projectref:pass123@"
        "aws-0-ap-southeast-2.pooler.supabase.com:5432/postgres?sslmode=require&pgbouncer=true"
    )
    clean_url, connect_args = prepare_async_database_url_and_args(raw)
    assert clean_url.startswith("postgresql+asyncpg://")
    # sslmode and pgbouncer must be stripped from asyncpg URL query
    assert "sslmode" not in clean_url
    assert "pgbouncer" not in clean_url
    assert connect_args.get("statement_cache_size") == 0
    ssl_val = connect_args.get("ssl")
    assert isinstance(ssl_val, ssl.SSLContext)
    assert ssl_val.verify_mode == ssl.CERT_NONE


def test_prepare_async_database_url_with_sslrootcert() -> None:
    import certifi
    cert_file = certifi.where()
    raw = f"postgresql+asyncpg://user:pass@remote:5432/db?sslmode=verify-full&sslrootcert={cert_file}"
    clean_url, connect_args = prepare_async_database_url_and_args(raw)
    assert "sslmode" not in clean_url
    assert "sslrootcert" not in clean_url
    assert isinstance(connect_args.get("ssl"), ssl.SSLContext)


def test_prepare_async_database_url_sqlite() -> None:
    raw = "sqlite+aiosqlite:///:memory:"
    clean_url, connect_args = prepare_async_database_url_and_args(raw)
    assert clean_url == raw
    assert connect_args == {}


def test_settings_admin_password_optional_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    monkeypatch.setenv("ADMIN_PASSWORD", "")
    settings = Settings(
        DATABASE_URL="sqlite+aiosqlite:///:memory:",
        JWT_SECRET="super-secret-key-that-is-at-least-32-bytes-long",
    )
    assert settings.ADMIN_PASSWORD == ""


@pytest.mark.asyncio
async def test_api_v1_health_endpoints() -> None:
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # /api/v1/health/live
        live_res = await client.get("/api/v1/health/live")
        assert live_res.status_code == 200
        assert live_res.json()["status"] == "ok"

        # /api/v1/health
        health_res = await client.get("/api/v1/health")
        assert health_res.status_code == 200
        assert "db" in health_res.json()
        assert "migration" in health_res.json()


def test_prepare_sync_database_url_for_supabase_pooler() -> None:
    raw = (
        "postgres://postgres.proj:secret@"
        "aws-0-ap-southeast-1.pooler.supabase.com:6543/postgres?sslmode=require&pgbouncer=true"
    )
    clean_url, connect_args = prepare_sync_database_url_and_args(raw)
    assert clean_url.startswith("postgresql+psycopg://")
    assert "pgbouncer" not in clean_url
    assert "sslmode=require" in clean_url
    assert connect_args.get("prepare_threshold") is None
    assert "prepare_threshold" in connect_args


def test_build_async_engine_kwargs_postgres_and_sqlite() -> None:
    settings = Settings(
        DATABASE_URL="sqlite+aiosqlite:///:memory:",
        JWT_SECRET="super-secret-key-that-is-at-least-32-bytes-long",
        DB_POOL_SIZE=7,
        DB_MAX_OVERFLOW=14,
        DB_POOL_RECYCLE=240,
        DB_CONNECT_TIMEOUT=8,
        DB_COMMAND_TIMEOUT=25,
    )

    pg_kwargs = build_async_engine_kwargs(
        "postgresql+asyncpg://u:p@host:5432/db",
        {"statement_cache_size": 0},
        settings,
    )
    assert pg_kwargs["pool_size"] == 7
    assert pg_kwargs["max_overflow"] == 14
    assert pg_kwargs["pool_recycle"] == 240
    assert pg_kwargs["connect_args"]["statement_cache_size"] == 0
    assert pg_kwargs["connect_args"]["timeout"] == 8
    assert pg_kwargs["connect_args"]["command_timeout"] == 25

    sqlite_kwargs = build_async_engine_kwargs("sqlite+aiosqlite:///:memory:", {}, settings)
    assert "pool_size" not in sqlite_kwargs
    assert "max_overflow" not in sqlite_kwargs
    assert sqlite_kwargs["connect_args"] == {}
