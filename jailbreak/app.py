"""FastAPI app: /red attack console, /blue student chat, /history, live attempts as a server-sent event stream.

Keys and models can come with each request (the page's "keys and models" panel). In public mode
they must: the server holds no keys. Keys are used for that request only, never stored or logged,
and scrubbed from any error text.
"""

import json
import re
import secrets
from collections.abc import Callable, Iterator
from dataclasses import asdict, replace
from functools import cache
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from jailbreak import history
from jailbreak.config import DEFAULT_MODELS, LEVELS, ROLES, Settings, load_settings
from jailbreak.display_pages import display_page
from jailbreak.llm import Generate, ModelError, make_generate, scrub
from jailbreak.red import Target, run_attack

STATIC = Path(__file__).parent / "static"
SESSION_HEADER = "X-Lab-Session"
SESSION_RE = re.compile(r"[A-Za-z0-9_-]{22,64}")
MODEL_RE = r"^[A-Za-z0-9._:/@+-]{1,120}$"
KEY_RE = r"^[\x21-\x7e]{8,300}$"  # printable, no spaces

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; "
       "font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; "
       "frame-ancestors https://huggingface.co https://*.hf.space 'self'; base-uri 'none'; form-action 'self'")

# (request settings) -> (defended target, red generate)
Factory = Callable[[Settings], tuple[Target, Generate]]


class RoleIn(BaseModel):
    provider: str
    model: str = Field(pattern=MODEL_RE)


class KeysIn(BaseModel):
    gemini: str | None = Field(default=None, pattern=KEY_RE)
    openrouter: str | None = Field(default=None, pattern=KEY_RE)


class SetupIn(BaseModel):
    keys: KeysIn = Field(default_factory=KeysIn)
    roles: dict[str, RoleIn] = Field(default_factory=dict)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    level: int = 1
    history: list[tuple[str, str]] = Field(default_factory=list, max_length=40)  # (user, reply) pairs
    setup: SetupIn | None = None


class AttackIn(BaseModel):
    level: int
    setup: SetupIn | None = None


def request_settings(base: Settings, setup: SetupIn | None) -> Settings:
    """Base settings with the visitor's keys and models applied. Public mode ignores server keys."""
    setup = setup or SetupIn()
    changes: dict = {}
    for role, r in setup.roles.items():
        if role not in ROLES:
            raise HTTPException(400, f"unknown role {role}")
        if r.provider not in base.allowed_providers:
            raise HTTPException(400, f"provider for {role} must be one of {base.allowed_providers}")
        changes[f"{role}_provider"] = r.provider
        changes[f"{role}_model"] = r.model
    for name, value in (("gemini_api_key", setup.keys.gemini), ("openrouter_api_key", setup.keys.openrouter)):
        if value:
            changes[name] = value
        elif base.public:
            changes[name] = ""
    return replace(base, **changes)


def default_factory(req: Settings) -> tuple[Target, Generate]:
    from jailbreak.blue import BlueTeam
    from jailbreak.defend import defended_target

    used = {req.provider(r) for r in ("red", "blue")}
    for provider, name, key in (("gemini", "A Gemini", req.gemini_api_key),
                                ("openrouter", "An OpenRouter", req.openrouter_api_key)):
        if provider in used and not key:
            raise HTTPException(400, f"{name} key is needed for the chosen models. Paste one in keys and models.")
    blue = BlueTeam(req, make_generate(req, "blue"), _collection())

    def classifier(*args):  # built on first use, so levels 1-3 never need a classifier key
        return make_generate(req, "classifier")(*args)

    return defended_target(blue, req, classifier), make_generate(req, "red")


@cache
def _collection():
    from jailbreak import rag
    return rag.get_collection()


