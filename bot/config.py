import os
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
IST = ZoneInfo("Asia/Kolkata")

BRAND = "Cyber Security Stories"
HANDLE = "@cybersecuritystories"
WHATSAPP_URL = "https://whatsapp.com/channel/0029Vb9Zf0eJENy7RM9gWN1O"
PROMO_HANDLES = ["@aidrop_daily", "@wartechdaily"]

NEWS_POSTS_PER_DAY = int(os.getenv("NEWS_POSTS_PER_DAY", "5"))
DAY_START_HOUR = 8.0      # IST, first news slot window starts
DAY_END_HOUR = 22.5       # IST, last news slot window ends
HISTORY_HOUR = 21.0       # IST, the daily "Hack history" story
SLOT_GRACE_MIN = 120      # a slot older than this is marked missed (no burst posting)
MAX_SLOT_TRIES = 3
FEED_MAX_AGE_HOURS = 72
CANDIDATES_PER_RUN = 6



def env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()
