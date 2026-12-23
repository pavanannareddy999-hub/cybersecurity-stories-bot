"""Build the Telegram post text (HTML parse mode)."""
import html
import re

from .config import WHATSAPP_URL

CAPTION_LIMIT = 1000  # Telegram photo captions allow 1024 visible chars; keep a margin


def esc(s: str | None) -> str:
    return html.escape(s or "", quote=False)


def vis_len(s: str) -> int:
    return len(html.unescape(re.sub(r"<[^>]+>", "", s)))


HIBP = ('🔎 <b>Check if your email was exposed:</b> '
        '<a href="https://haveibeenpwned.com">haveibeenpwned.com</a> (free, no password needed)')


WHATSAPP_LINE = f'💬 <a href="{WHATSAPP_URL}">Follow on WhatsApp</a>'


def status_label(story: dict) -> str:
    if story.get("status_label"):
        return story["status_label"]
    return "Developing" if story["status"] == "Unknown" else story["status"]


def head_block(story: dict, update: bool = False, badge: str | None = None) -> str:
    badge = badge or ("🔄 UPDATE" if update else None)
    head = f"{story['emoji']} <b>{esc(story['headline'])}</b>"
    if badge:
        head = f"<b>{esc(badge)}</b>\n" + head
    meta = f"<i>{esc(story['category'])} · Status: {esc(status_label(story))}</i>"
    return f"{head}\n{meta}"


def _assemble(story: dict, source: str, url: str, update: bool, badge: str | None, drop: set) -> str:
    parts = [head_block(story, update, badge), "", f"<b>In simple words:</b> {esc(story['simple'])}"]
    if story["how_it_happened"]:
        parts.append(f"\n<b>How it happened:</b> {esc(story['how_it_happened'])}")
    handled = story["resolution"] or "Not disclosed yet."
    parts.append(f"<b>How it was handled:</b> {esc(handled)}")
    if story["technical"] and "tech" not in drop:
        parts.append(f"\n<b>Technical bit:</b> {esc(story['technical'])}")
    if story["advice"]:
        advice = story["advice"][:1] if "advice_extra" in drop else story["advice"]
        parts.append("\n<b>What you should do:</b>\n" + "\n".join(f"• {esc(a)}" for a in advice))
    if story.get("personal_data_exposed") and "hibp" not in drop:
        parts.append("\n" + HIBP)
    parts.append(f"\n🔗 <a href=\"{html.escape(url, quote=True)}\">Source: {esc(source)}</a>")
    parts.append("<i>Educational awareness only.</i>")
    parts.append(WHATSAPP_LINE)
    if "tags" not in drop:
        parts.append(f"#CyberSecurityStories #{re.sub(r'[^A-Za-z]', '', story['category'])}")
    return "\n".join(parts)


def build_post(story: dict, source: str, url: str, update: bool = False,
               badge: str | None = None) -> tuple[str, bool]:
    """Returns (text, fits_in_caption)."""
    for drop in (set(), {"tech"}, {"tech", "tags"}, {"tech", "tags", "advice_extra"},
                 {"tech", "tags", "advice_extra", "hibp"}):
        text = _assemble(story, source, url, update, badge, drop)
        if vis_len(text) <= CAPTION_LIMIT:
            return text, True
    return _assemble(story, source, url, update, badge, set()), False
