import json

from app.cli import format_report, main, run_analysis
from app.config import Settings
from app.core.feedback import LLMFeedback, RuleBasedFeedback
from app.services.analysis import build_feedback_generator
from tests.conftest import EXAMPLES, build_pdf

RESUME = str(EXAMPLES / "curriculo_exemplo.txt")
JOB = str(EXAMPLES / "vaga_estagio_backend.txt")


def test_cli_prints_report(capsys):
    assert main([RESUME, JOB]) == 0
    out = capsys.readouterr().out
    assert "Nota:" in out
    assert "O que falta" in out
    assert "Docker (diferencial)" in out


def test_cli_json_output(capsys):
    assert main([RESUME, JOB, "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert 0 <= data["score"] <= 100
    assert data["feedback"]["source"] == "rules"


def test_cli_reads_pdf(tmp_path, capsys):
    pdf = tmp_path / "cv.pdf"
    pdf.write_bytes(build_pdf("Python SQL Git Docker"))
    assert main([str(pdf), JOB, "--json"]) == 0
    matched = {s["name"] for s in json.loads(capsys.readouterr().out)["matched_skills"]}
    assert {"Python", "Docker"} <= matched


def test_cli_missing_file(capsys):
    assert main(["nao_existe.txt", JOB]) == 2
    assert "não encontrado" in capsys.readouterr().err


def test_report_without_color_has_no_escape_codes(example_resume, example_job):
    report = format_report(run_analysis(example_resume, example_job, Settings()), color=False)
    assert "\033[" not in report
    assert "estágio" in report


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("API_KEY", "abc")
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "5")
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("LLM_MODEL", "m")
    settings = Settings.from_env()
    assert settings.api_key == "abc"
    assert settings.rate_limit_per_minute == 5
    assert settings.llm_enabled


def test_empty_env_vars_mean_disabled(monkeypatch):
    monkeypatch.setenv("API_KEY", "")
    monkeypatch.setenv("LLM_API_KEY", "")
    settings = Settings.from_env()
    assert settings.api_key is None
    assert not settings.llm_enabled


def test_feedback_factory():
    assert isinstance(build_feedback_generator(Settings()), RuleBasedFeedback)
    assert isinstance(build_feedback_generator(Settings(llm_api_key="k", llm_model="m")), LLMFeedback)
