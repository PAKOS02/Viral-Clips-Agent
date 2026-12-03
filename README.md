# Viral Clip Engine

Turns long-form podcasts and videos you have rights to clip (bounty campaigns, licensed or your own) into high-retention 9:16 clips and distributes them on a schedule. Base44 handles discovery, bounty-cap tracking and approval alerts.

```
ingest (yt-dlp + Whisper) → score (Claude) → edit (reframe, captions, hooks) → approve (Base44) → publish (Upload-Post/Late/Postiz) → stats → Base44
```

## Quick start
```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # fill in keys (see docs/SETUP.md §2)
python scripts/doctor.py
```

Then in Claude Code: `/doctor` → `/discover` → `/process-video <url> --campaign <id>` → `/publish-batch --dry-run`.

## Status
- [x] Phase 1: setup guide, env doctor, config, directory layout, Base44 entity schemas, Claude Code commands and skill
- [ ] Phase 2: implement `vce/` modules, Base44 app + `clipIngest` function, inbound server

## Optional: fewer permission prompts
To let Claude Code run pipeline commands without asking each time, add this to `.claude/settings.local.json` yourself:
```json
{
  "permissions": {
    "allow": [
      "Bash(.venv/bin/python scripts/doctor.py)",
      "Bash(.venv/bin/python -m vce.cli:*)",
      "Bash(ffprobe:*)"
    ],
    "deny": ["Read(./.env)"]
  }
}
```
Publishing stays behind a confirmation either way.
