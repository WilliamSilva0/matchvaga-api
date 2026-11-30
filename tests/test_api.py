"""Testes de ponta a ponta da API HTTP."""

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.jobs import GitHubJobSource  # noqa: E402
from tests.conftest import build_pdf  # noqa: E402
from tests.test_jobs import ISSUES, FakeGitHub  # noqa: E402

JOB = "Estágio Back-end\nRequisitos:\n- Python e SQL\n- Git\nDiferenciais:\n- Docker\n- LLMs e IA generativa"
RESUME = "Estudante de Ciência da Computação. Projetos em Python, SQL e Git. github.com/fulano"


@pytest.fixture
def client(tmp_path):
    app = create_app(Settings(database_path=str(tmp_path / "api.db")))
    return TestClient(app)


@pytest.fixture
def protected_client(tmp_path):
    app = create_app(Settings(database_path=str(tmp_path / "api.db"), api_key="segredo"))
    return TestClient(app)


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["llm_enabled"] is False
    assert body["skills_in_catalog"] > 0


def test_index_page_and_docs(client):
    assert "MatchVaga" in client.get("/").text
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").json()["info"]["title"] == "MatchVaga API"


def test_create_and_fetch_analysis(client):
    response = client.post("/api/v1/analyses", json={"resume_text": RESUME, "job_description": JOB})
    assert response.status_code == 201
    body = response.json()
    assert 0 <= body["score"] <= 100
    assert {s["name"] for s in body["matched_skills"]} >= {"Python", "SQL", "Git"}
    assert "Docker" in {s["name"] for s in body["missing_skills"]}
    assert body["feedback"]["source"] == "rules"

    fetched = client.get(f"/api/v1/analyses/{body['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == body["id"]

    listing = client.get("/api/v1/analyses")
    assert [a["id"] for a in listing.json()] == [body["id"]]


def test_validation_error_for_short_text(client):
    response = client.post("/api/v1/analyses", json={"resume_text": "curto", "job_description": JOB})
    assert response.status_code == 422


def test_unknown_analysis_returns_404(client):
    assert client.get("/api/v1/analyses/nao-existe").status_code == 404


def test_list_limit_is_validated(client):
    assert client.get("/api/v1/analyses?limit=1000").status_code == 422


def test_extract_skills(client):
    response = client.post("/api/v1/skills/extract", json={"text": "Python, FastAPI e Docker"})
    assert response.status_code == 200
    assert response.json()["total"] == 3


def test_skills_catalog(client):
    body = client.get("/api/v1/skills").json()
    assert body["total"] > 80
    assert "FastAPI" in body["by_category"]["Back-end"]


def test_rate_limit(tmp_path):
    app = create_app(Settings(database_path=str(tmp_path / "rl.db"), rate_limit_per_minute=2))
    client = TestClient(app)
    payload = {"text": "Python e Docker"}
    assert client.post("/api/v1/skills/extract", json=payload).status_code == 200
    assert client.post("/api/v1/skills/extract", json=payload).status_code == 200
    blocked = client.post("/api/v1/skills/extract", json=payload)
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1
    assert client.get("/health").status_code == 200  # leitura não é limitada


def test_stats(client):
    client.post("/api/v1/analyses", json={"resume_text": RESUME, "job_description": JOB})
    stats = client.get("/api/v1/stats").json()
    assert stats["total_analyses"] == 1
    assert stats["top_missing_skills"]


def test_analysis_from_pdf(client):
    pdf = build_pdf("Estudante com Python, SQL, Git e Docker. Projetos de APIs.")
    response = client.post(
        "/api/v1/analyses/pdf",
        files={"resume_file": ("cv.pdf", pdf, "application/pdf")},
        data={"job_description": JOB},
    )
    assert response.status_code == 201, response.text
    assert "Docker" in {s["name"] for s in response.json()["matched_skills"]}


def test_invalid_pdf_returns_422(client):
    response = client.post(
        "/api/v1/analyses/pdf",
        files={"resume_file": ("cv.pdf", b"nao sou pdf", "application/pdf")},
        data={"job_description": JOB},
    )
    assert response.status_code == 422


def test_api_key_protection(protected_client):
    payload = {"resume_text": RESUME, "job_description": JOB}
    assert protected_client.post("/api/v1/analyses", json=payload).status_code == 401
    assert protected_client.post("/api/v1/analyses", json=payload, headers={"X-API-Key": "errada"}).status_code == 401
    assert protected_client.post("/api/v1/analyses", json=payload, headers={"X-API-Key": "segredo"}).status_code == 201
    # leitura continua pública
    assert protected_client.get("/health").status_code == 200


def test_analysis_returns_highlights(client):
    body = client.post("/api/v1/analyses", json={"resume_text": RESUME, "job_description": JOB}).json()
    marked = {JOB[h["start"] : h["end"]]: h["status"] for h in body["job_highlights"]}
    assert marked["Python"] == "tem"
    assert marked["Docker"] == "falta_desejavel"


def test_resume_text_from_pdf(client):
    pdf = build_pdf("Estudante com Python e SQL")
    response = client.post("/api/v1/resumes/text", files={"resume_file": ("cv.pdf", pdf, "application/pdf")})
    assert response.status_code == 200
    assert "Python e SQL" in response.json()["text"]


def test_job_recommendations(client):
    client.app.state.job_source = GitHubJobSource(fetch=FakeGitHub([(200, ISSUES, {})]))
    payload = {"resume_text": RESUME + " FastAPI, Docker.", "levels": ["estagio", "junior"]}
    response = client.post("/api/v1/jobs/recommendations", json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["source"] == "github.com/backend-br/vagas"
    assert body["total_open"] == 4
    titles = [j["title"] for j in body["jobs"]]
    assert "Dev Java Sênior" not in titles  # filtrada pelo nível
    assert body["jobs"][0]["affinity"] >= body["jobs"][-1]["affinity"]


def test_job_recommendations_unavailable(client):
    client.app.state.job_source = GitHubJobSource(fetch=FakeGitHub([TimeoutError("sem rede")]))
    response = client.post("/api/v1/jobs/recommendations", json={"resume_text": RESUME})
    assert response.status_code == 503
