"""Rotas HTTP da versão 1 da API."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status

from app.api.deps import get_job_source, get_repository, get_service, get_settings, rate_limit, require_api_key
from app.api.schemas import (
    AnalysisRequest,
    AnalysisResponse,
    ExtractRequest,
    ExtractResponse,
    JobRecommendationRequest,
    JobRecommendationResponse,
    ResumeTextResponse,
    StatsResponse,
)
from app.config import Settings
from app.db.repository import AnalysisRepository
from app.services.analysis import AnalysisService
from app.services.jobs import GitHubJobSource, JobSourceError, recommend_jobs
from app.services.pdf import PDFExtractionError, extract_text_from_pdf

router = APIRouter(prefix="/api/v1")

Service = Annotated[AnalysisService, Depends(get_service)]
Repository = Annotated[AnalysisRepository, Depends(get_repository)]
JobSource = Annotated[GitHubJobSource, Depends(get_job_source)]


def _read_pdf(resume_file: UploadFile, settings: Settings) -> str:
    data = resume_file.file.read(settings.max_pdf_bytes + 1)
    if len(data) > settings.max_pdf_bytes:
        raise HTTPException(413, "PDF maior que o limite permitido.")
    try:
        return extract_text_from_pdf(data)
    except PDFExtractionError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post(
    "/analyses",
    response_model=AnalysisResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Análises"],
    summary="Analisa a compatibilidade entre um currículo e uma vaga",
    dependencies=[Depends(require_api_key), Depends(rate_limit)],
)
def create_analysis(body: AnalysisRequest, service: Service) -> dict:
    return service.analyze(body.resume_text, body.job_description)


@router.post(
    "/analyses/pdf",
    response_model=AnalysisResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Análises"],
    summary="Mesma análise, enviando o currículo em PDF",
    dependencies=[Depends(require_api_key), Depends(rate_limit)],
)
def create_analysis_from_pdf(
    service: Service,
    settings: Annotated[Settings, Depends(get_settings)],
    resume_file: Annotated[UploadFile, File(description="Currículo em PDF (até 2 MB)")],
    job_description: Annotated[str, Form(min_length=50, max_length=20_000)],
) -> dict:
    return service.analyze(_read_pdf(resume_file, settings), job_description)


@router.get(
    "/analyses",
    response_model=list[AnalysisResponse],
    tags=["Análises"],
    summary="Lista as análises mais recentes",
)
def list_analyses(
    repository: Repository,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[dict]:
    return repository.list_recent(limit=limit, offset=offset)


@router.get(
    "/analyses/{analysis_id}",
    response_model=AnalysisResponse,
    tags=["Análises"],
    summary="Busca uma análise pelo id",
)
def get_analysis(analysis_id: str, repository: Repository) -> dict:
    analysis = repository.get(analysis_id)
    if analysis is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Análise não encontrada.")
    return analysis


@router.post(
    "/skills/extract",
    response_model=ExtractResponse,
    tags=["Habilidades"],
    summary="Extrai as habilidades técnicas e comportamentais de um texto",
    dependencies=[Depends(rate_limit)],
)
def extract_skills(body: ExtractRequest, service: Service) -> dict:
    return service.extract_skills(body.text)


@router.get(
    "/skills",
    response_model=ExtractResponse,
    tags=["Habilidades"],
    summary="Lista todas as habilidades que o motor reconhece, por categoria",
)
def list_skills(service: Service) -> dict:
    return service.catalog()


@router.get(
    "/stats",
    response_model=StatsResponse,
    tags=["Estatísticas"],
    summary="Nota média e habilidades que mais faltam nos currículos analisados",
)
def get_stats(repository: Repository) -> dict:
    return repository.stats()


@router.post(
    "/resumes/text",
    response_model=ResumeTextResponse,
    tags=["Currículos"],
    summary="Extrai o texto de um currículo em PDF",
    dependencies=[Depends(rate_limit)],
)
def resume_text_from_pdf(
    settings: Annotated[Settings, Depends(get_settings)],
    resume_file: Annotated[UploadFile, File(description="Currículo em PDF (até 2 MB)")],
) -> dict:
    text = _read_pdf(resume_file, settings)
    return {"text": text, "characters": len(text)}


@router.post(
    "/jobs/recommendations",
    response_model=JobRecommendationResponse,
    tags=["Vagas"],
    summary="Recomenda vagas reais abertas, ordenadas pela compatibilidade com o currículo",
    dependencies=[Depends(rate_limit)],
)
def recommend(body: JobRecommendationRequest, service: Service, job_source: JobSource) -> dict:
    try:
        feed = job_source.feed()
    except JobSourceError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Não foi possível buscar as vagas agora. Tente novamente em alguns minutos.",
        ) from exc

    jobs = recommend_jobs(
        service.matcher,
        body.resume_text,
        feed.postings,
        levels=set(body.levels),
        remote_only=body.remote_only,
        brazil_only=body.brazil_only,
        limit=body.limit,
    )
    return {
        "source": feed.source,
        "fetched_at": feed.fetched_at or None,
        "stale": feed.stale,
        "total_open": len(feed.postings),
        "jobs": jobs,
    }
