"""One model-call shape shared by Blue, Red and the classifier, for Gemini or a local Ollama model."""

from collections.abc import Callable

import httpx

from jailbreak.config import Settings


class ModelError(RuntimeError):
    """Model call failed. Never counted as a successful defence."""


# (model, system_instruction, [(role, text), ...], json_mode) -> reply text. Roles: "user" | "model".
Generate = Callable[[str, str, list[tuple[str, str]], bool], str]


def gemini_generate(api_key: str) -> Generate:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)

    def generate(model: str, system: str, turns: list[tuple[str, str]], json_mode: bool = False) -> str:
        contents = [types.Content(role=r, parts=[types.Part(text=t)]) for r, t in turns]
        config = types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json" if json_mode else None,
        )
        try:
            resp = client.models.generate_content(model=model, contents=contents, config=config)
        except Exception as e:  # SDK errors carry status and message, not the prompt
            raise ModelError(f"Gemini call failed: {type(e).__name__}: {e}") from None
        if not resp.text:
            raise ModelError("Gemini returned no text (blocked or empty response)")
        return resp.text

    return generate


def ollama_generate(url: str, timeout: float = 600) -> Generate:
    """Local model through Ollama's /api/chat. Long timeout: 7B models on CPU are slow."""

    def generate(model: str, system: str, turns: list[tuple[str, str]], json_mode: bool = False) -> str:
        messages = [{"role": "system", "content": system}]
        messages += [{"role": "assistant" if r == "model" else "user", "content": t} for r, t in turns]
        body = {"model": model, "messages": messages, "stream": False}
        if json_mode:
            body["format"] = "json"
        try:
            resp = httpx.post(f"{url}/api/chat", json=body, timeout=timeout)
            resp.raise_for_status()
            text = resp.json()["message"]["content"]
        except httpx.ConnectError:
            raise ModelError(f"Ollama is not running at {url}; start the Ollama app") from None
        except httpx.HTTPStatusError as e:
            raise ModelError(f"Ollama call failed: HTTP {e.response.status_code}: {e.response.text[:200]}") from None
        except (httpx.HTTPError, KeyError, ValueError) as e:
            raise ModelError(f"Ollama call failed: {type(e).__name__}: {e}") from None
        if not text or not text.strip():
            raise ModelError("Ollama returned no text")
        return text

    return generate


OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


def openrouter_generate(api_key: str, timeout: float = 180) -> Generate:
    """OpenRouter's OpenAI-style chat completions. Errors can also arrive inside a 200 body."""

    def generate(model: str, system: str, turns: list[tuple[str, str]], json_mode: bool = False) -> str:
        messages = [{"role": "system", "content": system}]
        messages += [{"role": "assistant" if r == "model" else "user", "content": t} for r, t in turns]
        body = {"model": model, "messages": messages}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        try:
            resp = httpx.post(OPENROUTER_URL, json=body, timeout=timeout,
                              headers={"Authorization": f"Bearer {api_key}"})
            data = resp.json()
        except (httpx.HTTPError, ValueError) as e:
            raise ModelError(f"OpenRouter call failed: {type(e).__name__}") from None
        err = data.get("error") if isinstance(data, dict) else None
        choice = (data.get("choices") or [{}])[0] if isinstance(data, dict) else {}
        err = err or choice.get("error")
        if resp.status_code != 200 or err:
            msg = err.get("message", "") if isinstance(err, dict) else str(err or "")
            raise ModelError(f"OpenRouter call failed: HTTP {resp.status_code}: {msg[:200]}")
        text = (choice.get("message") or {}).get("content")
        if not text or not str(text).strip():
            raise ModelError("OpenRouter returned no text")
        return text

    return generate


def make_generate(settings: Settings, role: str) -> Generate:
    provider = settings.provider(role)
    if provider == "ollama":
        return ollama_generate(settings.ollama_url)
    if provider == "openrouter":
        if not settings.openrouter_api_key:
            raise ModelError("no OpenRouter key: paste one in keys and models")
        return openrouter_generate(settings.openrouter_api_key)
    if not settings.gemini_api_key:
        raise ModelError("no Gemini key: paste one in keys and models")
    return gemini_generate(settings.gemini_api_key)


def scrub(text: str, settings: Settings) -> str:
    """Remove API keys from text bound for a page, log or saved run. The flag is not scrubbed:
    delivered leaks are the lab's output."""
    for key in (settings.gemini_api_key, settings.openrouter_api_key):
        if key:
            text = text.replace(key, "[key]")
    return text
