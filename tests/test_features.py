import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bot import alerts, archive, article, extras, gemini, imagecard, main, schedule, site, video
from bot import format as fmt, state as state_mod
from bot import story as story_mod
from bot.config import IST, ROOT
from bot.telegram import DryRunTelegram
from test_offline import ARTICLE, good_story


def kev(cve, vendor, product, added, ransomware="Unknown"):
    return {"cveID": cve, "vendorProject": vendor, "product": product, "vulnerabilityName": f"{product} Bug",
            "dateAdded": added, "shortDescription": "x", "requiredAction": "Apply updates per vendor instructions.",
            "knownRansomwareCampaignUse": ransomware}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.saved = {m: m.ROOT for m in (state_mod, archive, site, main)}
        for m in self.saved:
            m.ROOT = self.tmp
        (self.tmp / "state").mkdir()
        self.orig_gen = gemini.generate_json
        self.orig_fetch = article.fetch_text

    def tearDown(self):
        for m, r in self.saved.items():
            m.ROOT = r
        gemini.generate_json = self.orig_gen
        article.fetch_text = self.orig_fetch
        shutil.rmtree(ROOT / "out", ignore_errors=True)

    def run_bot(self, force, tg=None):
        tg = tg or DryRunTelegram(self.tmp / "out")
        res = main.run(mode="staging", force=force, tg=tg)
        return res, tg

    def add_history(self, n=4):
        st = state_mod.State.load("staging")
        for i in range(n):
            st.add_history({"type": "news", "date": datetime.now(IST).isoformat(), "headline": f"Story number {i}",
                            "simple": f"Something happened in case {i}.", "resolution": None, "status": "Ongoing",
                            "category": ["Breach", "Scam", "Malware", "Breach"][i % 4], "emoji": "🔓",
                            "url": f"https://x.example/{i}", "source": "S", "score": 10 - i})
        st.save()


class CisaGuidanceTests(unittest.TestCase):
    def test_long_guidance_is_left_out_not_cut(self):
        v = kev("CVE-2026-1", "Apple", "iOS", "2026-12-23")
        sel = {"vuln": v, "label": "iPhone (iOS)", "how": "Update."}
        self.assertIn("CISA guidance", alerts.build(sel)[0])
        v["requiredAction"] = "Apply mitigations in accordance with vendor instructions " * 5
        self.assertNotIn("CISA guidance", alerts.build(sel)[0])


class ScheduleTests(unittest.TestCase):
    def types(self, y, m, d):
        import random
        return [s["type"] for s in schedule.build_plan(datetime(y, m, d, 6, 0, tzinfo=IST), random.Random(3))["slots"]]

    def test_daily_items(self):
        t = self.types(2026, 12, 22)  # Tuesday
        self.assertEqual(t.count("news"), 5)
        self.assertEqual(t.count("tip"), 1)
        self.assertEqual(t.count("alert"), 2)
        self.assertEqual(t.count("history"), 1)
        self.assertNotIn("case", t)      # replaced by the daily story

    def test_weekend(self):
        self.assertIn("scam", self.types(2026, 12, 26))  # Saturday
        sun = self.types(2026, 12, 27)
        for k in ("video", "stats", "roundup"):
            self.assertIn(k, sun)


class AlertTests(Base):
    def test_select_prefers_consumer_products(self):
        today = datetime.now(timezone.utc).date().isoformat()
        vulns = [kev("CVE-1", "Obscure", "Thing", today), kev("CVE-2", "Adobe", "Acrobat Reader", today),
                 kev("CVE-3", "Google", "Chromium V8", today, "Known"), kev("CVE-4", "Google", "Chrome", "2020-01-01")]
        st = state_mod.State.load("staging")
        sel = alerts.select(vulns, st, datetime.now(IST))
        self.assertEqual(sel["vuln"]["cveID"], "CVE-3")
        text, story, url = alerts.build(sel)
        self.assertIn("ransomware", text)
        self.assertLessEqual(fmt.vis_len(text), 1000)
        self.assertTrue(imagecard.render(story, badge="UPDATE NOW").startswith(b"\x89PNG"))

    def test_post_once(self):
        today = datetime.now(timezone.utc).date().isoformat()
        alerts.fetch_kev = lambda: [kev("CVE-9", "Apple", "iOS", today)]
        res, tg = self.run_bot("alert")
        self.assertEqual(res["posted"], "alert")
        self.assertEqual(tg.sent[0]["kind"], "photo")
        self.assertIn("Update now: iPhone", tg.sent[0]["caption"])
        self.assertEqual(len(archive.load("staging")), 1)
        res, tg = self.run_bot("alert")
        self.assertEqual(tg.sent, [])  # same CVE is never posted twice


class FormatTests(unittest.TestCase):
    def test_hibp_line_only_when_personal_data(self):
        on = story_mod.sanitize(good_story(personal_data_exposed=True))
        off = story_mod.sanitize(good_story(personal_data_exposed=False))
        self.assertIn("haveibeenpwned.com", fmt.build_post(on, "S", "https://x.example")[0])
        self.assertNotIn("haveibeenpwned", fmt.build_post(off, "S", "https://x.example")[0])
        scam = story_mod.sanitize(good_story(category="Scam", personal_data_exposed=True))
        self.assertFalse(scam["personal_data_exposed"])  # only for breaches

    def test_badge(self):
        s = story_mod.sanitize(good_story())
        s["status_label"] = "Historical"
        text, _ = fmt.build_post(s, "Wikipedia", "https://x.example", badge="📁 CASE FILE")
        self.assertIn("CASE FILE", text)
        self.assertIn("Historical", text)


