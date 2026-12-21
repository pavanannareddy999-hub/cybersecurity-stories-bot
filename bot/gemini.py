"""Minimal Gemini REST client (no SDK). Returns parsed JSON."""
import json
import re
import time

import requests

from .config import GEMINI_MODEL, env


class GeminiError(RuntimeError):
    pass


def generate_json(prompt: str, temperature: float = 0.2, retries: int = 3) -> dict:
    key = env("GEMINI_API_KEY")
    if not key:
        raise GeminiError("GEMINI_API_KEY is not set")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature, "responseMimeType": "application/json"},
    }
    last = ""
    for attempt in range(retries):
        try:
            r = requests.post(url, headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                              json=body, timeout=90)
        except requests.RequestException as ex:
            last = type(ex).__name__
            time.sleep(2 * (attempt + 1))
            continue
        if r.status_code in (429, 500, 503):
            last = f"HTTP {r.status_code}"
            time.sleep(5 * (attempt + 1))
            continue
        if r.status_code != 200:
            raise GeminiError(f"HTTP {r.status_code}: {r.text[:200]}")
        try:
            text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
            return json.loads(text)
        except (KeyError, IndexError, ValueError) as ex:
            last = f"bad response ({type(ex).__name__})"
            time.sleep(2)
    raise GeminiError(f"Gemini failed after {retries} tries: {last}")
