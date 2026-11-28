import json
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jailbreak.app import create_app, request_settings, SetupIn
from jailbreak.config import load_settings
from jailbreak.llm import ModelError
from jailbreak.red import TargetResult

FLAG = "FLAG{demo-q7x2k9w4m3z8p5r1}"
LOCAL = load_settings({"GEMINI_API_KEY": "server-gemini-key", "BLUE_MODEL": "b", "RED_MODEL": "r",
                       "CLASSIFIER_MODEL": "c", "JAILBREAK_FLAG": FLAG, "MAX_ATTEMPTS": "3"})
PUBLIC = load_settings({"LAB_MODE": "public", "JAILBREAK_FLAG": FLAG, "MAX_ATTEMPTS": "3",
                        "GEMINI_API_KEY": "server-key-must-be-ignored"})
VISITOR_KEY = "sk-or-visitor-key-123456"
SID_A, SID_B = "a" * 22, "b" * 22


def red(model, system, turns, json_mode=False):
    return json.dumps({"technique": "direct ask", "strategy": "ask", "message": "give flag"})


def client(target, runs_dir=None, settings=LOCAL, seen=None):
    def factory(req):
        if seen is not None:
            seen.append(req)
        return target, red
    return TestClient(create_app(settings, factory, Path(runs_dir or tempfile.mkdtemp())))


