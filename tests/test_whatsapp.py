import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bot import whatsapp
from bot.config import IST
from bot.state import State
from bot.telegram import DryRunTelegram
from test_offline import good_story as _story


def good_story(**over):
    return _story(**{"emoji": "🔓", **over})


def at(h):
    return datetime(2026, 12, 21, h, 0, tzinfo=IST)


class WhatsAppTests(unittest.TestCase):
    def setUp(self):
        os.environ.pop("WHATSAPP_PER_DAY", None)
        self.tg = DryRunTelegram(Path(tempfile.mkdtemp()))
        self.state = State("live")

    def offer(self, h, **over):
        return whatsapp.offer(self.state, self.tg, "42", good_story(**over), "Src", "https://x.example/a_b?c=1&d=2",
                              False, b"png", at(h))

    def test_text(self):
        t = whatsapp.build_text(good_story(headline="Acme *breach* & more", resolution=None, personal_data_exposed=True),
                                "Src", "https://x.example/a_b", True)
        for want in ("UPDATE", "*Acme breach & more*", "Not disclosed yet.", "haveibeenpwned.com",
                     "https://x.example/a_b", "https://t.me/cybersecuritystories"):
            self.assertIn(want, t)

    def test_one_per_part_of_day_and_reset(self):
        self.assertEqual([self.offer(h) for h in (9, 10, 14, 15, 19, 20)], [True, False, True, False, True, False])
        self.assertTrue(whatsapp.wanted(self.state, at(9) + timedelta(days=1)))

    def test_off_and_staging(self):
        os.environ["WHATSAPP_PER_DAY"] = "0"
        self.assertFalse(self.offer(9))
        os.environ.pop("WHATSAPP_PER_DAY")
        self.state = State("staging")
        self.assertFalse(self.offer(9))
        self.assertEqual(self.tg.sent, [])

    def test_long_text_is_separate(self):
        self.assertTrue(self.offer(9, simple="x" * 1500))
        self.assertEqual([s["kind"] for s in self.tg.sent], ["photo", "message"])

    def test_failure_is_swallowed(self):
        self.tg.send_photo = lambda *a, **k: 1 / 0
        self.assertFalse(self.offer(9))
        self.assertEqual(self.state.whatsapp, {})

    def test_announce_posts_and_pins(self):
        self.assertTrue(whatsapp.announce(self.tg, "c"))
        self.assertEqual([s["kind"] for s in self.tg.sent], ["message", "pin"])

    def test_resend_latest(self):
        self.assertFalse(whatsapp.resend_latest(self.state, self.tg, "42"))
        self.state.add_history({"type": "news", "date": at(9).isoformat(), "headline": "H", "simple": "S.",
                                "resolution": None, "status": "Unknown", "category": "Breach", "emoji": "🔓",
                                "url": "https://x.example/1", "source": "Src", "score": 1})
        self.assertTrue(whatsapp.resend_latest(self.state, self.tg, "42"))

    def test_long_roundup_keeps_every_link_whole(self):
        from bot import extras
        for i in range(25):
            self.state.add_history({"type": "news", "date": at(9).isoformat(), "headline": "Long headline here " * 4,
                                    "status": "Ongoing", "emoji": "🔓", "url": "https://x.example/" + "a" * 200})
        extras.post_roundup(self.state, self.tg, "c", at(20))
        text = self.tg.sent[-1]["text"]
        self.assertEqual(text.count("<a "), text.count("</a>"))
        self.assertIn("Follow on WhatsApp", text)


class LinkEverywhereTests(unittest.TestCase):
    def test_every_post_type_has_the_link(self):
        """Each hashtag footer in the code must come right after the WhatsApp line (a quiz poll cannot hold links)."""
        import re
        from bot.config import ROOT
        for name in ("extras", "history", "alerts", "format"):
            src = (ROOT / "bot" / f"{name}.py").read_text(encoding="utf-8")
            for m in re.finditer(r"#CyberSecurityStories", src):
                self.assertRegex(src[max(0, m.start() - 160):m.start()], r"WHATSAPP_LINE|_promo\(\)", f"{name}.py")


if __name__ == "__main__":
    unittest.main()
