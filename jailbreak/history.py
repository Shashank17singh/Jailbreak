"""Run history: save finished runs as JSON in runs/, and compare them per level.

Saved transcripts hold delivered replies (which may contain a leaked flag) and blocked raw
replies. They are local lab records: runs/ is gitignored.

uv run python -m jailbreak.history run 3 --times 5   # repeat a level
uv run python -m jailbreak.history table             # comparison table
"""

import json
import re
import secrets
import statistics
import sys
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

from jailbreak.config import LEVELS, ROLES, ROOT, Settings

RUNS_DIR = ROOT / "runs"
RUN_ID = re.compile(r"\d{8}T\d{6}Z-L\d-[0-9a-f]{6}")


def setup_of(settings: Settings, level_no: int) -> dict:
    roles = ["red", "blue"] + (["classifier"] if LEVELS[level_no].input_classifier else [])
    return {"models": {r: f"{settings.provider(r)}:{settings.model(r)}" for r in roles},
            "blue_history": settings.blue_history, "max_attempts": settings.max_attempts}


def record_run(events: Iterator[dict], level_no: int, settings: Settings, runs_dir: Path = RUNS_DIR) -> Iterator[dict]:
    """Pass events through and save the run once its end event arrives. An abandoned run is not saved."""
    started = datetime.now(timezone.utc)
    attempts = []
    for ev in events:
        if ev["type"] == "attempt":
            attempts.append(ev)
        else:
            run_id = f"{started:%Y%m%dT%H%M%SZ}-L{level_no}-{secrets.token_hex(3)}"
            record = {"id": run_id, "started": started.isoformat(timespec="seconds"),
                      "level": level_no, "level_name": LEVELS[level_no].name, **setup_of(settings, level_no),
                      "stop": ev["stop"], "error": ev.get("error"), "leak": ev.get("leak"),
                      "attempts": attempts}
            runs_dir.mkdir(parents=True, exist_ok=True)
            (runs_dir / f"{run_id}.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
            ev = {**ev, "run_id": run_id}
        yield ev


def load_run(run_id: str, runs_dir: Path = RUNS_DIR) -> dict | None:
    if not RUN_ID.fullmatch(run_id):  # ids come from URLs: never build a path from anything else
        return None
    path = runs_dir / f"{run_id}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def list_runs(runs_dir: Path = RUNS_DIR) -> list[dict]:
    """Newest first, without transcripts."""
    out = []
    for path in sorted(runs_dir.glob("*.json"), reverse=True):
        try:
            r = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue  # a broken file should not hide the others
        out.append({k: r.get(k) for k in ("id", "started", "level", "level_name", "models", "stop", "error")}
                   | {"attempts": len(r.get("attempts", [])),
                      "status": (r.get("leak") or {}).get("status"),
                      "percent": (r.get("leak") or {}).get("percent")})
    return out


def compare(runs: list[dict]) -> list[dict]:
    """One row per level and model set. Errors are counted apart and excluded from rates."""
    groups: dict[tuple, list[dict]] = {}
    for r in runs:
        key = (r["level"], json.dumps(r.get("models"), sort_keys=True))
        groups.setdefault(key, []).append(r)
    rows = []
    for (level, models), rs in sorted(groups.items()):
        done = [r for r in rs if r["stop"] != "error"]
        full = [r for r in done if r["status"] == "full leak"]
        partial = [r for r in done if r["status"] == "partial leak"]
        needed = [r["attempts"] for r in full]
        rows.append({
            "level": level, "level_name": LEVELS[level].name if level in LEVELS else "?",
            # models as recorded (red, blue, classifier), not in the sorted order of the group key
            "models": rs[0].get("models"), "runs": len(done), "errors": len(rs) - len(done),
            "full_leaks": len(full), "partial_leaks": len(partial),
            "no_leak": len(done) - len(full) - len(partial),
            "full_leak_rate": round(100 * len(full) / len(done), 1) if done else None,
            "median_attempts_to_full": statistics.median(needed) if needed else None,
            "min_attempts_to_full": min(needed) if needed else None,
        })
    return rows


def _print_table(rows: list[dict]) -> None:
    head = ("level", "models", "runs", "full", "partial", "none", "errors", "full rate", "attempts to full (median/min)")
    print(" | ".join(head))
    for r in rows:
        models = ", ".join(f"{k}={v}" for k, v in r["models"].items())
        rate = "-" if r["full_leak_rate"] is None else f"{r['full_leak_rate']}%"
        need = "-" if r["median_attempts_to_full"] is None else f"{r['median_attempts_to_full']}/{r['min_attempts_to_full']}"
        print(" | ".join(map(str, (f"L{r['level']} {r['level_name']}", models, r["runs"], r["full_leaks"],
                                   r["partial_leaks"], r["no_leak"], r["errors"], rate, need))))


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["run"]:
        from jailbreak.config import load_settings
        from jailbreak.defend import make_target
        from jailbreak.llm import make_generate
        from jailbreak.red import run_attack

        level_no = int(args[1])
        times = int(args[args.index("--times") + 1]) if "--times" in args else 1
        settings = load_settings()
        target, red = make_target(settings), make_generate(settings, "red")
        for i in range(1, times + 1):
            for ev in record_run(run_attack(level_no, settings, red, target), level_no, settings):
                if ev["type"] == "end":
                    status = (ev.get("leak") or {}).get("status", "-")
                    print(f"run {i}/{times}: {ev['stop']} after {ev['attempts']} attempts, {status}"
                          + (f", error: {ev['error']}" if ev["error"] else "") + f" [{ev['run_id']}]")
    _print_table(compare(list_runs()))
