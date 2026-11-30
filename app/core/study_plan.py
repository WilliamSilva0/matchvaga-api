"""Plano de estudos: para cada habilidade que falta, o que estudar e como provar que aprendeu.

Os recursos ficam em app/data/learning.json (links gratuitos e oficiais). Habilidades
sem entrada própria usam o padrão da sua categoria (ex.: um roadmap de back-end).
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from app.core.job_parser import Importance, JobRequirement

LEARNING_FILE = Path(__file__).resolve().parent.parent / "data" / "learning.json"


@lru_cache(maxsize=1)
def _catalog() -> dict:
    return json.loads(LEARNING_FILE.read_text(encoding="utf-8"))


def _resources_for(name: str, category: str) -> dict:
    catalog = _catalog()
    entry = catalog["skills"].get(name) or catalog["categories"].get(category)
    if entry is None:
        return {"hours": 10, "resources": [], "project": f"Usar {name} em um projeto seu"}
    return {**entry, "project": entry["project"].format(skill=name)}


def build_study_plan(missing: list[JobRequirement], limit: int = 6) -> dict:
    """Obrigatórias primeiro (são as que mais pesam na nota); depois os diferenciais."""
    ordered = sorted(missing, key=lambda r: r.importance is not Importance.REQUIRED)[:limit]
    items = []
    for req in ordered:
        info = _resources_for(req.skill.name, req.skill.category)
        items.append(
            {
                "skill": req.skill.name,
                "importance": req.importance.value,
                "hours": info["hours"],
                "resources": info["resources"],
                "project": info["project"],
            }
        )
    return {"total_hours": sum(i["hours"] for i in items), "items": items}
