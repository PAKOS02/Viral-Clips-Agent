---
name: clip-standards
description: Editing, scoring and compliance rules for the Viral Clip Engine. Use when writing or changing virality_scorer.py, editor.py, publisher.py, caption styles, prompt text, or reviewing rendered clips.
---

# Clip standards

## What a good clip is
- **Hook in ≤ 3s**: a claim, a question, a conflict or a number. Never a greeting or "so, um".
- **Standalone**: understandable with zero context. No unresolved "he"/"that thing" in the first 10s.
- **Arc**: setup → tension → payoff. End on the payoff or a strong line, never mid-sentence.
- Durations: `tiktok_rewards` 61–75s (strictly > 60s), `shorts_reels` 30–58s.

## Visual rules
- 1080×1920, 30fps, H.264 high, yuv420p, AAC 192k, -14 LUFS integrated, true peak ≤ -1 dBTP.
- Captions: ≤ 3 words per line, current word highlighted, inside the safe zone (top 12%, bottom 22%, right 14% stay clear of UI).
- Hook overlay only in the first 3s, in the top safe area, never covering a face.
- Reframing: smooth the camera (EMA), never jitter. 2 speakers far apart = stacked split screen.
- Zoom punch-ins ≤ 12%, on emphasis words or every ~4s, never mid-word.

## Compliance (non-negotiable)
- Only process sources with `rights_basis` ∈ {campaign, license, own}. Code must refuse otherwise.
- Follow each campaign brief: required tags, mentions, disclosure (#ad / paid partnership if required), allowed platforms.
- Music: only licensed or royalty-free tracks from `assets/music/`.
- Each rendered file goes to exactly one account. Recycled clips need a new hook, caption and edit.
- Enhancements are editorial value (captions, hooks, pacing, B-roll), not tricks to dodge duplicate or Content ID detection.

## Code conventions
- Pure functions for planning (timestamps, crop plans, ASS text), side effects only in render/publish.
- Build every FFmpeg command as an argument list (no shell strings) and log it to `data/logs/`.
- LLM calls: `claude-opus-5-5`, structured outputs with a JSON schema, adaptive thinking. Validate every timestamp against the transcript before use.
