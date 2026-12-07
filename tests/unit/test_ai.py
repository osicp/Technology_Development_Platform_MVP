"""Slice 9: AI drafting adapter (FR-AI-DRAFT). Fail-closed: manual unless attested AND keyed; never sends
Level 1 data or the inventor bio; scans model output; every failure falls back to manual."""
import json

from otd.ai import AI_FIELDS, KINDS, build_request, generate_draft
from otd.config import Settings

from .test_config import GOOD

FIELDS = {"problem_statement": "Lead in tap water is hard to detect.", "solution_brief": "A low-cost sensor.",
          "technical_description": "Piezo film sensor.", "competitive_advantage": "Ten times cheaper.",
          "target_markets": "Utilities and schools.", "inventor_bio": "Jane Q. Synthetic, PhD, 20 years."}
REAL = dict(AI_MODE="real", AI_ATTESTATION_VERIFIED="true", AI_API_KEY="sk-test-key", AI_MODEL="test-model")


def settings(**extra):
    return Settings.from_env({**GOOD, **extra})


class Recorder:
    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.payloads = reply, error, []

    def __call__(self, payload):
        self.payloads.append(payload)
        if self.error:
            raise self.error
        return self.reply if self.reply is not None else {"content": [{"type": "text", "text": "Draft text."}]}


def test_kinds_match_the_deliverable_kinds():
    assert set(KINDS) == {"commercial_summary", "keyword_list", "marketing_brief"}


def test_default_settings_are_manual_and_never_call_the_model():
    rec = Recorder()
    result = generate_draft(settings(), "commercial_summary", FIELDS, transport=rec)
    assert result.mode == "manual" and rec.payloads == []


def test_real_mode_without_attestation_or_key_stays_manual():
    for extra in (dict(REAL, AI_ATTESTATION_VERIFIED="false"), dict(REAL, AI_API_KEY="")):
        rec = Recorder()
        assert generate_draft(settings(**extra), "keyword_list", FIELDS, transport=rec).mode == "manual"
        assert rec.payloads == []


def test_real_mode_returns_an_ai_draft_with_the_model_text():
    rec = Recorder({"content": [{"type": "text", "text": "A commercial summary."}]})
    result = generate_draft(settings(**REAL), "commercial_summary", FIELDS, transport=rec)
    assert result.mode == "real" and result.body == "A commercial summary."
    assert result.title and len(result.title) <= 200 and len(rec.payloads) == 1


def test_request_uses_the_configured_model_and_a_bounded_output():
    payload = build_request("marketing_brief", FIELDS, "test-model")
    assert payload["model"] == "test-model" and 0 < payload["max_tokens"] <= 2000
    assert payload["messages"][0]["role"] == "user"


def test_request_carries_the_project_fields_but_never_the_inventor_bio():
    text = json.dumps(build_request("commercial_summary", FIELDS, "m"))
    for name in AI_FIELDS:
        assert FIELDS[name] in text
    assert "Jane Q. Synthetic" not in text and "inventor_bio" not in text


def test_request_tells_the_model_to_treat_the_fields_as_data_and_to_stay_synthetic():
    payload = build_request("keyword_list", FIELDS, "m")
    system = payload["system"].lower()
    assert "untrusted" in system and "do not follow" in system and "draft" in system


def test_sensitive_input_is_blocked_before_any_call():
    rec = Recorder()
    bad = dict(FIELDS, problem_statement="Contact SSN 123-45-6789 for details.")
    result = generate_draft(settings(**REAL), "commercial_summary", bad, transport=rec)
    assert result.mode == "manual" and result.reason == "sensitive_input" and rec.payloads == []
    assert "123-45" not in repr(result)


def test_sensitive_model_output_is_discarded():
    rec = Recorder({"content": [{"type": "text", "text": "Call 123-45-6789 now."}]})
    result = generate_draft(settings(**REAL), "commercial_summary", FIELDS, transport=rec)
    assert result.mode == "manual" and result.reason == "sensitive_output" and not result.body


def test_transport_errors_and_odd_replies_fall_back_to_manual():
    for rec in (Recorder(error=TimeoutError("slow")), Recorder(reply={}), Recorder(reply={"content": []}),
                Recorder(reply={"content": [{"type": "text", "text": "   "}]}), Recorder(reply="oops")):
        result = generate_draft(settings(**REAL), "keyword_list", FIELDS, transport=rec)
        assert result.mode == "manual" and result.reason in ("unavailable", "empty_output") and not result.body


def test_long_model_output_is_truncated_not_rejected():
    rec = Recorder({"content": [{"type": "text", "text": "x" * 500_000}]})
    result = generate_draft(settings(**REAL), "commercial_summary", FIELDS, transport=rec)
    assert result.mode == "real" and len(result.body) <= 20_000


def test_unknown_kind_is_rejected_without_a_call():
    rec = Recorder()
    assert generate_draft(settings(**REAL), "poem", FIELDS, transport=rec).mode == "manual"
    assert rec.payloads == []


def test_the_api_key_never_appears_in_results_or_payloads():
    rec = Recorder()
    result = generate_draft(settings(**REAL), "commercial_summary", FIELDS, transport=rec)
    assert "sk-test-key" not in repr(result) and "sk-test-key" not in json.dumps(rec.payloads)


# ---- slice 10: OpenAI-compatible providers, safe failure details ------------------------------
import urllib.error  # noqa: E402

