"""Ponto de entrada da aplicação (application factory)."""

import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from app.api.routes import router
from app.api.schemas import HealthResponse
from app.config import APP_VERSION, Settings
from app.core.matcher import ResumeJobMatcher
from app.db.repository import AnalysisRepository
from app.services.analysis import AnalysisService, build_feedback_generator
from app.services.jobs import GitHubJobSource
from app.services.rate_limit import SlidingWindowRateLimiter

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

_INDEX_HTML = Path(__file__).parent / "static" / "index.html"

DESCRIPTION = """
**MatchVaga** analisa a compatibilidade entre um currículo e uma vaga de tecnologia
e explica o resultado: habilidades que batem, o que falta (obrigatório x desejável)
e recomendações práticas para o candidato.

- Motor de NLP próprio (extração de habilidades + similaridade do cosseno), sem custo de API
- Feedback opcional por LLM (qualquer API compatível com OpenAI), com fallback automático
- Dados pessoais mascarados antes de qualquer envio externo; o currículo não é armazenado
- Limite de requisições por IP (rate limiting) nas rotas de escrita
- Recomendação de vagas reais abertas (github.com/backend-br/vagas), ordenadas pela compatibilidade
"""


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    app = FastAPI(
        title="MatchVaga API",
        version=APP_VERSION,
        description=DESCRIPTION,
        contact={"name": "William de Sousa Silva"},
        license_info={"name": "MIT"},
    )
    app.state.settings = settings
    app.state.service = AnalysisService(
        matcher=ResumeJobMatcher(),
        feedback=build_feedback_generator(settings),
        repository=AnalysisRepository(settings.database_path),
    )
    app.state.rate_limiter = (
        SlidingWindowRateLimiter(settings.rate_limit_per_minute, window_seconds=60)
        if settings.rate_limit_per_minute > 0
        else None
    )
    app.state.job_source = GitHubJobSource(
        repos=settings.jobs_repos,
        token=settings.github_token,
        snapshot_url=settings.jobs_snapshot_url,
        cache_seconds=settings.jobs_cache_seconds,
    )
    app.include_router(router)

    @app.get("/health", response_model=HealthResponse, tags=["Infra"], summary="Verifica se a API está no ar")
    def health() -> dict:
        return {
            "status": "ok",
            "version": APP_VERSION,
            "llm_enabled": settings.llm_enabled,
            "skills_in_catalog": app.state.service.matcher.extractor.size,
        }

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def index() -> str:
        return _INDEX_HTML.read_text(encoding="utf-8")

    return app


app = create_app()
