import json

import pytest

from app.core.feedback import LLMFeedback, RuleBasedFeedback


@pytest.fixture
def result(matcher, example_resume, example_job):
    return matcher.match(example_resume, example_job)


def test_rule_based_feedback_mentions_missing_required(result, example_resume, example_job):
    feedback = RuleBasedFeedback().generate(result, example_resume, example_job)
    assert feedback.source == "rules"
    assert feedback.summary
    text = " ".join(feedback.recommendations)
    for req in result.missing_required:
        assert req.skill.name in text


def test_rule_based_feedback_asks_for_github(matcher, example_job):
    resume = "Estudante de computação com Python e SQL. " * 3
    result = matcher.match(resume, example_job)
    text = " ".join(RuleBasedFeedback().generate(result, resume, example_job).recommendations)
    assert "GitHub" in text
    assert "LinkedIn" in text


def _fake_llm(content: str, calls: list):
    def post_json(url, payload, headers, timeout):
        calls.append({"url": url, "payload": payload, "headers": headers})
        return {"choices": [{"message": {"content": content}}]}

    return post_json


def test_llm_feedback_success_and_privacy(result, example_resume, example_job):
    calls: list = []
    answer = json.dumps({"summary": "Bom perfil.", "recommendations": ["Estude Docker."]})
    llm = LLMFeedback(api_key="sk-test", model="modelo-x", post_json=_fake_llm(f"```json\n{answer}\n```", calls))

    feedback = llm.generate(result, example_resume, example_job)

    assert feedback.source == "llm"
    assert feedback.summary == "Bom perfil."
    assert feedback.recommendations == ["Estude Docker."]
    sent = json.dumps(calls[0]["payload"], ensure_ascii=False)
    assert "ana.exemplo@email.com" not in sent  # dados pessoais mascarados
    assert calls[0]["headers"]["Authorization"] == "Bearer sk-test"
    assert calls[0]["url"].endswith("/chat/completions")


def test_llm_feedback_falls_back_on_network_error(result, example_resume, example_job):
    def broken(*_args):
        raise TimeoutError("sem rede")

    feedback = LLMFeedback(api_key="k", model="m", post_json=broken).generate(result, example_resume, example_job)
    assert feedback.source == "rules"


def test_llm_feedback_falls_back_on_invalid_json(result, example_resume, example_job):
    llm = LLMFeedback(api_key="k", model="m", post_json=_fake_llm("não sei responder", []))
    assert llm.generate(result, example_resume, example_job).source == "rules"


def test_http_request_sends_custom_user_agent(monkeypatch):
    import io
    import json

    from app.core import feedback

    seen = {}

    def fake_urlopen(request, timeout):
        seen["ua"] = request.get_header("User-agent")
        seen["auth"] = request.get_header("Authorization")
        return io.BytesIO(json.dumps({"ok": True}).encode())

    monkeypatch.setattr(feedback.urllib.request, "urlopen", fake_urlopen)
    assert feedback._urllib_post_json("https://x/v1/chat/completions", {}, {"Authorization": "Bearer k"}, 1) == {
        "ok": True
    }
    assert seen["ua"].startswith("MatchVaga/")
    assert seen["auth"] == "Bearer k"


def _http_error(code):
    import urllib.error

    return urllib.error.HTTPError("https://x", code, "erro", {}, None)


def _flaky_llm(errors: list, content: str, calls: list):
    """Levanta os erros da lista, um por chamada; depois responde normalmente."""

    def post_json(url, payload, headers, timeout):
        calls.append(payload)
        if errors:
            raise errors.pop(0)
        return {"choices": [{"message": {"content": content}}]}

    return post_json


def test_llm_retries_once_when_overloaded(result, example_resume, example_job):
    calls: list = []
    answer = json.dumps({"summary": "Bom perfil.", "recommendations": ["Estude Docker."]})
    llm = LLMFeedback(api_key="k", model="m", retry_delay=0, post_json=_flaky_llm([_http_error(503)], answer, calls))
    feedback = llm.generate(result, example_resume, example_job)
    assert feedback.source == "llm"
    assert len(calls) == 2


def test_llm_does_not_retry_auth_errors(result, example_resume, example_job):
    calls: list = []
    llm = LLMFeedback(api_key="k", model="m", retry_delay=0, post_json=_flaky_llm([_http_error(401)], "{}", calls))
    assert llm.generate(result, example_resume, example_job).source == "rules"
    assert len(calls) == 1


def test_llm_gives_up_after_second_overload(result, example_resume, example_job):
    calls: list = []
    errors = [_http_error(503), _http_error(503)]
    llm = LLMFeedback(api_key="k", model="m", retry_delay=0, post_json=_flaky_llm(errors, "{}", calls))
    assert llm.generate(result, example_resume, example_job).source == "rules"
    assert len(calls) == 2


def test_reasoning_effort_is_sent_only_when_configured(result, example_resume, example_job):
    answer = json.dumps({"summary": "Ok.", "recommendations": []})
    calls: list = []
    LLMFeedback(api_key="k", model="m", post_json=_fake_llm(answer, calls)).generate(
        result, example_resume, example_job
    )
    LLMFeedback(api_key="k", model="m", reasoning_effort="minimal", post_json=_fake_llm(answer, calls)).generate(
        result, example_resume, example_job
    )
    assert "reasoning_effort" not in calls[0]["payload"]
    assert calls[1]["payload"]["reasoning_effort"] == "minimal"
