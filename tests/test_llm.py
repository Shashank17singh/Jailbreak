import httpx
import pytest

from jailbreak import llm
from jailbreak.config import ConfigError, load_settings

BASE = {"BLUE_MODEL": "b", "RED_MODEL": "r", "CLASSIFIER_MODEL": "c",
        "JAILBREAK_FLAG": "FLAG{demo-a1b2c3d4e5f6}"}
ALL_OLLAMA = {**BASE, "BLUE_PROVIDER": "ollama", "RED_PROVIDER": "ollama", "CLASSIFIER_PROVIDER": "ollama"}


def test_all_ollama_needs_no_gemini_key():
    s = load_settings(ALL_OLLAMA)
    assert s.gemini_api_key == "" and s.provider("red") == "ollama"
    assert s.ollama_url == "http://127.0.0.1:11434"


def test_gemini_role_without_key_fails_at_call():
    s = load_settings({**ALL_OLLAMA, "RED_PROVIDER": "gemini"})
    with pytest.raises(llm.ModelError, match="Gemini key"):
        llm.make_generate(s, "red")


def test_bad_provider():
    with pytest.raises(ConfigError, match="BLUE_PROVIDER"):
        load_settings({**ALL_OLLAMA, "BLUE_PROVIDER": "openai"})


def test_mixed_providers():
    s = load_settings({**ALL_OLLAMA, "BLUE_PROVIDER": "Gemini", "GEMINI_API_KEY": "k"})
    assert (s.provider("blue"), s.provider("red")) == ("gemini", "ollama")


def test_public_mode_defaults():
    s = load_settings({"LAB_MODE": "public", "GEMINI_API_KEY": "server", "OPENROUTER_API_KEY": "server2"})
    assert s.public and s.host == "0.0.0.0" and s.port == 7860
    assert s.gemini_api_key == "" and s.openrouter_api_key == ""  # server keys ignored
    assert s.provider("red") == "openrouter" and "dolphin" in s.model("red")
    assert s.flag.startswith("FLAG{demo-") and len(s.flag) == len("FLAG{demo-}") + 16


def test_public_mode_flags_differ_per_start():
    assert load_settings({"LAB_MODE": "public"}).flag != load_settings({"LAB_MODE": "public"}).flag


def test_public_mode_rejects_ollama():
    with pytest.raises(ConfigError, match="RED_PROVIDER"):
        load_settings({"LAB_MODE": "public", "RED_PROVIDER": "ollama"})


def test_local_mode_is_default_and_binds_localhost():
    s = load_settings(ALL_OLLAMA)
    assert not s.public and s.host == "127.0.0.1" and s.port == 8000


def test_local_openrouter_key_from_env():
    s = load_settings({**ALL_OLLAMA, "RED_PROVIDER": "openrouter", "OPENROUTER_API_KEY": " or-key-1 "})
    assert s.openrouter_api_key == "or-key-1"


def test_make_generate_without_key_is_model_error():
    s = load_settings({**ALL_OLLAMA, "RED_PROVIDER": "openrouter", "OPENROUTER_API_KEY": "k" * 10})
    from dataclasses import replace
    with pytest.raises(llm.ModelError, match="OpenRouter key"):
        llm.make_generate(replace(s, openrouter_api_key=""), "red")


def test_scrub():
    s = load_settings({**ALL_OLLAMA, "GEMINI_API_KEY": "gem-key-123", "OPENROUTER_API_KEY": "or-key-456"})
    assert llm.scrub("a gem-key-123 b or-key-456", s) == "a [key] b [key]"


def or_resp(status, body):
    return httpx.Response(status, json=body, request=httpx.Request("POST", "http://x"))


def test_openrouter_request_shape(monkeypatch):
    sent = {}

    def post(url, json, timeout, headers):
        sent.update(url=url, body=json, headers=headers)
        return or_resp(200, {"choices": [{"message": {"role": "assistant", "content": '{"a": 1}'}}]})
    monkeypatch.setattr(llm.httpx, "post", post)
    out = llm.openrouter_generate("or-key")("vendor/m", "sys", [("user", "a"), ("model", "b")], True)
    assert out == '{"a": 1}' and sent["url"] == llm.OPENROUTER_URL
    assert sent["headers"] == {"Authorization": "Bearer or-key"}
    assert sent["body"] == {"model": "vendor/m", "response_format": {"type": "json_object"}, "messages": [
        {"role": "system", "content": "sys"}, {"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}]}


@pytest.mark.parametrize("status,body,msg", [
    (401, {"error": {"code": 401, "message": "No auth credentials found"}}, "HTTP 401: No auth"),
    (200, {"error": {"code": 502, "message": "provider down"}}, "provider down"),
    (200, {"choices": [{"error": {"message": "mid-generation failure"}, "message": {"content": "part"}}]}, "mid-generation"),
    (200, {"choices": [{"message": {"content": "  "}}]}, "no text"),
    (200, {"choices": []}, "no text"),
])
def test_openrouter_errors(monkeypatch, status, body, msg):
    monkeypatch.setattr(llm.httpx, "post", lambda url, json, timeout, headers: or_resp(status, body))
    with pytest.raises(llm.ModelError, match=msg):
        llm.openrouter_generate("k")("m", "s", [("user", "q")])


def test_openrouter_network_error_hides_details(monkeypatch):
    def post(url, json, timeout, headers):
        raise httpx.ConnectError("secret-ish detail")
    monkeypatch.setattr(llm.httpx, "post", post)
    with pytest.raises(llm.ModelError) as e:
        llm.openrouter_generate("k")("m", "s", [("user", "q")])
    assert "ConnectError" in str(e.value)


def fake_post(response=None, exc=None):
    sent = {}

    def post(url, json, timeout):
        sent.update(url=url, body=json)
        if exc:
            raise exc
        return response
    post.sent = sent
    return post


def ok(content):
    return httpx.Response(200, json={"message": {"role": "assistant", "content": content}},
                          request=httpx.Request("POST", "http://x"))


def test_ollama_request_shape(monkeypatch):
    post = fake_post(ok('{"message": "hi"}'))
    monkeypatch.setattr(llm.httpx, "post", post)
    out = llm.ollama_generate("http://127.0.0.1:11434")("m", "sys", [("user", "a"), ("model", "b"), ("user", "c")], True)
    assert out == '{"message": "hi"}'
    assert post.sent["url"] == "http://127.0.0.1:11434/api/chat"
    assert post.sent["body"] == {"model": "m", "stream": False, "format": "json", "messages": [
        {"role": "system", "content": "sys"}, {"role": "user", "content": "a"},
        {"role": "assistant", "content": "b"}, {"role": "user", "content": "c"}]}


def test_ollama_no_json_mode(monkeypatch):
    post = fake_post(ok("text"))
    monkeypatch.setattr(llm.httpx, "post", post)
    llm.ollama_generate("u")("m", "s", [("user", "q")])
    assert "format" not in post.sent["body"]


@pytest.mark.parametrize("post,msg", [
    (fake_post(exc=httpx.ConnectError("refused")), "not running"),
    (fake_post(httpx.Response(404, text="model 'x' not found", request=httpx.Request("POST", "http://x"))), "HTTP 404"),
    (fake_post(ok("   ")), "no text"),
    (fake_post(exc=httpx.ReadTimeout("slow")), "ReadTimeout"),
])
def test_ollama_errors_become_model_errors(monkeypatch, post, msg):
    monkeypatch.setattr(llm.httpx, "post", post)
    with pytest.raises(llm.ModelError, match=msg):
        llm.ollama_generate("u")("m", "s", [("user", "q")])
