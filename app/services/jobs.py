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


# --- Link de candidatura ---------------------------------------------------------
# Muitas vagas trazem uma seção "Como se candidatar" com um formulário, site, e-mail
# ou WhatsApp. Achamos esse link para o botão "Candidatar-se" levar direto até ele.

_APPLY_HEADING = re.compile(
    r"^\s*(?:#{1,6}\s*|\*\*)\s*(?:como\s+(?:se\s+)?(?:candidatar|aplicar|inscrever)|candidatura|candidate-se|"
    r"inscri[cç](?:[aã]o|[oõ]es)|aplica[cç][aã]o|how\s+to\s+apply|apply)\b",
    re.IGNORECASE | re.MULTILINE,
)
_NEXT_HEADING = re.compile(r"^\s*#{1,6}\s", re.MULTILINE)
_APPLY_HINT = re.compile(r"candidat|aplicar|apply|inscrev|inscri[cç]|envie|curr[ií]culo|cv\b|cadastr", re.IGNORECASE)
_LINK = re.compile(
    r"\]\(\s*((?:https?://|mailto:)[^\s)]+)\s*\)|((?:https?://|mailto:)[^\s<>()\[\]\"'`*]+)", re.IGNORECASE
)
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
_IGNORED_HOSTS = ("github.com", "githubusercontent.com", "shields.io")


def _links(text: str) -> list[str]:
    found = []
    for match in _LINK.finditer(text):
        url = (match.group(1) or match.group(2)).rstrip(".,;:!?")
        host = url.split("//", 1)[-1].split("/", 1)[0].lower()
        if url.lower().startswith("mailto:") or not any(host.endswith(h) for h in _IGNORED_HOSTS):
            found.append(url)
    return found


def _kind(url: str) -> str:
    lowered = url.lower()
    if lowered.startswith("mailto:"):
        return "email"
    if "wa.me/" in lowered or "whatsapp.com" in lowered:
        return "whatsapp"
    return "site"


def _is_homepage(url: str) -> bool:
    """ "https://empresa.com" ou "https://empresa.com/": site da empresa, não a página da vaga."""
    path = url.split("//", 1)[-1].partition("/")[2]
    return not path.strip("/")


def _rank(url: str) -> int:
    kind = _kind(url)
    if kind == "site":
        return 2 if _is_homepage(url) else 0
    return {"email": 1, "whatsapp": 3}[kind]


def _best(links: list[str]) -> tuple[str, str] | None:
    """Prefere formulário/página da vaga; depois e-mail; depois o site da empresa; por último WhatsApp."""
    ranked = sorted(links, key=_rank)  # sort estável: mantém a ordem do texto
    return (ranked[0], _kind(ranked[0])) if ranked else None


def extract_apply_link(body: str) -> tuple[str, str] | None:
    """Devolve (link, tipo) para se candidatar, ou None. Tipo: "site", "email" ou "whatsapp"."""
    heading = _APPLY_HEADING.search(body)
    if heading:
        rest = body[heading.end() :]
        nxt = _NEXT_HEADING.search(rest)
        section = rest[: nxt.start()] if nxt else rest[:1500]
        found = _best(_links(heading.group(0) + section))
        if found:
            return found
        email = _EMAIL.search(section)
        if email:
            return f"mailto:{email.group(0)}", "email"
    # Sem seção própria: uma linha que fala em candidatura e traz um link
    # (às vezes o link vem logo na linha de baixo: "Cadastre-se agora!\nhttps://...").
    lines = body.splitlines()
    for i, line in enumerate(lines):
        if not _APPLY_HINT.search(line):
            continue
        found = _best(_links(line)) or _best(_links("\n".join(lines[i + 1 : i + 3])))
        if found:
            return found
        email = _EMAIL.search(line)
        if email:
            return f"mailto:{email.group(0)}", "email"
    # Algumas comunidades põem o link da vaga sozinho na primeira linha do anúncio.
    first = next((line.strip() for line in lines if line.strip()), "")
    links = _links(first)
    if len(links) == 1 and first.strip("<>").rstrip("/") == links[0].rstrip("/") and not _is_homepage(links[0]):
        return links[0], _kind(links[0])
    return None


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
    repo: str = "backend-br/vagas"

    @property
    def community(self) -> str:
        """Nome curto da comunidade que publicou (ex.: "backend-br")."""
        return self.repo.split("/")[0]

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
    def apply(self) -> tuple[str, str] | None:
        return extract_apply_link(self.body)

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


