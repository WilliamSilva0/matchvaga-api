"""Dependências injetadas nas rotas (Dependency Injection do FastAPI)."""

import secrets

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import APIKeyHeader

from app.config import Settings
from app.db.repository import AnalysisRepository
from app.services.analysis import AnalysisService
from app.services.jobs import GitHubJobSource

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_service(request: Request) -> AnalysisService:
    return request.app.state.service


def get_job_source(request: Request) -> GitHubJobSource:
    return request.app.state.job_source


def get_repository(request: Request) -> AnalysisRepository:
    return request.app.state.service.repository


def rate_limit(request: Request) -> None:
    """Bloqueia (HTTP 429) quem passar do limite de requisições por minuto."""
    limiter = request.app.state.rate_limiter
    if limiter is None:
        return
    client = request.client.host if request.client else "desconhecido"
    wait = limiter.hit(client)
    if wait is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Muitas requisições. Tente novamente em instantes.",
            headers={"Retry-After": limiter.retry_after_header(wait)},
        )


def require_api_key(
    api_key: str | None = Depends(_api_key_header),
    settings: Settings = Depends(get_settings),
) -> None:
    """Se API_KEY estiver configurada, as rotas protegidas exigem o header X-API-Key."""
    # compare_digest evita ataques de tempo (timing attacks) na comparação.
    if settings.api_key and not secrets.compare_digest(api_key or "", settings.api_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key ausente ou inválida (header X-API-Key).",
        )