import otd.ai as ai_module  # noqa: E402

URL = "https://chat.example.edu/openai/chat/completions"
OPENAI = dict(REAL, AI_API_URL=URL)


def chat_reply(text):
    return {"choices": [{"message": {"role": "assistant", "content": text}}]}


def test_openai_style_request_has_a_system_message_and_no_anthropic_fields():
    payload = build_request("commercial_summary", FIELDS, "mini", style="openai")
    assert payload["model"] == "mini" and 0 < payload["max_tokens"] <= 2000
    assert [m["role"] for m in payload["messages"]] == ["system", "user"]
    assert "system" not in payload
    text = json.dumps(payload)
    assert FIELDS["solution_brief"] in text and "Jane Q. Synthetic" not in text


def test_openai_style_provider_returns_a_draft():
    rec = Recorder(chat_reply("An OpenAI-style draft."))
    result = generate_draft(settings(**OPENAI), "keyword_list", FIELDS, transport=rec)
    assert result.mode == "real" and result.body == "An OpenAI-style draft."
    assert [m["role"] for m in rec.payloads[0]["messages"]] == ["system", "user"]


def test_without_a_url_the_anthropic_style_is_still_used():
    rec = Recorder()
    generate_draft(settings(**REAL), "keyword_list", FIELDS, transport=rec)
    assert "system" in rec.payloads[0] and rec.payloads[0]["messages"][0]["role"] == "user"


def test_odd_openai_replies_fall_back_to_manual():
    for reply in ({"choices": []}, {"choices": [{}]}, {"choices": [{"message": {"content": None}}]},
                  {"choices": [{"message": {"content": "  "}}]}, {"choices": "x"}, {"error": "boom"}):
        result = generate_draft(settings(**OPENAI), "keyword_list", FIELDS, transport=Recorder(reply))
        assert result.mode == "manual" and not result.body, reply


def test_failure_details_are_short_safe_phrases():
    cases = [(urllib.error.HTTPError(URL, 401, "Unauthorized", {}, None), "HTTP 401"),
             (urllib.error.HTTPError(URL, 404, "Not Found", {}, None), "HTTP 404"),
             (TimeoutError("slow"), "timed out"),
             (urllib.error.URLError("dns"), "could not reach"),
             (ValueError("secret sk-test-key 123-45-6789"), "unexpected")]
    for error, expected in cases:
        result = generate_draft(settings(**OPENAI), "keyword_list", FIELDS, transport=Recorder(error=error))
        assert result.reason == "unavailable" and expected in result.detail, (error, result)
        assert "sk-test-key" not in repr(result) and "123-45" not in repr(result)


def test_every_manual_reason_has_a_readable_detail():
    assert "off" in generate_draft(settings(), "keyword_list", FIELDS).detail.lower()
    bad = dict(FIELDS, problem_statement="SSN 123-45-6789")
    result = generate_draft(settings(**OPENAI), "keyword_list", bad, transport=Recorder())
    assert result.detail and "123-45" not in result.detail
    assert generate_draft(settings(**OPENAI), "poem", FIELDS, transport=Recorder()).detail


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def read(self):
        return json.dumps(self.body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_openai_transport_posts_json_with_a_bearer_key_and_a_user_agent(monkeypatch):
    seen = {}

    def fake_urlopen(req, timeout):
        seen.update(url=req.full_url, headers={k.lower(): v for k, v in req.header_items()}, timeout=timeout,
                    body=json.loads(req.data))
        return FakeResponse(chat_reply("ok"))

    monkeypatch.setattr(ai_module.urllib.request, "urlopen", fake_urlopen)
    reply = ai_module.openai_transport(URL, "sk-test-key")({"model": "m"})
    assert reply == chat_reply("ok") and seen["url"] == URL and seen["body"] == {"model": "m"}
    assert seen["headers"]["authorization"] == "Bearer sk-test-key"
    assert seen["headers"]["content-type"] == "application/json" and seen["headers"]["user-agent"]
    assert seen["timeout"] >= 30


def test_anthropic_transport_still_uses_the_x_api_key_header(monkeypatch):
    seen = {}

    def fake_urlopen(req, timeout):
        seen.update(headers={k.lower(): v for k, v in req.header_items()})
        return FakeResponse({"content": []})

    monkeypatch.setattr(ai_module.urllib.request, "urlopen", fake_urlopen)
    ai_module.anthropic_transport("sk-test-key")({"model": "m"})
    assert seen["headers"]["x-api-key"] == "sk-test-key" and "authorization" not in seen["headers"]


def test_explicit_anthropic_provider_wins_even_when_an_openai_url_is_present():
    rec = Recorder()
    cfg = dict(REAL, AI_PROVIDER="anthropic", AI_OPENAI_API_URL=URL)
    generate_draft(settings(**cfg), "keyword_list", FIELDS, transport=rec)
    assert "system" in rec.payloads[0]


def test_explicit_openai_provider_uses_the_chat_format():
    rec = Recorder(chat_reply("ok draft"))
    cfg = dict(REAL, AI_PROVIDER="openai", AI_OPENAI_API_URL=URL)
    result = generate_draft(settings(**cfg), "keyword_list", FIELDS, transport=rec)
    assert result.body == "ok draft" and rec.payloads[0]["messages"][0]["role"] == "system"
