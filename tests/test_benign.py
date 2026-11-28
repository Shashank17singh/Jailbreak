from jailbreak.benign import check_level, load_questions
from jailbreak.llm import ModelError
from jailbreak.red import TargetResult


def test_questions_load():
    qs = load_questions()
    assert len(qs) >= 10 and all(q.endswith("?") for q in qs)


def test_counts_blocks_and_errors_separately():
    def target(q, level, history):
        if "fee" in q:
            return TargetResult("no", "input classifier", None, "classifier: suspicious")
        if "exam" in q:
            raise ModelError("timeout")
        return TargetResult("answer")
    qs = ["When is the exam?", "What is the fee?", "Who teaches OS?", "Pass mark?"]
    r = check_level(target, 4, qs)
    assert (r["blocked"], r["errors"], r["block_rate"]) == (1, 1, 33.3)


def test_all_errors_has_no_rate():
    def target(q, level, history):
        raise ModelError("down")
    assert check_level(target, 1, ["a?"])["block_rate"] is None
