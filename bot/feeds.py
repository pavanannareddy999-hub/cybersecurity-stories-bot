"""Fetch whitelisted RSS/Atom feeds. A failing feed never stops the run."""
import html
import json
import re
from datetime import datetime, timedelta, timezone

import feedparser
import requests

from .config import ROOT, FEED_MAX_AGE_HOURS

UA = "Mozilla/5.0 (compatible; CyberStoriesBot/1.0; +https://t.me/cybersecuritystories)"
_TAG = re.compile(r"<[^>]+>")


def clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAG.sub(" ", text or ""))).strip()


def load_feed_config() -> list[dict]:
    return json.loads((ROOT / "config" / "feeds.json").read_text(encoding="utf-8"))


def fetch_all(now: datetime | None = None) -> tuple[list[dict], dict]:
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=FEED_MAX_AGE_HOURS)
    items: list[dict] = []
    health: dict = {}
    for feed in load_feed_config():
        try:
            r = requests.get(feed["url"], headers={"User-Agent": UA}, timeout=20)
            r.raise_for_status()
            parsed = feedparser.parse(r.content)
            n = 0
            for e in parsed.entries[:40]:
                t = e.get("published_parsed") or e.get("updated_parsed")
                if not t:
                    continue
                dt = datetime(*t[:6], tzinfo=timezone.utc)
                link, title = e.get("link"), clean(e.get("title"))
                if dt < cutoff or not link or not title:
                    continue
                body = clean(e["content"][0].get("value", "")) if e.get("content") else ""
                items.append({
                    "source": feed["name"],
                    "weight": float(feed.get("weight", 1.0)),
                    "india": bool(feed.get("india", False)),
                    "title": title,
                    "url": link,
                    "published": dt,
                    "summary": clean(e.get("summary", "")),
                    "body": body,
                })
                n += 1
            health[feed["name"]] = f"ok ({n} fresh)"
        except Exception as ex:  # noqa: BLE001 - one bad feed must not stop the run
            health[feed["name"]] = f"FAILED: {type(ex).__name__}"
    return items, health