class ExtrasTests(Base):
    def test_tip_cycles_in_order(self):
        tips = json.loads((ROOT / "config" / "tips.json").read_text())
        _, tg1 = self.run_bot("tip")
        _, tg2 = self.run_bot("tip")
        self.assertIn(fmt.esc(tips[0]), tg1.sent[0]["text"])
        self.assertIn(fmt.esc(tips[1]), tg2.sent[0]["text"])

    def test_scam_has_helpline(self):
        gemini.generate_json = lambda p, temperature=0.2, retries=3: {
            "how_it_works": "Scammers pretend to be someone you trust.", "red_flags": ["a", "b", "c"], "do_this": ["x", "y"]}
        res, tg = self.run_bot("scam")
        self.assertEqual(res["posted"], "scam")
        self.assertIn("1930", tg.sent[0]["text"])
        self.assertIn("cybercrime.gov.in", tg.sent[0]["text"])

    def test_case_file_and_dead_link(self):
        calls = []

        def fake_fetch(url):
            calls.append(url)
            return "" if len(calls) == 1 else ARTICLE  # first case: dead link; second works

        article.fetch_text = fake_fetch

        def fake_gen(prompt, temperature=0.2, retries=3):
            if "strict fact-checker" in prompt:
                return {"verdict": "pass", "unsupported_claims": []}
            return good_story()
        gemini.generate_json = fake_gen
        res, tg = self.run_bot("case")
        self.assertEqual(res["posted"], "case")
        self.assertEqual(len(calls), 2)
        self.assertIn("CASE FILE", tg.sent[0]["caption"])
        self.assertIn("Historical", tg.sent[0]["caption"])
        self.assertEqual(archive.load("staging")[0]["type"], "case")

    def test_stats(self):
        self.add_history(4)
        res, tg = self.run_bot("stats")
        self.assertEqual(res["posted"], "stats")
        self.assertIn("4 stories", tg.sent[0]["caption"])

    def test_stats_needs_stories(self):
        res, tg = self.run_bot("stats")
        self.assertIsNone(res["posted"])


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not installed")
class VideoTests(Base):
    def test_video_builds_silent(self):
        items = [{"headline": f"Headline {i} about a breach", "simple": "Something happened. " * 6,
                  "category": "Breach", "status": "Ongoing"} for i in range(3)]
        out = Path(self.tmp / "v.mp4")
        path = video.build(items, out, tts=lambda text, p: False)
        self.assertTrue(path and path.exists())
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                    str(path)], capture_output=True, text=True).stdout)
        self.assertGreater(dur, 15)
        info = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                               "stream=width,height", "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout
        self.assertEqual(info.strip(), "1080,1920")

    def test_post_video(self):
        self.add_history(4)
        real = video._tts
        video._tts = lambda text, p: False
        orig = video.build
        video.build = lambda items, out, tts=lambda t, p: False: orig(items, out, tts=tts)
        try:
            res, tg = self.run_bot("video")
        finally:
            video._tts = real
            video.build = orig
        self.assertEqual(res["posted"], "video")
        self.assertEqual(tg.sent[0]["kind"], "video")


class SiteTests(Base):
    def test_site_build_and_escape(self):
        archive.add("live", {"type": "news", "date": datetime.now(IST).isoformat(), "headline": "</script><b>x</b>",
                             "simple": "s", "how": None, "resolution": None, "status": "Unknown", "category": "Breach",
                             "emoji": "🔓", "url": "javascript:alert(1)", "source": "S"})
        n = site.build("live")
        self.assertEqual(n, 1)
        html = (self.tmp / "docs" / "index.html").read_text(encoding="utf-8")
        data = html.split('<script id="data" type="application/json">')[1].split("</script>")[0]
        parsed = json.loads(data)
        self.assertEqual(parsed["items"][0]["headline"], "</script><b>x</b>")  # round-trips, did not break the page
        self.assertEqual(html.count("</script>"), 2)  # only the two real closing tags
        self.assertIn("safe(", html)  # javascript: links are neutralised client-side


class LowPostsTests(Base):
    def test_one_private_alert_on_a_thin_day(self):
        tg = DryRunTelegram(self.tmp / "out")
        plan = {"slots": [{"type": t, "status": st} for t, st in
                          (("tip", "done"), ("news", "done"), ("alert", "done"), ("news", "missed"))]}
        late = datetime(2026, 12, 29, 23, 0, tzinfo=IST)
        main.check_low_posts(plan, tg, "me", late.replace(hour=22))
        self.assertEqual(tg.sent, [])
        main.check_low_posts(plan, tg, "me", late)
        main.check_low_posts(plan, tg, "me", late)
        self.assertEqual(len(tg.sent), 1)
        self.assertIn("Only 2 post", str(tg.sent[0]))
        plan = {"slots": [{"type": "news", "status": "done"}] * 3}
        main.check_low_posts(plan, tg, "me", late)
        self.assertEqual(len(tg.sent), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
