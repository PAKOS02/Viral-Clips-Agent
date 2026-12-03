---
description: Schedule approved clips across accounts with per-account caps, 3.5h spacing and jitter
argument-hint: "[--dry-run]"
---
Schedule: $ARGUMENTS

1. Run `.venv/bin/python -m vce.cli publish` to build the schedule from clips approved in Base44 (plan only).
2. Show the plan as a table: when (local time), account, platform, clip title, duration, campaign. Check:
   - each account stays within `publishing.per_account_daily`
   - ≥ `spacing_hours` between posts on the same account, all inside `posting_windows`
   - TikTok slots only get `tiktok_rewards` variants (>60s)
   - campaign-required hashtags/mentions/disclosures are in the caption
   - the same rendered file never goes to two accounts
3. If `--dry-run` is set, stop here. Otherwise **ask me to confirm** before calling the publisher API, because posting is public.
4. After confirming, run `.venv/bin/python -m vce.cli publish --live`. It schedules on Upload-Post and marks each clip posted in Base44 with its job id.
