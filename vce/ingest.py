"""Ingest: watch channels/RSS/campaign briefs, download via yt-dlp, transcribe with word timestamps.

Contract:
    ingest(url: str, *, rights_basis: str, campaign_id: str | None) -> Source
        Refuses sources without rights_basis in {campaign, license, own}.
        Writes data/raw/<source_id>.mp4 and data/transcripts/<source_id>.json
        ({words: [{w, start, end, prob}], segments: [...], language, duration}).
    poll_sources(config) -> list[Source]   # channels + RSS, deduped against DB

Phase 1 scaffold: interface only. Implemented in Phase 2.
"""
from __future__ import annotations
