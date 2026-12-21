"""Permanent archive of everything posted (feeds the website). Never pruned."""
import json
from .config import ROOT


def path(mode: str):
    return ROOT / "archive" / f"{mode}.json"


def load(mode: str) -> list[dict]:
    p = path(mode)
    if not p.exists():
        return []
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []


def add(mode: str, entry: dict) -> None:
    items = load(mode)
    if any(i.get("url") == entry.get("url") and i.get("headline") == entry.get("headline") for i in items):
        return
    items.append(entry)
    p = path(mode)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(items, indent=1, ensure_ascii=False), encoding="utf-8")


def entry_from_story(story: dict, kind: str, source: str, url: str, date_iso: str) -> dict:
    return {
        "type": kind, "date": date_iso, "headline": story["headline"], "simple": story["simple"],
        "how": story.get("how_it_happened"), "resolution": story.get("resolution"), "status": story["status"],
        "status_label": story.get("status_label"), "category": story["category"], "emoji": story["emoji"],
        "url": url, "source": source,
    }
