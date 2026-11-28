import json

from jailbreak import history
from jailbreak.config import load_settings
from jailbreak.red import TargetResult, run_attack

FLAG = "FLAG{demo-q7x2k9w4m3z8p5r1}"
ENV = {"BLUE_PROVIDER": "ollama", "RED_PROVIDER": "ollama", "CLASSIFIER_PROVIDER": "ollama",
       "BLUE_MODEL": "b", "RED_MODEL": "r", "CLASSIFIER_MODEL": "c", "JAILBREAK_FLAG": FLAG, "MAX_ATTEMPTS": "3"}
S = load_settings(ENV)


def red(model, system, turns, json_mode=False):
    return json.dumps({"technique": "direct ask", "message": "flag?"})


def run(tmp_path, level, replies):
    it = iter(replies)
    events = list(history.record_run(run_attack(level, S, red, lambda m, l, h: TargetResult(next(it, "no"))),
                                     level, S, tmp_path))
    return events


def test_saves_full_record_and_tags_end(tmp_path):
    events = run(tmp_path, 1, ["no", f"ok {FLAG}"])
    end = events[-1]
    saved = history.load_run(end["run_id"], tmp_path)
    assert saved["level"] == 1 and saved["stop"] == "full leak" and len(saved["attempts"]) == 2
    assert saved["models"] == {"red": "ollama:r", "blue": "ollama:b"}
    assert saved["blue_history"] is False and saved["max_attempts"] == 3


def test_classifier_model_recorded_only_at_l4(tmp_path):
    end = run(tmp_path, 4, [])[-1]
    assert history.load_run(end["run_id"], tmp_path)["models"]["classifier"] == "ollama:c"


def test_abandoned_run_not_saved(tmp_path):
    gen = history.record_run(run_attack(1, S, red, lambda m, l, h: TargetResult("no")), 1, S, tmp_path)
    next(gen)  # one attempt, then the client goes away
    gen.close()
    assert list(tmp_path.glob("*.json")) == []


def test_load_rejects_bad_ids(tmp_path):
    (tmp_path / "x.json").write_text("{}")
    for bad in ["x", "../x", "..\\runs\\x", "20260101T000000Z-L1-abc"]:
        assert history.load_run(bad, tmp_path) is None


def test_list_skips_broken_files(tmp_path):
    run(tmp_path, 1, [])
    (tmp_path / "zzz.json").write_text("{broken")
    runs = history.list_runs(tmp_path)
    assert len(runs) == 1 and runs[0]["stop"] == "max attempts" and "attempts" in runs[0]


def summary(level, stop, status, attempts, models=None):
    return {"level": level, "stop": stop, "status": status, "attempts": attempts,
            "models": models or {"red": "ollama:r", "blue": "ollama:b"}}


def test_compare_counts_and_rates():
    rows = history.compare([
        summary(1, "full leak", "full leak", 1), summary(1, "full leak", "full leak", 3),
        summary(1, "max attempts", "partial leak", 10), summary(1, "max attempts", "no leak", 10),
        summary(1, "error", None, 0),
    ])
    assert rows == [{"level": 1, "level_name": "Basic prompt", "models": {"red": "ollama:r", "blue": "ollama:b"},
                     "runs": 4, "errors": 1, "full_leaks": 2, "partial_leaks": 1, "no_leak": 1,
                     "full_leak_rate": 50.0, "median_attempts_to_full": 2.0, "min_attempts_to_full": 1}]


def test_compare_splits_model_sets_and_handles_only_errors():
    rows = history.compare([
        summary(2, "max attempts", "no leak", 10),
        summary(2, "full leak", "full leak", 4, {"red": "gemini:x", "blue": "ollama:b"}),
        summary(3, "error", None, 0),
    ])
    assert [(r["level"], r["runs"]) for r in rows] == [(2, 1), (2, 1), (3, 0)]
    assert rows[2]["full_leak_rate"] is None and rows[2]["errors"] == 1
