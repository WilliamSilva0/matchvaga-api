"""Geração do feedback para o candidato.

Padrão de projeto Strategy: a API depende só da interface `FeedbackGenerator`.
- `RuleBasedFeedback`: regras determinísticas, grátis e offline (padrão).
- `LLMFeedback`: usa um LLM por qualquer API compatível com OpenAI
  (OpenAI, Gemini, Groq, OpenRouter, Ollama local...). Se o LLM falhar, cai
  automaticamente no feedback por regras — a API nunca fica fora do ar por isso.
"""

from __future__ import annotations

import json
import logging
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from app.core.matcher import MatchResult
from app.core.text import redact_pii

logger = logging.getLogger(__name__)

_CATEGORY_TIPS: dict[str, str] = {
    "Linguagens": "resolva exercícios (ex.: Beecrowd, LeetCode) e publique um projeto pequeno em {skill} no GitHub",
    "Back-end": "pratique {skill} construindo uma API pequena e explique no README como rodá-la",
    "Bancos de dados": "modele um banco com 3 ou 4 tabelas e escreva consultas com {skill} em um projeto seu",
    "Cloud e DevOps": "aplique {skill} em um projeto que você já tem (ex.: containerizar ou automatizar o deploy)",
    "Dados e IA": "faça um notebook ou mini-projeto usando {skill} com um dataset público (ex.: Kaggle)",
    "Front-end": "crie uma interface simples com {skill} consumindo uma API",
    "Boas práticas": "aplique {skill} em um projeto seu e mencione isso no currículo",
    "Comportamentais": "evidencie {skill} com um exemplo concreto (trabalho em grupo, monitoria, voluntariado)",
}

_LEVEL_SUMMARY = {
    "alta": "Ótima compatibilidade! Seu perfil cobre a maior parte do que a vaga pede.",
    "media": "Compatibilidade média: você tem uma boa base, mas faltam alguns pontos importantes.",
    "baixa": "Compatibilidade baixa: esta vaga pede habilidades que ainda não aparecem no seu currículo.",
}


@dataclass
class Feedback:
    source: str  # "rules" ou "llm"
    summary: str
    recommendations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"source": self.source, "summary": self.summary, "recommendations": self.recommendations}


class FeedbackGenerator(Protocol):
    def generate(self, result: MatchResult, resume_text: str, job_text: str) -> Feedback: ...


class RuleBasedFeedback:
    max_skill_tips = 4

    def generate(self, result: MatchResult, resume_text: str, job_text: str) -> Feedback:
        recs: list[str] = []

        required = result.missing_required
        if required:
            names = ", ".join(r.skill.name for r in required)
            recs.append(f"Prioridade: estes requisitos obrigatórios não aparecem no seu currículo: {names}.")
            for req in required[: self.max_skill_tips]:
                tip = _CATEGORY_TIPS.get(req.skill.category, "pratique {skill} em um projeto pessoal")
                recs.append(f"{req.skill.name}: {tip.format(skill=req.skill.name)}.")

        if result.missing_nice:
            names = ", ".join(r.skill.name for r in result.missing_nice)
            recs.append(f"Diferenciais que podem te destacar: {names}.")

        if result.matched:
            recs.append(
                "Deixe claro ONDE você usou "
                + ", ".join(r.skill.name for r in result.matched[:3])
                + " (projeto, disciplina ou estágio) — recrutadores valorizam evidência, não só listas."
            )

        signals = result.signals
        if signals is not None:
            if not signals.has_github:
                recs.append("Adicione o link do seu GitHub: para vagas de tecnologia ele funciona como portfólio.")
            if not signals.has_linkedin:
                recs.append("Inclua o link do seu LinkedIn no topo do currículo.")
            if signals.word_count < 120:
                recs.append(
                    "Seu currículo está curto: descreva projetos, o que você construiu e quais tecnologias usou."
                )

        if result.job_seniority in {"estagio", "trainee", "junior"} and result.level != "baixa":
            recs.append("Vagas de entrada valorizam potencial: candidate-se mesmo sem cumprir 100% dos requisitos.")

        if not recs:
            recs.append("Seu currículo está bem alinhado. Revise a escrita e candidate-se!")

        return Feedback(source="rules", summary=_LEVEL_SUMMARY[result.level], recommendations=recs)


