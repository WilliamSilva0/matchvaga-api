"""Extração de habilidades (skills) a partir de texto livre.

Abordagem: um catálogo curado (app/data/skills.json) + expressões regulares com
"fronteiras" cuidadosas. É a técnica de NER baseada em dicionário (gazetteer):
simples, rápida, sem custo de API e 100% explicável — dá para dizer exatamente
por que cada habilidade foi encontrada.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.core.text import normalize, normalize_with_map

DEFAULT_CATALOG = Path(__file__).resolve().parent.parent / "data" / "skills.json"

# Caracteres que, se aparecerem colados ao termo, indicam que é OUTRA palavra.
# Ex.: "sql" dentro de "mysql" não conta; "java" dentro de "javascript" não conta;
# "linguagem c" seguido de "#" é C#, não C.
_WORD_CHARS = r"a-z0-9+#"


@dataclass(frozen=True, order=True)
class Skill:
    name: str
    category: str


def _alias_pattern(alias: str) -> str:
    escaped = re.escape(alias)
    # Aceita plural simples no final do termo:
    # "microsservico" casa com "microsservicos", "embedding" com "embeddings".
    plural = "s?" if alias[-1].isalpha() else ""
    return rf"(?<![{_WORD_CHARS}]){escaped}{plural}(?![{_WORD_CHARS}])"


class SkillExtractor:
    """Encontra habilidades conhecidas em um texto."""

    def __init__(self, catalog: list[dict]) -> None:
        self._patterns: list[tuple[Skill, re.Pattern[str]]] = []
        by_name: dict[str, Skill] = {}
        for entry in catalog:
            skill = Skill(name=entry["name"], category=entry["category"])
            by_name[skill.name] = skill
            aliases = sorted({normalize(a) for a in entry["aliases"]}, key=len, reverse=True)
            combined = "|".join(_alias_pattern(a) for a in aliases)
            self._patterns.append((skill, re.compile(combined)))

        # Habilidades implícitas: quem cita "PostgreSQL" sabe "SQL".
        self._implies: dict[Skill, set[Skill]] = {
            by_name[e["name"]]: {by_name[target] for target in e.get("implies", [])}
            for e in catalog
            if e.get("implies")
        }

    @classmethod
    def from_file(cls, path: Path = DEFAULT_CATALOG) -> SkillExtractor:
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(data["skills"])

    @property
    def size(self) -> int:
        return len(self._patterns)

    @property
    def skills(self) -> list[Skill]:
        """Todas as habilidades do catálogo, na ordem do arquivo."""
        return [skill for skill, _ in self._patterns]

    def extract(self, text: str) -> set[Skill]:
        """Retorna o conjunto de habilidades mencionadas no texto."""
        # Usa os trechos sem sobreposição: "React Native" não conta também como "React".
        found = {span.skill for span in self._spans(normalize(text))}
        # Repete até estabilizar, para cadeias como NestJS -> Node.js -> (outras).
        while True:
            implied = set().union(*(self._implies.get(s, set()) for s in found)) - found
            if not implied:
                return found
            found |= implied

    def find_spans(self, text: str) -> list[SkillSpan]:
        """Posições (no texto original) de cada menção a uma habilidade, sem sobreposição."""
        normalized, index = normalize_with_map(text)
        return [
            SkillSpan(start=index[s.start], end=index[s.end - 1] + 1, skill=s.skill) for s in self._spans(normalized)
        ]

    def _spans(self, normalized: str) -> list[SkillSpan]:
        """Trechos (no texto normalizado) de cada habilidade, sem sobreposição."""
        spans = [
            SkillSpan(start=m.start(), end=m.end(), skill=skill)
            for skill, pattern in self._patterns
            for m in pattern.finditer(normalized)
        ]
        return _remove_overlaps(spans)


@dataclass(frozen=True)
class SkillSpan:
    """Trecho do texto original onde uma habilidade foi citada."""

    start: int
    end: int
    skill: Skill


def _remove_overlaps(spans: list[SkillSpan]) -> list[SkillSpan]:
    """Se dois trechos se sobrepõem ("node.js" contém "js"), fica o mais longo."""
    kept: list[SkillSpan] = []
    for span in sorted(spans, key=lambda s: (s.start, -(s.end - s.start))):
        if not kept or span.start >= kept[-1].end:
            kept.append(span)
    return kept


@lru_cache(maxsize=1)
def default_extractor() -> SkillExtractor:
    """Instância única (o catálogo é carregado e compilado só uma vez)."""
    return SkillExtractor.from_file()
