"""Camada de serviço: junta motor de IA + feedback + banco.

As rotas HTTP só chamam este serviço; ele não sabe nada de HTTP. Isso deixa a
regra de negócio testável sem subir servidor e fácil de reaproveitar (CLI, fila...).
"""

from __future__ import annotations

from app.config import Settings
from app.core.feedback import FeedbackGenerator, LLMFeedback, RuleBasedFeedback
from app.core.job_parser import ignored_ranges
from app.core.matcher import MatchResult, ResumeJobMatcher
from app.core.study_plan import build_study_plan
from app.db.repository import AnalysisRepository


def build_feedback_generator(settings: Settings) -> FeedbackGenerator:
    """Usa o LLM só se ele estiver configurado; senão, o feedback por regras."""
    if settings.llm_enabled:
        return LLMFeedback(
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            base_url=settings.llm_base_url,
            timeout=settings.llm_timeout_seconds,
            reasoning_effort=settings.llm_reasoning_effort,
        )
    return RuleBasedFeedback()


class AnalysisService:
    def __init__(
        self,
        matcher: ResumeJobMatcher,
        feedback: FeedbackGenerator,
        repository: AnalysisRepository,
    ) -> None:
        self.matcher = matcher
        self.feedback = feedback
        self.repository = repository

    def analyze(self, resume_text: str, job_text: str) -> dict:
        result = self.matcher.match(resume_text, job_text)
        feedback = self.feedback.generate(result, resume_text, job_text)
        saved = self.repository.save(
            {**result.to_dict(), "feedback": feedback.to_dict(), "study_plan": build_study_plan(result.missing)}
        )
        # Marcações para a interface destacar as habilidades no texto da vaga.
        # Não vão para o banco: só fazem sentido junto do texto, que não guardamos.
        return {**saved, "job_highlights": self.highlights(result, job_text)}

    def highlights(self, result: MatchResult, job_text: str) -> list[dict]:
        status = {r.skill: "tem" for r in result.matched}
        status.update({r.skill: f"falta_{r.importance.value}" for r in result.missing})
        ignored = ignored_ranges(job_text, self.matcher.extractor)
        return [
            {"start": span.start, "end": span.end, "skill": span.skill.name, "status": status[span.skill]}
            for span in self.matcher.extractor.find_spans(job_text)
            if span.skill in status and not any(a <= span.start < b for a, b in ignored)
        ]

    def extract_skills(self, text: str) -> dict:
        return _group_by_category(sorted(self.matcher.extractor.extract(text)))

    def catalog(self) -> dict:
        return _group_by_category(self.matcher.extractor.skills)


def _group_by_category(skills) -> dict:
    by_category: dict[str, list[str]] = {}
    for skill in skills:
        by_category.setdefault(skill.category, []).append(skill.name)
    return {"total": sum(len(v) for v in by_category.values()), "by_category": by_category}
