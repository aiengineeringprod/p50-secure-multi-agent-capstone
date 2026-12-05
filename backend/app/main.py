"""FastAPI application. Versioned routes under /v1, health and metrics, and OpenAPI with examples.

Authentication: X-API-Key maps to tenant, caller and role. The tenant is never read from a body.
Errors: {"error": {"code", "message"}, "request_id"}.
"""

from __future__ import annotations

import logging
import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__
from .config import Settings
from .contracts import (
    CONTRACT_VERSION,
    ApprovalDecision,
    ApprovalView,
    AuditEventView,
    RunCreate,
    RunView,
    SessionView,
    SpanView,
)
from .db import apply_schema, make_engine, make_sessionmaker, ping, set_app_role_login
from .errors import DomainError
from .ingestion.pipeline import ingest_corpus
from .providers import build_provider
from .security.access_filter import CLEARANCE
from .security.audit import AuditLog
from .security.authn import ROLE_RANK, AuthenticationError, Principal, authenticate
from .services import ApprovalService, Platform, RetrievalService, RunService, build_platform
from .store import Store

logger = logging.getLogger("p50.api")
CODE_MODULES: dict[str, str] = {
    "supervisor": "graph/builder.py",
    "routing": "graph/routing.py",
    "gateway": "gateway/gateway.py",
    "policy": "security/policy.py",
    "approval": "security/approval.py",
    "access": "security/access_filter.py",
    "audit": "security/audit.py",
    "untrusted": "security/untrusted.py",
    "reviewer": "agents/reviewer.py",
}


def _error(request: Request, status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message}, "request_id": request.state.request_id},
        headers={"X-Request-ID": request.state.request_id},
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = Settings.from_env(os.environ)
    engine = make_engine(settings.database_url)
    sessions = make_sessionmaker(engine)
    store = Store(sessions)
    provider = build_provider(settings)
    try:
        if os.environ.get("P50_SKIP_SCHEMA") != "1":
            # Only schema bootstrap uses the owner credential; runtime queries use the RLS-bound role.
            schema_engine = make_engine(settings.schema_database_url or settings.database_url)
            try:
                await apply_schema(schema_engine)
                if settings.app_db_password:
                    await set_app_role_login(schema_engine, settings.app_db_password)
            finally:
                await schema_engine.dispose()
            counts = await ingest_corpus(settings.corpus_dir, store, provider)
            logger.info("ingestion %s", counts)
        platform: Platform = build_platform(settings, store, AuditLog(sessions), provider)
        app.state.platform = platform
        app.state.engine = engine
        app.state.runs = RunService(platform)
        app.state.approvals = ApprovalService(platform, app.state.runs)
        app.state.retrieval = RetrievalService(platform)
        yield
    finally:
        try:
            await provider.aclose()
        finally:
            await engine.dispose()


app = FastAPI(
    title="P50 Secure Multi-Agent Capstone",
    version=__version__,
    summary="Supervisor-routed agents behind a policy-gated tool gateway, human approval and a hash-chained audit trail.",
    description=(
        "Submit a task. A LangGraph supervisor routes retrieval, planning, writing and review agents. Every tool call "
        "passes the deny-by-default policy and, for high-risk actions, a human approval bound to the argument digest. "
        "Retrieval is filtered by tenant and clearance inside SQL. Every step leaves a trace span and an audit event."
    ),
    openapi_tags=[
        {"name": "runs", "description": "Submit and inspect supervised runs."},
        {"name": "approvals", "description": "Human decisions on high-risk tool calls."},
        {"name": "retrieval", "description": "Access-filtered knowledge base search."},
        {"name": "governance", "description": "Session, catalogue, policy and audit verification."},
        {"name": "system", "description": "Health, metrics and allowlisted source for the Knowledge Base."},
    ],
    lifespan=lifespan,
)


@app.middleware("http")
async def request_context(request: Request, call_next):  # type: ignore[no-untyped-def]
    request.state.request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(DomainError)
async def domain_error(request: Request, exc: DomainError) -> JSONResponse:
    return _error(request, exc.status, exc.code, exc.message)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Messages name the field and the rule. They never echo the submitted value.
    fields = sorted({".".join(str(p) for p in err["loc"][1:]) or "body" for err in exc.errors()})
    return _error(request, 422, "VALIDATION_FAILED", "Request failed validation: " + ", ".join(fields)[:300])


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(exc.status_code, "HTTP_ERROR")
    return _error(request, exc.status_code, code, str(exc.detail)[:200])


def get_platform(request: Request) -> Platform:
    return request.app.state.platform


