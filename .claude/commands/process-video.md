---
description: Full pipeline for one source - download, transcribe, score with Claude, render top clips, sync to Base44
argument-hint: "<url> [--rights campaign|license|own] [--campaign <id>] [--variant tiktok_rewards|shorts_reels|both] [--top N]"
---
Process: $ARGUMENTS

Run `.venv/bin/python -m vce.cli process $ARGUMENTS` and report each stage as it finishes:

1. **Ingest**: confirm rights_basis/campaign; download; transcribe (backend from `.env`). Show duration and word count.
2. **Score**: list candidates as a table: score, start-end, duration, hook text, title. Flag any outside the variant's min/max seconds.
3. **Render**: top N above `clips.min_virality_score`. After each render, run `ffprobe` and verify: 1080x1920, 30fps, duration in range, audio present, loudness ≈ -14 LUFS.
4. **Hand-off**: this command renders locally only. Episodes queued in Base44 are processed by `python -m vce.cli run` (GitHub Actions), which uploads renders and sends approval alerts.

On failure, show the stage, the exact error, and the fix. Don't silently skip clips.
Finish with the paths in `data/renders/` and how many clips are now awaiting approval.
