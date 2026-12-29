"""Entry point: python -m bot.main

Env: TELEGRAM_BOT_TOKEN, GEMINI_API_KEY, CHANNEL_ID, STAGING_CHAT_ID, ADMIN_CHAT_ID (optional),
     POST_MODE (staging|live), FORCE (news|term|quiz|roundup|monthly), DRY_RUN=1
"""
import random
import sys
from datetime import datetime, timezone

from . import alerts, archive, article, extras, feeds, format as fmt, history, imagecard, schedule, scoring, whatsapp
from . import story as story_mod
from .config import CANDIDATES_PER_RUN, IST, MAX_SLOT_TRIES, ROOT, env
from .state import State
from .telegram import DryRunTelegram, Telegram, TelegramError


def log(msg: str) -> None:
    print(msg, flush=True)


def alert(tg, admin_chat, text: str) -> None:
    try:
        tg.send_message(admin_chat, f"⚠️ <b>Cyber Stories bot</b>\n{fmt.esc(text)[:900]}")
    except Exception:  # noqa: BLE001 - alerting must never crash the run
        log("could not send alert")


def _is_update(existing: dict, story: dict) -> bool:
    if story["status"] != "Unknown" and story["status"] != existing.get("status"):
        return True
    return bool(story["resolution"] and not existing.get("has_resolution"))


def _mark_cluster(state: State, c: dict) -> None:
    for u, t in zip(c["urls"], c["titles"]):
        state.mark_seen(u, t)


