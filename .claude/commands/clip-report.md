---
description: Performance digest - views, estimated earnings vs bounty caps, winning hooks
argument-hint: "[--days N]"
---
Build a performance report for $ARGUMENTS (default last 7 days):

1. Refresh stats: `.venv/bin/python -m vce.cli report --refresh`.
2. Query `data/vce.db` (sqlite MCP) and/or Base44 `Clip` records.
3. Show: total views, est. earnings, clips published, clips ≥85% of bounty cap, top 5 clips (hook text, score, views, views/hour in first 24h), and the score-vs-views correlation (is the scorer predicting well?).
4. Recommend 3 concrete changes (hook patterns to favor, durations, posting windows, accounts to rest), with the numbers behind each.
