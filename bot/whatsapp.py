"""WhatsApp-ready copies of the day's news posts, sent privately to the admin chat on Telegram.

WhatsApp has no official API for posting to Channels, so the last step (paste into the channel) stays manual.
No Gemini calls, no WhatsApp account access. A failure here never affects the Telegram channel."""
import os
import re
from datetime import datetime

from . import format as fmt, imagecard
from .config import HANDLE, WHATSAPP_URL

DAYPARTS = (13, 18)      # hours IST: before 13:00 / 13:00-18:00 / after 18:00, one story from each


def per_day() -> int:
    """Repo variable WHATSAPP_PER_DAY (default 3, 0 = off)."""
    try:
        return max(0, int(os.getenv("WHATSAPP_PER_DAY") or 3))
    except ValueError:
        return 3


def daypart(now: datetime) -> int:
    return sum(now.hour >= h for h in DAYPARTS)


def sent_today(state, now: datetime) -> list:
    return state.whatsapp.get("sent", []) if state.whatsapp.get("date") == now.date().isoformat() else []


def wanted(state, now: datetime) -> bool:
    sent = sent_today(state, now)
    return len(sent) < per_day() and (per_day() > 3 or daypart(now) not in sent)


def plain(s: str | None) -> str:
    """Drop characters WhatsApp would read as formatting."""
    return re.sub(r"\s+", " ", re.sub(r"[*~`]", "", s or "")).strip()


def build_text(story: dict, source: str, url: str, update: bool = False) -> str:
    lines = ["🔄 *UPDATE*"] if update else []
    lines += [f"{story['emoji']} *{plain(story['headline'])}*",
              f"_{plain(story['category'])} · Status: {plain(fmt.status_label(story))}_", "", plain(story["simple"]), "",
              f"*How it was handled:* {plain(story.get('resolution')) or 'Not disclosed yet.'}"]
    if story.get("advice"):
        lines += ["", "*What you should do:*"] + [f"• {plain(a)}" for a in story["advice"]]
    if story.get("personal_data_exposed"):
        lines += ["", "🔎 Check if your email was exposed: https://haveibeenpwned.com"]
    lines += ["", f"🔗 Source: {plain(source)}", url, "_Educational awareness only._", "",
              f"📢 More on Telegram: https://t.me/{HANDLE.lstrip('@')}"]
    return "\n".join(lines)


def send(tg, admin_chat, text: str, png: bytes) -> None:
    """Card + text in a code block, so one tap copies the whole text."""
    body = f"<pre>{fmt.esc(text)}</pre>"
    if len(text) <= fmt.CAPTION_LIMIT:
        tg.send_photo(admin_chat, png, body)
    else:
        tg.send_photo(admin_chat, png, "WhatsApp copy: image. The text follows.")
        tg.send_message(admin_chat, body)


def offer(state, tg, admin_chat, story: dict, source: str, url: str, update: bool, png: bytes, now: datetime) -> bool:
    """Called right after a news post went out. Uses a daily place only if the copy was delivered."""
    try:
        if state.mode != "live" or not wanted(state, now):
            return False
        send(tg, admin_chat, build_text(story, source, url, update), png)
        state.whatsapp = {"date": now.date().isoformat(), "sent": sent_today(state, now) + [daypart(now)]}
        print("  WhatsApp-ready copy sent to you")
        return True
    except Exception as ex:  # noqa: BLE001 - a bonus; the Telegram post is already out
        print(f"  WhatsApp copy skipped: {type(ex).__name__}")
        return False


def resend_latest(state, tg, admin_chat) -> bool:
    """FORCE=whatsapp: send the newest news story again, ignoring the daily limit. Posts nothing to the channel."""
    news = [h for h in state.history if h.get("type") == "news"]
    if not news:
        print("whatsapp: no news story in the history yet")
        return False
    h = max(news, key=lambda h: h["date"])
    story = {**h, "how_it_happened": None, "technical": None, "advice": h.get("advice") or [], "chain_steps": None, "key_facts": []}
    send(tg, admin_chat, build_text(story, h["source"], h["url"]), imagecard.render(story))
    return True


def announce(tg, chat) -> bool:
    """FORCE=whatsapp_announce: post the WhatsApp channel link once in the Telegram channel and pin it."""
    mid = tg.send_message(chat, "💬 <b>Cyber Security Stories is now on WhatsApp!</b>\nReal attacks and scams in simple "
                                "English, up to 3 a day. Share it with family who don't use Telegram.\n"
                                f"👉 {WHATSAPP_URL}")
    try:
        tg.pin(chat, mid)
        print(f"announcement posted and pinned: message {mid}")
    except Exception as ex:  # noqa: BLE001 - it is already posted; pinning can be done by hand
        print(f"announcement posted (message {mid}) but NOT pinned (give the bot 'Pin messages'): {ex}")
    return True
