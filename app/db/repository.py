"""Persistência das análises em SQLite (padrão Repository).

Privacidade por design: o texto do currículo NÃO é armazenado — só o resultado
da análise. Assim o histórico e as estatísticas existem sem guardar dados pessoais.

Usamos o módulo `sqlite3` da biblioteca padrão com SQL escrito à mão, para deixar
visível o que acontece no banco. Trocar por PostgreSQL exigiria mudar só esta classe.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS analyses (
    id          TEXT PRIMARY KEY,
    created_at  TEXT NOT NULL,
    score       INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
    level       TEXT NOT NULL,
    seniority   TEXT,
    payload     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_analyses_created_at ON analyses (created_at DESC);
"""


class AnalysisRepository:
    def __init__(self, database_path: str) -> None:
        self.database_path = database_path
        Path(database_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        # Uma conexão por operação: simples e seguro com as threads do servidor.
        conn = sqlite3.connect(self.database_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def save(self, analysis: dict) -> dict:
        """Salva a análise e devolve uma cópia com `id` e `created_at`."""
        record = {
            "id": str(uuid.uuid4()),
            "created_at": datetime.now(UTC).isoformat(),
            **analysis,
        }
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO analyses (id, created_at, score, level, seniority, payload) "
                "VALUES (?, ?, ?, ?, ?, ?)",  # placeholders "?" evitam SQL injection
                (
                    record["id"],
                    record["created_at"],
                    record["score"],
                    record["level"],
                    record.get("job_seniority"),
                    json.dumps(record, ensure_ascii=False),
                ),
            )
        return record

    def get(self, analysis_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT payload FROM analyses WHERE id = ?", (analysis_id,)).fetchone()
        return json.loads(row["payload"]) if row else None

    def list_recent(self, limit: int = 20, offset: int = 0) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload FROM analyses ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
        return [json.loads(r["payload"]) for r in rows]

    def stats(self, top: int = 10) -> dict:
        """Média das notas e as habilidades que mais faltam nos currículos analisados."""
        with self._connect() as conn:
            total, average = conn.execute("SELECT COUNT(*), AVG(score) FROM analyses").fetchone()
            rows = conn.execute("SELECT payload FROM analyses").fetchall()

        missing: Counter[str] = Counter()
        for row in rows:
            for skill in json.loads(row["payload"]).get("missing_skills", []):
                missing[skill["name"]] += 1

        return {
            "total_analyses": total,
            "average_score": round(average, 1) if average is not None else None,
            "top_missing_skills": [{"name": n, "count": c} for n, c in missing.most_common(top)],
        }
