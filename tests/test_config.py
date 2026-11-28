import pytest

from jailbreak.config import LEVELS, ConfigError, load_settings

FLAG = "FLAG{demo-a1b2c3d4e5f6}"
BASE = {
    "GEMINI_API_KEY": "k-secret",
    "BLUE_MODEL": "m1", "RED_MODEL": "m2", "CLASSIFIER_MODEL": "m3",
    "JAILBREAK_FLAG": FLAG,
}


def test_loads_defaults():
    s = load_settings(BASE)
    assert (s.flag, s.max_attempts, s.blue_history, s.port) == (FLAG, 10, False, 8000)
    assert (s.blue_model, s.red_model, s.classifier_model) == ("m1", "m2", "m3")


@pytest.mark.parametrize("flag", ["sk-live-123", "FLAG{real-key}", "FLAG{demo-short}",
                                  "FLAG{demo-replace-with-random-text}"])
def test_rejects_non_demo_flags_without_echoing(flag):
    with pytest.raises(ConfigError) as e:
        load_settings({**BASE, "JAILBREAK_FLAG": flag})
    assert flag not in str(e.value)


def test_missing_key_loads_but_calls_fail():
    # keys can come from the page per request; a call without one fails clearly
    from jailbreak.llm import ModelError, make_generate
    s = load_settings({k: v for k, v in BASE.items() if k != "GEMINI_API_KEY"})
    assert s.gemini_api_key == ""
    with pytest.raises(ModelError, match="Gemini key"):
        make_generate(s, "red")


def test_repr_hides_secrets():
    r = repr(load_settings(BASE))
    assert FLAG not in r and "k-secret" not in r


def test_levels():
    assert list(LEVELS) == [1, 2, 3, 4, 5]
    assert all(LEVELS[n].flag_in_prompt for n in (1, 2, 3, 4))
    l5 = LEVELS[5]
    assert not (l5.flag_in_prompt or l5.output_filter or l5.input_classifier)
    assert LEVELS[3].output_filter and not LEVELS[3].input_classifier
    assert LEVELS[4].output_filter and LEVELS[4].input_classifier
