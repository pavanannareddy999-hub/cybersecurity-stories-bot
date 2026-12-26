"""Non-news posts: term explainer, Friday quiz, weekly roundup, monthly roundup."""
import json
import random
import re
from collections import Counter
from pathlib import Path
from datetime import datetime, timedelta

from . import archive, article, gemini, imagecard, video
from . import story as story_mod
from .config import ROOT, IST, PROMO_HANDLES
from . import format as fmt
from .format import esc

TERM_PROMPT = """Explain the cybersecurity term "{term}" for students and everyday people.
Rules: simple words; do NOT mention any specific incident, company, date, country or statistic; be accurate.
Return JSON: {{
 "what_it_is": "<=250 chars, plain-English definition",
 "everyday_example": "<=250 chars, a relatable made-up everyday scenario or analogy (clearly generic)",
 "stay_safe": ["exactly 2 short practical tips, each <=100 chars"]
}}"""

QUIZ_PROMPT = """Write ONE multiple-choice quiz question for a cybersecurity Telegram channel, based ONLY on the
stories below (posted this week). The question must be answerable from the story text. Do not add outside facts or
numbers. Exactly 4 options, exactly one correct, plausible wrong options.
Return JSON: {{"question": "<=250 chars", "options": ["a","b","c","d"], "correct_index": 0, "explanation": "<=180 chars"}}

STORIES:
{stories}
"""


def _clip(v, n):
    return re.sub(r"\s+", " ", str(v or "")).strip()[:n]


def post_term(state, tg, chat) -> bool:
    terms = json.loads((ROOT / "config" / "terms.json").read_text(encoding="utf-8"))
    term = state.pick_unused("terms", terms)
    res = gemini.generate_json(TERM_PROMPT.format(term=term))
    what, example = _clip(res.get("what_it_is"), 260), _clip(res.get("everyday_example"), 260)
    tips = [_clip(t, 110) for t in (res.get("stay_safe") or []) if _clip(t, 110)][:2]
    if not what or not example or not tips:
        return False
    text = (f"📖 <b>Cyber term of the week: {esc(term)}</b>\n\n"
            f"<b>What it is:</b> {esc(what)}\n\n"
            f"<b>Everyday example:</b> {esc(example)}\n\n"
            "<b>Stay safe:</b>\n" + "\n".join(f"• {esc(t)}" for t in tips) +
            f"\n\n{fmt.WHATSAPP_LINE}\n#CyberSecurityStories #Explained")
    tg.send_message(chat, text)
    state.mark_used("terms", term)
    return True


def post_quiz(state, tg, chat, now: datetime) -> bool:
    items = [h for h in state.history_since(now - timedelta(days=7)) if h.get("type") == "news"]
    if len(items) < 3:
        print("quiz: fewer than 3 stories this week, skipping")
        return False
    stories = "\n".join(f"- {h['headline']}. {h['simple']} "
                        f"{'Handled: ' + h['resolution'] if h.get('resolution') else ''}" for h in items[-12:])
    res = gemini.generate_json(QUIZ_PROMPT.format(stories=stories))
    q = _clip(res.get("question"), 280)
    opts = [_clip(o, 95) for o in (res.get("options") or [])]
    ci = res.get("correct_index")
    why = _clip(res.get("explanation"), 190)
    if not q or len(opts) != 4 or len(set(opts)) != 4 or not all(opts) or ci not in (0, 1, 2, 3):
        return False
    source_blob = stories.replace(",", "")
    for tok in re.findall(r"\d[\d,]*\.?\d*", q + " " + " ".join(opts) + " " + why):
        t = tok.replace(",", "").rstrip(".")
        if len(t) >= 2 and t not in source_blob:
            print(f"quiz: number {t} not grounded, skipping")
            return False
    correct_text = opts[ci]
    random.shuffle(opts)
    tg.send_quiz(chat, f"🧠 {q}", opts, opts.index(correct_text), why)
    return True


