"""Publisher: schedule approved clips via Upload-Post / Late / Postiz with per-account caps,
3.5h spacing, posting windows and jitter.

Contract:
    plan_schedule(clips, accounts, config) -> list[Slot]
    publish(slot: Slot, dry_run: bool = False) -> PostResult
    fetch_stats(post_ids) -> dict[str, Stats]

Phase 1 scaffold: interface only. Implemented in Phase 2.
"""
from __future__ import annotations
