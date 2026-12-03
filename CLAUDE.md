# Viral Clip Engine

Long-form podcasts/videos → 9:16 clips (61–75s TikTok Rewards, 30–58s Shorts/Reels) → scheduled publishing, with Base44 as the control plane (sources, bounty caps, approvals).

## Layout
- `config.yaml`: behaviour (durations, scoring weights, caption style, cadence). `.env`: secrets only.
- `vce/`: ingest → virality_scorer → editor → publisher, plus base44_sync (outbound webhooks), server (inbound from Base44), db (SQLite at `data/vce.db`), cli.
- `base44/entities/`: Campaign, Clip, Account schemas mirrored in the Base44 app.
- `data/`: raw downloads, transcripts, candidates, renders, logs (git-ignored).
- `docs/SETUP.md`: install, API keys, Base44 bridge, MCPs.

## Commands
- Env check: `.venv/bin/python scripts/doctor.py`
- Slash commands: `/doctor`, `/discover`, `/process-video`, `/publish-batch`, `/clip-report`

## Rules
- Follow `.claude/skills/clip-standards/SKILL.md` for anything touching scoring, editing or publishing.
- Never read or print `.env`. Never publish without an explicit confirmation or Base44 approval.
- Python 3.11, type hints, FFmpeg commands as argument lists.
