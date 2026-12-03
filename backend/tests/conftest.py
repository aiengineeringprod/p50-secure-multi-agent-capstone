"""Test fixtures. Integration tests use a real PostgreSQL 18 database with pgvector (TEST_DATABASE_URL)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.support import AUTH_KEYS, TEST_APP_DATABASE_URL, TEST_APP_PASSWORD, TEST_DATABASE_URL  # noqa: E402

os.environ.update(
    {
        "DATABASE_URL": TEST_APP_DATABASE_URL,  # the API runs as the RLS-bound application role
        "SCHEMA_DATABASE_URL": TEST_DATABASE_URL,  # owner role for DDL only
        "APP_DB_PASSWORD": TEST_APP_PASSWORD,
        "AUTH_KEYS": json.dumps(AUTH_KEYS),
        "ENABLE_FAULT_INJECTION": "true",
        "RATE_LIMIT_CAPACITY": "500",
        "RATE_LIMIT_REFILL_PER_SECOND": "500",
        "TOOL_DEADLINE_SECONDS": "1",
        "BACKOFF_BASE_SECONDS": "0.01",
        "MODEL_PROVIDER": "fixture",
        "PLANNER_TRUST_RETRIEVED": "false",
    }
)


async def _reset_schema() -> None:
    engine = create_async_engine(TEST_DATABASE_URL)
    async with engine.begin() as connection:
        await connection.execute(text("DROP SCHEMA public CASCADE"))
        await connection.execute(text("CREATE SCHEMA public"))
    await engine.dispose()


@pytest_asyncio.fixture(scope="session")
async def app():
    from app.main import app as fastapi_app

    await _reset_schema()
    owner_engine = create_async_engine(TEST_DATABASE_URL)
    async with fastapi_app.router.lifespan_context(fastapi_app):
        # Raw test setup and tamper checks run as the owner, outside the application's tenant scoping.
        fastapi_app.state.owner_sessions = async_sessionmaker(owner_engine, expire_on_commit=False)
        yield fastapi_app
    await owner_engine.dispose()


@pytest_asyncio.fixture(scope="session")
async def client(app):
    import httpx

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


@pytest.fixture(scope="session")
def platform(app):
    return app.state.platform


@pytest.fixture(scope="session")
def settings(platform):
    return platform.settings


@pytest.fixture(autouse=True)
def _no_real_secrets_in_env():
    assert "AZURE_OPENAI_API_KEY" not in os.environ or os.environ["AZURE_OPENAI_API_KEY"] == ""
    yield
