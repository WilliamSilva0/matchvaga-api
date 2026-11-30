"""Orquestra a análise: currículo + vaga -> nota de compatibilidade explicada.

Fórmula (pesos documentados e ajustáveis):

    nota = 100 * (0.80 * cobertura_de_habilidades + 0.20 * similaridade_normalizada)

- cobertura_de_habilidades: soma dos pesos das habilidades da vaga que o
  candidato tem / soma dos pesos de todas as habilidades da vaga
  (obrigatória = 1.0, desejável = 0.5).
- similaridade_normalizada: cosseno entre os textos, dividido por 0.5 e
  limitado a 1.0 — na prática, textos reais de currículo e vaga raramente
  passam de 0.5 de cosseno, mesmo quando combinam muito bem.

Se a vaga não cita nenhuma habilidade do catálogo, a nota usa só a similaridade.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

from app.core.job_parser import Importance, JobRequirement, detect_seniority, parse_requirements
from app.core.similarity import cosine_similarity
from app.core.skills import Skill, SkillExtractor, default_extractor
from app.core.text import normalize, word_count

SKILLS_WEIGHT = 0.80
SIMILARITY_WEIGHT = 0.20
SIMILARITY_CEILING = 0.50

_GITHUB_RE = re.compile(r"github\.com/\S+")
_LINKEDIN_RE = re.compile(r"linkedin\.com/in/\S+")


@dataclass(frozen=True)
class ResumeSignals:
    """Sinais de qualidade do currículo, úteis para o feedback."""

    word_count: int
    has_github: bool
    has_linkedin: bool


@dataclass
class MatchResult:
    score: int
    level: str
    skills_coverage: float | None
    text_similarity: float
    job_seniority: str | None
    matched: list[JobRequirement] = field(default_factory=list)
    missing: list[JobRequirement] = field(default_factory=list)
    extra: list[Skill] = field(default_factory=list)
    signals: ResumeSignals | None = None

    @property
    def missing_required(self) -> list[JobRequirement]:
        return [r for r in self.missing if r.importance is Importance.REQUIRED]

    @property
    def missing_nice(self) -> list[JobRequirement]:
        return [r for r in self.missing if r.importance is Importance.NICE_TO_HAVE]

    def to_dict(self) -> dict:
        def req(r: JobRequirement) -> dict:
            return {"name": r.skill.name, "category": r.skill.category, "importance": r.importance.value}

        return {
            "score": self.score,
            "level": self.level,
            "breakdown": {
                "skills_coverage": self.skills_coverage,
                "text_similarity": self.text_similarity,
            },
            "job_seniority": self.job_seniority,
            "matched_skills": [req(r) for r in self.matched],
            "missing_skills": [req(r) for r in self.missing],
            "extra_skills": [{"name": s.name, "category": s.category} for s in self.extra],
        }


def score_level(score: int) -> str:
    if score >= 75:
        return "alta"
    if score >= 50:
        return "media"
    return "baixa"


class ResumeJobMatcher:
    def __init__(self, extractor: SkillExtractor | None = None) -> None:
        self.extractor = extractor or default_extractor()
        # Cache: a mesma vaga é comparada com muitos currículos (ex.: recomendação de vagas),
        # então guardamos o resultado da leitura de cada texto de vaga.
        self._requirements = lru_cache(maxsize=512)(self._parse_requirements)

    def _parse_requirements(self, job_text: str) -> tuple[JobRequirement, ...]:
        return tuple(parse_requirements(job_text, self.extractor))

    def match(self, resume_text: str, job_text: str) -> MatchResult:
        requirements = self._requirements(job_text)
        resume_skills = self.extractor.extract(resume_text)

        matched = [r for r in requirements if r.skill in resume_skills]
        missing = [r for r in requirements if r.skill not in resume_skills]
        required_skills = {r.skill for r in requirements}
        extra = sorted(resume_skills - required_skills, key=lambda s: (s.category, s.name))

        coverage: float | None = None
        if requirements:
            total = sum(r.weight for r in requirements)
            coverage = sum(r.weight for r in matched) / total

        similarity = cosine_similarity(resume_text, job_text)
        normalized_similarity = min(similarity / SIMILARITY_CEILING, 1.0)

        if coverage is None:
            raw = normalized_similarity
        else:
            raw = SKILLS_WEIGHT * coverage + SIMILARITY_WEIGHT * normalized_similarity
        score = round(raw * 100)

        normalized_resume = normalize(resume_text)
        return MatchResult(
            score=score,
            level=score_level(score),
            skills_coverage=round(coverage, 3) if coverage is not None else None,
            text_similarity=round(similarity, 3),
            job_seniority=detect_seniority(job_text),
            matched=matched,
            missing=missing,
            extra=extra,
            signals=ResumeSignals(
                word_count=word_count(resume_text),
                has_github=bool(_GITHUB_RE.search(normalized_resume)),
                has_linkedin=bool(_LINKEDIN_RE.search(normalized_resume)),
            ),
        )
