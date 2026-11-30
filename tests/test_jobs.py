import pytest

from app.services.jobs import GitHubJobSource, JobPosting, JobSourceError, _parse_issue, recommend_jobs


def issue(number, title, body, labels, created="2026-11-20T10:00:00Z", **extra):
    return {
        "number": number,
        "title": title,
        "html_url": f"https://github.com/backend-br/vagas/issues/{number}",
        "body": body,
        "labels": [{"name": name} for name in labels],
        "created_at": created,
        **extra,
    }


ISSUES = [
    issue(1, "Estágio Back-end Python", "## Requisitos\n- Python\n- SQL\n- Git", ["Estagiário", "Remoto", "Python"]),
    issue(2, "Dev Java Sênior", "## Requisitos\n- Java\n- Spring Boot\n- Kubernetes", ["Sênior", "Presencial"]),
    issue(3, "[Remote] Backend Engineer", "Requirements: Python, FastAPI, Docker", ["Remoto", "verificada"]),
    issue(4, "Vaga recusada", "Python", ["triagem-recusada"]),
    issue(5, "PR, não vaga", "Python", [], pull_request={"url": "x"}),
    issue(6, "Vaga Júnior PHP", "Requisitos: PHP e Laravel", ["Júnior", "Híbrido"]),
]

RESUME = "Estudante de Computação. Projetos em Python, FastAPI, SQL, Docker e Git. github.com/fulano"


class FakeGitHub:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, url, headers, timeout):
        self.calls.append({"url": url, "headers": headers})
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


@pytest.fixture
def postings():
    return [p for p in map(_parse_issue, ISSUES) if p is not None]


def test_parse_skips_pull_requests_and_rejected_postings(postings):
    assert [p.id for p in postings] == [1, 2, 3, 6]


def test_posting_reads_level_and_modality_from_labels(postings):
    by_id = {p.id: p for p in postings}
    assert (by_id[1].seniority, by_id[1].modality) == ("estagio", "remoto")
    assert (by_id[2].seniority, by_id[2].modality) == ("senior", "presencial")
    assert by_id[3].modality == "remoto"  # sem label de nível; "Remote" no título
    assert by_id[6].modality == "hibrido"
    assert "verificada" not in by_id[3].display_labels


def test_tech_labels_count_as_requirements():
    posting = JobPosting(1, "Vaga", "", "Texto sem habilidades", ("PJ", "Python", "Docker", "Remoto"), "2026-01-01")
    assert "Tecnologias: Python, Docker" in posting.matching_text
    assert "Remoto" not in posting.matching_text
    assert "PJ" not in posting.matching_text  # tipo de contrato não é habilidade


def test_recommendation_orders_by_affinity(matcher, postings):
    jobs = recommend_jobs(matcher, RESUME, postings)
    titles = [j["title"] for j in jobs]
    assert titles[0] in {"Estágio Back-end Python", "[Remote] Backend Engineer"}
    assert titles.index("Dev Java Sênior") > titles.index("Estágio Back-end Python")
    affinities = [j["affinity"] for j in jobs]
    assert affinities == sorted(affinities, reverse=True)
    assert "Vaga Júnior PHP" not in titles  # nenhuma habilidade em comum: não é recomendada


def test_affinity_prefers_jobs_that_use_more_of_the_profile(matcher):
    # Vaga curta: 1 de 2 habilidades em comum (cobertura alta, mas usa pouco do perfil)
    short = JobPosting(1, "Vaga .NET", "", "Requisitos: SQL e C#", (), "2026-01-01")
    # Vaga detalhada: muitas habilidades, várias em comum com o currículo
    detailed = JobPosting(
        2,
        "Vaga Python",
        "",
        "Requisitos: Python, SQL, Git, AWS, Redis, Kafka, Terraform, Java, Rust, Azure, Go, PHP, Ruby",
        (),
        "2026-01-01",
    )
    jobs = recommend_jobs(matcher, RESUME, [short, detailed])
    by_title = {j["title"]: j for j in jobs}
    assert by_title["Vaga .NET"]["score"] > by_title["Vaga Python"]["score"]  # cobre mais da vaga curta...
    assert jobs[0]["title"] == "Vaga Python"  # ...mas a detalhada aproveita mais o perfil


def test_recommendation_filters(matcher, postings):
    juniors = recommend_jobs(matcher, RESUME, postings, levels={"estagio", "junior"})
    titles = {j["title"] for j in juniors}
    assert "Dev Java Sênior" not in titles
    assert "[Remote] Backend Engineer" in titles  # sem nível informado: continua aparecendo

    remote = recommend_jobs(matcher, RESUME, postings, remote_only=True)
    assert {j["modality"] for j in remote} == {"remoto"}

    assert len(recommend_jobs(matcher, RESUME, postings, limit=2)) == 2


