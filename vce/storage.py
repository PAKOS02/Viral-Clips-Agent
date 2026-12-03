"""Rendered-clip storage on GitHub Releases (free, no quota for public repos).

Each MP4 becomes an asset of one release tagged `renders`. The asset's public download URL is what
Base44 shows for approval and what Upload-Post fetches when it publishes.
Needs GITHUB_TOKEN (contents: write) and GITHUB_REPOSITORY (both set automatically in GitHub Actions).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from . import config

TAG = "renders"
API = "https://api.github.com"


def _client() -> tuple[httpx.Client, str]:
    token, repo = config.env("GITHUB_TOKEN"), config.env("GITHUB_REPOSITORY")
    if not token or not repo:
        raise RuntimeError("Set GITHUB_TOKEN and GITHUB_REPOSITORY (owner/repo) to store renders")
    return httpx.Client(timeout=300, headers={"Authorization": f"Bearer {token}",
                                              "Accept": "application/vnd.github+json",
                                              "X-GitHub-Api-Version": "2022-11-28"}), repo


def _release(c: httpx.Client, repo: str) -> dict:
    r = c.get(f"{API}/repos/{repo}/releases/tags/{TAG}")
    if r.status_code == 404:
        r = c.post(f"{API}/repos/{repo}/releases", json={
            "tag_name": TAG, "name": "Rendered clips",
            "body": "Machine-managed storage for rendered clips. Assets are removed after publishing.",
            "prerelease": True})
    r.raise_for_status()
    return r.json()


def upload(path: Path) -> str:
    c, repo = _client()
    rel = _release(c, repo)
    for a in rel.get("assets", []):
        if a["name"] == path.name:            # re-render: replace
            c.delete(f"{API}/repos/{repo}/releases/assets/{a['id']}").raise_for_status()
    r = c.post(f"https://uploads.github.com/repos/{repo}/releases/{rel['id']}/assets",
               params={"name": path.name}, content=path.read_bytes(), headers={"Content-Type": "video/mp4"})
    r.raise_for_status()
    return r.json()["browser_download_url"]


def cleanup(older_than_days: int = 21) -> int:
    c, repo = _client()
    rel = _release(c, repo)
    cutoff = datetime.now(timezone.utc) - timedelta(days=older_than_days)
    removed = 0
    for a in rel.get("assets", []):
        if datetime.fromisoformat(a["created_at"].replace("Z", "+00:00")) < cutoff:
            c.delete(f"{API}/repos/{repo}/releases/assets/{a['id']}").raise_for_status()
            removed += 1
    return removed
