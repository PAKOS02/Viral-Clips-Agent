# Go live: free tier, step by step

What runs where:

| Piece | Where | Cost |
|---|---|---|
| Pipeline (download → transcribe → AI picks clips → render) | GitHub Actions, every 3 hours | **free** (public repo) |
| Rendered MP4s | GitHub Release `renders` in this repo | **free** |
| Dashboard, approvals, bounty alerts | Base44 app: https://lurking-clip-flow-engine.base44.app | your Base44 plan |
| Transcription | Groq Whisper API | **free tier** (about 8 hours of audio/day) |
| Choosing the clips | free Groq model, or Claude (`claude-opus-5-5`) once you add a key: about $0.20–0.40 per episode | **free** to start |
| Posting | Upload-Post | **free: 10 uploads/month, YouTube + Instagram only.** TikTok needs Basic ($24/mo). |

You don't keep anything open. GitHub runs the job on its servers, Base44 runs the dashboard, and you approve clips from your phone.

---

## 1. Keys (about 15 minutes)

| Key | Where to get it | Put it in |
|---|---|---|
| `GROQ_API_KEY` | console.groq.com → API Keys (free) | GitHub secret |
| `ANTHROPIC_API_KEY` *(optional, later)* | platform.claude.com → API keys, $5 credit. Better clip picking; used automatically when set. | GitHub secret |
| `UPLOAD_POST_API_KEY` | app.upload-post.com → API Keys (free plan) | GitHub secret |
| `PIPELINE_API_KEY` | **make one up**: a long random string, e.g. from a password manager | GitHub secret **and** Base44 secret (same value) |
| `TELEGRAM_BOT_TOKEN` | Telegram → @BotFather → `/newbot` | Base44 secret |
| `TELEGRAM_CHAT_ID` | message your bot once, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `chat.id` | Base44 secret |

## 2. GitHub (this repo)
Settings → Secrets and variables → Actions:
- **Secrets**: `GROQ_API_KEY`, `UPLOAD_POST_API_KEY`, `PIPELINE_API_KEY` (later, optionally, `ANTHROPIC_API_KEY`)
- **Variables**: `BASE44_APP_URL` = `https://lurking-clip-flow-engine.base44.app`
- Optional secret `YTDLP_COOKIES`: contents of a cookies.txt export, only if YouTube blocks downloads (see below)

Until these are set, the scheduled run just logs "not configured yet" and exits green.

## 3. Base44
Open the app editor → **Secrets** (the builder is already asking for them) and set `PIPELINE_API_KEY` (same value as GitHub), `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`.

Then in the app:
1. **Accounts**: add one record per social account. Set `platform`, `handle`, and **`pipeline_account_id` = your Upload-Post profile username** (the profile where that account is connected). `daily_post_limit` 3–5.
2. **Campaigns**: one per campaign or creator you're allowed to clip. Set `source_url` to their YouTube channel feed (`https://www.youtube.com/feeds/videos.xml?channel_id=UC...`) or podcast RSS, `rights_basis`, bounty cap and rate, `required_tags` from the brief, and `target_platforms`.
3. Discovery runs hourly and queues new episodes. To test right away, add a clip manually with status `queued` and a `source_url`.

## 4. Upload-Post
Create a profile and connect YouTube and Instagram. On the free plan TikTok is not available; connect it after upgrading.

## 5. First run
GitHub → Actions → **Clip engine** → *Run workflow* (max_jobs `1`, publish_live off for the first test).
About 10–20 minutes later, clips show up in Base44 as *pending approval* and Telegram pings you with Approve/Reject links. Approved clips get scheduled on the next run.

---

## Known limits on the free setup
- **YouTube downloads from GitHub's servers are often blocked** ("confirm you're not a bot"). Work-arounds, best first: use source files the campaign gives you (Drive/Dropbox links work); add `YTDLP_COOKIES`, preferably from a secondary Google account; or run the pipeline on your own computer (`python -m vce.cli process <url>`).
- **Podcast RSS episodes are audio-only.** The engine needs video, so use the show's YouTube channel feed instead.
- **The repo is public.** That's what makes Actions free, but rendered clips in the `renders` release are publicly downloadable until cleaned up (after 21 days). Secrets stay secret. Switching to a private repo gives 2,000 free minutes/month (about 60–100 episodes).
- GitHub pauses scheduled workflows after 60 days without repo activity. Any commit or a manual run re-enables them.
- Stats sync uses Upload-Post's post-analytics endpoint, whose response format isn't fully documented. Check the first runs' logs and the dashboard's view counts.

## When it works: scaling up
1. Upload-Post Basic ($24/mo) adds TikTok, which is what Creator Rewards needs (61–75s clips).
2. More episodes per run: raise `max_jobs`. Each episode takes about 10–15 minutes on GitHub's 4-core runners.
3. Heavier volume, or YouTube blocking: move the same code to a Hetzner VPS (about €5–15/mo) and run `python -m vce.cli run` from cron. Nothing else changes.
