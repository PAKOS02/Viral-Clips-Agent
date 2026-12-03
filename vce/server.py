"""Inbound API for Base44 → pipeline (FastAPI). Exposed via Cloudflare Tunnel / Tailscale Funnel.

Routes (Bearer PIPELINE_INBOUND_TOKEN):
    POST /sources               {url, rights_basis, campaign_id}
    POST /clips/{clip_id}/approve
    POST /clips/{clip_id}/reject {reason}

Phase 1 scaffold: interface only. Implemented in Phase 2.
"""
from __future__ import annotations
