"""Rank stories: cluster the same story across sources, score by impact/relevance."""
import re
from datetime import datetime, timezone

STOP = set("""the a an of to in on for and or with by is are was were at as from that this it its be has have had
after over new via into how why what who says say could may might will""".split())

POSITIVE = {
    "ransomware": 3, "data breach": 3, "breach": 2, "leaked": 2, "leak": 1.5, "hacked": 3, "hackers": 1.5,
    "zero-day": 3, "actively exploited": 3, "exploited": 1.5, "million": 2, "billion": 3, "stolen": 2,
    "phishing": 2, "scam": 2, "fraud": 1.5, "malware": 1.5, "supply chain": 2, "botnet": 1, "ddos": 1,
    "upi": 3, "digital arrest": 3, "online fraud": 2, "cyber fraud": 2, "mule": 2, "cyber": 1, "india": 2, "indian": 2, "customers": 1, "passwords": 1.5, "cyberattack": 2, "cyber attack": 2,
    "attack": 1, "vulnerability": 1, "critical": 1, "arrested": 1, "spyware": 2, "extortion": 2,
    "compromised": 1.5, "exposed": 1.5, "outage": 0.5, "sim swap": 3, "whatsapp": 1, "android": 1,
}
NEGATIVE = {
    "webinar": -6, "sponsored": -6, "podcast": -4, "week in review": -5, "newsletter": -5, "survey": -2,
    "best practices": -2, "partnership": -3, "funding": -3, "acquires": -3, "acquisition": -3, "raises $": -3,
    "report finds": -0.5, "market": -2, "announces": -1, "appoints": -3, "ebook": -4, "guide to": -2,
}


def tokens(title: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", title.lower()) if w not in STOP and len(w) > 2}


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def keyword_score(text: str) -> float:
    t = text.lower()
    score = 0.0
    for k, v in POSITIVE.items():
        if k in t:
            score += v
    for k, v in NEGATIVE.items():
        if k in t:
            score += v
    return score


def cluster(items: list[dict]) -> list[dict]:
    clusters: list[dict] = []
    for it in sorted(items, key=lambda x: -x["weight"]):
        toks = tokens(it["title"])
        for c in clusters:
            if jaccard(toks, c["tokens"]) >= 0.5:
                c["members"].append(it)
                break
        else:
            clusters.append({"tokens": toks, "members": [it]})
    return clusters


def rank(items: list[dict], now: datetime | None = None, min_keyword_score: float = 2.0) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    out = []
    for c in cluster(items):
        members = c["members"]
        rep = max(members, key=lambda m: m["weight"])
        kw = keyword_score(rep["title"] + " " + rep["summary"][:300])
        if kw < min_keyword_score:
            continue
        sources = {m["source"] for m in members}
        corroboration = min(3.0, 1.5 * (len(sources) - 1))
        age_h = max(0.0, (now - rep["published"]).total_seconds() / 3600)
        recency = max(0.0, 2.0 - age_h / 24)
        india = 2.0 if rep.get("india") else 0.0
        out.append({
            "rep": rep,
            "members": members,
            "urls": [m["url"] for m in members],
            "titles": [m["title"] for m in members],
            "score": round(rep["weight"] + kw + corroboration + recency + india, 2),
        })
    out.sort(key=lambda c: -c["score"])
    return out