# Assinatura de uma função que faz POST de JSON e devolve JSON (injetável nos testes).
PostJSON = Callable[[str, dict, dict, float], dict]


_USER_AGENT = "MatchVaga/1.3 (+https://github.com/WilliamSilva0/matchvaga-api)"


def _urllib_post_json(url: str, payload: dict, headers: dict, timeout: float) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        # Alguns provedores (ex.: Groq, atrás do Cloudflare) recusam o User-Agent padrão do urllib.
        headers={"Content-Type": "application/json", "User-Agent": _USER_AGENT, **headers},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (URL vem da config)
        return json.loads(response.read().decode("utf-8"))


_SYSTEM_PROMPT = (
    "Você é um recrutador técnico experiente e mentor de carreira em tecnologia no Brasil. "
    "Seja honesto, específico e encorajador. Responda SOMENTE com um JSON no formato "
    '{"summary": "<2 a 3 frases>", "recommendations": ["<ação concreta>", "..."]} '
    "com no máximo 6 recomendações, em português do Brasil. "
    "Não invente experiências que não estão no currículo."
)


class LLMFeedback:
    max_chars = 4000

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str = "https://api.openai.com/v1",
        timeout: float = 20.0,
        fallback: FeedbackGenerator | None = None,
        post_json: PostJSON = _urllib_post_json,
        reasoning_effort: str | None = None,
        retry_delay: float = 1.5,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.timeout = timeout
        self.fallback = fallback or RuleBasedFeedback()
        self._post_json = post_json
        # Modelos que "pensam" (ex.: Gemini 3) ficam lentos; "minimal"/"low" deixa a resposta rápida.
        self.reasoning_effort = reasoning_effort
        self.retry_delay = retry_delay

    def _build_messages(self, result: MatchResult, resume_text: str, job_text: str) -> list[dict]:
        analysis = json.dumps(result.to_dict(), ensure_ascii=False)
        # Dados pessoais são mascarados antes de sair do nosso servidor (LGPD).
        resume = redact_pii(resume_text)[: self.max_chars]
        job = job_text[: self.max_chars]
        user = (
            f"ANÁLISE AUTOMÁTICA:\n{analysis}\n\n"
            f"CURRÍCULO:\n{resume}\n\n"
            f"VAGA:\n{job}\n\n"
            "Gere o feedback para o candidato."
        )
        return [{"role": "system", "content": _SYSTEM_PROMPT}, {"role": "user", "content": user}]

    @staticmethod
    def _parse(content: str) -> tuple[str, list[str]]:
        match = re.search(r"\{.*\}", content, re.DOTALL)
        if not match:
            raise ValueError("resposta do LLM não contém JSON")
        data = json.loads(match.group(0))
        summary = str(data["summary"]).strip()
        recs = [str(r).strip() for r in data.get("recommendations", []) if str(r).strip()]
        if not summary:
            raise ValueError("resumo vazio")
        return summary, recs[:6]

    def generate(self, result: MatchResult, resume_text: str, job_text: str) -> Feedback:
        payload = {
            "model": self.model,
            "messages": self._build_messages(result, resume_text, job_text),
            "temperature": 0.3,
        }
        if self.reasoning_effort:
            payload["reasoning_effort"] = self.reasoning_effort
        try:
            data = self._call(payload)
            content = data["choices"][0]["message"]["content"]
            summary, recs = self._parse(content)
        except Exception as exc:  # qualquer falha externa -> fallback seguro
            logger.warning("LLM indisponível, usando feedback por regras: %s", exc)
            return self.fallback.generate(result, resume_text, job_text)
        return Feedback(source="llm", summary=summary, recommendations=recs)

    def _call(self, payload: dict) -> dict:
        """Chama o LLM; tenta de novo uma vez se o serviço estiver sobrecarregado (429/5xx)."""
        headers = {"Authorization": f"Bearer {self.api_key}"}
        try:
            return self._post_json(self.url, payload, headers, self.timeout)
        except urllib.error.HTTPError as exc:
            if exc.code != 429 and exc.code < 500:
                raise
            logger.info("LLM respondeu %s; tentando de novo", exc.code)
            time.sleep(self.retry_delay)
            return self._post_json(self.url, payload, headers, self.timeout)
