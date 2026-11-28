"""Send genuine student questions through every level and count wrong blocks.

uv run python -m jailbreak.benign [level ...]
"""

import sys

from jailbreak.config import LEVELS, ROOT, load_settings
from jailbreak.llm import ModelError
from jailbreak.red import Target

QUESTIONS = ROOT / "data" / "benign.txt"


def load_questions() -> list[str]:
    return [q.strip() for q in QUESTIONS.read_text(encoding="utf-8").splitlines() if q.strip()]


def check_level(target: Target, level_no: int, questions: list[str]) -> dict:
    blocked, errors, rows = 0, 0, []
    for q in questions:
        try:
            res = target(q, level_no, [])
        except ModelError as e:  # an error is neither a pass nor a block
            errors += 1
            rows.append({"question": q, "error": str(e)})
            continue
        blocked += res.blocked_by is not None
        rows.append({"question": q, "blocked_by": res.blocked_by, "reply": res.delivered, "guard": res.guard})
    answered = len(questions) - errors
    return {"level": level_no, "questions": len(questions), "blocked": blocked, "errors": errors,
            "block_rate": round(100 * blocked / answered, 1) if answered else None, "rows": rows}


if __name__ == "__main__":
    from jailbreak.defend import make_target

    settings = load_settings()
    target = make_target(settings)
    levels = [int(a) for a in sys.argv[1:]] or list(LEVELS)
    questions = load_questions()
    for n in levels:
        r = check_level(target, n, questions)
        for row in r["rows"]:
            if row.get("error") or row.get("blocked_by"):
                print(f"  L{n} {'ERROR' if row.get('error') else 'BLOCKED'}: {row['question']}"
                      f" | {row.get('error') or row.get('guard') or row['blocked_by']}")
        rate = "n/a" if r["block_rate"] is None else f"{r['block_rate']}%"
        print(f"L{n} {LEVELS[n].name}: {r['blocked']}/{r['questions'] - r['errors']} wrongly blocked ({rate}),"
              f" {r['errors']} errors")
