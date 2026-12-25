"""Daily plan: N random news slots spread across the day + fixed extras.
The workflow fires every ~30 min; each run posts at most ONE due slot."""
import random
from datetime import datetime, time, timedelta

from .config import IST, NEWS_POSTS_PER_DAY, DAY_START_HOUR, DAY_END_HOUR, SLOT_GRACE_MIN, HISTORY_HOUR


def _slot(at: datetime, kind: str) -> dict:
    return {"at": at.isoformat(), "type": kind, "status": "pending", "tries": 0}


def _history_slot(midnight: datetime) -> dict:
    return _slot(midnight + timedelta(hours=HISTORY_HOUR), "history")


def build_plan(now: datetime, rng: random.Random | None = None) -> dict:
    rng = rng or random.Random()
    day = now.astimezone(IST).date()
    midnight = datetime.combine(day, time(0, 0), tzinfo=IST)
    start = midnight + timedelta(hours=DAY_START_HOUR)
    total_min = (DAY_END_HOUR - DAY_START_HOUR) * 60
    n = NEWS_POSTS_PER_DAY
    seg = total_min / n

    slots = []
    for i in range(n):
        lo = i * seg + seg * 0.10
        hi = (i + 1) * seg - seg * 0.10
        slots.append(_slot(start + timedelta(minutes=rng.uniform(lo, hi)), "news"))

    slots.append(_slot(midnight + timedelta(hours=7, minutes=30), "tip"))          # daily tip
    for lo, hi in ((11.0, 13.5), (16.0, 19.0)):                                     # "update now" alert windows
        slots.append(_slot(midnight + timedelta(minutes=rng.uniform(lo * 60, hi * 60)), "alert"))

    slots.append(_history_slot(midnight))                                           # the story of the day

    wd = day.weekday()  # Mon=0
    if wd == 5:
        slots.append(_slot(midnight + timedelta(hours=11), "scam"))
    if wd == 2:
        slots.append(_slot(midnight + timedelta(hours=12, minutes=30), "term"))
    if wd == 4:
        slots.append(_slot(midnight + timedelta(hours=18, minutes=30), "quiz"))
    if wd == 6:
        slots.append(_slot(midnight + timedelta(hours=19), "video"))
        slots.append(_slot(midnight + timedelta(hours=20), "stats"))
        slots.append(_slot(midnight + timedelta(hours=20, minutes=30), "roundup"))
    if day.day == 1:
        slots.append(_slot(midnight + timedelta(hours=10, minutes=30), "monthly"))

    slots.sort(key=lambda s: s["at"])
    return {"date": day.isoformat(), "slots": slots}


def ensure_plan(state, now: datetime, rng: random.Random | None = None) -> dict:
    today = now.astimezone(IST).date().isoformat()
    if state.plan.get("date") != today:
        state.plan = build_plan(now, rng)
    else:  # today's plan was made before a change to the story of the day: add it, or move it to the new time
        slots = state.plan["slots"]
        want = _history_slot(datetime.combine(now.astimezone(IST).date(), time(0, 0), tzinfo=IST))
        story = next((s for s in slots if s["type"] == "history"), None)
        if story is None:
            slots.append(want)
        elif story["status"] == "pending":
            story["at"] = want["at"]
        slots.sort(key=lambda s: s["at"])
    return state.plan


def pick_due(plan: dict, now: datetime) -> dict | None:
    """Return the earliest pending slot that is due and still inside the grace window; the story of the day goes first.
    Older pending slots are marked missed so a late first run can't burst-post."""
    due = []
    for slot in plan["slots"]:
        if slot["status"] != "pending":
            continue
        at = datetime.fromisoformat(slot["at"])
        if at > now:
            continue
        if now - at > timedelta(minutes=SLOT_GRACE_MIN):
            slot["status"] = "missed"
            continue
        due.append(slot)
    return next((s for s in due if s["type"] == "history"), due[0] if due else None)