def test_recommendation_lists_what_is_missing(matcher, postings):
    job = next(j for j in recommend_jobs(matcher, RESUME, postings) if j["title"] == "Dev Java Sênior")
    assert {"Java", "Spring Boot"} <= set(job["missing_required"])


def test_source_caches_results():
    fake = FakeGitHub([(200, ISSUES, {"ETag": '"v1"'})])
    clock = Clock()
    source = GitHubJobSource(fetch=fake, clock=clock, cache_seconds=60)

    first = source.feed()
    clock.now = 30
    second = source.feed()

    assert len(fake.calls) == 1  # a segunda chamada veio do cache
    assert [p.id for p in first.postings] == [p.id for p in second.postings] == [1, 2, 3, 6]
    assert "per_page=100" in fake.calls[0]["url"]
    assert "backend-br/vagas" in fake.calls[0]["url"]


def test_source_uses_etag_and_accepts_304():
    fake = FakeGitHub([(200, ISSUES, {"ETag": '"v1"'}), (304, None, {})])
    clock = Clock()
    source = GitHubJobSource(fetch=fake, clock=clock, cache_seconds=60)

    source.feed()
    clock.now = 61
    feed = source.feed()

    assert fake.calls[1]["headers"]["If-None-Match"] == '"v1"'
    assert len(feed.postings) == 4
    assert not feed.stale


def test_source_returns_stale_cache_when_github_fails():
    fake = FakeGitHub([(200, ISSUES, {}), TimeoutError("sem rede")])
    clock = Clock()
    source = GitHubJobSource(fetch=fake, clock=clock, cache_seconds=60)

    source.feed()
    clock.now = 61
    feed = source.feed()

    assert feed.stale
    assert len(feed.postings) == 4


def test_source_raises_without_cache():
    source = GitHubJobSource(fetch=FakeGitHub([TimeoutError("sem rede")]))
    with pytest.raises(JobSourceError):
        source.feed()


def test_token_is_sent_when_configured():
    fake = FakeGitHub([(200, [], {})])
    GitHubJobSource(token="abc", fetch=fake).feed()
    assert fake.calls[0]["headers"]["Authorization"] == "Bearer abc"


SNAPSHOT = "https://raw.githubusercontent.com/usuario/matchvaga-api/dados/vagas.json"