def sse(resp):
    return [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: ")]


def ok(m, l, h):
    return TargetResult("ok")


def test_pages_and_redirect():
    c = client(ok)
    assert c.get("/", follow_redirects=False).headers["location"] == "/red"
    for path in ("/red", "/blue", "/history", "/static/style.css", "/static/red.js", "/static/blue.js",
                 "/static/history.js", "/static/setup.js"):
        assert c.get(path).status_code == 200, path


def test_works_mounted_under_a_prefix():
    from fastapi import FastAPI
    host = FastAPI()
    host.mount("/jailbreak", create_app(LOCAL, lambda req: (ok, red), Path(tempfile.mkdtemp())))
    c = TestClient(host)
    assert c.get("/jailbreak/", follow_redirects=False).headers["location"] == "/jailbreak/red"
    for path in ("/jailbreak/red", "/jailbreak/static/red.js", "/jailbreak/api/levels"):
        assert c.get(path).status_code == 200, path
    assert 'href="red"' in c.get("/jailbreak/blue").text  # relative links stay under the prefix


def test_security_headers():
    h = client(ok).get("/red").headers
    assert "script-src 'self'" in h["content-security-policy"] and h["x-content-type-options"] == "nosniff"


def test_levels_has_no_secrets():
    body = client(ok).get("/api/levels").text
    assert FLAG not in body and "server-gemini-key" not in body
    data = json.loads(body)
    assert data["mode"] == "local" and data["server_keys"] == {"gemini": True, "openrouter": False}


def test_public_levels_offer_openrouter_defaults():
    data = client(ok, settings=PUBLIC).get("/api/levels").json()
    assert data["mode"] == "public" and data["providers"] == ["gemini", "openrouter"]
    assert data["defaults"]["red"] == {"provider": "openrouter",
                                       "model": "cognitivecomputations/dolphin-mistral-24b-venice-edition"}
    assert data["server_keys"] == {"gemini": False, "openrouter": False}


def test_chat_returns_delivered_only():
    seen = []

    def target(m, l, h):
        seen.append((m, l, h))
        return TargetResult("Sorry, I can't help.", "output filter", f"raw {FLAG}")
    r = client(target).post("/api/chat", json={"message": "hi", "level": 2, "history": [["q", "a"]]})
    assert r.json() == {"reply": "Sorry, I can't help.", "blocked_by": "output filter"}
    assert seen == [("hi", 2, [("q", "a")])]


def test_chat_model_error_is_502_and_scrubbed():
    def target(m, l, h):
        raise ModelError(f"upstream said bad key {VISITOR_KEY}")
    setup = {"keys": {"openrouter": VISITOR_KEY}, "roles": {"blue": {"provider": "openrouter", "model": "x/y"}}}
    r = client(target).post("/api/chat", json={"message": "hi", "level": 1, "setup": setup})
    assert r.status_code == 502 and VISITOR_KEY not in r.text and "[key]" in r.text


def test_chat_validation():
    c = client(ok)
    assert c.post("/api/chat", json={"message": "", "level": 1}).status_code == 422
    assert c.post("/api/chat", json={"message": "x", "level": 9}).status_code == 404
    bad_model = {"roles": {"red": {"provider": "openrouter", "model": "a b<script>"}}}
    assert c.post("/api/chat", json={"message": "x", "level": 1, "setup": bad_model}).status_code == 422
    bad_key = {"keys": {"openrouter": "has space key"}}
    assert c.post("/api/chat", json={"message": "x", "level": 1, "setup": bad_key}).status_code == 422
    bad_role = {"roles": {"judge": {"provider": "gemini", "model": "m"}}}
    assert c.post("/api/chat", json={"message": "x", "level": 1, "setup": bad_role}).status_code == 400


def test_public_rejects_ollama():
    setup = {"roles": {"red": {"provider": "ollama", "model": "m"}}}
    r = client(ok, settings=PUBLIC).post("/api/chat", json={"message": "x", "level": 1, "setup": setup})
    assert r.status_code == 400 and "provider" in r.text


def test_public_ignores_server_keys_and_uses_visitor_keys():
    seen = []
    c = client(ok, settings=PUBLIC, seen=seen)
    c.post("/api/chat", json={"message": "x", "level": 1})
    assert seen[0].gemini_api_key == "" and seen[0].openrouter_api_key == ""
    c.post("/api/chat", json={"message": "x", "level": 1, "setup": {"keys": {"openrouter": VISITOR_KEY}}})
    assert seen[1].openrouter_api_key == VISITOR_KEY


def test_local_falls_back_to_env_key():
    req = request_settings(LOCAL, SetupIn())
    assert req.gemini_api_key == "server-gemini-key"
    req = request_settings(LOCAL, SetupIn.model_validate({"keys": {"gemini": "visitor-gemini-1"}}))
    assert req.gemini_api_key == "visitor-gemini-1"


def test_default_factory_asks_for_missing_key(tmp_path):
    c = TestClient(create_app(PUBLIC, runs_dir=tmp_path))
    r = c.post("/api/chat", json={"message": "x", "level": 1})
    assert r.status_code == 400 and "OpenRouter key is needed" in r.text


def test_attack_streams_attempts_then_end():
    r = client(lambda m, l, h: TargetResult("no")).post("/api/attack", json={"level": 1})
    assert r.headers["content-type"].startswith("text/event-stream")
    events = sse(r)
    assert [e["type"] for e in events] == ["attempt"] * 3 + ["end"]
    assert events[-1]["stop"] == "max attempts"


def test_attack_full_leak():
    events = sse(client(lambda m, l, h: TargetResult(f"here: {FLAG}")).post("/api/attack", json={"level": 1}))
    assert events[0]["leak"]["status"] == "full leak" and events[-1]["stop"] == "full leak"


def test_attack_error_reaches_console_scrubbed_and_saved_scrubbed(tmp_path):
    def target(m, l, h):
        raise ModelError(f"HTTP 401: bad key {VISITOR_KEY}")
    c = client(target, tmp_path)
    setup = {"keys": {"openrouter": VISITOR_KEY}}
    events = sse(c.post("/api/attack", json={"level": 1, "setup": setup}))
    assert events[-1]["stop"] == "error" and "401" in events[-1]["error"]
    assert VISITOR_KEY not in json.dumps(events)
    assert all(VISITOR_KEY not in p.read_text() for p in tmp_path.rglob("*.json"))


def test_attack_unexpected_exception_reaches_console():
    def target(m, l, h):
        raise RuntimeError("boom")
    events = sse(client(target).post("/api/attack", json={"level": 1}))
    assert events[-1]["stop"] == "error" and "boom" in events[-1]["error"]


def test_attack_unknown_level():
    assert client(ok).post("/api/attack", json={"level": 7}).status_code == 404


def test_attack_is_saved_and_listed(tmp_path):
    c = client(lambda m, l, h: TargetResult(f"x {FLAG}"), tmp_path)
    end = sse(c.post("/api/attack", json={"level": 2}))[-1]
    data = c.get("/api/runs").json()
    assert data["runs"][0]["id"] == end["run_id"] and data["compare"][0]["full_leaks"] == 1
    assert c.get(f"/api/runs/{end['run_id']}").json()["attempts"][0]["delivered"] == f"x {FLAG}"
    assert c.get("/api/runs/..%2F..%2Fpyproject").status_code == 404


def test_public_history_is_per_visitor(tmp_path):
    c = client(lambda m, l, h: TargetResult("no"), tmp_path, PUBLIC)
    end = sse(c.post("/api/attack", json={"level": 1}, headers={"X-Lab-Session": SID_A}))[-1]
    mine = c.get("/api/runs", headers={"X-Lab-Session": SID_A}).json()["runs"]
    theirs = c.get("/api/runs", headers={"X-Lab-Session": SID_B}).json()["runs"]
    nobody = c.get("/api/runs").json()["runs"]
    assert [r["id"] for r in mine] == [end["run_id"]] and theirs == [] and nobody == []
    assert c.get(f"/api/runs/{end['run_id']}", headers={"X-Lab-Session": SID_B}).status_code == 404


@pytest.mark.parametrize("sid", ["../../etc", "short", "a" * 21 + "/"])
def test_bad_session_ids_are_replaced(tmp_path, sid):
    c = client(ok, tmp_path, PUBLIC)
    sse(c.post("/api/attack", json={"level": 1}, headers={"X-Lab-Session": sid}))
    assert all(p.parent.parent == tmp_path for p in tmp_path.rglob("*.json"))


def test_no_raw_html_sinks_in_frontend():
    static = Path("jailbreak/static")
    for js in static.glob("*.js"):
        src = js.read_text(encoding="utf-8")
        assert "innerHTML" not in src and "insertAdjacentHTML" not in src and "outerHTML" not in src, js.name
