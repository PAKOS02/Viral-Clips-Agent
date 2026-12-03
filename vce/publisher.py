"""Publisher: plan posting slots for approved clips and schedule them through Upload-Post.

Accounts come from Base44 `Account` records: `platform`, `handle`, `daily_post_limit`, and
`pipeline_account_id` = the Upload-Post profile username that has that social account connected.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx
from rich.console import Console
from rich.table import Table

from . import config

console = Console()
UP_API = "https://api.upload-post.com"
UP_PLATFORM = {"tiktok": "tiktok", "youtube_shorts": "youtube", "instagram_reels": "instagram"}
VARIANT_PLATFORMS = {"tiktok_rewards": ["tiktok"], "shorts_reels": ["youtube_shorts", "instagram_reels"]}


@dataclass
class Slot:
    clip: dict
    profile: str                    # Upload-Post username
    accounts: list[dict]            # Base44 Account records posted to in this call
    when: datetime                  # UTC

    @property
    def platforms(self) -> list[str]:
        return [a["platform"] for a in self.accounts]


# ── planning ──────────────────────────────────────────────────
def plan(queue: dict, now: datetime | None = None, seed: int | None = None) -> list[Slot]:
    cfg = config.load()
    pub = cfg["publishing"]
    tz = ZoneInfo(cfg["project"]["timezone"])
    rng = random.Random(seed)
    now = now or datetime.now(timezone.utc)

    accounts = [a for a in queue.get("accounts", []) if a.get("pipeline_account_id")]
    history: dict[str, list[datetime]] = {}
    for p in queue.get("recent_posts", []):
        if p.get("account_handle") and p.get("posted_at"):
            for h in p["account_handle"].split(","):
                history.setdefault(h.strip(), []).append(_parse(p["posted_at"]))

    slots: list[Slot] = []
    for clip in sorted(queue.get("approved", []), key=lambda c: -(c.get("virality_score") or 0)):
        if not clip.get("video_url"):
            continue
        wanted = VARIANT_PLATFORMS.get(clip.get("variant") or "", list(UP_PLATFORM))
        if clip.get("platforms"):
            wanted = [p for p in wanted if p in clip["platforms"]]
        targets = [a for a in accounts if a["platform"] in wanted]
        if not targets:
            continue
        by_profile: dict[str, list[dict]] = {}
        for a in targets:  # one account per platform within a profile
            if not any(x["platform"] == a["platform"] for x in by_profile.get(a["pipeline_account_id"], [])):
                by_profile.setdefault(a["pipeline_account_id"], []).append(a)
        # each rendered file goes to exactly one profile: the one with the earliest free slot
        options = [(max(_next_slot(a, history, now, pub, tz, rng) for a in accs), profile, accs)
                   for profile, accs in by_profile.items()]
        when, profile, accs = min(options, key=lambda o: o[0])
        for a in accs:
            history.setdefault(_key(a), []).append(when)
        slots.append(Slot(clip, profile, accs, when))
    return sorted(slots, key=lambda s: s.when)


def _key(a: dict) -> str:
    return a.get("handle") or a["id"]


def _next_slot(acc: dict, history: dict[str, list[datetime]], now: datetime, pub: dict,
               tz: ZoneInfo, rng: random.Random) -> datetime:
    posts = sorted(history.get(_key(acc), []))
    cap = min(int(acc.get("daily_post_limit") or pub["per_account_daily"]["max"]), pub["per_account_daily"]["max"])
    spacing = timedelta(hours=pub["spacing_hours"])
    t = max(now + timedelta(minutes=20), (posts[-1] + spacing) if posts else now)
    t += timedelta(minutes=rng.uniform(0, pub["jitter_minutes"]))
    windows = pub["posting_windows"].get(acc["platform"], ["00:00-23:59"])
    for _ in range(400):
        local = t.astimezone(tz)
        same_day = [p for p in posts if p.astimezone(tz).date() == local.date()]
        if len(same_day) >= cap:
            t = datetime.combine(local.date() + timedelta(days=1), time(0, 0), tz).astimezone(timezone.utc)
            continue
        win = _window_start(local, windows, tz)
        if win is None:
            t = datetime.combine(local.date() + timedelta(days=1), time(0, 0), tz).astimezone(timezone.utc)
            continue
        if win > local:
            t = win.astimezone(timezone.utc) + timedelta(minutes=rng.uniform(0, pub["jitter_minutes"]))
            continue
        if any(abs(p - t) < spacing for p in posts):
            t += timedelta(minutes=15)
            continue
        return t.replace(second=0, microsecond=0)
    raise RuntimeError(f"no slot found for {_key(acc)} within the search horizon")


def _window_start(local: datetime, windows: list[str], tz: ZoneInfo) -> datetime | None:
    """local if inside a window, else the next window start today, else None."""
    for w in sorted(windows):
        a, b = (time.fromisoformat(x) for x in w.split("-"))
        start = datetime.combine(local.date(), a, tz)
        end = datetime.combine(local.date(), b, tz)
        if local <= end:
            return max(start, local)
    return None


def _parse(s: str) -> datetime:
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def show(slots: list[Slot]) -> None:
    tz = ZoneInfo(config.load()["project"]["timezone"])
    t = Table(title="Publishing plan")
    for col in ("When (local)", "Profile", "Platforms", "Score", "Variant", "Title"):
        t.add_column(col)
    for s in slots:
        t.add_row(s.when.astimezone(tz).strftime("%a %d %b %H:%M"), s.profile, ", ".join(s.platforms),
                  str(round(s.clip.get("virality_score") or 0)), s.clip.get("variant") or "", (s.clip.get("title") or "")[:60])
    console.print(t)


# ── Upload-Post ───────────────────────────────────────────────
def caption_for(clip: dict, campaign: dict | None) -> tuple[str, str]:
    """(title, caption) with hashtags and any tags the campaign brief requires."""
    title = (clip.get("title") or "")[:95]
    tags = clip.get("hashtags") or ""
    required = (campaign or {}).get("required_tags") or ""
    missing = " ".join(t for t in required.split() if t.lower() not in tags.lower())
    caption = " ".join(x for x in [clip.get("caption") or title, tags, missing] if x).strip()
    return title, caption[:2200]


def publish(slot: Slot, campaign: dict | None, dry_run: bool = False) -> dict:
    cfg = config.load()
    title, caption = caption_for(slot.clip, campaign)
    form: list[tuple[str, str]] = [
        ("user", slot.profile),
        ("video", slot.clip["video_url"]),
        ("title", title),
        ("description", caption),
        ("scheduled_date", slot.when.strftime("%Y-%m-%dT%H:%M:%SZ")),
        ("external_id", slot.clip.get("local_clip_id") or slot.clip["id"]),
    ]
    form += [("platform[]", UP_PLATFORM[p]) for p in slot.platforms]
    if "tiktok" in slot.platforms:
        form.append(("tiktok_title", caption))
    if "instagram_reels" in slot.platforms:
        form += [("media_type", "REELS"), ("instagram_description", caption)]
    if "youtube_shorts" in slot.platforms:
        form += [("youtube_title", title), ("youtube_description", caption)]
        form += [("tags[]", t.lstrip("#")) for t in (slot.clip.get("hashtags") or "").split()[:10]]
    if cfg["publishing"].get("disclose_paid_partnership") and (campaign or {}).get("rights_basis", "campaign") == "campaign":
        form.append(("paid_partnership", "true"))

    if dry_run:
        return {"dry_run": True, "form": form}
    key = config.env("UPLOAD_POST_API_KEY")
    if not key:
        raise RuntimeError("UPLOAD_POST_API_KEY is not set")
    r = httpx.post(f"{UP_API}/api/upload", data=form, timeout=120,
                   headers={"Authorization": f"Apikey {key}",
                            "Idempotency-Key": f"{slot.clip['id']}-{slot.profile}"})
    if r.status_code >= 400:
        raise RuntimeError(f"Upload-Post {r.status_code}: {r.text[:500]}")
    return r.json()


def job_status(job_id: str) -> dict:
    key = config.env("UPLOAD_POST_API_KEY")
    r = httpx.get(f"{UP_API}/api/uploadposts/status", params={"job_id": job_id},
                  headers={"Authorization": f"Apikey {key}"}, timeout=60)
    r.raise_for_status()
    return r.json()


def post_views(request_id: str) -> dict:
    """Per-post analytics. Response shape is not fully documented: we sum any numeric views/likes we find."""
    key = config.env("UPLOAD_POST_API_KEY")
    r = httpx.get(f"{UP_API}/api/uploadposts/post-analytics/{request_id}",
                  headers={"Authorization": f"Apikey {key}"}, timeout=60)
    r.raise_for_status()
    data = r.json()
    totals = {"views": 0, "likes": 0, "comments": 0, "shares": 0}

    def walk(node: object) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                if k in totals and isinstance(v, (int, float)):
                    totals[k] += v
                else:
                    walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(data)
    return totals
