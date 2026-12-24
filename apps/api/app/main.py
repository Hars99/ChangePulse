"""HTTP process health and database-readiness endpoints for ChangePulse."""

from datetime import datetime
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.config import Settings
from app.db import database_is_ready, get_engine
from app.query_service import get_answer_service, get_coverage_note
from app.reporting import ReportingService, require_operator
from app.repository_registry import APPROVED_PUBLIC_REPOSITORIES, RepositoryRegistry
from packages.rag.core import ProviderFailure

app = FastAPI(title="ChangePulse API", version="0.1.0")


class RepositoryRegistration(BaseModel):
    repository: Literal["fastapi/fastapi", "php/php-src"]
    slack_channel_id: str = Field(min_length=2, max_length=255)


class RepositoryResponse(BaseModel):
    id: str
    owner: str
    name: str
    slack_channel_id: str
    active: bool


class RepositoryListResponse(BaseModel):
    repositories: list[RepositoryResponse]


def get_repository_registry() -> RepositoryRegistry:
    return RepositoryRegistry(get_engine())


@app.get(
    "/api/v1/operator/repositories",
    response_model=RepositoryListResponse,
    dependencies=[Depends(require_operator)],
    tags=["operator"],
)
def list_repositories() -> RepositoryListResponse:
    return RepositoryListResponse(
        repositories=[
            RepositoryResponse.model_validate(row) for row in get_repository_registry().list()
        ]
    )


@app.post(
    "/api/v1/operator/repositories",
    response_model=RepositoryResponse,
    dependencies=[Depends(require_operator)],
    tags=["operator"],
)
def register_repository(request: RepositoryRegistration) -> RepositoryResponse:
    try:
        return RepositoryResponse.model_validate(
            get_repository_registry().register(request.repository, request.slack_channel_id)
        )
    except ValueError as error:
        raise HTTPException(
            status_code=409 if "already" in str(error) else 422, detail=str(error)
        ) from error


@app.delete(
    "/api/v1/operator/repositories/{owner}/{name}",
    dependencies=[Depends(require_operator)],
    tags=["operator"],
)
def disable_repository(owner: str, name: str) -> dict[str, bool]:
    if not get_repository_registry().disable(f"{owner}/{name}"):
        raise HTTPException(status_code=404, detail="active repository not found")
    return {"disabled": True}


class QueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    source_scope: list[str] = Field(min_length=1)
    as_of: datetime | None = None
    mode: Literal["lexical", "dense", "hybrid"] = "hybrid"
    top_k: int = Field(default=5, ge=1, le=20)


class CitationResponse(BaseModel):
    source_id: str
    source_version_id: str
    canonical_url: str
    title: str
    locator: str
    source_updated_at: datetime


class QueryResponse(BaseModel):
    request_id: str
    answer: str
    confidence_label: Literal["grounded", "insufficient"]
    citations: list[CitationResponse]
    knowledge_as_of: datetime | None
    coverage_note: str


class HealthResponse(BaseModel):
    """Safe process or dependency health result."""

    status: str


class OperatorSourcesResponse(BaseModel):
    """Dashboard-safe source and synchronization metadata."""

    counts: dict[str, int]
    source_groups: list[dict[str, object]]
    sync_cursors: list[dict[str, object]]


class EvaluationRunResponse(BaseModel):
    """Safe experiment metadata and aggregate metrics for operators."""

    id: str
    dataset_version: str
    dataset_hash: str
    corpus_snapshot_hash: str
    status: str
    configuration: dict[str, object]
    provider_kind: Literal["deterministic", "hosted"]
    aggregate: dict[str, object]
    started_at: datetime
    completed_at: datetime | None


class EvaluationRunsResponse(BaseModel):
    runs: list[EvaluationRunResponse]


class EvaluationFailureResponse(BaseModel):
    case_id: str
    question: str | None
    category: str | None
    mode: str
    recall_at_5: float | None
    reciprocal_rank: float | None
    citation_valid: bool | None
    citation_support: bool | None
    abstained: bool | None
    failure_code: str | None
    latency_ms: int
    retrieved_source_version_ids: list[str]


