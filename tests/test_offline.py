import random
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bot import article, feeds, format as fmt, gemini, imagecard, main, scoring, schedule, state as state_mod
from bot import story as story_mod
from bot.config import IST
from bot.telegram import DryRunTelegram

ARTICLE = ("Acme Corp confirmed on Monday that attackers stole customer records after an employee clicked a phishing "
           "link. The company said 120000 customers were affected. Acme reset all passwords and hired an outside "
           "forensics firm. The intrusion lasted about 3 days before detection. ") * 3


def good_story(**over):
    s = {
        "is_relevant": True, "incident_key": "acme-corp|breach", "same_incident_as": None,
        "headline": "Acme Corp breach exposes data of 120000 customers", "category": "Breach", "status": "Contained",
        "simple": "Attackers stole customer records from Acme Corp. About 120000 customers were affected.",
        "how_it_happened": "An employee clicked a phishing link, giving attackers access.",
        "resolution": "Acme reset all passwords and hired a forensics firm.",
        "technical": "The intrusion lasted about 3 days before detection.",
        "advice": ["Change your Acme password", "Turn on two-factor login", "Beware of phishing emails"],
        "chain_steps": ["Phishing email", "Employee clicks", "Attackers log in", "Records stolen"],
        "key_facts": ["120000 customers affected"],
    }
    s.update(over)
    return s


class ScheduleTests(unittest.TestCase):
    def test_plan_has_five_spread_news_slots(self):
        now = datetime(2026, 12, 21, 7, 0, tzinfo=IST)  # Monday
        plan = schedule.build_plan(now, random.Random(1))
        news = [s for s in plan["slots"] if s["type"] == "news"]
        self.assertEqual(len(news), 5)
        times = [datetime.fromisoformat(s["at"]) for s in news]
        self.assertTrue(all(8 <= t.hour + t.minute / 60 <= 22.5 for t in times))
        self.assertEqual(times, sorted(times))
        self.assertTrue(all((b - a) > timedelta(minutes=45) for a, b in zip(times, times[1:])))

    def test_extras_on_right_days(self):
        def types(d):
            return {s["type"] for s in schedule.build_plan(d, random.Random(1))["slots"]}
        self.assertIn("term", types(datetime(2026, 12, 23, 6, 0, tzinfo=IST)))      # Wed
        self.assertIn("quiz", types(datetime(2026, 12, 25, 6, 0, tzinfo=IST)))      # Fri
        self.assertIn("roundup", types(datetime(2026, 12, 20, 6, 0, tzinfo=IST)))   # Sun
        self.assertIn("monthly", types(datetime(2027, 1, 1, 6, 0, tzinfo=IST)))     # 1st

    def test_pick_due_and_grace(self):
        now = datetime(2026, 12, 21, 12, 0, tzinfo=IST)
        plan = schedule.build_plan(now, random.Random(2))
        # Late first run at 20:00 must not burst: old slots become missed, at most one returned
        late = datetime(2026, 12, 21, 20, 0, tzinfo=IST)
        due = schedule.pick_due(plan, late)
        missed = [s for s in plan["slots"] if s["status"] == "missed"]
        self.assertTrue(len(missed) >= 2)
        if due:
            self.assertLessEqual(late - datetime.fromisoformat(due["at"]), timedelta(minutes=120))
        before = datetime(2026, 12, 21, 7, 0, tzinfo=IST)
        plan2 = schedule.build_plan(before, random.Random(2))
        self.assertIsNone(schedule.pick_due(plan2, before))


