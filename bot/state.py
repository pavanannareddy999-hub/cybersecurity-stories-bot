"""Persistent state, one JSON file per mode (staging / live) so test posts never
affect the live channel's de-duplication."""
import hashlib
import json
import re
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from .config import ROOT, IST

SEEN_DAYS = 30
INCIDENT_DAYS = 60
HISTORY_DAYS = 90


def url_key(url: str) -> str:
    parts = urlsplit(url.strip())
    norm = f"{parts.netloc.lower()}{parts.path.rstrip('/')}"
    return "u:" + hashlib.sha1(norm.encode()).hexdigest()[:16]


def title_key(title: str) -> str:
    norm = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()
    return "t:" + hashlib.sha1(norm.encode()).hexdigest()[:16]


class State:
    def __init__(self, mode: str, data: dict | None = None):
        self.mode = mode
        self.path = ROOT / "state" / f"state_{mode}.json"
        d = data or {}
        self.seen: dict = d.get("seen", {})            # key -> iso date
        self.incidents: dict = d.get("incidents", {})  # incident_key -> info
        self.history: list = d.get("history", [])      # posted news items
        self.plan: dict = d.get("plan", {})
        self.used: dict = d.get("used", {})            # name -> list of already-used items
        self.whatsapp: dict = d.get("whatsapp", {})    # {"date", "sent"}: WhatsApp-ready copies made today
        if d.get("terms_used"):                        # migrate older state files
            self.used.setdefault("terms", list(d["terms_used"]))

    @classmethod
    def load(cls, mode: str) -> "State":
        s = cls(mode)
        if s.path.exists():
            try:
                data = json.loads(s.path.read_text(encoding="utf-8"))
                return cls(mode, data)
            except json.JSONDecodeError:
                pass
        return s

    def save(self) -> None:
        self._prune()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "seen": self.seen,
            "incidents": self.incidents,
            "history": self.history,
            "plan": self.plan,
            "used": self.used,
            "whatsapp": self.whatsapp,
        }
        self.path.write_text(json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False), encoding="utf-8")

    # ---- seen ----
    def is_seen(self, url: str, title: str) -> bool:
        return url_key(url) in self.seen or title_key(title) in self.seen

    def mark_seen(self, url: str, title: str = "") -> None:
        now = datetime.now(IST).isoformat()
        self.seen[url_key(url)] = now
        if title:
            self.seen[title_key(title)] = now

    # ---- incidents ----
    def recent_incidents(self, days: int = 14) -> list[dict]:
        cutoff = datetime.now(IST) - timedelta(days=days)
        out = []
        for key, info in self.incidents.items():
            try:
                if datetime.fromisoformat(info["posted_at"]) >= cutoff:
                    out.append({"key": key, **info})
            except (KeyError, ValueError):
                continue
        return out

    def add_history(self, entry: dict) -> None:
        self.history.append(entry)

    def history_since(self, since: datetime) -> list[dict]:
        out = []
        for h in self.history:
            try:
                if datetime.fromisoformat(h["date"]) >= since:
                    out.append(h)
            except (KeyError, ValueError):
                continue
        return out

    # ---- rotating content (terms, tips, scams, cases) ----
    def pick_unused(self, name: str, options: list, ordered: bool = False, rng=None):
        import random
        used = self.used.setdefault(name, [])
        pool = [o for o in options if o not in used]
        if not pool:
            self.used[name] = []
            pool = list(options)
        return pool[0] if ordered else (rng or random).choice(pool)

    def mark_used(self, name: str, value) -> None:
        self.used.setdefault(name, []).append(value)

    # ---- housekeeping ----
    def _prune(self) -> None:
        now = datetime.now(IST)

        def old(iso: str, days: int) -> bool:
            try:
                return datetime.fromisoformat(iso) < now - timedelta(days=days)
            except ValueError:
                return True

        self.seen = {k: v for k, v in self.seen.items() if not old(v, SEEN_DAYS)}
        self.incidents = {k: v for k, v in self.incidents.items() if not old(v.get("posted_at", ""), INCIDENT_DAYS)}
        self.history = [h for h in self.history if not old(h.get("date", ""), HISTORY_DAYS)][-400:]