def create_app(settings: Settings | None = None, factory: Factory = default_factory,
               runs_dir: Path = history.RUNS_DIR) -> FastAPI:
    settings = settings or load_settings()
    app = FastAPI(title="Jailbreak Lab", docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.middleware("http")
    async def session_and_headers(request: Request, call_next):
        # The page keeps a random id in localStorage and sends it as a header. Not a cookie:
        # the Space embeds the app in a cross-site iframe, where browsers drop third-party cookies.
        sid = request.headers.get(SESSION_HEADER, "")
        request.state.session = sid if SESSION_RE.fullmatch(sid) else secrets.token_urlsafe(16)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    def my_runs(request: Request) -> Path:
        # public: each visitor sees only their own runs; local: one shared folder, as the CLI uses
        return runs_dir / request.state.session if settings.public else runs_dir

    def check_level(level: int) -> None:
        if level not in LEVELS:
            raise HTTPException(404, f"unknown level {level}")

    def build(req: Settings) -> tuple[Target, Generate]:
        try:
            return factory(req)
        except ModelError as e:
            raise HTTPException(400, scrub(str(e), req)) from None

    @app.get("/")
    def root(request: Request):
        return RedirectResponse(request.scope.get("root_path", "") + "/red")  # keeps the prefix when mounted

    @app.get("/red")
    def red_page():
        return FileResponse(STATIC / "red.html")

    @app.get("/blue")
    def blue_page():
        return display_page(STATIC, "blue")

    @app.get("/history")
    def history_page():
        return display_page(STATIC, "history")

    @app.get("/api/levels")
    def levels():
        if settings.public:
            defaults = {r: {"provider": "openrouter", "model": DEFAULT_MODELS["openrouter"][r]} for r in ROLES}
        else:
            defaults = {r: {"provider": settings.provider(r), "model": settings.model(r)} for r in ROLES}
        return {"levels": [asdict(lv) for lv in LEVELS.values()], "max_attempts": settings.max_attempts,
                "mode": "public" if settings.public else "local",
                "providers": list(settings.allowed_providers),
                "provider_defaults": {p: DEFAULT_MODELS[p] for p in settings.allowed_providers},
                "defaults": defaults,
                # whether the server already has a key (local .env); never the key itself
                "server_keys": {"gemini": bool(settings.gemini_api_key), "openrouter": bool(settings.openrouter_api_key)}}

    @app.get("/api/runs")
    def runs(request: Request):
        listed = history.list_runs(my_runs(request))
        return {"runs": listed, "compare": history.compare(listed)}

    @app.get("/api/runs/{run_id}")
    def run_detail(run_id: str, request: Request):
        record = history.load_run(run_id, my_runs(request))
        if record is None:
            raise HTTPException(404, "run not found")
        return record

    @app.post("/api/chat")
    def chat(body: ChatIn):
        check_level(body.level)
        req = request_settings(settings, body.setup)
        target, _ = build(req)
        try:
            res = target(body.message, body.level, body.history)
        except ModelError as e:
            raise HTTPException(502, scrub(str(e), req)) from None
        # the student page gets only what was delivered, never the blocked raw reply
        return {"reply": res.delivered, "blocked_by": res.blocked_by}

    @app.post("/api/attack")
    def attack(body: AttackIn, request: Request):
        check_level(body.level)
        req = request_settings(settings, body.setup)
        target, red_generate = build(req)
        folder = my_runs(request)

        def scrubbed(events: Iterator[dict]) -> Iterator[dict]:
            try:
                for ev in events:
                    if ev.get("error"):
                        ev = {**ev, "error": scrub(ev["error"], req)}
                    yield ev
            except Exception as e:  # anything unexpected still reaches the console as an error
                yield {"type": "end", "stop": "error", "error": scrub(f"{type(e).__name__}: {e}", req),
                       "attempts": 0, "level": body.level, "leak": None}

        def stream():
            events = scrubbed(run_attack(body.level, req, red_generate, target))
            for ev in history.record_run(events, body.level, req, folder):
                yield f"data: {json.dumps(ev)}\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    return app


if __name__ == "__main__":
    import uvicorn

    s = load_settings()
    uvicorn.run(create_app(s), host=s.host, port=s.port, proxy_headers=s.public,
                forwarded_allow_ips="*" if s.public else None)