class ScoringTests(unittest.TestCase):
    def _item(self, src, title, w, summary="", hours=3):
        return {"source": src, "weight": w, "title": title, "url": f"https://{src}.example/{abs(hash(title))}",
                "published": datetime.now(timezone.utc) - timedelta(hours=hours), "summary": summary, "body": ""}

    def test_cluster_and_rank(self):
        items = [
            self._item("a", "Acme Corp confirms ransomware attack, 2 million customers affected", 2.0),
            self._item("b", "Ransomware attack hits Acme Corp, millions of customers affected", 3.0),
            self._item("c", "Webinar: best practices for cloud security", 3.0),
            self._item("d", "Startup raises $20M funding round for security platform", 2.0),
            self._item("e", "New UPI scam in India tricks users with fake refund links", 1.5),
        ]
        ranked = scoring.rank(items)
        titles = [c["rep"]["title"] for c in ranked]
        self.assertEqual(len(ranked), 2)  # webinar + funding filtered out
        self.assertTrue(titles[0].lower().startswith(("ransomware", "acme")))
        self.assertEqual(len(ranked[0]["members"]), 2)  # clustered across sources


class StoryTests(unittest.TestCase):
    def test_sanitize_rejects_irrelevant(self):
        self.assertIsNone(story_mod.sanitize({"is_relevant": False, "headline": "x", "simple": "y"}))

    def test_chain_requires_how(self):
        s = story_mod.sanitize(good_story(how_it_happened=None))
        self.assertIsNone(s["chain_steps"])

    def test_number_guard(self):
        s = story_mod.sanitize(good_story())
        self.assertEqual(story_mod.ungrounded_numbers(s, ARTICLE), [])
        s2 = story_mod.sanitize(good_story(simple="Attackers stole data of 5000000 customers."))
        self.assertIn("5000000", story_mod.ungrounded_numbers(s2, ARTICLE))


class FormatTests(unittest.TestCase):
    def test_fits_and_escapes(self):
        s = story_mod.sanitize(good_story(headline="Acme <script> & Co breach"))
        text, fits = fmt.build_post(s, "BleepingComputer", "https://x.example/a?b=1&c=2")
        self.assertTrue(fits)
        self.assertIn("&lt;script&gt;", text)
        self.assertLessEqual(fmt.vis_len(text), 1000)
        self.assertIn("Educational awareness only", text)

    def test_long_story_falls_back(self):
        s = story_mod.sanitize(good_story())
        s["simple"] = "word " * 80  # forces overflow even after dropping optional parts
        s["how_it_happened"] = "word " * 40
        s["resolution"] = "word " * 40
        text, fits = fmt.build_post(s, "Src", "https://x.example/a")
        self.assertFalse(fits)


