import json

from app.core.job_parser import Importance, JobRequirement
from app.core.skills import Skill
from app.core.study_plan import LEARNING_FILE, build_study_plan


def req(name, category, importance=Importance.REQUIRED):
    return JobRequirement(Skill(name, category), importance)


def test_required_skills_come_first_and_have_resources():
    plan = build_study_plan([req("Docker", "Cloud e DevOps", Importance.NICE_TO_HAVE), req("SQL", "Bancos de dados")])
    assert [i["skill"] for i in plan["items"]] == ["SQL", "Docker"]
    assert plan["items"][0]["resources"][0]["url"].startswith("https://")
    assert plan["total_hours"] == sum(i["hours"] for i in plan["items"])


def test_skill_without_entry_uses_category_default():
    plan = build_study_plan([req("Kotlin", "Linguagens")])
    assert "Kotlin" in plan["items"][0]["project"]
    assert plan["items"][0]["resources"]


def test_limit():
    reqs = [req(n, "Linguagens") for n in ["Python", "Java", "Go", "Rust", "PHP", "Kotlin", "Ruby"]]
    assert len(build_study_plan(reqs, limit=3)["items"]) == 3


def test_every_link_is_https_and_every_skill_exists_in_catalog():
    learning = json.loads(LEARNING_FILE.read_text(encoding="utf-8"))
    skills_file = LEARNING_FILE.parent / "skills.json"
    names = {s["name"] for s in json.loads(skills_file.read_text(encoding="utf-8"))["skills"]}
    assert set(learning["skills"]) <= names
    for entry in [*learning["skills"].values(), *learning["categories"].values()]:
        assert all(r["url"].startswith("https://") for r in entry["resources"])


def test_analysis_includes_study_plan(tmp_path, matcher, example_resume, example_job):
    from app.core.feedback import RuleBasedFeedback
    from app.db.repository import AnalysisRepository
    from app.services.analysis import AnalysisService

    service = AnalysisService(matcher, RuleBasedFeedback(), AnalysisRepository(str(tmp_path / "a.db")))
    plan = service.analyze(example_resume, example_job)["study_plan"]
    assert plan["items"] and plan["items"][0]["importance"] == "obrigatoria"
