"""'Update now' alerts from CISA's Known Exploited Vulnerabilities list.
Fully deterministic (no AI): CISA's own wording plus our hand-written update steps."""
from datetime import datetime, timedelta, timezone

import requests

from . import format as fmt, imagecard
from .feeds import UA

KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
MAX_AGE_DAYS = 7

# (vendor contains, product contains, label, how to update, priority)
RULES = [
    ("google", "chrom", "Google Chrome", "Open Chrome > ⋮ menu > Help > About Google Chrome. Let it update, then click Relaunch.", 10),
    ("google", "android", "Android phones", "Settings > System > Software update (or About phone). Install the latest security update.", 10),
    ("apple", "ios", "iPhone (iOS)", "Settings > General > Software Update. Install the latest version.", 10),
    ("apple", "ipados", "iPad (iPadOS)", "Settings > General > Software Update. Install the latest version.", 9),
    ("apple", "macos", "Mac (macOS)", "System Settings > General > Software Update. Install the latest version.", 9),
    ("apple", "safari", "Safari", "Update macOS or iOS via Software Update. Safari updates come with them.", 9),
    ("microsoft", "windows", "Microsoft Windows", "Settings > Windows Update > Check for updates. Install, then restart.", 9),
    ("microsoft", "edge", "Microsoft Edge", "Edge menu > Help and feedback > About Microsoft Edge. Let it update and restart.", 9),
    ("microsoft", "office", "Microsoft Office", "Open any Office app > Account > Update Options > Update Now.", 8),
    ("whatsapp", "", "WhatsApp", "Open the Play Store or App Store and update WhatsApp.", 9),
    ("mozilla", "firefox", "Mozilla Firefox", "Menu > Help > About Firefox. Let it update and restart.", 8),
    ("samsung", "", "Samsung phones", "Settings > Software update > Download and install.", 8),
    ("adobe", "acrobat", "Adobe Acrobat", "Open Acrobat > Help > Check for Updates.", 6),
    ("adobe", "reader", "Adobe Reader", "Open Reader > Help > Check for Updates.", 6),
    ("zoom", "", "Zoom", "Open Zoom > your profile picture > Check for Updates.", 6),
    ("rarlab", "winrar", "WinRAR", "Download the latest version from the official win-rar.com site and install it.", 6),
    ("tp-link", "", "TP-Link routers", "Check your router's admin page or the maker's website for a firmware update. If the model is no longer supported, consider replacing it.", 5),
    ("d-link", "", "D-Link routers", "Check your router's admin page or the maker's website for a firmware update. If the model is no longer supported, consider replacing it.", 5),
]


def fetch_kev() -> list[dict]:
    r = requests.get(KEV_URL, headers={"User-Agent": UA}, timeout=30)
    r.raise_for_status()
    return r.json().get("vulnerabilities", [])


def match(v: dict):
    vendor, product = v.get("vendorProject", "").lower(), v.get("product", "").lower()
    for rv, rp, label, how, prio in RULES:
        if rv in vendor and (not rp or rp in product):
            return label, how, prio
    return None


def nvd_url(cve: str) -> str:
    return f"https://nvd.nist.gov/vuln/detail/{cve}"


def select(vulns: list[dict], state, now: datetime) -> dict | None:
    cutoff = (now.astimezone(timezone.utc) - timedelta(days=MAX_AGE_DAYS)).date().isoformat()
    cands = []
    for v in vulns:
        m = match(v)
        cve = v.get("cveID", "")
        if not m or not cve or v.get("dateAdded", "") < cutoff:
            continue
        if state.is_seen(nvd_url(cve), f"kev {cve}"):
            continue
        cands.append((m[2], v.get("dateAdded", ""), v, m))
    if not cands:
        return None
    cands.sort(key=lambda c: (c[0], c[1]), reverse=True)
    _, _, v, m = cands[0]
    return {"vuln": v, "label": m[0], "how": m[1]}


def build(sel: dict) -> tuple[str, dict, str]:
    v, label = sel["vuln"], sel["label"]
    cve = v["cveID"]
    ransom = ("\n⚠️ <i>CISA notes it has been used in ransomware campaigns.</i>"
              if v.get("knownRansomwareCampaignUse") == "Known" else "")
    action = " ".join(str(v.get("requiredAction", "")).split())
    if len(action) > 170 or "URL in Notes" in action:   # long legal boilerplate for US agencies: no use to readers
        action = ""
    name = " ".join(str(v.get("vulnerabilityName", "")).split())[:120]
    text = (f"🚨 <b>Update now: {fmt.esc(label)}</b>\n<i>Vulnerability · Actively exploited</i>\n\n"
            f"<b>What's wrong:</b> {fmt.esc(name)} ({fmt.esc(cve)})\n"
            f"<b>Why it matters:</b> CISA, the US cyber agency, lists this flaw as exploited by attackers in real attacks."
            f"{ransom}\n\n<b>What to do:</b> {fmt.esc(sel['how'])}\n"
            + (f"\n<b>CISA guidance:</b> {fmt.esc(action)}\n" if action else "") +
            f"\n🔗 <a href=\"{nvd_url(cve)}\">Details: {fmt.esc(cve)}</a>\n<i>Educational awareness only.</i>\n{fmt.WHATSAPP_LINE}\n"
            "#CyberSecurityStories #UpdateNow")
    story = {"headline": f"Update {label} now", "category": "Vulnerability", "emoji": "🚨", "status": "Ongoing",
             "status_label": "Actively exploited", "simple": f"{name} ({cve}) is being exploited in real attacks.",
             "how_it_happened": None, "resolution": None, "chain_steps": None,
             "key_facts": [cve, "Exploited in real attacks", f"Added {v.get('dateAdded', '')}"]}
    return text, story, nvd_url(cve)


def post_alert(state, tg, chat, now: datetime) -> bool:
    from . import archive
    sel = select(fetch_kev(), state, now)
    if not sel:
        print("alerts: nothing new for everyday products")
        return False
    text, story, url = build(sel)
    if fmt.vis_len(text) > 1000 and "<b>CISA guidance:</b>" in text:  # long CISA text: drop the guidance line
        text = text.replace(text[text.index("<b>CISA guidance:</b>"):text.index("\n🔗")], "")
    png = imagecard.render(story, badge="UPDATE NOW")
    tg.send_photo(chat, png, text)
    cve = sel["vuln"]["cveID"]
    state.mark_seen(url, f"kev {cve}")
    entry = archive.entry_from_story(story, "alert", "CISA KEV", url, now.isoformat())
    archive.add(state.mode, entry)
    state.add_history({**entry, "score": 5, "type": "alert"})
    print(f"alerts: posted {cve} ({sel['label']})")
    return True