def _parse_issue(issue: dict, repo: str | None = None) -> JobPosting | None:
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
        repo=issue.get("repo") or repo or "backend-br/vagas",
    )


DEFAULT_REPOS = ("backend-br/vagas",)


class GitHubJobSource:
    """Busca as vagas, com cache, em duas fontes, na ordem:

    1. Cópia (snapshot) gerada a cada 6 h pelo GitHub Actions deste projeto e lida
       pelo raw.githubusercontent.com, que não tem o limite da API sem autenticação.
    2. A própria API do GitHub (uma chamada por repositório), se a cópia falhar.
    """

    def __init__(
        self,
        repos: tuple[str, ...] | list[str] | str = DEFAULT_REPOS,
        token: str | None = None,
        snapshot_url: str | None = None,
        cache_seconds: float = 1800,
        max_items: int = 100,
        timeout: float = 10.0,
        fetch: FetchJSON = _urllib_get_json,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.repos = (repos,) if isinstance(repos, str) else tuple(repos)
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
        self._by_url: dict[str, list[JobPosting]] = {}  # último resultado bom de cada URL
        self._fetched_at: str | None = None
        self._expires_at = 0.0

    @property
    def source(self) -> str:
        return ", ".join(f"github.com/{repo}" for repo in self.repos)

    def api_url(self, repo: str) -> str:
        return (
            f"https://api.github.com/repos/{repo}/issues"
            f"?state=open&sort=created&direction=desc&per_page={self.max_items}"
        )

    def _headers(self, url: str) -> dict:
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "matchvaga-api"}
        if self.token and url.startswith("https://api.github.com/"):
            headers["Authorization"] = f"Bearer {self.token}"
        if url in self._etags and url in self._by_url:
            headers["If-None-Match"] = self._etags[url]
        return headers

    def _get(self, url: str, repo: str | None) -> list[JobPosting]:
        """Busca uma URL; em 304 (nada mudou), devolve o que já tínhamos dela."""
        status, data, headers = self._fetch(url, self._headers(url), self.timeout)
        if status == 304 and url in self._by_url:
            return self._by_url[url]
        postings = [p for p in (_parse_issue(i, repo) for i in data) if p is not None]
        self._by_url[url] = postings
        etag = headers.get("ETag") or headers.get("etag")
        if etag:
            self._etags[url] = etag
        return postings

    def feed(self) -> JobFeed:
        with self._lock:  # evita várias atualizações simultâneas
            now = self._clock()
            if self._postings is not None and now < self._expires_at:
                return self._snapshot(stale=False)

            postings: list[JobPosting] | None = None
            if self.snapshot_url:
                try:
                    postings = self._get(self.snapshot_url, None)
                except Exception as exc:  # rede, arquivo ausente, JSON inválido...
                    logger.warning("Falha ao ler a cópia das vagas: %r", exc)

            if postings is None:
                collected, ok = [], False
                for repo in self.repos:
                    url = self.api_url(repo)
                    try:
                        collected.extend(self._get(url, repo))
                        ok = True
                    except Exception as exc:  # limite da API, repositório fora do ar...
                        logger.warning("Falha ao buscar vagas de %s: %r", repo, exc)
                        collected.extend(self._by_url.get(url, []))
                postings = collected if ok else None

            if postings is None:
                if self._postings is not None:
                    logger.warning("Usando vagas do cache (desatualizadas)")
                    return self._snapshot(stale=True)
                raise JobSourceError("Não foi possível buscar as vagas no GitHub.")

            self._postings = postings
            self._fetched_at = datetime.now(UTC).isoformat()
            self._expires_at = now + self.cache_seconds
            logger.info("Vagas disponíveis: %d", len(postings))
            return self._snapshot(stale=False)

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
        apply = posting.apply
        results.append(
            {
                "id": posting.id,
                "title": posting.title,
                "url": posting.url,
                "apply_url": apply[0] if apply else None,
                "apply_kind": apply[1] if apply else None,
                "created_at": posting.created_at,
                "labels": posting.display_labels,
                "seniority": posting.seniority,
                "modality": posting.modality,
                "country": posting.country,
                "community": posting.community,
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