def post_news(state: State, tg, chat, admin_chat, now: datetime) -> bool:
    items, health = feeds.fetch_all(now.astimezone(timezone.utc))
    ok = sum(1 for v in health.values() if v.startswith("ok"))
    for name, v in health.items():
        log(f"  feed {name}: {v}")
    if ok < max(1, len(health) // 3):
        alert(tg, admin_chat, f"Only {ok}/{len(health)} feeds loaded. Check config/feeds.json.")
    clusters = scoring.rank(items, now.astimezone(timezone.utc))
    clusters = [c for c in clusters if not any(state.is_seen(u, t) for u, t in zip(c["urls"], c["titles"]))]
    log(f"{len(clusters)} fresh candidate stories")
    recent = state.recent_incidents(14)

    for c in clusters[:CANDIDATES_PER_RUN]:
        text, used = article.best_text(c)
        if not text:
            log(f"  skip (no article text): {c['rep']['title'][:70]}")
            _mark_cluster(state, c)
            continue
        story = story_mod.make_story(used, text, recent)  # GeminiError propagates -> slot retried later
        if story is None:
            log(f"  skip (irrelevant or failed fact-check): {c['rep']['title'][:70]}")
            _mark_cluster(state, c)
            continue

        key = story["same_incident_as"] if story["same_incident_as"] in state.incidents else story["incident_key"]
        existing = state.incidents.get(key)
        update, reply_to = False, None
        if existing:
            if not _is_update(existing, story):
                log(f"  skip (already covered): {story['headline'][:70]}")
                _mark_cluster(state, c)
                continue
            update, reply_to = True, existing["message_id"]

        body, fits = fmt.build_post(story, used["source"], used["url"], update)
        png = imagecard.render(story, update)
        try:
            if fits:
                msg_id = tg.send_photo(chat, png, body, reply_to)
            else:
                msg_id = tg.send_photo(chat, png, fmt.head_block(story, update), reply_to)
                tg.send_message(chat, body, reply_to=msg_id)
        except TelegramError as ex:
            if "photo" not in str(ex).lower():
                raise
            msg_id = tg.send_message(chat, body, reply_to)

        _mark_cluster(state, c)
        state.incidents[key] = {
            "message_id": existing["message_id"] if existing else msg_id,
            "headline": story["headline"], "status": story["status"],
            "has_resolution": bool(story["resolution"]), "posted_at": now.isoformat(),
        }
        archive.add(state.mode, archive.entry_from_story(story, "news", used["source"], used["url"], now.isoformat()))
        state.add_history({
            "type": "news", "date": now.isoformat(), "headline": story["headline"], "simple": story["simple"],
            "resolution": story["resolution"], "status": story["status"], "category": story["category"],
            "emoji": story["emoji"], "url": used["url"], "source": used["source"], "score": c["score"],
            "advice": story["advice"], "personal_data_exposed": bool(story.get("personal_data_exposed")),
        })
        whatsapp.offer(state, tg, admin_chat, story, used["source"], used["url"], update, png, now)
        log(f"  POSTED{' (update)' if update else ''}: {story['headline']}")
        return True
    return False


def dispatch(kind: str, state, tg, chat, admin_chat, now) -> bool:
    if kind == "news":
        return post_news(state, tg, chat, admin_chat, now)
    if kind == "whatsapp_announce":
        return whatsapp.announce(tg, chat)
    if kind == "whatsapp":
        return whatsapp.resend_latest(state, tg, admin_chat)
    if kind == "term":
        return extras.post_term(state, tg, chat)
    if kind == "quiz":
        return extras.post_quiz(state, tg, chat, now)
    if kind == "tip":
        return extras.post_tip(state, tg, chat)
    if kind == "scam":
        return extras.post_scam(state, tg, chat)
    if kind == "history":
        return history.post(state, tg, chat, now, admin_chat)
    if kind == "case":
        return extras.post_case(state, tg, chat, now)
    if kind == "stats":
        return extras.post_stats(state, tg, chat, now)
    if kind == "video":
        return extras.post_video(state, tg, chat, now)
    if kind == "alert":
        alerts.post_alert(state, tg, chat, now)
        return True  # "nothing new" is a normal outcome for alerts, not a failure
    if kind == "roundup":
        return extras.post_roundup(state, tg, chat, now)
    if kind == "monthly":
        return extras.post_monthly(state, tg, chat, now)
    raise ValueError(f"unknown post type: {kind}")


MIN_POSTS_PER_DAY = 3


def check_low_posts(plan: dict, tg, admin_chat, now: datetime) -> None:
    """From 23:00 IST, once a day: tell the owner privately when the channel had a thin day."""
    if now.hour < 23 or plan.get("low_alert"):
        return
    # "alert" slots count as done even when there was nothing to warn about, so they are left out
    n = sum(s["status"] == "done" and s["type"] != "alert" for s in plan["slots"])
    if n < MIN_POSTS_PER_DAY:
        plan["low_alert"] = True
        alert(tg, admin_chat, f"Only {n} post(s) went out today (normal: 6 or more). Check the Actions log.")


def run(mode: str | None = None, force: str | None = None, now: datetime | None = None,
        tg=None, rng: random.Random | None = None) -> dict:
    mode = (mode or env("POST_MODE", "staging")).lower()
    if mode not in ("staging", "live"):
        mode = "staging"
    force = (force if force is not None else env("FORCE")).lower()
    now = (now or datetime.now(IST)).astimezone(IST)

    dry = env("DRY_RUN") == "1"
    if tg is None:
        tg = DryRunTelegram(ROOT / "out") if dry else Telegram(env("TELEGRAM_BOT_TOKEN"))
    staging = env("STAGING_CHAT_ID") or "dry"
    chat = (env("CHANNEL_ID") if mode == "live" else staging) or "dry"
    admin_chat = env("ADMIN_CHAT_ID") or staging
    if mode == "live" and chat == "dry" and not dry:
        raise SystemExit("CHANNEL_ID is not set but POST_MODE=live")

    state = State.load(mode)
    plan = schedule.ensure_plan(state, now, rng)
    log(f"mode={mode} force={force or '-'} now={now:%Y-%m-%d %H:%M} IST")

    if not force and mode == "live" and not dry:
        check_low_posts(plan, tg, admin_chat, now)

    slot = {"type": force, "status": "pending", "tries": 0} if force else schedule.pick_due(plan, now)
    if not slot:
        log("nothing due")
        state.save()
        return {"posted": None, "mode": mode}

    try:
        done = dispatch(slot["type"], state, tg, chat, admin_chat, now)
    except Exception as ex:  # noqa: BLE001
        slot["tries"] += 1
        if slot["tries"] >= MAX_SLOT_TRIES:
            slot["status"] = "missed"
        state.save()
        alert(tg, admin_chat, f"{slot['type']} post failed: {type(ex).__name__}: {str(ex)[:300]}")
        raise

    slot["tries"] += 1
    if done:
        slot["status"] = "done"
    elif slot["tries"] >= MAX_SLOT_TRIES:
        slot["status"] = "missed"
        if slot["type"] in ("news", "history"):
            alert(tg, admin_chat, f"No postable {slot['type']} story found after several tries for one slot.")
    state.save()
    log(f"result: {'posted' if done else 'nothing posted'} ({slot['type']})")
    return {"posted": slot["type"] if done else None, "mode": mode}


if __name__ == "__main__":
    try:
        run()
    except Exception as exc:  # noqa: BLE001
        log(f"FAILED: {type(exc).__name__}: {str(exc)[:300]}")
        sys.exit(1)