class RoutedGitHub:
    """Fake que responde de acordo com a URL (cópia ou API)."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def __call__(self, url, headers, timeout):
        self.calls.append(url)
        response = self.routes["snapshot" if url == SNAPSHOT else "api"]
        if isinstance(response, Exception):
            raise response
        return response


def test_snapshot_is_the_primary_source():
    fake = RoutedGitHub({"snapshot": (200, ISSUES[:2], {}), "api": (200, ISSUES, {})})
    feed = GitHubJobSource(snapshot_url=SNAPSHOT, fetch=fake).feed()
    assert fake.calls == [SNAPSHOT]  # a API nem foi chamada
    assert [p.id for p in feed.postings] == [1, 2]


def test_falls_back_to_api_when_snapshot_fails():
    fake = RoutedGitHub({"snapshot": TimeoutError("sem cópia"), "api": (200, ISSUES, {})})
    feed = GitHubJobSource(snapshot_url=SNAPSHOT, fetch=fake).feed()
    assert fake.calls[0] == SNAPSHOT and "api.github.com" in fake.calls[1]
    assert len(feed.postings) == 4


def test_raises_when_every_source_fails():
    fake = RoutedGitHub({"snapshot": TimeoutError("x"), "api": PermissionError("403 rate limit")})
    with pytest.raises(JobSourceError):
        GitHubJobSource(snapshot_url=SNAPSHOT, fetch=fake).feed()


def test_token_is_not_sent_to_the_snapshot():
    fake = FakeGitHub([(200, [], {})])
    GitHubJobSource(token="abc", snapshot_url=SNAPSHOT, fetch=fake).feed()
    assert "Authorization" not in fake.calls[0]["headers"]


def test_detect_country():
    from app.services.jobs import detect_country

    assert detect_country("[São Paulo, Brasil] Dev Python") == "brasil"
    assert detect_country("[João Pessoa - PB] Estágio") == "brasil"
    assert detect_country("[Remoto] Back-end Júnior") == "brasil"
    assert detect_country("[Cidade do México, México] Software Engineer") == "exterior"
    assert detect_country("[Remote] Founding Engineer") == "exterior"
    assert detect_country("Dev Python sem local") is None


def test_brazil_only_filter(matcher):
    br = JobPosting(1, "[Recife, PE] Dev Python", "", "Python e SQL", (), "2026-01-01")
    mx = JobPosting(2, "[Cidade do México, México] Dev Python", "", "Python e SQL", (), "2026-01-01")
    titles = {j["title"] for j in recommend_jobs(matcher, RESUME, [br, mx], brazil_only=True)}
    assert titles == {"[Recife, PE] Dev Python"}


def test_multiple_repos_and_one_failing():
    def fetch(url, headers, timeout):
        if "soujava" in url:
            return 200, [issue(50, "[São Paulo, SP] Dev Java", "Java e Spring Boot", ["Júnior"])], {}
        if "frontendbr" in url:
            raise TimeoutError("fora do ar")
        return 200, ISSUES, {}

    source = GitHubJobSource(repos=["backend-br/vagas", "soujava/vagas-java", "frontendbr/vagas"], fetch=fetch)
    feed = source.feed()
    by_id = {p.id: p for p in feed.postings}
    assert 50 in by_id and by_id[50].community == "soujava"
    assert by_id[1].community == "backend-br"
    assert len(feed.postings) == 5  # 4 do backend-br + 1 do soujava; frontendbr falhou sem derrubar os outros


def test_snapshot_keeps_repo_of_each_posting():
    data = [dict(issue(9, "Vaga PHP", "PHP", []), repo="phpdevbr/vagas")]
    feed = GitHubJobSource(snapshot_url=SNAPSHOT, fetch=RoutedGitHub({"snapshot": (200, data, {})})).feed()
    assert feed.postings[0].community == "phpdevbr"


# --- Link de candidatura -----------------------------------------------------------
from app.services.jobs import extract_apply_link  # noqa: E402


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (
            "### Requisitos\n- Python\n\n### Como se candidatar\n\nEnvie seu CV no formulário "
            "https://forms.gle/45hRpfEdqzKRGYAY6\n\n### Confirmações\n- [x] ok",
            ("https://forms.gle/45hRpfEdqzKRGYAY6", "site"),
        ),
        (
            "### Como se candidatar\nEnvie para **[info@mkdigital.ch](mailto:info@mkdigital.ch)** com o assunto X.",
            ("mailto:info@mkdigital.ch", "email"),
        ),
        (
            "### Como se candidatar\nFale pelo [WhatsApp](https://wa.me/5511999999999) ou "
            "[aqui](https://empresa.com/vagas/123).",
            ("https://empresa.com/vagas/123", "site"),
        ),
        (
            "### Como se candidatar\nMande um e-mail para vagas@empresa.com.br.",
            ("mailto:vagas@empresa.com.br", "email"),
        ),
        (
            "## How to apply\nApply at https://jobs.lever.co/acme/abc).",
            ("https://jobs.lever.co/acme/abc", "site"),
        ),
        (
            "Vaga legal.\nPara se candidatar acesse https://empresa.gupy.io/jobs/42, até sexta.",
            ("https://empresa.gupy.io/jobs/42", "site"),
        ),
    ],
)
def test_extract_apply_link(body, expected):
    assert extract_apply_link(body) == expected


def test_apply_link_ignores_github_and_unrelated_links():
    body = (
        "Conheça a empresa: https://empresa.com\n"
        "### Como se candidatar\nComente nesta issue: https://github.com/backend-br/vagas/issues/1"
    )
    assert extract_apply_link(body) is None


def test_recommendation_includes_apply_link(matcher):
    body = "Requisitos:\n- Python\n- SQL\n\n### Como se candidatar\nhttps://forms.gle/abc"
    posting = JobPosting(
        1, "Dev Python Júnior", "https://github.com/backend-br/vagas/issues/1", body, (), "2026-11-20T10:00:00Z"
    )
    [job] = recommend_jobs(matcher, "Sei Python e SQL.", [posting])
    assert job["apply_url"] == "https://forms.gle/abc"
    assert job["apply_kind"] == "site"


def test_apply_link_prefers_email_over_company_homepage():
    body = (
        "### Como se candidatar\nConheça a empresa em https://www.mkdigital.ch e envie para "
        "[info@mkdigital.ch](mailto:info@mkdigital.ch)."
    )
    assert extract_apply_link(body) == ("mailto:info@mkdigital.ch", "email")


def test_apply_link_uses_homepage_when_it_is_the_only_option():
    assert extract_apply_link("### Como se candidatar\nAcesse https://empresa.com/") == ("https://empresa.com/", "site")


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (
            "Venha trabalhar conosco.\n📩 Cadastre-se agora e faça parte do time!\nhttps://empresa.recruitee.com/o/dev\n",
            ("https://empresa.recruitee.com/o/dev", "site"),
        ),
        (
            "Requisitos: SQL\nEnvie seu CV com pretensão salarial para: vagas@dados.com.br",
            ("mailto:vagas@dados.com.br", "email"),
        ),
        (
            "https://empresa.gupy.io/jobs/123\n\nDescrição:\nAnalista de dados.",
            ("https://empresa.gupy.io/jobs/123", "site"),
        ),
    ],
)
def test_apply_link_other_formats(body, expected):
    assert extract_apply_link(body) == expected


def test_apply_link_none_when_company_will_contact():
    body = "Caso você seja a pessoa que procuramos, aguarde nosso contato.\nDúvidas: rh@empresa.com"
    assert extract_apply_link(body) is None
