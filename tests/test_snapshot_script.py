import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "snapshot_jobs.py"
spec = importlib.util.spec_from_file_location("snapshot_jobs", SCRIPT)
snapshot_jobs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(snapshot_jobs)


def test_slim_keeps_only_needed_fields_in_github_format():
    issue = {
        "number": 7,
        "title": "Vaga",
        "html_url": "https://github.com/x/y/issues/7",
        "body": "Python",
        "created_at": "2026-11-30T00:00:00Z",
        "labels": [{"name": "Júnior", "color": "fff", "id": 1}],
        "user": {"login": "alguem"},
    }
    slim = snapshot_jobs.slim(issue)
    assert slim == {
        "number": 7,
        "title": "Vaga",
        "html_url": "https://github.com/x/y/issues/7",
        "body": "Python",
        "created_at": "2026-11-30T00:00:00Z",
        "labels": [{"name": "Júnior"}],
    }


def test_slim_skips_pull_requests():
    assert snapshot_jobs.slim({"pull_request": {}, "labels": []}) is None


def test_slim_records_the_repo():
    issue = {"number": 1, "title": "t", "html_url": "u", "body": "", "created_at": "c", "labels": []}
    assert snapshot_jobs.slim(issue, "soujava/vagas-java")["repo"] == "soujava/vagas-java"
