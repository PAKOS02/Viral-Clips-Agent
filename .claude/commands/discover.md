---
description: Find new clip-able source videos for active campaigns or a niche, deduped against what we've already processed
argument-hint: "[campaign_id | niche] [--auto]"
---
Goal: produce a short, ranked queue of new source videos we are **allowed** to clip.

Target: $ARGUMENTS (empty = all active campaigns).

1. Load active campaigns: Base44 `Campaign` entity (status=active) via the Base44 MCP if available, else `config.yaml` → `sources.campaigns`.
2. For each campaign's `source_channels` (and `sources.channels` / `sources.rss_feeds` that carry a rights_basis), list uploads newer than `sources.max_source_age_days` with `yt-dlp --flat-playlist`.
3. Drop anything already in `data/vce.db` (sources table) or shorter than 8 minutes.
4. Rank by: views/hour since upload, duration (long podcasts = more candidates), campaign RPM and remaining budget.
5. Show a table: rank, title, channel, age, views, duration, campaign, rights_basis, URL.
6. Ask which to process, or with `--auto` queue the top 5 via `/process-video`.

Never add a source that has no rights_basis (campaign / license / own). If a channel isn't covered by a campaign brief, list it under "needs permission" instead.
