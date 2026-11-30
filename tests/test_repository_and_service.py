import pytest

from app.core.feedback import RuleBasedFeedback
from app.db.repository import AnalysisRepository
from app.services.analysis import AnalysisService
from app.services.pdf import PDFExtractionError, extract_text_from_pdf
from tests.conftest import build_pdf


@pytest.fixture
def service(tmp_path, matcher):
    repo = AnalysisRepository(str(tmp_path / "test.db"))
    return AnalysisService(matcher=matcher, feedback=RuleBasedFeedback(), repository=repo)


def test_analyze_saves_and_returns_id(service, example_resume, example_job):
    saved = service.analyze(example_resume, example_job)
    assert saved["id"]
    assert saved["feedback"]["source"] == "rules"
    assert service.repository.get(saved["id"]) == saved


def test_resume_text_is_not_stored(service, example_resume, example_job):
    saved = service.analyze(example_resume, example_job)
    stored = str(service.repository.get(saved["id"]))
    assert "ana.exemplo@email.com" not in stored


def test_get_unknown_returns_none(service):
    assert service.repository.get("nao-existe") is None


def test_list_and_stats(service, example_resume, example_job):
    for _ in range(3):
        service.analyze(example_resume, example_job)
    assert len(service.repository.list_recent(limit=2)) == 2

    stats = service.repository.stats()
    assert stats["total_analyses"] == 3
    assert stats["average_score"] is not None
    assert stats["top_missing_skills"][0]["count"] == 3


def test_stats_on_empty_database(service):
    assert service.repository.stats() == {"total_analyses": 0, "average_score": None, "top_missing_skills": []}


def test_extract_skills_groups_by_category(service):
    data = service.extract_skills("Python, Docker e PostgreSQL")
    assert data["total"] == 4  # PostgreSQL implica SQL
    assert data["by_category"]["Linguagens"] == ["Python"]
    assert data["by_category"]["Bancos de dados"] == ["PostgreSQL", "SQL"]


def test_catalog_lists_every_skill(service):
    data = service.catalog()
    assert data["total"] == service.matcher.extractor.size
    assert "Python" in data["by_category"]["Linguagens"]


def test_pdf_extraction():
    text = extract_text_from_pdf(build_pdf("Python FastAPI SQL Docker"))
    assert "Python FastAPI SQL Docker" in text


@pytest.mark.parametrize("data", [b"isto nao e um pdf", b"%PDF-1.4 corrompido"])
def test_pdf_extraction_rejects_invalid_files(data):
    with pytest.raises(PDFExtractionError):
        extract_text_from_pdf(data)