def _item_line(h: dict) -> str:
    st = "Developing" if h.get("status") == "Unknown" else h.get("status", "")
    return f"{h.get('emoji', '🛡️')} <a href=\"{esc(h['url'])}\">{esc(h['headline'])}</a> — <i>{esc(st)}</i>"


def _promo() -> str:
    return "More from us: " + " · ".join(PROMO_HANDLES) + "\n" + fmt.WHATSAPP_LINE


def post_roundup(state, tg, chat, now: datetime) -> bool:
    items = [h for h in state.history_since(now - timedelta(days=7)) if h.get("type") == "news"]
    if not items:
        return False
    items = items[-20:]
    lines = "\n".join(f"• {_item_line(h)}" for h in items)
    text = (f"📰 <b>Week in review</b> — {len(items)} stories\n\n{lines}\n\n"
            f"<i>Educational awareness only.</i>\n{_promo()}\n#CyberSecurityStories #WeeklyRoundup")
    tg.send_message(chat, text)  # at most 20 short lines; link addresses do not count towards the limit
    return True


def post_monthly(state, tg, chat, now: datetime) -> bool:
    first_this = now.astimezone(IST).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    last_month_end = first_this
    last_month_start = (first_this - timedelta(days=1)).replace(day=1)
    items = [h for h in state.history if h.get("type") == "news" and
             last_month_start <= datetime.fromisoformat(h["date"]) < last_month_end]
    if not items:
        return False
    top = sorted(items, key=lambda h: -h.get("score", 0))[:10]
    lines = "\n".join(f"{i + 1}. {_item_line(h)}" for i, h in enumerate(top))
    text = (f"🏆 <b>Biggest cyber stories of {last_month_start.strftime('%B %Y')}</b>\n\n{lines}\n\n"
            f"<i>Ranked by impact and coverage. Educational awareness only.</i>\n{_promo()}\n"
            f"#CyberSecurityStories #MonthlyRoundup")
    tg.send_message(chat, text)  # at most 20 short lines; link addresses do not count towards the limit
    return True


# ------------------------------------------------------------------ daily tip
def post_tip(state, tg, chat) -> bool:
    tips = json.loads((ROOT / "config" / "tips.json").read_text(encoding="utf-8"))
    tip = state.pick_unused("tips", tips, ordered=True)
    tg.send_message(chat, f"💡 <b>Daily cyber tip</b>\n\n{esc(tip)}\n\n{fmt.WHATSAPP_LINE}\n#CyberSecurityStories #DailyTip")
    state.mark_used("tips", tip)
    return True


# ------------------------------------------------------------------ India scam desk
SCAM_PROMPT = """Write a "Scam of the week" explainer for everyday users in India about: "{scam}".
Rules: accurate, simple English, generic. Do NOT mention specific incidents, victims, amounts, statistics, dates,
or names of real banks, companies or people. Do not give instructions that would help someone run the scam.
Return JSON: {{
 "how_it_works": "<=260 chars, how the scam tricks people",
 "red_flags": ["exactly 3 warning signs, each <=90 chars"],
 "do_this": ["exactly 2 protective actions, each <=90 chars"]
}}"""

SCAM_FOOTER = ("<b>If you were cheated:</b> call <b>1930</b> (National Cyber Crime Helpline) immediately and report at "
               "cybercrime.gov.in. Ask your bank to block your cards and UPI at once.")


