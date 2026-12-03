# Viral Clip Engine

Turns long-form podcasts and videos you have rights to clip (bounty campaigns, licensed or your own) into high-retention 9:16 clips, and schedules them across TikTok, YouTube Shorts and Instagram Reels. Base44 is the control center: campaigns, approvals, view tracking, $200 bounty-cap alerts.

```
Base44 (discovers episodes) → GitHub Actions every 3h: download → Groq Whisper → Groq (free) or Claude picks moments
→ reframe 9:16 + captions + hook + zooms → GitHub Release → Base44 "pending approval" + Telegram
→ you tap Approve → next run schedules it on Upload-Post → views flow back → cap alerts
```

**Start free: [docs/FREE-START.md](docs/FREE-START.md)** (€0, about 30 minutes). Full setup: [docs/GO-LIVE.md](docs/GO-LIVE.md)
Install and architecture details: [docs/SETUP.md](docs/SETUP.md)

## Run locally
```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # add keys
python scripts/doctor.py
python -m vce.cli process "<video url or file>" --rights own --top 3
```
Renders land in `data/renders/`.

## Commands
| | |
|---|---|
| `python -m vce.cli process <url>` | ingest, score and render one source locally |
| `python -m vce.cli run` | the scheduled job: Base44 queue → render → upload → publish approved → stats |
| `python -m vce.cli publish [--live]` | show (or schedule) the posting plan for approved clips |
| `python -m vce.cli stats` | refresh view counts and push them to Base44 |
| `pytest tests` | offline tests: renders all three layouts with a synthetic video |

In Claude Code: `/doctor`, `/discover`, `/process-video`, `/publish-batch`, `/clip-report`.

## What the editor does
- **Reframing**: OpenCV YuNet face tracking. One speaker: the camera follows with a dead zone and cuts on speaker switches. Two speakers: stacked split screen. No face: blurred-background fit.
- **Captions**: word-by-word, current word highlighted, kept inside the TikTok/Reels safe zone. A 3-second hook box opens the clip.
- **Pacing**: silent gaps over 450ms are cut, unless that would push a TikTok clip under 61s. Zoom punch-ins every 4s and on emphasis words.
- **Finish**: progress bar, light grade (or your `.cube` LUT), -14 LUFS loudness, optional ducked music from `assets/music/`.

## Optional: fewer permission prompts
To let Claude Code run pipeline commands without asking each time, add this to `.claude/settings.local.json` yourself:
```json
{
  "permissions": {
    "allow": [
      "Bash(.venv/bin/python scripts/doctor.py)",
      "Bash(.venv/bin/python -m vce.cli process:*)",
      "Bash(.venv/bin/python -m vce.cli publish)",
      "Bash(ffprobe:*)"
    ],
    "deny": ["Read(./.env)"]
  }
}
```
`publish --live` stays behind a prompt on purpose.

Font: Montserrat (SIL Open Font License, `assets/fonts/Montserrat-OFL.txt`). Face model: OpenCV Zoo YuNet (MIT).
