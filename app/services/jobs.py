"""Vagas reais: busca e recomendação.

Fonte: o repositório público github.com/backend-br/vagas, onde empresas publicam
vagas de back-end como issues, com labels de nível (Júnior, Pleno...), modalidade
(Remoto, Híbrido...) e tecnologias. Lemos pela API oficial do GitHub.

Cuidados de engenharia:
- Cache em memória (padrão: 30 min): a API do GitHub permite só 60 requisições
  por hora sem autenticação, e as vagas não mudam a cada segundo.
- Requisição condicional (ETag): se nada mudou, o GitHub responde 304 e essa
  resposta NÃO conta no limite.
- Se o GitHub falhar, devolvemos o último resultado bom marcado como "stale"
  (desatualizado) em vez de quebrar a página.
- Fonte principal: uma cópia das vagas gerada pelo GitHub Actions a cada 6 h
  (scripts/snapshot_jobs.py), porque servidores gratuitos compartilham IP e o
  limite de 60 req/hora da API sem autenticação acaba rápido.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from app.core.job_parser import detect_seniority
from app.core.matcher import ResumeJobMatcher
from app.core.text import normalize

logger = logging.getLogger(__name__)

# Labels do repositório que classificam a vaga.
LEVEL_LABELS = {
    "estagiario": "estagio",
    "junior": "junior",
    "pleno": "pleno",
    "senior": "senior",
    "especialista": "especialista",
}
MODALITY_LABELS = {"remoto": "remoto", "hibrido": "hibrido", "presencial": "presencial"}
# Tipo de contratação: aparece como etiqueta, mas não é habilidade.
CONTRACT_LABELS = {"clt", "pj", "contrato", "freelance", "estagio"}
# Labels de moderação: vaga recusada, link quebrado ou abandonada não é recomendada.
EXCLUDED_LABELS = {"triagem-recusada", "link-quebrado", "stale"}
# Labels internas que não interessam ao candidato.
HIDDEN_LABELS = {"verificada", "em-triagem", "formato-sugerido", "dependencies"}


# Localização: o repositório backend-br/vagas põe o local entre colchetes no título,
# ex.: "[São Paulo, Brasil] ...", "[Remoto] ...", "[Cidade do México, México] ...".
_BR_PLACES = (
    "brasil",
    "brazil",
    "sao paulo",
    "rio de janeiro",
    "belo horizonte",
    "curitiba",
    "porto alegre",
    "florianopolis",
    "recife",
    "salvador",
    "fortaleza",
    "brasilia",
    "joao pessoa",
    "campinas",
    "goiania",
    "manaus",
    "belem",
    "natal",
    "vitoria",
    "maceio",
    "aracaju",
    "teresina",
    "sao luis",
    "campina grande",
)
_BR_STATES = re.compile(r"\b(ac|al|ap|am|ba|ce|df|es|go|ma|mt|ms|mg|pa|pb|pr|pe|pi|rj|rn|rs|ro|rr|sc|sp|se|to)\b")
_PT_REMOTE = ("remoto", "home office", "100% remoto")


def detect_country(title: str) -> str | None:
    """'brasil', 'exterior' ou None (não dá para saber)."""
    match = re.match(r"\s*\[([^\]]+)\]", title)
    if not match:
        return None
    place = normalize(match.group(1))
    if any(p in place for p in _BR_PLACES) or _BR_STATES.search(place):
        return "brasil"
    if any(p in place for p in _PT_REMOTE):
        return "brasil"  # vaga remota anunciada em português, num repositório brasileiro
    return "exterior"


class JobSourceError(RuntimeError):
    """Não foi possível obter vagas (e não há cache para usar)."""


@dataclass(frozen=True)
class JobPosting:
    id: int
    title: str
    url: str
    body: str
    labels: tuple[str, ...]
    created_at: str

    @property
    def _normalized_labels(self) -> set[str]:
        return {normalize(label) for label in self.labels}

    @property
    def seniority(self) -> str | None:
        for label in self._normalized_labels:
            if label in LEVEL_LABELS:
                return LEVEL_LABELS[label]
        return detect_seniority(self.title)

    @property
    def modality(self) -> str | None:
        for label in self._normalized_labels:
            if label in MODALITY_LABELS:
                return MODALITY_LABELS[label]
        title = normalize(self.title)
        return "remoto" if "remote" in title or "remoto" in title else None

    @property
    def country(self) -> str | None:
        return detect_country(self.title)

    @property
    def display_labels(self) -> list[str]:
        return [label for label in self.labels if normalize(label) not in HIDDEN_LABELS]

    @property
    def matching_text(self) -> str:
        """Texto usado na comparação. As labels de tecnologia entram como requisitos."""
        not_skills = LEVEL_LABELS.keys() | MODALITY_LABELS.keys() | CONTRACT_LABELS
        techs = [label for label in self.display_labels if normalize(label) not in not_skills]
        header = f"{self.title}\nTecnologias: {', '.join(techs)}\n" if techs else f"{self.title}\n"
        return header + self.body


@dataclass(frozen=True)
class JobFeed:
    postings: list[JobPosting]
    fetched_at: str
    stale: bool
    source: str


# GET que devolve (status, json, headers). Injetável nos testes.
FetchJSON = Callable[[str, dict, float], tuple[int, object, dict]]


def _urllib_get_json(url: str, headers: dict, timeout: float) -> tuple[int, object, dict]:
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (URL fixa do GitHub)
            return response.status, json.loads(response.read().decode("utf-8")), dict(response.headers)
    except urllib.error.HTTPError as exc:
        if exc.code == 304:  # "nada mudou desde o seu ETag"
            return 304, None, dict(exc.headers)
        raise


def _parse_issue(issue: dict) -> JobPosting | None:
    if "pull_request" in issue:  # a API de issues também lista PRs
        return None
    labels = tuple(label["name"] for label in issue.get("labels", []))
    if {normalize(label) for label in labels} & EXCLUDED_LABELS:
        return None
    return JobPosting(
        id=issue["number"],
        title=issue["title"].strip(),
        url=issue["html_url"],
        body=issue.get("body") or "",
        labels=labels,
        created_at=issue["created_at"],
    )


class GitHubJobSource:
    """Busca as vagas, com cache, em duas fontes, na ordem:

    1. Cópia (snapshot) gerada a cada 6 h pelo GitHub Actions deste projeto e lida
       pelo raw.githubusercontent.com, que não tem o limite da API sem autenticação.
    2. A própria API do GitHub, se a cópia não estiver disponível.
    """

    def __init__(
        self,
        repo: str = "backend-br/vagas",
        token: str | None = None,
        snapshot_url: str | None = None,
        cache_seconds: float = 1800,
        max_items: int = 100,
        timeout: float = 10.0,
        fetch: FetchJSON = _urllib_get_json,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.repo = repo
        self.token = token
        self.snapshot_url = snapshot_url
        self.cache_seconds = cache_seconds
        self.max_items = min(max_items, 100)  # limite por página da API
        self.timeout = timeout
        self._fetch = fetch
        self._clock = clock
        self._lock = threading.Lock()
        self._postings: list[JobPosting] | None = None
        self._etags: dict[str, str] = {}
        self._last_url: str | None = None
        self._fetched_at: str | None = None
        self._expires_at = 0.0

    @property
    def source(self) -> str:
        return f"github.com/{self.repo}"

    @property
    def api_url(self) -> str:
        return (
            f"https://api.github.com/repos/{self.repo}/issues"
            f"?state=open&sort=created&direction=desc&per_page={self.max_items}"
        )

    def _urls(self) -> list[str]:
        return [url for url in (self.snapshot_url, self.api_url) if url]

    def _headers(self, url: str) -> dict:
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "matchvaga-api"}
        if self.token and url == self.api_url:
            headers["Authorization"] = f"Bearer {self.token}"
        if url in self._etags and self._postings is not None and url == self._last_url:
            headers["If-None-Match"] = self._etags[url]
        return headers

    def feed(self) -> JobFeed:
        with self._lock:  # evita várias atualizações simultâneas
            now = self._clock()
            if self._postings is not None and now < self._expires_at:
                return self._snapshot(stale=False)

            for url in self._urls():
                try:
                    status, data, headers = self._fetch(url, self._headers(url), self.timeout)
                    if status == 304 and self._postings is not None:
                        logger.info("Vagas sem mudanças (304) em %s", url)
                    else:
                        self._postings = [p for p in map(_parse_issue, data) if p is not None]
                        etag = headers.get("ETag") or headers.get("etag")
                        if etag:
                            self._etags[url] = etag
                        self._fetched_at = datetime.now(UTC).isoformat()
                        logger.info("Vagas atualizadas de %s: %d abertas", url, len(self._postings))
                    self._last_url = url
                    self._expires_at = now + self.cache_seconds
                    return self._snapshot(stale=False)
                except Exception as exc:  # rede, limite da API, JSON inválido...
                    logger.warning("Falha ao buscar vagas em %s: %r", url, exc)

            if self._postings is not None:
                logger.warning("Usando vagas do cache (desatualizadas)")
                return self._snapshot(stale=True)
            raise JobSourceError("Não foi possível buscar as vagas no GitHub.")

    def _snapshot(self, stale: bool) -> JobFeed:
        return JobFeed(
            postings=list(self._postings or []),
            fetched_at=self._fetched_at or "",
            stale=stale,
            source=self.source,
        )


def recommend_jobs(
    matcher: ResumeJobMatcher,
    resume_text: str,
    postings: list[JobPosting],
    levels: set[str] | None = None,
    remote_only: bool = False,
    limit: int = 10,
    brazil_only: bool = False,
) -> list[dict]:
    """Compara o currículo com cada vaga e devolve as de maior afinidade primeiro.

    Por que não ordenar só pela compatibilidade? Ela mede quanto da VAGA o candidato
    cobre (revocação). Uma vaga curta que cita 4 habilidades dá 50% com só 2 em comum,
    enquanto uma vaga detalhada que cita 22 dá 40% mesmo com 9 em comum. Para recomendar,
    olhamos também quanto do PERFIL a vaga aproveita (precisão) e combinamos as duas
    com a média harmônica (F1), como em sistemas de busca e recomendação:

        afinidade = 2 * cobertura * aproveitamento / (cobertura + aproveitamento)

    Filtro de nível: vagas sem nível informado continuam aparecendo, porque muitas
    empresas não marcam o nível e o candidato pode decidir pelo texto.
    """
    resume_skills = matcher.extractor.extract(resume_text)
    results = []
    for posting in postings:
        if levels and posting.seniority is not None and posting.seniority not in levels:
            continue
        if remote_only and posting.modality != "remoto":
            continue
        if brazil_only and posting.country == "exterior":
            continue  # vagas sem local informado continuam aparecendo

        result = matcher.match(resume_text, posting.matching_text)
        if not result.matched or not resume_skills:
            continue  # nenhuma habilidade em comum: não é uma recomendação útil

        affinity = _affinity(result.skills_coverage or 0.0, len(result.matched) / len(resume_skills))
        results.append(
            {
                "id": posting.id,
                "title": posting.title,
                "url": posting.url,
                "created_at": posting.created_at,
                "labels": posting.display_labels,
                "seniority": posting.seniority,
                "modality": posting.modality,
                "country": posting.country,
                "affinity": affinity,
                "affinity_level": _affinity_level(affinity),
                "score": result.score,
                "level": result.level,
                "matched_skills": [r.skill.name for r in result.matched],
                "missing_required": [r.skill.name for r in result.missing_required],
                "missing_nice": [r.skill.name for r in result.missing_nice],
                "description": posting.matching_text,
            }
        )

    # Maior afinidade primeiro; empate: maior compatibilidade; depois a vaga mais recente.
    results.sort(key=lambda r: r["created_at"], reverse=True)
    results.sort(key=lambda r: (r["affinity"], r["score"]), reverse=True)  # sort estável
    return results[:limit]


def _affinity(coverage: float, utilization: float) -> int:
    if coverage + utilization == 0:
        return 0
    return round(100 * 2 * coverage * utilization / (coverage + utilization))


def _affinity_level(affinity: int) -> str:
    if affinity >= 55:
        return "alta"
    if affinity >= 30:
        return "media"
    return "baixa"