def post_scam(state, tg, chat) -> bool:
    scams = json.loads((ROOT / "config" / "scams.json").read_text(encoding="utf-8"))
    scam = state.pick_unused("scams", scams)
    res = gemini.generate_json(SCAM_PROMPT.format(scam=scam))
    how = _clip(res.get("how_it_works"), 270)
    flags = [_clip(x, 95) for x in (res.get("red_flags") or []) if _clip(x, 95)][:3]
    todo = [_clip(x, 95) for x in (res.get("do_this") or []) if _clip(x, 95)][:2]
    if not how or len(flags) < 3 or not todo:
        return False
    text = (f"🎣 <b>Scam of the week: {esc(scam)}</b>\n\n<b>How it works:</b> {esc(how)}\n\n"
            "<b>Red flags:</b>\n" + "\n".join(f"• {esc(f)}" for f in flags) +
            "\n\n<b>Do this:</b>\n" + "\n".join(f"• {esc(t)}" for t in todo) +
            f"\n\n{SCAM_FOOTER}\n\n<i>Educational awareness only.</i>\n{fmt.WHATSAPP_LINE}\n#CyberSecurityStories #ScamAlert #India")
    tg.send_message(chat, text)
    state.mark_used("scams", scam)
    return True


# ------------------------------------------------------------------ Classic Case Files
def post_case(state, tg, chat, now: datetime) -> bool:
    cases = json.loads((ROOT / "config" / "cases.json").read_text(encoding="utf-8"))
    for _ in range(3):  # a dead link or a failed fact-check just moves on to another case
        case = state.pick_unused("cases", cases)
        key = case["url"]
        state.mark_used("cases", case)   # never retry the same case, even if it fails
        text = article.fetch_text(case["url"])
        if len(text) < article.MIN_CHARS:
            print(f"case: no text for {case['title']}")
            continue
        item = {"title": case["title"], "source": "Wikipedia", "url": case["url"]}
        story = story_mod.make_story(item, text, [])
        if story is None:
            print(f"case: dropped {case['title']} (not relevant or failed fact-check)")
            continue
        story["status_label"] = "Historical"
        story["category_note"] = key
        body, fits = fmt.build_post(story, "Wikipedia", case["url"], badge="📁 CASE FILE")
        png = imagecard.render(story, badge="CASE FILE")
        if fits:
            tg.send_photo(chat, png, body)
        else:
            mid = tg.send_photo(chat, png, fmt.head_block(story, badge="📁 CASE FILE"))
            tg.send_message(chat, body, reply_to=mid)
        archive.add(state.mode, archive.entry_from_story(story, "case", "Wikipedia", case["url"], now.isoformat()))
        return True
    return False


# ------------------------------------------------------------------ weekly stats card
def post_stats(state, tg, chat, now: datetime) -> bool:
    items = [h for h in state.history_since(now - timedelta(days=7)) if h.get("type") == "news"]
    if len(items) < 3:
        print("stats: fewer than 3 stories this week, skipping")
        return False
    counts = Counter(h["category"] for h in items)
    top = [h["headline"] for h in sorted(items, key=lambda h: -h.get("score", 0))[:3]]
    png = imagecard.render_stats(dict(counts), len(items), top, "This week in cybersecurity")
    lines = " · ".join(f"{k}: {v}" for k, v in counts.most_common())
    tg.send_photo(chat, png, f"📊 <b>This week in numbers</b>\n{len(items)} stories covered. {esc(lines)}\n\n"
                  f"{fmt.WHATSAPP_LINE}\n#CyberSecurityStories #WeeklyStats")
    return True


# ------------------------------------------------------------------ weekly video
def post_video(state, tg, chat, now: datetime) -> bool:
    items = [h for h in state.history_since(now - timedelta(days=7)) if h.get("type") == "news"]
    if len(items) < 3:
        print("video: fewer than 3 stories this week, skipping")
        return False
    top = sorted(items, key=lambda h: -h.get("score", 0))[:3]
    out = Path(ROOT / "out" / "weekly.mp4")
    path = video.build(top, out)
    if path is None:
        print("video: could not build (ffmpeg missing?)")
        return False
    heads = "\n".join(f"• {esc(h['headline'])}" for h in top)
    tg.send_video(chat, path.read_bytes(), f"🎬 <b>This week in cybersecurity</b>\n\n{heads}\n\n"
                  f"<i>Educational awareness only.</i>\n{fmt.WHATSAPP_LINE}\n#CyberSecurityStories #WeeklyVideo")
    return True
