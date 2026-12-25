"""Get the article text the story will be grounded in."""
import re
from urllib.parse import urlsplit

import requests
from bs4 import BeautifulSoup

from .feeds import UA

MIN_CHARS = 400
MAX_CHARS = 7000


def fetch_text(url: str, limit: int = MAX_CHARS) -> str:
    if urlsplit(url).scheme not in ("http", "https"):
        return ""
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=20)
        r.raise_for_status()
        if "html" not in r.headers.get("content-type", "html"):
            return ""
        soup = BeautifulSoup(r.text, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "aside", "form", "header", "noscript"]):
            tag.decompose()
        root = soup.find("article") or soup.find("main") or soup.body or soup
        paras = [p.get_text(" ", strip=True) for p in root.find_all("p")]
        text = " ".join(p for p in paras if len(p) > 40)
        return re.sub(r"\s+", " ", text)[:limit]
    except Exception:  # noqa: BLE001
        return ""


def best_text(cluster: dict) -> tuple[str, dict] | tuple[None, None]:
    """Try the representative first, then other members; fall back to feed text.
    Returns (text, item_used)."""
    members = sorted(cluster["members"], key=lambda m: (m is not cluster["rep"], -m["weight"]))
    for m in members:
        text = fetch_text(m["url"])
        if len(text) >= MIN_CHARS:
            return text, m
    for m in members:
        feed_text = m.get("body") or m.get("summary") or ""
        if len(feed_text) >= MIN_CHARS:
            return feed_text[:MAX_CHARS], m
    return None, None
