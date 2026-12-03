"""Virality scorer: Claude reads the timestamped transcript and returns ranked clip candidates.

Contract:
    score(source_id: str, variant: str) -> list[Candidate]
        Candidate = {start_time, end_time, virality_score (1-100), hook_strength,
                     emotional_tension, information_density, standalone_completeness,
                     hook_overlay_text, title, description, hashtags, broll_keywords,
                     emphasis_words, reasoning}
        Uses structured outputs (JSON schema), then snaps cut points to word boundaries
        and enforces the variant's min/max duration from config.yaml.

Phase 1 scaffold: interface only. Implemented in Phase 2.
"""
from __future__ import annotations