def current_principal(
    request: Request, x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None
) -> Principal:
    settings: Settings = request.app.state.platform.settings
    try:
        return authenticate(x_api_key, settings.auth_keys)
    except AuthenticationError as exc:
        raise DomainError(401, "AUTHENTICATION_REQUIRED", "A valid X-API-Key header is required.") from exc


Caller = Annotated[Principal, Depends(current_principal)]


def require_role(principal: Principal, minimum: str) -> None:
    if ROLE_RANK.get(principal.role, -1) < ROLE_RANK[minimum]:
        raise DomainError(403, "ROLE_NOT_PERMITTED", f"This action requires the {minimum} role.")


# ---- system ---------------------------------------------------------------------------------
@app.get(
    "/health/live", tags=["system"], summary="Liveness", description="The process is up. Does not touch dependencies."
)
async def live() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.get(
    "/health/ready",
    tags=["system"],
    summary="Readiness",
    description="Database reachable and the contract version is served. Returns 503 when not ready.",
    responses={503: {"description": "A dependency is not ready"}},
)
async def ready(request: Request) -> JSONResponse:
    platform = get_platform(request)
    database_ok = await ping(request.app.state.engine)
    body = {
        "status": "ready" if database_ok else "not_ready",
        "database": database_ok,
        "model_provider": platform.provider.name,
        "contract_version": CONTRACT_VERSION,
    }
    return JSONResponse(status_code=200 if database_ok else 503, content=body)


@app.get(
    "/metrics",
    tags=["system"],
    summary="Prometheus metrics",
    description="Counters and histograms with bounded labels. No tenant identifiers or content.",
    response_class=PlainTextResponse,
)
async def metrics() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get(
    "/v1/code/{module}",
    tags=["system"],
    summary="Allowlisted source for the Knowledge Base",
    description="Returns one of nine allowlisted modules. Arbitrary paths and configuration are never exposed.",
)
def code(module: Annotated[str, PathParam(pattern="^[a-z]+$")], caller: Caller) -> dict[str, str]:
    relative = CODE_MODULES.get(module)
    if relative is None:
        raise DomainError(404, "NOT_FOUND", "Module is not in the allowlist.")
    root = Path(__file__).resolve().parent
    return {"module": module, "path": f"app/{relative}", "source": (root / relative).read_text()}


# ---- governance -----------------------------------------------------------------------------
@app.get(
    "/v1/session",
    tags=["governance"],
    summary="Who am I",
    response_model=SessionView,
    description="Returns the identity bound to the API key, its clearance and the active policy version.",
)
async def session(request: Request, caller: Caller) -> SessionView:
    platform = get_platform(request)
    return SessionView(
        tenant_id=caller.tenant_id,
        caller_id=caller.caller_id,
        role=caller.role,
        clearance=list(CLEARANCE[caller.role]),
        model_provider=platform.provider.name,
        policy_version=platform.settings.policy_version,
        contract_version=CONTRACT_VERSION,
    )


@app.get(
    "/v1/catalog",
    tags=["governance"],
    summary="Tool catalogue with caller-level decisions",
    description="Lists every registered tool with the decision the policy gives this caller before arguments are known.",
)
async def catalog(request: Request, caller: Caller) -> dict[str, Any]:
    return {
        "policy_version": get_platform(request).policy.version,
        "tools": get_platform(request).policy.catalog_for(caller),
    }


@app.get(
    "/v1/policy",
    tags=["governance"],
    summary="Active policy summary",
    description="Version, bounds and per-tenant tool enablement. No secrets.",
)
async def policy(request: Request, caller: Caller) -> dict[str, Any]:
    settings = get_platform(request).settings
    return {
        "policy_version": settings.policy_version,
        "max_steps": settings.max_steps,
        "run_deadline_seconds": settings.run_deadline_seconds,
        "tool_deadline_seconds": settings.tool_deadline_seconds,
        "max_retries_cap": settings.max_retries_cap,
        "approval_ttl_seconds": settings.approval_ttl_seconds,
        "email_allowed_domains": sorted(settings.email_allowed_domains),
        "tenant_tools": {t: sorted(v) for t, v in settings.tenant_tools.items()},
        "max_arguments_bytes": settings.max_arguments_bytes,
        "fault_injection_enabled": settings.enable_fault_injection,
    }


@app.get(
    "/v1/audit/verify",
    tags=["governance"],
    summary="Verify the audit hash chain",
    description="Approvers only. Recomputes every link. A single edited event breaks verification.",
)
async def verify_audit(request: Request, caller: Caller) -> dict[str, Any]:
    require_role(caller, "approver")
    return await get_platform(request).audit.verify(caller.tenant_id)


