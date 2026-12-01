"""Configuração via variáveis de ambiente (12-factor app): nada de segredo no código."""

from __future__ import annotations

import os
from dataclasses import dataclass

APP_VERSION = "1.4.0"


@dataclass(frozen=True)
class Settings:
    database_path: str = "data/matchvaga.db"
    api_key: str | None = None  # se definida, exige o header X-API-Key nas rotas de escrita
    max_pdf_bytes: int = 2 * 1024 * 1024
    llm_api_key: str | None = None
    llm_model: str | None = None
    llm_base_url: str = "https://api.openai.com/v1"
    llm_timeout_seconds: float = 20.0
    llm_reasoning_effort: str | None = None
    rate_limit_per_minute: int = 30  # requisições POST por IP por minuto; 0 desativa
    # Repositórios públicos de vagas (issues) de comunidades brasileiras
    jobs_repos: tuple[str, ...] = (
        "backend-br/vagas",
        "soujava/vagas-java",
        "phpdevbr/vagas",
        "frontendbr/vagas",
        "react-brasil/vagas",
        "datascience-br/vagas",
        "qa-brasil/vagas",
        "androiddevbr/vagas",
        "CocoaHeadsBrasil/vagas",
    )
    jobs_cache_seconds: int = 1800
    # Cópia das vagas atualizada pelo GitHub Actions (vazio = usar só a API do GitHub)
    jobs_snapshot_url: str | None = None
    github_token: str | None = None  # opcional: aumenta o limite da API do GitHub

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_api_key and self.llm_model)

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            database_path=os.getenv("DATABASE_PATH", cls.database_path),
            api_key=os.getenv("API_KEY") or None,
            max_pdf_bytes=int(os.getenv("MAX_PDF_BYTES", cls.max_pdf_bytes)),
            llm_api_key=os.getenv("LLM_API_KEY") or None,
            llm_model=os.getenv("LLM_MODEL") or None,
            llm_base_url=os.getenv("LLM_BASE_URL", cls.llm_base_url),
            llm_timeout_seconds=float(os.getenv("LLM_TIMEOUT_SECONDS", cls.llm_timeout_seconds)),
            llm_reasoning_effort=os.getenv("LLM_REASONING_EFFORT") or None,
            rate_limit_per_minute=int(os.getenv("RATE_LIMIT_PER_MINUTE", cls.rate_limit_per_minute)),
            jobs_repos=tuple(r.strip() for r in os.getenv("JOBS_REPOS", "").split(",") if r.strip()) or cls.jobs_repos,
            jobs_cache_seconds=int(os.getenv("JOBS_CACHE_SECONDS", cls.jobs_cache_seconds)),
            jobs_snapshot_url=os.getenv("JOBS_SNAPSHOT_URL") or None,
            github_token=os.getenv("GITHUB_TOKEN") or None,
        )
