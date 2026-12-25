import copy
import json
import random
import re
import unittest
from datetime import datetime

from bot import archive, article, format as fmt, gemini, history, schedule, site, state as state_mod
from bot.config import IST, ROOT
from bot.telegram import DryRunTelegram
from test_features import Base

TEXT = ("The Example worm was released on 2 November 1988 by a student. It spread to about 6000 computers in 24 hours. "
        "Universities disconnected their machines. The student was convicted in 1990 and fined $10,050. ") * 12

RAW = {
    "is_relevant": True, "headline": "The student experiment that jammed the early internet", "category": "Malware", "when": "November 1988",
    "hook": "In 24 hours, one student's program reached about 6000 computers.",
    "background": "The early internet connected universities and research labs.",
    "timeline": ["On 2 November 1988, the worm was released.", "It spread to about 6000 computers.", "Universities disconnected their machines.",
                 "In 1990 the student was convicted."],
    "how_it_worked": "The worm copied itself from one computer to the next.", "damage": "About 6000 computers were hit.",
    "how_it_ended": "The student was convicted in 1990 and fined $10,050.", "who_did_it": "A student released it.",
    "why_it_matters": "It is remembered as an early worm.", "lessons": ["Install updates", "Use strong passwords", "Keep backups"],
    "chain_steps": ["Worm released", "Copies itself", "Computers slow down"], "key_facts": ["6000 computers"],
}


def gen(verdicts=None, raw=RAW):
    calls = []

    def fake(prompt, temperature=0.2, retries=3):
        calls.append(prompt)
        if "strict fact-checker" in prompt:
            claims = verdicts.pop(0) if verdicts else []
            return {"verdict": "fail" if claims else "pass", "unsupported_claims": claims}
        return copy.deepcopy(raw)
    fake.calls = calls
    return fake


