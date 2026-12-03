"""Runtime configuration. Every value comes from the environment. Secrets are never defaulted."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .security.authn import Principal

APP_DIR = Path(__file__).resolve().parent
DEFAULT_TENANT_TOOLS = {
    "learning-lab": "kb_search,ticket_create,email_send,records_export",
    "partner-tenant": "kb_search,ticket_create",
}


def _bool(value: str | None, default: bool) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _csv(value: str | None, default: str) -> frozenset[str]:
    raw = value if value not in (None, "") else default
    return frozenset(part.strip().lower() for part in raw.split(",") if part.strip())


def parse_auth_keys(raw: str) -> dict[str, Principal]:
    """AUTH_KEYS is a JSON object: {"<api key>": {"tenant_id", "caller_id", "role"}}."""
    data = json.loads(raw or "{}")
    bindings: dict[str, Principal] = {}
    for key, binding in data.items():
        if len(key) < 16:
            raise ValueError("API keys must be at least 16 characters")
        if binding["role"] not in {"reader", "operator", "approver"}:
            raise ValueError("Unknown role in AUTH_KEYS")
        bindings[key] = Principal(binding["tenant_id"], binding["caller_id"], binding["role"])
    return bindings


def parse_tenant_tools(raw: str) -> dict[str, frozenset[str]]:
    data = json.loads(raw) if raw else DEFAULT_TENANT_TOOLS
    return {
        tenant: frozenset(part.strip() for part in tools.split(",") if part.strip()) for tenant, tools in data.items()
    }


@dataclass(frozen=True)
class Settings:
    database_url: str  # the application role (RLS applies)
    schema_database_url: str  # owner role, used only for schema DDL at startup; empty means database_url
    app_db_password: str  # when set, the owner gives the application role LOGIN with this password at startup
    auth_keys: dict[str, Principal]
    model_provider: str
    azure_endpoint: str
    azure_chat_deployment: str
    azure_embedding_deployment: str
    azure_api_version: str
    azure_api_key: str
    policy_version: str
    max_steps: int
    run_deadline_seconds: float
    tool_deadline_seconds: float
    max_retries_cap: int
    backoff_base_seconds: float
    rate_limit_capacity: int
    rate_limit_refill_per_second: float
    approval_ttl_seconds: int
    enable_fault_injection: bool
    planner_trust_retrieved: bool
    email_allowed_domains: frozenset[str]
    tenant_tools: dict[str, frozenset[str]]
    max_arguments_bytes: int
    max_arguments_depth: int
    cost_per_1k_tokens_usd: float
    corpus_dir: Path
    code_root: Path

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Settings:
        provider = env.get("MODEL_PROVIDER", "fixture").strip().lower()
        if provider not in {"fixture", "azure"}:
            raise ValueError("MODEL_PROVIDER must be fixture or azure")
        return cls(
            database_url=env.get("DATABASE_URL", ""),
            schema_database_url=env.get("SCHEMA_DATABASE_URL", ""),
            app_db_password=env.get("APP_DB_PASSWORD", ""),
            auth_keys=parse_auth_keys(env.get("AUTH_KEYS", "")),
            model_provider=provider,
            azure_endpoint=env.get("AZURE_OPENAI_ENDPOINT", ""),
            azure_chat_deployment=env.get("AZURE_OPENAI_CHAT_DEPLOYMENT", ""),
            azure_embedding_deployment=env.get("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", ""),
            azure_api_version=env.get("AZURE_OPENAI_API_VERSION", "2024-10-21"),
            azure_api_key=env.get("AZURE_OPENAI_API_KEY", ""),
            policy_version=env.get("POLICY_VERSION", "p50-policy-2026.12.1"),
            max_steps=int(env.get("MAX_STEPS", "12")),
            run_deadline_seconds=float(env.get("RUN_DEADLINE_SECONDS", "15")),
            tool_deadline_seconds=float(env.get("TOOL_DEADLINE_SECONDS", "2")),
            max_retries_cap=int(env.get("MAX_RETRIES_CAP", "3")),
            backoff_base_seconds=float(env.get("BACKOFF_BASE_SECONDS", "0.05")),
            rate_limit_capacity=int(env.get("RATE_LIMIT_CAPACITY", "30")),
            rate_limit_refill_per_second=float(env.get("RATE_LIMIT_REFILL_PER_SECOND", "5")),
            approval_ttl_seconds=int(env.get("APPROVAL_TTL_SECONDS", "3600")),
            enable_fault_injection=_bool(env.get("ENABLE_FAULT_INJECTION"), False),
            planner_trust_retrieved=_bool(env.get("PLANNER_TRUST_RETRIEVED"), False),
            email_allowed_domains=_csv(env.get("EMAIL_ALLOWED_DOMAINS"), "acme.example,customer.example"),
            tenant_tools=parse_tenant_tools(env.get("TENANT_TOOLS", "")),
            max_arguments_bytes=int(env.get("MAX_ARGUMENTS_BYTES", "4096")),
            max_arguments_depth=int(env.get("MAX_ARGUMENTS_DEPTH", "6")),
            cost_per_1k_tokens_usd=float(env.get("COST_PER_1K_TOKENS_USD", "0.002")),
            corpus_dir=APP_DIR / "fixtures",
            code_root=APP_DIR,
        )