class ImageTests(unittest.TestCase):
    def test_renders(self):
        s1 = story_mod.sanitize(good_story())
        s2 = story_mod.sanitize(good_story(how_it_happened=None, headline="A very long headline " * 6))
        for s in (s1, s2):
            png = imagecard.render(s)
            self.assertTrue(png.startswith(b"\x89PNG"))
        Path(tempfile.gettempdir(), "card_chain.png").write_bytes(imagecard.render(s1))
        Path(tempfile.gettempdir(), "card_facts.png").write_bytes(imagecard.render(s2, update=True))


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "state").mkdir()
        self._orig = {
            "root": state_mod.ROOT, "fetch_all": feeds.fetch_all, "fetch_text": article.fetch_text,
            "gen": gemini.generate_json, "main_root": main.ROOT,
        }
        state_mod.ROOT = self.tmp
        main.ROOT = self.tmp
        self.calls = []
        self.story_override = {}

        def fake_feeds(now=None):
            return ([{
                "source": "BleepingComputer", "weight": 2.0,
                "title": "Acme Corp confirms data breach after phishing attack",
                "url": "https://bc.example/acme", "published": datetime.now(timezone.utc) - timedelta(hours=2),
                "summary": "Acme data breach stolen customers phishing", "body": ""}],
                {"BleepingComputer": "ok (1 fresh)"})

        def fake_gemini(prompt, temperature=0.2, retries=3):
            self.calls.append("verify" if "strict fact-checker" in prompt else "story")
            if "strict fact-checker" in prompt:
                return {"verdict": "pass", "unsupported_claims": []}
            if "FIX THESE PROBLEMS" in prompt:
                return good_story()
            return good_story(**self.story_override)

        feeds.fetch_all = fake_feeds
        article.fetch_text = lambda url: ARTICLE
        gemini.generate_json = fake_gemini

    def tearDown(self):
        state_mod.ROOT = self._orig["root"]
        main.ROOT = self._orig["main_root"]
        feeds.fetch_all = self._orig["fetch_all"]
        article.fetch_text = self._orig["fetch_text"]
        gemini.generate_json = self._orig["gen"]

    def _run(self, **kw):
        tg = DryRunTelegram(self.tmp / "out")
        res = main.run(mode="staging", tg=tg, **kw)
        return res, tg

    def test_forced_news_posts_once_and_dedupes(self):
        res, tg = self._run(force="news")
        self.assertEqual(res["posted"], "news")
        self.assertEqual(tg.sent[0]["kind"], "photo")
        self.assertEqual(self.calls, ["story", "verify"])
        res2, tg2 = self._run(force="news")  # same story again -> already seen -> nothing
        self.assertIsNone(res2["posted"])
        self.assertEqual(tg2.sent, [])

    def test_ungrounded_number_triggers_repair(self):
        self.story_override = {"simple": "Attackers stole data of 5000000 customers."}
        res, tg = self._run(force="news")
        self.assertEqual(res["posted"], "news")
        self.assertEqual(self.calls, ["story", "story", "verify"])  # repaired before ever reaching verify
        self.assertNotIn("5000000", tg.sent[0]["caption"])

    def test_failed_factcheck_skips_story(self):
        def always_fail(prompt, temperature=0.2, retries=3):
            if "strict fact-checker" in prompt:
                return {"verdict": "fail", "unsupported_claims": ["invented claim"]}
            return good_story()
        gemini.generate_json = always_fail
        res, tg = self._run(force="news")
        self.assertIsNone(res["posted"])
        self.assertEqual(tg.sent, [])

    def test_update_replies_to_original(self):
        self._run(force="news")
        # New article about same incident with a changed status
        def fake_feeds2(now=None):
            return ([{"source": "Krebs on Security", "weight": 2.5,
                      "title": "Acme says patch released and attackers locked out after breach",
                      "url": "https://krebs.example/acme2",
                      "published": datetime.now(timezone.utc) - timedelta(hours=1),
                      "summary": "Acme breach attackers customers stolen patched", "body": ""}],
                    {"Krebs on Security": "ok (1 fresh)"})
        feeds.fetch_all = fake_feeds2
        self.story_override = {"same_incident_as": "acme-corp|breach", "status": "Patched"}
        res, tg = self._run(force="news")
        self.assertEqual(res["posted"], "news")
        self.assertIsNotNone(tg.sent[0]["reply_to"])
        self.assertIn("UPDATE", tg.sent[0]["caption"])

    def test_term_roundup_quiz(self):
        for i in range(4):  # build up history
            st = state_mod.State.load("staging")
            st.add_history({"type": "news", "date": datetime.now(IST).isoformat(), "headline": f"Story {i}",
                            "simple": f"Something happened number {i}.", "resolution": None, "status": "Ongoing",
                            "category": "Breach", "emoji": "🔓", "url": f"https://x.example/{i}", "source": "S",
                            "score": 10 - i})
            st.save()

        def fake(prompt, temperature=0.2, retries=3):
            if "quiz question" in prompt:
                return {"question": "What happened in Story 1?", "options": ["A", "B", "C", "D"],
                        "correct_index": 1, "explanation": "Because."}
            return {"what_it_is": "A scam.", "everyday_example": "A fake call.", "stay_safe": ["Hang up", "Verify"]}
        gemini.generate_json = fake
        res, tg = self._run(force="term")
        self.assertEqual(res["posted"], "term")
        res, tg = self._run(force="quiz")
        self.assertEqual(res["posted"], "quiz")
        res, tg = self._run(force="roundup")
        self.assertEqual(res["posted"], "roundup")
        self.assertIn("@aidrop_daily", tg.sent[0]["text"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
