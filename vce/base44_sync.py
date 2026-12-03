"""Base44 bridge: signed (HMAC-SHA256) webhook events to the Base44 clipIngest function.

Contract:
    emit(event: str, clip: dict) -> None
        event in {clip.scored, clip.rendered, clip.scheduled, clip.published, clip.stats}
        Header X-VCE-Signature: sha256=<hex hmac of raw body with BASE44_WEBHOOK_SECRET>

Phase 1 scaffold: interface only. Implemented in Phase 2.
"""
from __future__ import annotations
