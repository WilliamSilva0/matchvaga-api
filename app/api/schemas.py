"""Contratos da API (Pydantic): validam a entrada e documentam a saída no Swagger."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

_EXAMPLE_RESUME = (
    "Estudante de Ciência da Computação. Projetos: API em Python com FastAPI e SQLite, "
    "testes com pytest, versionamento com Git. Inglês intermediário. github.com/exemplo"
)
_EXAMPLE_JOB = (
    "Estágio Back-end Python\nRequisitos:\n- Python e SQL\n- Git\nDiferenciais:\n- Docker\n- Experiência com LLMs"
)


class AnalysisRequest(BaseModel):
    resume_text: str = Field(..., min_length=50, max_length=20_000, description="Texto do currículo")
    job_description: str = Field(..., min_length=50, max_length=20_000, description="Descrição da vaga")

    model_config = ConfigDict(
        json_schema_extra={"examples": [{"resume_text": _EXAMPLE_RESUME, "job_description": _EXAMPLE_JOB}]}
    )


class ExtractRequest(BaseModel):
    text: str = Field(..., min_length=3, max_length=20_000)


class SkillOut(BaseModel):
    name: str
    category: str


class RequirementOut(SkillOut):
    importance: Literal["obrigatoria", "desejavel"]


class ScoreBreakdown(BaseModel):
    skills_coverage: float | None = Field(
        None, description="Fração ponderada das habilidades da vaga presentes no currículo (0 a 1)"
    )
    text_similarity: float = Field(..., description="Similaridade do cosseno entre os textos (0 a 1)")


class FeedbackOut(BaseModel):
    source: Literal["rules", "llm"]
    summary: str
    recommendations: list[str]


class Highlight(BaseModel):
    start: int = Field(..., description="Posição inicial no texto da vaga")
    end: int
    skill: str
    status: Literal["tem", "falta_obrigatoria", "falta_desejavel"]


class StudyResource(BaseModel):
    title: str
    url: str


class StudyItem(BaseModel):
    skill: str
    importance: Literal["obrigatoria", "desejavel"]
    hours: int = Field(..., description="Estimativa de horas para chegar ao nível básico")
    resources: list[StudyResource]
    project: str = Field(..., description="Mini-projeto para provar a habilidade no portfólio")


class StudyPlan(BaseModel):
    total_hours: int
    items: list[StudyItem]


class AnalysisResponse(BaseModel):
    id: str
    created_at: datetime
    score: int = Field(..., ge=0, le=100)
    level: Literal["alta", "media", "baixa"]
    breakdown: ScoreBreakdown
    job_seniority: str | None
    matched_skills: list[RequirementOut]
    missing_skills: list[RequirementOut]
    extra_skills: list[SkillOut]
    feedback: FeedbackOut
    study_plan: StudyPlan = Field(default_factory=lambda: StudyPlan(total_hours=0, items=[]))
    job_highlights: list[Highlight] = Field(
        default_factory=list, description="Onde cada habilidade aparece no texto da vaga (só na criação)"
    )


class ExtractResponse(BaseModel):
    total: int
    by_category: dict[str, list[str]]


class MissingSkillCount(BaseModel):
    name: str
    count: int


class StatsResponse(BaseModel):
    total_analyses: int
    average_score: float | None
    top_missing_skills: list[MissingSkillCount]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    version: str
    llm_enabled: bool
    skills_in_catalog: int


Seniority = Literal["estagio", "trainee", "junior", "pleno", "senior", "especialista"]


class JobRecommendationRequest(BaseModel):
    resume_text: str = Field(..., min_length=50, max_length=20_000, description="Texto do currículo")
    levels: list[Seniority] = Field(
        default_factory=list, description="Níveis desejados (vazio = todos). Vagas sem nível sempre aparecem."
    )
    remote_only: bool = Field(False, description="Mostrar só vagas remotas")
    brazil_only: bool = Field(True, description="Esconder vagas no exterior")
    limit: int = Field(10, ge=1, le=30)

    model_config = ConfigDict(
        json_schema_extra={"examples": [{"resume_text": _EXAMPLE_RESUME, "levels": ["estagio", "junior"]}]}
    )


class RecommendedJob(BaseModel):
    id: int
    title: str
    url: str = Field(..., description="Página da vaga (issue no GitHub)")
    apply_url: str | None = Field(None, description="Link para se candidatar (site, formulário, e-mail ou WhatsApp)")
    apply_kind: Literal["site", "email", "whatsapp"] | None = None
    created_at: datetime
    labels: list[str]
    seniority: str | None
    modality: str | None
    country: Literal["brasil", "exterior"] | None = None
    community: str = Field("backend-br", description="Comunidade que publicou a vaga no GitHub")
    affinity: int = Field(
        ..., ge=0, le=100, description="F1 entre cobertura da vaga e aproveitamento do currículo (ordena a lista)"
    )
    affinity_level: Literal["alta", "media", "baixa"]
    score: int = Field(..., ge=0, le=100, description="Compatibilidade com a vaga, igual à da análise completa")
    level: Literal["alta", "media", "baixa"]
    matched_skills: list[str]
    missing_required: list[str]
    missing_nice: list[str]
    description: str = Field(..., description="Texto da vaga usado na comparação")


class JobRecommendationResponse(BaseModel):
    source: str
    fetched_at: datetime | None
    stale: bool = Field(..., description="True se o GitHub falhou e estas vagas vieram do cache")
    total_open: int
    jobs: list[RecommendedJob]


class ResumeTextResponse(BaseModel):
    text: str
    characters: int
