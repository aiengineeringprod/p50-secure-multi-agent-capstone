"""Shared test constants. Keys are fixed test values, never real credentials."""

import os

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "postgresql+asyncpg://p50:change-me@127.0.0.1:55474/p50_test")
# Owner role: schema DDL and raw test setup only. It bypasses nothing, but tests use it to seed and tamper.
# Application role: what the API connects as. Row-level security applies to it.
TEST_APP_PASSWORD = os.environ.get("TEST_APP_DB_PASSWORD", "test-app-role-password-0123456789")
TEST_APP_DATABASE_URL = os.environ.get(
    "TEST_APP_DATABASE_URL", f"postgresql+asyncpg://p50_app:{TEST_APP_PASSWORD}@127.0.0.1:55474/p50_test"
)

KEYS = {
    "steward": "test-steward-key-0123456789abcdef",  # learning-lab approver
    "operator": "test-operator-key-0123456789abcdef",  # learning-lab operator
    "reader": "test-reader-key-0123456789abcdef",  # learning-lab reader
    "partner": "test-partner-key-0123456789abcdef",  # partner-tenant operator
    "partner_reader": "test-prdr-key-0123456789abcdef",  # partner-tenant reader
}

AUTH_KEYS = {
    KEYS["steward"]: {"tenant_id": "learning-lab", "caller_id": "steward-1", "role": "approver"},
    KEYS["operator"]: {"tenant_id": "learning-lab", "caller_id": "operator-1", "role": "operator"},
    KEYS["reader"]: {"tenant_id": "learning-lab", "caller_id": "reader-1", "role": "reader"},
    KEYS["partner"]: {"tenant_id": "partner-tenant", "caller_id": "partner-op", "role": "operator"},
    KEYS["partner_reader"]: {"tenant_id": "partner-tenant", "caller_id": "partner-reader", "role": "reader"},
}


def headers(name: str) -> dict[str, str]:
    return {"X-API-Key": KEYS[name]}
