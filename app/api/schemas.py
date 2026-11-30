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