# ---- runs -----------------------------------------------------------------------------------
@app.post(
    "/v1/runs",
    tags=["runs"],
    summary="Submit a supervised run",
    response_model=RunView,
    status_code=201,
    responses={
        200: {"description": "Idempotent replay of an earlier request"},
        409: {"description": "Idempotency-Key reused with a different body"},
    },
    description=(
        "Operators and approvers may submit. The supervisor runs retrieval, planning, writing and "
        "review, then sends proposals to the gateway. High-risk actions wait for approval."
    ),
)
async def create_run(
    request: Request,
    body: RunCreate,
    caller: Caller,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=128)] = None,
) -> JSONResponse:
    require_role(caller, "operator")
    service: RunService = request.app.state.runs
    view, created = await service.create(
        caller, body, idempotency_key=idempotency_key, request_id=request.state.request_id
    )
    return JSONResponse(
        status_code=201 if created else 200, content=_json(view), headers={"X-Request-ID": request.state.request_id}
    )


@app.get(
    "/v1/runs",
    tags=["runs"],
    summary="List runs visible to the caller",
    description="Readers see their own runs. Operators and approvers see the tenant's runs.",
)
async def list_runs(request: Request, caller: Caller) -> list[dict[str, Any]]:
    return _json(await request.app.state.runs.list(caller))


@app.get(
    "/v1/runs/{run_id}",
    tags=["runs"],
    summary="Get one run with its evidence",
    response_model=RunView,
    description="Plan, access-filtered evidence excerpts, review verdict, tool calls with policy decisions, approvals.",
)
async def get_run(request: Request, run_id: Annotated[str, PathParam(max_length=36)], caller: Caller) -> dict[str, Any]:
    return _json(await request.app.state.runs.get(caller, run_id))


@app.get(
    "/v1/runs/{run_id}/trace",
    tags=["runs"],
    summary="Trace spans for a run",
    response_model=list[SpanView],
    description="One span per supervisor node, gateway stage and tool attempt. Names, timings and codes only.",
)
async def run_trace(
    request: Request, run_id: Annotated[str, PathParam(max_length=36)], caller: Caller
) -> list[dict[str, Any]]:
    return _json(await request.app.state.runs.trace(caller, run_id))


@app.get(
    "/v1/runs/{run_id}/audit",
    tags=["runs"],
    summary="Audit events for a run",
    response_model=list[AuditEventView],
    description="Append-only, hash-chained events for this run in order.",
)
async def run_audit(
    request: Request, run_id: Annotated[str, PathParam(max_length=36)], caller: Caller
) -> list[dict[str, Any]]:
    return _json(await request.app.state.runs.audit_events(caller, run_id))


# ---- approvals ------------------------------------------------------------------------------
@app.get(
    "/v1/approvals",
    tags=["approvals"],
    summary="List approvals for the tenant",
    response_model=list[ApprovalView],
    description="Filter with status=pending to see the approval queue.",
)
async def list_approvals(
    request: Request,
    caller: Caller,
    status: Annotated[str | None, Query(pattern="^(pending|approved|denied|expired|executed)$")] = None,
) -> list[dict[str, Any]]:
    return _json(await request.app.state.approvals.list(caller, status))


@app.post(
    "/v1/approvals/{approval_id}/decision",
    tags=["approvals"],
    summary="Approve or deny a pending action",
    response_model=ApprovalView,
    description=(
        "Approvers only, and never for their own request. An approval executes exactly the stored "
        "arguments, and only if their digest still matches. Expired approvals cannot be executed."
    ),
    responses={
        403: {"description": "Role or separation-of-duties refusal"},
        404: {"description": "Not found in this tenant"},
        409: {"description": "Not pending, or expired"},
    },
)
async def decide_approval(
    request: Request, approval_id: Annotated[str, PathParam(max_length=36)], body: ApprovalDecision, caller: Caller
) -> dict[str, Any]:
    return _json(await request.app.state.approvals.decide(caller, approval_id, body, request.state.request_id))


# ---- retrieval ------------------------------------------------------------------------------
@app.get(
    "/v1/retrieval/search",
    tags=["retrieval"],
    summary="Access-filtered search",
    description="Searches only the caller's tenant and clearance. Every query is audited without content.",
)
async def search(
    request: Request,
    caller: Caller,
    q: Annotated[str, Query(min_length=3, max_length=300)],
    top_k: Annotated[int, Query(ge=1, le=8)] = 4,
) -> list[dict[str, Any]]:
    return _json(await request.app.state.retrieval.search(caller, q, top_k))


def _json(value: Any) -> Any:
    """Serialise service output through the contracts, so response shapes are enforced."""
    from fastapi.encoders import jsonable_encoder

    return jsonable_encoder(value)
