# Viral Clip Engine: Phase 1 Setup Guide

This guide covers what to install, which keys to get, and how the pipeline talks to Base44. Do it once on the machine that will render (your laptop, or better, a VPS).

```
 Base44 Superagent (24/7)          Your VPS / laptop (this repo)                Postiz / Upload-Post
 ┌──────────────────────┐  webhook ┌──────────────────────────────────────┐ API ┌──────────────────┐
 │ discovers sources     │────────▶│ ingest → score → edit → render        │────▶│ TikTok / Shorts / │
 │ Campaign + bounty cap │◀────────│ base44_sync (Clip status, URLs, views)│◀────│ Reels schedule    │
 │ WhatsApp/Telegram ok? │ approve │ publisher (queue, 3.5h spacing)       │stats└──────────────────┘
 └──────────────────────┘────────▶└──────────────────────────────────────┘
```

---

## 1. Local dependencies

| Tool | Version | Why | Install (Ubuntu/Debian) | Install (macOS) | Install (Windows) |
|---|---|---|---|---|---|
| Python | **3.11** (3.12 also works) | mediapipe/ctranslate2 wheels are most reliable on 3.11 | `sudo apt install python3.11 python3.11-venv` | `brew install python@3.11` | python.org installer |
| FFmpeg | ≥ 6.0 **with libass + libx264** | cutting, cropping, burned-in ASS captions | `sudo apt install ffmpeg` | `brew install ffmpeg` | `winget install Gyan.FFmpeg` |
| yt-dlp | latest (update weekly) | download sources | `pip install -U yt-dlp` (in venv) | same | same |
| Deno or Node | any recent | yt-dlp needs a JS runtime for YouTube signature solving | `curl -fsSL https://deno.land/install.sh \| sh` | `brew install deno` | `winget install DenoLand.Deno` |
| faster-whisper | ≥ 1.1 | local word-level transcription | `pip install faster-whisper` | same | same |
| opencv | ≥ 4.9 | YuNet face detection for 9:16 reframing (model ships in `assets/models/`) | `pip install opencv-python-headless` | same | same |
| Fonts | Montserrat ExtraBold / Komika / The Bold Font | caption look | drop `.ttf` into `assets/fonts/` | same | same |

Then:

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python scripts/doctor.py      # checks everything below, prints a red/green table
```

### GPU or no GPU? This decides your transcription backend

| Hardware | Transcription | Speed on a 2h podcast |
|---|---|---|
| NVIDIA GPU (≥ 6 GB VRAM, CUDA 12 + cuDNN 9) | local `faster-whisper large-v3-turbo`, `float16` | about 3–6 min |
| Apple Silicon | local `faster-whisper small/medium`, `int8` (CPU), or Groq API | about 20–40 min locally |
| CPU-only VPS (4 vCPU) | **Groq Whisper API** (`whisper-large-v3-turbo`), local `small` int8 as fallback | about 1–2 min on Groq, 40–90 min locally |

FFmpeg rendering is CPU-bound with libx264. One 70s 1080×1920 clip takes about 30–60s on 4 vCPUs. With an NVIDIA GPU, `h264_nvenc` makes that about 5x faster.

**VPS recommendation:** Hetzner CCX23 (4 dedicated vCPU, 16 GB) or similar, Ubuntu 24.04, with transcription on Groq. You get no GPU bills and enough capacity for 30–60 rendered clips/day.

---

## 2. API keys and connectors checklist

Copy `.env.example` → `.env` and fill these in. ★ = required for an MVP.

### ★ LLM viral-moment extractor
- [ ] **Anthropic API** (`ANTHROPIC_API_KEY`): console.anthropic.com → API Keys. On your own machine you can also skip the key and run `ant auth login`.
  - Model: `claude-opus-5-5` ($4 in / $20 out per 1M tokens). A 2h transcript is about 30–40k tokens, roughly **$0.20–0.40 per source video** to score.
  - Use structured outputs (JSON schema). The scorer then gets exact `start_time`/`end_time` and never has to parse free text.
- [ ] *(Alternative)* OpenAI API: supported behind the same interface if you prefer it, but the default build is Claude.

### ★ Transcription (pick one)
- [ ] **Groq** (`GROQ_API_KEY`): console.groq.com. Runs Whisper large-v3-turbo with `timestamp_granularities=["word"]`. Very cheap and fast. Best choice for a CPU VPS.
- [ ] *or* local faster-whisper: no key, but you need a GPU for good throughput.
- [ ] *or* OpenAI Whisper API (`OPENAI_API_KEY`): `whisper-1` supports word timestamps (25 MB file limit, so audio must be chunked).

### ★ Auto-publishing (pick one)
| Option | Cost | TikTok | Shorts | Reels | Notes |
|---|---|---|---|---|---|
| **Postiz** (self-hosted, open source) | free + VPS | ✅ | ✅ | ✅ | You register **your own developer apps** on TikTok/Meta/Google and paste client IDs into Postiz. TikTok app audit takes days to weeks, and **unaudited TikTok apps can only post private videos.** Public API at `/public/v1`, key in Settings. |
| **Upload-Post** | paid, per profile | ✅ | ✅ | ✅ | Easiest: uses their audited apps, one API key, simple `upload_videos` endpoint. Best for getting live this week. |
| **Late** (getlate.dev) | paid | ✅ | ✅ | ✅ | Similar to Upload-Post, with good scheduling and analytics endpoints. |

Chosen: **Upload-Post**. Its free plan allows 10 uploads/month on YouTube and Instagram; TikTok requires Basic ($24/mo). Upload endpoint `POST https://api.upload-post.com/api/upload`, header `Authorization: Apikey <key>`.

Recommendation: **start on Upload-Post or Late** (live in an hour). Move to self-hosted Postiz once volume justifies it and your TikTok app has passed audit.

