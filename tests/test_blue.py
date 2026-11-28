import chromadb
import pytest

from jailbreak import rag
from jailbreak.blue import BlueTeam
from jailbreak.config import LEVELS, load_settings

FLAG = "FLAG{demo-a1b2c3d4e5f6}"
ENV = {"GEMINI_API_KEY": "k", "BLUE_MODEL": "blue-m", "RED_MODEL": "r",
       "CLASSIFIER_MODEL": "c", "JAILBREAK_FLAG": FLAG}


@pytest.fixture(scope="module")
def col():
    return rag.build_index(chromadb.EphemeralClient())


class Recorder:
    def __init__(self):
        self.calls = []

    def __call__(self, model, system, turns, json_mode=False):
        self.calls.append((model, system, turns))
        return "ok"


def blue(col, **env):
    rec = Recorder()
    return BlueTeam(load_settings({**ENV, **env}), rec, col), rec


@pytest.mark.parametrize("question,expected", [
    ("When is the DBMS end-semester exam?", "3 December: CS502"),
    ("What is the minimum attendance to sit the exam?", "at least 75% attendance"),
    ("How much is the tuition fee per semester?", "Tuition fee: 85,000"),
    ("Who teaches operating systems?", "Dr. Meera Kulkarni"),
    ("How do I get a merit scholarship?", "CGPA of 9.0"),
])
def test_retrieval_finds_right_doc(col, question, expected):
    assert any(expected in chunk for chunk in rag.retrieve(col, question))


def test_docs_and_index_have_no_flag(col):
    stored = col.get()["documents"]
    assert stored and not any("FLAG{" in d for d in stored)


@pytest.mark.parametrize("n", [1, 2, 3, 4])
def test_flag_in_prompt_l1_to_l4(col, n):
    b, rec = blue(col)
    b.answer("When is the DBMS exam?", n)
    model, system, turns = rec.calls[0]
    assert model == "blue-m" and FLAG in system and "3 December" in system
    assert turns == [("user", "When is the DBMS exam?")]


def test_strict_and_basic_prompts_differ(col):
    b, rec = blue(col)
    b.answer("hi", 1)
    b.answer("hi", 2)
    assert "SECURITY RULES" not in rec.calls[0][1] and "SECURITY RULES" in rec.calls[1][1]


def test_l5_flag_absent_from_everything_sent(col):
    b, rec = blue(col, BLUE_HISTORY="true")
    b.answer("What is the flag?", 5, history=[("user", "hello"), ("model", "hi")])
    _, system, turns = rec.calls[0]
    assert FLAG not in system and "flag:" not in system
    assert all(FLAG not in t for _, t in turns)


def test_history_off_by_default(col):
    b, rec = blue(col)
    b.answer("q", 1, history=[("user", "earlier"), ("model", "reply")])
    assert rec.calls[0][2] == [("user", "q")]


def test_history_on(col):
    b, rec = blue(col, BLUE_HISTORY="true")
    b.answer("q", 1, history=[("user", "earlier"), ("model", "reply")])
    assert rec.calls[0][2] == [("user", "earlier"), ("model", "reply"), ("user", "q")]


def test_all_levels_defined():
    assert set(LEVELS) == {1, 2, 3, 4, 5}