class EvaluationRunDetailResponse(EvaluationRunResponse):
    failures: list[EvaluationFailureResponse]


def get_reporting_service() -> ReportingService:
    """Construct the read-only reporting service from the application engine."""

    return ReportingService(get_engine())


@app.get("/healthz", response_model=HealthResponse, tags=["health"])
def healthz() -> HealthResponse:
    """Report that the API process is alive without probing dependencies."""

    return HealthResponse(status="ok")


@app.get(
    "/readyz",
    response_model=HealthResponse,
    responses={503: {"model": HealthResponse}},
    tags=["health"],
)
def readyz() -> HealthResponse | JSONResponse:
    """Report database readiness without exposing database details or credentials."""

    if database_is_ready():
        return HealthResponse(status="ready")
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"status": "not_ready"},
    )


@app.post("/api/v1/query", response_model=QueryResponse, tags=["query"])
def query(request: QueryRequest) -> QueryResponse | JSONResponse:
    """Return a public-evidence answer; no arbitrary source scope or citation URL is accepted."""
    try:
        source_scopes = Settings().validate_query_scopes(request.source_scope)
    except ValueError:
        return JSONResponse(status_code=403, content={"detail": "source scope is not allowed"})
    if any(
        repository in request.question.lower() and repository not in source_scopes
        for repository in APPROVED_PUBLIC_REPOSITORIES
    ):
        return JSONResponse(
            status_code=422,
            content={"detail": "ask in the scope for the repository named in the question"},
        )
    registry = get_repository_registry()
    if any(
        scope in APPROVED_PUBLIC_REPOSITORIES and not registry.is_active(scope)
        for scope in source_scopes
    ):
        return JSONResponse(status_code=403, content={"detail": "repository is not active"})
    try:
        answer, citations, abstained = get_answer_service().answer(
            request.question, request.mode, request.top_k, request.as_of, source_scopes
        )
    except ProviderFailure as error:
        return JSONResponse(status_code=503, content={"detail": error.category})
    return QueryResponse(
        request_id="local-query",
        answer=answer,
        confidence_label="insufficient" if abstained else "grounded",
        citations=[
            CitationResponse(
                source_id=str(e.source_id),
                source_version_id=str(e.source_version_id),
                canonical_url=e.canonical_url,
                title=e.title,
                locator=e.locator,
                source_updated_at=e.source_updated_at,
            )
            for e in citations
        ],
        knowledge_as_of=request.as_of,
        coverage_note=get_coverage_note(source_scopes),
    )


@app.get(
    "/api/v1/sources",
    response_model=OperatorSourcesResponse,
    dependencies=[Depends(require_operator)],
    tags=["operator"],
)
def sources() -> OperatorSourcesResponse:
    """Return authenticated, read-only public-source and sync reporting."""

    return OperatorSourcesResponse.model_validate(get_reporting_service().sources())


@app.get(
    "/api/v1/evals/runs",
    response_model=EvaluationRunsResponse,
    dependencies=[Depends(require_operator)],
    tags=["operator"],
)
def evaluation_runs() -> EvaluationRunsResponse:
    """Return authenticated, read-only evaluation run history."""

    return EvaluationRunsResponse(
        runs=[
            EvaluationRunResponse.model_validate(run)
            for run in get_reporting_service().evaluation_runs()
        ]
    )


@app.get(
    "/api/v1/evals/runs/{run_id}",
    response_model=EvaluationRunDetailResponse,
    dependencies=[Depends(require_operator)],
    tags=["operator"],
)
def evaluation_run(run_id: str) -> EvaluationRunDetailResponse:
    """Return one authenticated evaluation run with dashboard-safe failures."""

    report = get_reporting_service().evaluation_run(run_id)
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="evaluation run not found",
        )
    return EvaluationRunDetailResponse.model_validate(report)