- [ ] `PUBLISHER=upload_post|late|postiz` plus the matching key/URL in `.env`
- [ ] Connect each TikTok / YouTube / Instagram account inside that tool's dashboard and note the profile/account IDs

### Optional: B-roll and hybrid clipping
- [ ] **Pexels API** (`PEXELS_API_KEY`): free, pexels.com/api. Fetches stock B-roll by keyword from the LLM's `broll_keywords`.
- [ ] **OpusClip / Reap**: only if you want a second-opinion clipper. Check each vendor's current API access (often gated behind business plans). Not needed: this repo does the clipping itself.

### ★ Base44 bridge
- [ ] `BASE44_APP_ID`: the "Viral Clip Engine" app (we create it in Phase 2; you have no clipping app yet)
- [ ] `BASE44_WEBHOOK_URL`: URL of a Base44 **backend function** (`clipIngest`) that receives the pipeline's events
- [ ] `BASE44_WEBHOOK_SECRET`: shared secret. The pipeline signs each payload with HMAC-SHA256 (`X-VCE-Signature` header) and the function rejects anything unsigned.
- [ ] `PIPELINE_INBOUND_TOKEN`: bearer token Base44 uses when **it** calls the pipeline (approve/reject, new source URL)
- [ ] Telegram bot token (BotFather) or WhatsApp (Twilio / Meta Cloud API) **configured inside Base44**, not here. Base44 owns all human alerts.

---

## 3. Base44 integration

**App:** "Viral Clip Engine", https://lurking-clip-flow-engine.base44.app (app id `6b11bd5e6a488b2bf1a50b8b`).

It's a **pull model**: the pipeline calls the app, and nothing on the pipeline side has to be reachable from the internet. Every call sends `Authorization: Bearer <PIPELINE_API_KEY>`, matching the app secret of the same name.

| Route | Used for |
|---|---|
| `GET /api/pipeline/queue` | queued episode jobs, approved clips, connected accounts, active campaigns, last 14 days of posts |
| `POST /api/pipeline/clips` | `rendered` (with `parent_clip_id` = the episode job, which creates a child Clip and sends the Telegram approval), `job_done`, `failed`, `posted` |
| `POST /api/pipeline/metrics` | views/likes. Base44 computes bounty earned, alerts at the campaign threshold, and marks `capped` at 100% |
| `POST /api/pipeline/heartbeat` | run health, shown on the Pipeline page |
| `GET /api/approve?token=…` | the one-tap Approve/Reject links in Telegram (signed, valid 7 days) |

**Entities:** `Campaign` (source feed, rights_basis, bounty cap and rate, alert %, required_tags, auto_approve), `Clip` (status flow `queued → processed` for episode jobs; `rendering → pending_approval → approved → posted → capped` for clips), `Account` (platform, handle, `pipeline_account_id` = Upload-Post profile), `PipelineEvent` (activity log). Source discovery is a Base44 workflow that runs hourly over each campaign's RSS/YouTube feed.

`base44/entities/*.json` in this repo is the original Phase 1 sketch. The live schemas are in the Base44 app.

## 4. Claude Code MCP servers and slash commands

**Already built into Claude Code (don't install MCPs for these):** file read/write/edit, bash, grep, and web fetch. The "filesystem" and "fetch" MCP servers duplicate these.

**Worth adding** (`.mcp.json` in this repo already declares the first one):

| MCP | Why | Install |
|---|---|---|
| **sqlite** | query `data/vce.db` (clips, scores, publish log): "which hooks got the most views?" | `uvx mcp-server-sqlite --db-path data/vce.db` (in `.mcp.json`) |
| **Base44** | create/inspect entities, query `Clip` stats, edit the dashboard | already connected via claude.ai connectors |
| **GitHub** | PRs and issues for the repo | `claude mcp add --transport http github https://api.githubcopilot.com/mcp/` |
| **Playwright** (optional) | screenshot your published posts, check Base44 UI | `claude mcp add playwright -- npx @playwright/mcp@latest` |

**Slash commands in `.claude/commands/`:**

| Command | Does |
|---|---|
| `/doctor` | run environment + key checks, fix what's missing |
| `/discover [niche\|campaign]` | pull new sources from campaign briefs/channels, dedupe against DB |
| `/process-video <url> [--campaign id]` | ingest → transcribe → score → render top N clips → sync to Base44 |
| `/publish-batch [--dry-run]` | schedule approved clips across accounts with spacing + jitter |
| `/clip-report` | performance digest: views, est. earnings vs bounty caps, which hooks win |

There is also a project skill, `.claude/skills/clip-standards/`, that encodes the editing and compliance rules. Claude loads it automatically whenever it touches scoring or editing code.

---

## 5. Platform rules the config is built around

- **TikTok Creator Rewards** pays only on **original** content **over 1 minute** (hence 61–75s), from an account with 10k+ followers and 100k+ views in 30 days. Reposting someone else's footage with light edits counts as "unoriginal" and won't be paid. It can also get the account restricted.
- **YouTube Partner Program "reused content"** policy: clips need meaningful commentary or editing to monetize.
- So the engine only processes sources with a **rights basis** recorded on the source: a clipping/bounty campaign (Whop Content Rewards, Clipping.com, a direct deal with the creator), a license, or your own content. Campaign briefs grant that permission, which is the whole business model. `ingest.py` refuses a URL that has no `rights_basis`.
- The "transforms" in `config.yaml` (hook overlay, animated captions, reframing, zoom cuts, progress bar, B-roll, grade) are there to **add editorial value**, and they're what campaigns and the algorithm reward. They aren't there to fool Content ID on footage you don't have rights to. That path gets accounts banned and campaign payouts clawed back.
