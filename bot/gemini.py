"""Minimal Gemini REST client (no SDK). Returns parsed JSON.

Model handling: GEMINI_MODEL (optional env/repo variable) is tried first, then the fallbacks below.
A model that returns 404 (retired / not available to this key) is skipped for the rest of the run, and a model
whose quota is exhausted (429 after retries) hands over to the next one."""
import json
import re
import time

import requests

from .config import env


class GeminiError(RuntimeError):
    pass


class _ModelUnavailable(Exception):
    def __init__(self, model: str, reason: str, permanent: bool):
        super().__init__(f"{model}: {reason}")
        self.model, self.reason, self.permanent = model, reason, permanent


FALLBACK_MODELS = ["gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
_dead: set[str] = set()
_announced: set[str] = set()


def models() -> list[str]:
    chain: list[str] = []
    for m in [env("GEMINI_MODEL")] + FALLBACK_MODELS:
        if m and m not in chain:
            chain.append(m)
    return chain


def _call(model: str, key: str, body: dict, retries: int) -> dict:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    last = ""
    for attempt in range(retries):
        try:
            r = requests.post(url, headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                              json=body, timeout=90)
        except requests.RequestException as ex:
            last = type(ex).__name__
            time.sleep(2 * (attempt + 1))
            continue
        if r.status_code == 404:
            raise _ModelUnavailable(model, "HTTP 404 (model not available to this key)", permanent=True)
        if r.status_code in (429, 500, 503):
            last = f"HTTP {r.status_code}"
            time.sleep(5 * (attempt + 1))
            continue
        if r.status_code != 200:
            raise GeminiError(f"{model}: HTTP {r.status_code}: {r.text[:200]}")
        try:
            text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
            return json.loads(text)
        except (KeyError, IndexError, ValueError) as ex:
            last = f"bad response ({type(ex).__name__})"
            time.sleep(2)
    raise _ModelUnavailable(model, f"failed after {retries} tries: {last}", permanent=False)


def generate_json(prompt: str, temperature: float = 0.2, retries: int = 3) -> dict:
    key = env("GEMINI_API_KEY")
    if not key:
        raise GeminiError("GEMINI_API_KEY is not set")
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature, "responseMimeType": "application/json"},
    }
    problems = []
    for model in models():
        if model in _dead:
            continue
        try:
            result = _call(model, key, body, retries)
        except _ModelUnavailable as ex:
            problems.append(str(ex))
            if ex.permanent:
                _dead.add(model)
            print(f"gemini: {ex}; trying next model", flush=True)
            continue
        if model not in _announced:
            _announced.add(model)
            print(f"gemini: using {model}", flush=True)
        return result
    raise GeminiError("No Gemini model worked. " + " | ".join(problems)[:400])
