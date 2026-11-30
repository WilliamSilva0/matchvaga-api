"""Leitura estruturada de uma descrição de vaga.

Uma vaga não pesa todas as habilidades igualmente: "Requisitos" é diferente de
"Diferenciais", e o que aparece em "Benefícios" (ex.: "curso de inglês") nem é
requisito. Este módulo identifica as seções e classifica cada habilidade.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

from app.core.skills import Skill, SkillExtractor
from app.core.text import normalize


class Importance(StrEnum):
    REQUIRED = "obrigatoria"
    NICE_TO_HAVE = "desejavel"


class _Section(StrEnum):
    REQUIRED = "required"
    NICE = "nice"
    IGNORED = "ignored"
    NEUTRAL = "neutral"


# Peso de cada importância no cálculo da compatibilidade.
IMPORTANCE_WEIGHT: dict[Importance, float] = {
    Importance.REQUIRED: 1.0,
    Importance.NICE_TO_HAVE: 0.5,
}

_HEADER_KEYWORDS: dict[_Section, tuple[str, ...]] = {
    _Section.NICE: (
        "diferencia",
        "desejavel",
        "desejaveis",
        "nice to have",
        "bonus",
        "plus",
        "seria legal",
        "sera um diferencial",
    ),
    _Section.REQUIRED: (
        "requisito",
        "obrigatorio",
        "o que esperamos",
        "o que buscamos",
        "qualificac",
        "requirements",
        "must have",
        "necessario",
        "voce precisa",
        "pre-requisito",
    ),
    _Section.IGNORED: ("beneficio", "benefits", "oferecemos", "sobre a empresa", "sobre nos", "about us"),
    _Section.NEUTRAL: ("responsabilidade", "atividades", "atribuic", "o que voce vai fazer", "sobre a vaga"),
}

_INLINE_NICE = re.compile(r"diferencia|desejavel|nice to have|\bplus\b|nao obrigatori|nao e obrigatori")

_SENIORITY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("estagio", re.compile(r"\b(estagio|estagiari[oa]s?|internship|intern)\b")),
    ("trainee", re.compile(r"\btrainee\b")),
    ("junior", re.compile(r"\b(junior|jr)\b")),
    ("pleno", re.compile(r"\b(pleno|mid[- ]level)\b")),
    ("senior", re.compile(r"\b(senior|sr)\b")),
    ("especialista", re.compile(r"\b(especialista|staff|principal)\b")),
]


@dataclass(frozen=True)
class JobRequirement:
    skill: Skill
    importance: Importance

    @property
    def weight(self) -> float:
        return IMPORTANCE_WEIGHT[self.importance]


def _detect_header(line: str, has_skills: bool) -> _Section | None:
    """Decide se a linha é um cabeçalho de seção.

    É cabeçalho se termina com ":" (ex.: "Requisitos:") ou se é curta e não cita
    nenhuma habilidade (ex.: "Diferenciais"). Assim, "Python é requisito" continua
    sendo conteúdo, e não título.
    """
    clean = line.strip(" \t#*-•").strip()
    if not clean or len(clean) > 60:
        return None
    looks_like_header = clean.endswith(":") or (len(clean.split()) <= 5 and not has_skills)
    if not looks_like_header and ":" not in clean:
        return None
    # "Requisitos: Python e SQL" -> o que vem antes do ":" é o título.
    title = clean.split(":", 1)[0] if ":" in clean else clean
    for section, keywords in _HEADER_KEYWORDS.items():
        if any(k in title for k in keywords):
            return section
    return None


@dataclass(frozen=True)
class _Line:
    start: int  # posição do início da linha no texto original
    end: int
    section: _Section
    skills: frozenset[Skill]
    text: str  # linha normalizada


def _scan_lines(job_text: str, extractor: SkillExtractor) -> list[_Line]:
    """Percorre a vaga linha a linha, sabendo em que seção cada linha está."""
    lines: list[_Line] = []
    current = _Section.NEUTRAL
    position = 0
    for raw_line in job_text.splitlines(keepends=True):
        start, position = position, position + len(raw_line)
        line = normalize(raw_line)
        if not line.strip():
            continue
        skills = frozenset(extractor.extract(line))
        header = _detect_header(line.rstrip("\r\n"), has_skills=bool(skills))
        if header is not None:
            current = header
        lines.append(_Line(start, position, current, skills, line))
    return lines


def ignored_ranges(job_text: str, extractor: SkillExtractor) -> list[tuple[int, int]]:
    """Trechos da vaga que não contam como requisito (ex.: "Benefícios")."""
    return [(ln.start, ln.end) for ln in _scan_lines(job_text, extractor) if ln.section is _Section.IGNORED]


def parse_requirements(job_text: str, extractor: SkillExtractor) -> list[JobRequirement]:
    """Lista as habilidades da vaga, cada uma com sua importância.

    Regras:
    - Seção "Requisitos" (ou vaga sem seções)   -> obrigatória
    - Seção "Diferenciais"/"Desejável"           -> desejável
    - Linha que diz "diferencial" em qualquer seção -> desejável
    - Seção "Responsabilidades"                  -> obrigatória (é o dia a dia da vaga)
    - Seção "Benefícios"/"Sobre a empresa"       -> ignorada
    Se a habilidade aparece em mais de um lugar, vale a maior importância.
    """
    found: dict[Skill, Importance] = {}

    for line in _scan_lines(job_text, extractor):
        if line.section is _Section.IGNORED or not line.skills:
            continue

        nice = line.section is _Section.NICE or bool(_INLINE_NICE.search(line.text))
        importance = Importance.NICE_TO_HAVE if nice else Importance.REQUIRED

        for skill in line.skills:
            previous = found.get(skill)
            if previous is None or IMPORTANCE_WEIGHT[importance] > IMPORTANCE_WEIGHT[previous]:
                found[skill] = importance

    return sorted(
        (JobRequirement(skill, imp) for skill, imp in found.items()),
        key=lambda r: (-r.weight, r.skill.category, r.skill.name),
    )


def detect_seniority(job_text: str) -> str | None:
    """Nível da vaga: a primeira menção no texto vence (normalmente está no título)."""
    text = normalize(job_text)
    best: tuple[int, str] | None = None
    for level, pattern in _SENIORITY_PATTERNS:
        match = pattern.search(text)
        if match and (best is None or match.start() < best[0]):
            best = (match.start(), level)
    return best[1] if best else None
