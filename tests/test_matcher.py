import pytest

from app.core.matcher import score_level
from app.core.similarity import cosine_similarity


def test_cosine_similarity_bounds():
    assert cosine_similarity("python fastapi docker", "python fastapi docker") == pytest.approx(1.0)
    assert cosine_similarity("python fastapi", "culinaria italiana") == 0.0
    assert cosine_similarity("", "python") == 0.0


def test_example_resume_against_example_job(matcher, example_resume, example_job):
    result = matcher.match(example_resume, example_job)
    matched = {r.skill.name for r in result.matched}
    missing = {r.skill.name for r in result.missing}

    assert {"Python", "SQL", "FastAPI", "Git"} <= matched
    assert "Docker" in missing
    assert "Inglês" in matched  # é diferencial e o currículo tem
    assert result.job_seniority == "estagio"
    assert 50 <= result.score <= 90
    assert result.signals.has_github and result.signals.has_linkedin


def test_unrelated_resume_scores_low(matcher, example_job):
    resume = "Chef de cozinha com 10 anos de experiência em restaurantes italianos e gestão de estoque."
    result = matcher.match(resume, example_job)
    assert result.score < 20
    assert result.level == "baixa"
    assert not result.matched


def test_better_resume_scores_higher(matcher, example_resume, example_job):
    improved = example_resume + "\nDocker, PostgreSQL, APIs REST, Scrum, LLMs."
    assert matcher.match(improved, example_job).score > matcher.match(example_resume, example_job).score


def test_job_without_known_skills_uses_similarity_only(matcher):
    result = matcher.match("Gosto de jardinagem e plantas", "Vaga para jardinagem e cuidado de plantas")
    assert result.skills_coverage is None
    assert result.score > 0


def test_to_dict_shape(matcher, example_resume, example_job):
    data = matcher.match(example_resume, example_job).to_dict()
    assert set(data) == {
        "score",
        "level",
        "breakdown",
        "job_seniority",
        "matched_skills",
        "missing_skills",
        "extra_skills",
    }
    assert {"name", "category", "importance"} == set(data["matched_skills"][0])


@pytest.mark.parametrize(("score", "level"), [(100, "alta"), (75, "alta"), (74, "media"), (50, "media"), (0, "baixa")])
def test_score_level(score, level):
    assert score_level(score) == level