class HistoryTests(Base):
    def setUp(self):
        super().setUp()
        article.fetch_text = lambda url, limit=0: TEXT

    def test_list_is_valid(self):
        cases = json.loads((ROOT / "config" / "history.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(cases), 140)
        self.assertEqual(len({c["url"] for c in cases}), len(cases))
        self.assertTrue(all(re.fullmatch(r"https://en\.wikipedia\.org/wiki/[^\s\"<>]+", c["url"]) for c in cases))

    def test_post_and_next_day_is_another_story(self):
        gemini.generate_json = gen()
        res, tg = self.run_bot("history")
        self.assertEqual(res["posted"], "history")
        self.assertEqual([m["kind"] for m in tg.sent], ["photo", "message"])
        self.assertIn("HACK HISTORY", tg.sent[0]["caption"])
        for _, label in history.SECTIONS:
            self.assertIn(label, tg.sent[1]["text"])
        self.assertEqual(tg.sent[1]["reply_to"], tg.sent[0]["id"])
        self.run_bot("history")
        told = state_mod.State.load("staging").used["history"]
        self.assertEqual(len(set(told)), 2)
        entry = archive.load("staging")[0]
        self.assertEqual(entry["type"], "history")
        site.build("staging")
        self.assertIn("Hack history", (self.tmp / "docs" / "index.html").read_text(encoding="utf-8"))

    def test_failed_fact_check_is_never_posted(self):
        gemini.generate_json = gen([["damage: wrong"]] * 9)
        res, tg = self.run_bot("history")
        self.assertIsNone(res["posted"])
        self.assertEqual(tg.sent, [])
        used = state_mod.State.load("staging").used
        self.assertEqual((len(used["history"]), len(used["history_failed"])), (0, 2))

    def test_repair_attempt_gets_the_problem(self):
        gemini.generate_json = g = gen([["damage: wrong number"]])
        res, _ = self.run_bot("history")
        self.assertEqual(res["posted"], "history")
        self.assertIn("damage: wrong number", g.calls[2])

    def test_invented_number_is_blocked(self):
        gemini.generate_json = gen(raw={**RAW, "damage": "It cost 98 million dollars."})
        res, tg = self.run_bot("history")
        self.assertIsNone(res["posted"])
        self.assertEqual(history.ungrounded_numbers(history.sanitize({**RAW, "damage": "It hit 60 sites."}), TEXT), ["60"])  # 60 is not 6000

    def test_quota_error_does_not_burn_the_story(self):
        def broken(*a, **k):
            raise gemini.GeminiError("quota")
        gemini.generate_json = broken
        with self.assertRaises(gemini.GeminiError):
            self.run_bot("history")
        used = state_mod.State.load("staging").used
        self.assertEqual((used.get("history"), used.get("history_failed")), ([], []))

    def test_longest_post_fits_telegram(self):
        long = "This sentence is here to fill the space completely. " * 30
        raw = {k: (long if isinstance(v, str) and k not in ("category", "when") else v) for k, v in RAW.items()}
        raw.update(timeline=[long] * 9, lessons=[long] * 5)
        s = history.sanitize(raw)
        text = history.body(s, "https://en.wikipedia.org/wiki/X")
        self.assertLessEqual(fmt.vis_len(text), 4000)
        self.assertLessEqual(fmt.vis_len(history.caption(s)), 1000)
        self.assertTrue(s["damage"].endswith("."))  # cut at a sentence, not in the middle

    def test_todays_older_plan_gets_the_story(self):
        now = datetime(2026, 12, 26, 9, 0, tzinfo=IST)
        st = state_mod.State("staging")
        st.plan = schedule.build_plan(now, random.Random(1))
        st.plan["slots"] = [s for s in st.plan["slots"] if s["type"] != "history"]
        before = len(st.plan["slots"])
        schedule.ensure_plan(st, now)
        schedule.ensure_plan(st, now)
        self.assertEqual(len(st.plan["slots"]), before + 1)
        self.assertEqual([s["at"][11:16] for s in st.plan["slots"] if s["type"] == "history"], ["19:00"])


    def test_new_time_moves_todays_story_but_not_a_posted_one(self):
        now = datetime(2026, 12, 26, 9, 0, tzinfo=IST)
        for status, expected in (("pending", "19:00"), ("done", "21:00")):
            st = state_mod.State("staging")
            st.plan = schedule.build_plan(now, random.Random(1))
            slot = next(s for s in st.plan["slots"] if s["type"] == "history")
            slot.update(at="2026-12-26T21:00:00+05:30", status=status)
            schedule.ensure_plan(st, now)
            self.assertEqual(slot["at"][11:16], expected)

    def test_story_goes_first_at_its_time(self):
        now = datetime(2026, 12, 27, 19, 1, tzinfo=IST)  # Sunday: the weekly video is also due at 19:00
        plan = schedule.build_plan(now, random.Random(1))
        first = schedule.pick_due(plan, now)
        self.assertEqual(first["type"], "history")
        first["status"] = "done"
        self.assertNotEqual(schedule.pick_due(plan, now)["type"], "history")

    def test_whatsapp_copy_only_when_live(self):
        gemini.generate_json = gen()
        for mode, copies in (("live", True), ("staging", False)):
            tg = DryRunTelegram(self.tmp / "out")
            self.assertTrue(history.post(state_mod.State(mode), tg, "chan", datetime.now(IST), "admin"))
            self.assertEqual(any("*HACK HISTORY*" in m.get("caption", "") + m.get("text", "") for m in tg.sent), copies)
        long = "This sentence is here to fill the space completely. " * 30
        s = history.sanitize({**RAW, **{k: long for k in ("hook", "background", "how_it_worked", "damage", "how_it_ended", "who_did_it", "why_it_matters")},
                              "timeline": [long] * 9, "lessons": [long] * 5})
        self.assertLessEqual(len(history.whatsapp_text(s, "https://en.wikipedia.org/wiki/X")), 4000)


if __name__ == "__main__":
    unittest.main()
