"""Base44 bridge: the pipeline talks to the Viral Clip Engine app's /api/pipeline/* routes.

Auth: `Authorization: Bearer <PIPELINE_API_KEY>`, the same value saved as the app secret PIPELINE_API_KEY.
Model: pull. The pipeline polls /queue (episode jobs, approved clips, accounts, campaigns) and
reports back to /clips and /metrics. Nothing on the pipeline side needs to be reachable from outside.
"""
from __future__ import annotations

from typing import Any

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from . import config


class Base44:
    def __init__(self) -> None:
        self.base = config.env("BASE44_APP_URL").rstrip("/")
        key = config.env("PIPELINE_API_KEY")
        if not self.base or not key:
            raise RuntimeError("Set BASE44_APP_URL and PIPELINE_API_KEY (see .env.example)")
        self.http = httpx.Client(base_url=self.base, timeout=60,
                                 headers={"Authorization": f"Bearer {key}", "User-Agent": "viral-clip-engine/0.2"})

    @retry(stop=stop_after_attempt(4), wait=wait_exponential(min=2, max=20), reraise=True)
    def _req(self, method: str, path: str, **kw: Any) -> dict:
        r = self.http.request(method, path, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"Base44 {method} {path} → {r.status_code}: {r.text[:300]}")
        return r.json()

    def queue(self) -> dict:
        return self._req("GET", "/api/pipeline/queue")

    def heartbeat(self, note: str, queued: int | None = None) -> dict:
        return self._req("POST", "/api/pipeline/heartbeat", json={"worker": "github-actions", "note": note, "queued": queued})

    def clip_rendered(self, job_id: str, clip: dict, video_url: str) -> dict:
        d = clip
        return self._req("POST", "/api/pipeline/clips", json={
            "action": "rendered",
            "parent_clip_id": job_id,
            "local_clip_id": d["clip_id"],
            "title": d["title"],
            "hook_text": d.get("hook_overlay_text", ""),
            "caption": d.get("description", ""),
            "hashtags": " ".join(f"#{h.lstrip('#')}" for h in d.get("hashtags", [])),
            "start_seconds": d["start_time"],
            "end_seconds": d["end_time"],
            "duration_seconds": d.get("rendered_duration") or round(d["end_time"] - d["start_time"], 2),
            "virality_score": d["virality_score"],
            "variant": d["variant"],
            "video_url": video_url,
            "log": d.get("reasoning", ""),
        })

    def job_failed(self, job_id: str, error: str) -> dict:
        return self._req("POST", "/api/pipeline/clips", json={"action": "failed", "clip_id": job_id, "error": error[-1500:]})

    def job_done(self, job_id: str, clips_created: int, log: str = "") -> dict:
        return self._req("POST", "/api/pipeline/clips",
                         json={"action": "job_done", "clip_id": job_id, "clips_created": clips_created, "log": log})

    def clip_posted(self, clip_id: str, platform: str, posted_at: str, publish_job_id: str, account_handle: str) -> dict:
        return self._req("POST", "/api/pipeline/clips", json={
            "action": "posted", "clip_id": clip_id, "platform": platform, "posted_at": posted_at,
            "publish_job_id": publish_job_id, "account_handle": account_handle})

    def metrics(self, clip_id: str, **stats: Any) -> dict:
        return self._req("POST", "/api/pipeline/metrics", json={"clip_id": clip_id, **stats})
