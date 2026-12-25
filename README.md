# Cyber Security Stories bot

Posts plain-English cybersecurity stories (what happened, how it happened, how it was handled, what you should do)
to the Telegram channel **@cybersecuritystories**. One famous story from hacking history is told in detail every evening. About 5 news posts a day at random times, plus weekly extras.
Educational awareness only.

## How it works

1. `config/feeds.json` lists the whitelisted RSS feeds (CISA, vendor blogs, Krebs, BleepingComputer, The Hacker News...).
2. Stories are clustered across sources and ranked (impact, relevance to everyday people, recency, how many sources report it).
3. The article text is fetched and Gemini writes the story **using only that text**.
4. Three accuracy guards before anything is posted:
   - every number (2+ digits) in the post must literally appear in the article;
   - a second Gemini pass fact-checks each claim against the article;
   - one repair attempt, then the story is dropped.
5. Unknown facts show as "Not disclosed yet" and status "Developing". The bot never guesses.
6. If a later article about the same incident adds a new status or resolution, it posts a reply tagged UPDATE.
7. A generated image card (attack-chain steps or key facts) is attached to each post.

## Posting schedule (IST)

| When | What |
|------|------|
| Daily 07:30 | 💡 Daily cyber tip (from `config/tips.json`, in order, 40 tips) |
| Daily, 5 random slots 08:00-22:30 | 📰 News story (grounded and fact-checked) |
| Daily, 1 random slot 14:00-16:30 | 🛡️ **Security Upgrade**: a new protection, software or hardware change, standard or policy, shown as THE THREAT → THE FIX with availability (Available now / Rolling out / Planned / Announced). Sources are vendor and standards blogs in `config/feeds_upgrades.json` (Google, Chromium, Android, Microsoft, Mozilla, FIDO Alliance, Let's Encrypt, Signal, NIST...) |
| Daily, 2 random slots (11:00-13:30, 16:00-19:00) | 🚨 **Update now** alert from CISA's Known Exploited list, only for everyday products (Chrome, Android, iPhone, Windows, WhatsApp, Firefox, routers...). Posts nothing if there is nothing new |
| Daily 19:00 | 🕰 **Hack history**: one famous past hack, worm, exploit or warning told in detail (from `config/history.json`, in order, fact-checked against its Wikipedia article) |
| Wed 12:30 | 📖 Term explainer |
| Thu 12:30 | 🎯 How attackers reach you (20 attack routes in `config/vectors.json`, with protections that exist today) |
| Fri 18:30 | 🧠 Quiz built from that week's stories |
| Sat 11:00 | 🎣 India scam of the week (with the 1930 helpline and cybercrime.gov.in footer) |
| Sun 19:00 / 20:00 / 20:30 | 🎬 Weekly video / 📊 stats card / 📰 weekly roundup |
| 1st of month 10:30 | 🏆 Top 10 of last month |

- A run posts at most one item. A slot more than 2 hours late is skipped, so there is no burst posting after downtime.
- Change the news count with the env var `NEWS_POSTS_PER_DAY` (default 5).
- Security Upgrade posts never predict. "Planned" or "Announced" is used only when the source article itself describes a future change, and the fact-check rejects anything else. The threat line is filled only if the article explains it.
- Breach posts that expose user data also get a "Check if your email was exposed: haveibeenpwned.com" line.
- India: RBI, The420.in and MediaNama feeds are boosted in ranking. CERT-In has no RSS feed that I could verify, so add one to `config/feeds.json` if you find it.

## Archive website

Every posted story is saved to `archive/<mode>.json` and the workflow rebuilds a searchable site in `docs/`.
Enable it once: repo Settings > Pages > Source: **Deploy from a branch** > Branch `main`, folder `/docs`.
The site shows only **live** posts (staging tests are not published). Preview staging locally with `SITE_MODE=staging python -m bot.site`.

## Weekly video

Sunday's run builds a 1080x1920 video of the week's top 3 stories and posts it to the channel. Narration uses
`edge-tts` (voice `en-IN-NeerjaNeural`, change with env `TTS_VOICE`); if it cannot reach the service the video is
silent. The workflow also keeps the MP4 as a downloadable "weekly-video" artifact (Actions run page) so you can
upload it to Instagram Reels or YouTube Shorts yourself. Automatic publishing to those platforms is not included.

## One-time setup

### 1. Telegram
1. Create the public channel (@cybersecuritystories) and a private **staging** channel.
2. Create a bot with @BotFather and add it as an admin with "Post messages" in **both** channels.
3. Get the staging channel's numeric id (looks like `-100...`), e.g. forward a staging post to @userinfobot or @RawDataBot.

### 2. GitHub repo secrets
Repo > Settings > Secrets and variables > Actions

| Type | Name | Value |
|------|------|-------|
| Secret | `TELEGRAM_BOT_TOKEN` | token from BotFather |
| Secret | `GEMINI_API_KEY` | your Gemini key |
| Secret | `CHANNEL_ID` | `@cybersecuritystories` |
| Secret | `STAGING_CHAT_ID` | staging channel id (`-100...`) |
| Secret | `ADMIN_CHAT_ID` | optional: where failure alerts go (defaults to staging) |
| Variable | `POST_MODE` | `staging` for now, later `live` |
| Variable | `GEMINI_MODEL` | optional. Forces a model tried first. By default the bot tries `gemini-3.6-flash`, then `gemini-3.5-flash-lite`, then `gemini-3.1-flash-lite`, and skips any model that returns 404 or has no quota left |

Also: Settings > Actions > General > Workflow permissions > **Read and write permissions** (the bot commits its state file).

### 3. Test in staging first
Actions > **Post** > Run workflow:
- `force` = `news`, `mode` = `staging` and check the post and image in the staging channel.
- Then try `force` = `upgrade`, `vector`, `tip`, `alert`, `scam`, `case`, `term`. Quiz, roundup, stats and video need about 3 news posts first.
- Open the run log: it prints the health of every feed (`ok (N fresh)` or `FAILED`). Remove or fix feeds that fail in `config/feeds.json`.

### 4. Go live
Change the repo variable `POST_MODE` to `live`. Staging and live keep separate state files, so test posts never block live posts.

### 5. Trigger every 30 minutes with cron-job.org
GitHub's own schedule is unreliable, so (same as your other bots) use cron-job.org:

- URL: `https://api.github.com/repos/<YOUR_GITHUB_USER>/cybersecurity-stories-bot/actions/workflows/post.yml/dispatches`
- Method: `POST`
- Schedule: every 30 minutes
- Headers:
  - `Authorization: Bearer <fine-grained token>` (repo access to this repo only, permission **Actions: Read and write**)
  - `Accept: application/vnd.github+json`
  - `Content-Type: application/json`
- Body: `{"ref":"main"}`   (use `master` if that is your default branch)

A success returns HTTP 204.

## Local dry run (nothing is sent to Telegram)

```bash
pip install -r requirements.txt
export GEMINI_API_KEY=...
DRY_RUN=1 FORCE=news python -m bot.main     # writes the post and image card to ./out
python -m unittest discover -s tests         # offline tests, no keys needed
```

## Files

- `bot/main.py` run loop, `bot/story.py` generation and fact-check, `bot/schedule.py` daily plan
- `bot/feeds.py`, `bot/scoring.py`, `bot/article.py` sourcing and ranking
- `bot/format.py` post text, `bot/imagecard.py` image cards, `bot/extras.py` tip, scam, case file, term, quiz, stats, roundups
- `bot/upgrades.py` security upgrade posts, `bot/alerts.py` update-now alerts, `bot/video.py` weekly video, `bot/site.py` + `bot/archive.py` archive website
- `state/` de-duplication and history, `archive/` permanent story log, `docs/` website (all committed by the workflow)

## Known limits

- RSS feed URLs are best-effort. Check the feed health lines in the first run log.
- Some sites block GitHub's servers. Then the bot falls back to the feed's own text, and skips the story if that is too short.
- Update-now steps are written by hand per product (`bot/alerts.py` RULES). CISA does not say a patch exists for every entry, so the post says to install the vendor's latest update and quotes CISA's own guidance.
- Case files rely on Wikipedia pages. A dead link or failed fact-check just skips to another case.
- The fact-check is strong but not perfect. Keep staging on for a few days and read the posts before going live.

## WhatsApp channel (`bot/whatsapp.py`)
WhatsApp has no official API for posting to Channels, so the last step is manual. After a news story goes live, the bot also sends `ADMIN_CHAT_ID` the image card with WhatsApp-formatted text. Tap the text to copy it, share the image to your WhatsApp channel and paste the text as its caption.
- Up to 3 a day: one story each from the morning, afternoon and evening. Change it with the variable `WHATSAPP_PER_DAY` (`0` turns it off).
- No extra Gemini calls, nothing in staging mode, and a failed copy never affects the Telegram post.
- If `ADMIN_CHAT_ID` is not set, the copy goes to the staging chat, like the failure alerts.
- Test: run the workflow with `force` = `whatsapp`.
