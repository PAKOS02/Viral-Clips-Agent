"""Command line: `python -m vce.cli <command>`.

  process <url>     ingest → score → render (local, no Base44 needed)
  run               the scheduled job: Base44 queue → process episodes → publish approved → refresh stats
  publish           plan (and with --live, schedule) approved clips from Base44
  stats             refresh views for recent posts and push them to Base44 (bounty alerts fire there)
"""
from __future__ import annotations

import json
import subprocess
import sys
import traceback
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from . import config, db, editor, ingest, virality_scorer

app = typer.Typer(add_completion=False, no_args_is_help=True)
console = Console()


@app.command()
def doctor() -> None:
    """Check tools, packages and keys."""
    raise typer.Exit(subprocess.call([sys.executable, str(config.ROOT / "scripts/doctor.py")]))


@app.command()
def process(url: str,
            rights: str = typer.Option("campaign", help="campaign | license | own"),
            campaign: Optional[str] = typer.Option(None, help="campaign id"),
            variant: str = typer.Option("both", help="tiktok_rewards | shorts_reels | both"),
            top: Optional[int] = typer.Option(None, help="clips to render (default: config render_top_n)")) -> None:
    """Ingest, score and render one source locally."""
    clips = _process(url, rights, campaign, variant, top)
    _table(clips)


def _process(url: str, rights: str, campaign_id: str | None, variant: str | list[str], top: int | None,
             title: str = "") -> list[dict]:
    cfg = config.load()
    src = ingest.ingest(url, rights_basis=rights, campaign_id=campaign_id, title=title)
    if isinstance(variant, list):
        variants = variant
    else:
        variants = list(cfg["clips"]["variants"]) if variant == "both" else [variant]
    scored = virality_scorer.score(src.source_id, variants)
    keep = [c for c in scored if c["virality_score"] >= cfg["clips"]["min_virality_score"]]
    keep = keep[: top or cfg["clips"]["render_top_n"]]
    console.print(f"{len(scored)} candidates, rendering {len(keep)} ≥ {cfg['clips']['min_virality_score']}")
    for c in keep:
        out = editor.render(c["clip_id"])
        row = db.get("clips", "clip_id", c["clip_id"])
        c["render_path"] = str(out)
        c["rendered_duration"] = row["data"].get("render_check", {}).get("duration")
    return keep


@app.command()
def run(max_jobs: int = typer.Option(2, help="episodes to process this run"),
        publish_live: bool = typer.Option(True, help="schedule approved clips on Upload-Post"),
        skip_stats: bool = False) -> None:
    """Scheduled job (GitHub Actions): process queued episodes, publish approved clips, refresh stats."""
    from . import base44_sync, publisher, storage

    b44 = base44_sync.Base44()
    q = b44.queue()
    campaigns = {c["id"]: c for c in q.get("campaigns", [])}
    console.print(f"queue: {len(q['queued'])} episode jobs, {len(q['approved'])} approved clips")
    variants = variants_for_accounts(q.get("accounts", []))
    console.print(f"making: {', '.join(variants)}")

    for job in q["queued"][:max_jobs]:
        camp = campaigns.get(job.get("campaign_id") or "", {})
        rights = camp.get("rights_basis") or "campaign"
        top = int(camp.get("clips_per_episode") or config.load()["clips"]["render_top_n"])
        try:
            clips = _process(job["source_url"], rights, job.get("campaign_id"), variants, top, job.get("source_title", ""))
            for c in clips:
                url = storage.upload(Path(c["render_path"]))
                db.upsert("clips", "clip_id", {"clip_id": c["clip_id"], "render_url": url})
                b44.clip_rendered(job["id"], c, url)
            b44.job_done(job["id"], len(clips))
        except Exception as e:  # report and move on: one bad source must not stop the run
            console.print(f"[red]job {job['id']} failed: {e}[/]")
            b44.job_failed(job["id"], f"{e}\n{traceback.format_exc()[-1200:]}")

    if q["approved"]:
        _publish(q, campaigns, live=publish_live)
    if not skip_stats:
        _stats(b44, q)
    b44.heartbeat(f"run ok: {min(len(q['queued']), max_jobs)} episodes, {len(q['approved'])} approved", len(q["queued"]))
    removed = storage.cleanup(21)
    if removed:
        console.print(f"cleaned {removed} old renders")


def variants_for_accounts(accounts: list[dict]) -> list[str]:
    """Only make clip lengths that a connected account can post (e.g. no TikTok account on the
    free Upload-Post plan → skip the 61-75s TikTok cut). No accounts yet → make both."""
    from .publisher import VARIANT_PLATFORMS

    platforms = {a.get("platform") for a in accounts if a.get("pipeline_account_id")}
    if not platforms:
        return list(config.load()["clips"]["variants"])
    return [v for v in config.load()["clips"]["variants"] if set(VARIANT_PLATFORMS[v]) & platforms]


@app.command()
def publish(live: bool = typer.Option(False, "--live", help="actually schedule (default: show the plan only)")) -> None:
    """Plan publishing for Base44-approved clips; --live schedules them on Upload-Post."""
    from . import base44_sync

    q = base44_sync.Base44().queue()
    _publish(q, {c["id"]: c for c in q.get("campaigns", [])}, live=live)


def _publish(q: dict, campaigns: dict, live: bool) -> None:
    from . import base44_sync, publisher

    slots = publisher.plan(q)
    publisher.show(slots)
    if not slots:
        console.print("[yellow]nothing to schedule (no approved clips with a video, or no connected accounts with an Upload-Post profile)[/]")
    if not live:
        return
    b44 = base44_sync.Base44()
    for s in slots:
        try:
            res = publisher.publish(s, campaigns.get(s.clip.get("campaign_id") or ""))
            job_id = res.get("job_id") or res.get("request_id") or ""
            b44.clip_posted(s.clip["id"], ",".join(s.platforms), s.when.isoformat(), job_id,
                            ",".join(a.get("handle") or a["id"] for a in s.accounts))
            console.print(f"[green]scheduled[/] {s.clip.get('title')} → {s.profile} {s.platforms} at {s.when:%Y-%m-%d %H:%M}Z")
        except Exception as e:
            console.print(f"[red]publish failed for {s.clip.get('title')}: {e}[/]")


@app.command()
def stats() -> None:
    """Refresh views for recent posts; Base44 computes bounty and sends cap alerts."""
    from . import base44_sync

    b44 = base44_sync.Base44()
    _stats(b44, b44.queue())


def _stats(b44, q: dict) -> None:
    from . import publisher

    for p in q.get("recent_posts", []):
        job = p.get("publish_job_id")
        if not job:
            continue
        try:
            status = publisher.job_status(job)
            request_id = status.get("request_id") or job
            totals = publisher.post_views(request_id)
            if totals["views"]:
                b44.metrics(p["id"], **totals)
        except Exception as e:
            console.print(f"[dim]stats skipped for {p['id']}: {e}[/]")


def _table(clips: list[dict]) -> None:
    t = Table(title="Rendered clips")
    for col in ("Score", "Variant", "Start", "Len", "Hook", "File"):
        t.add_column(col)
    for c in clips:
        t.add_row(str(c["virality_score"]), c["variant"], f"{c['start_time']:.0f}s",
                  f"{c.get('rendered_duration') or c['end_time'] - c['start_time']:.0f}s",
                  c.get("hook_overlay_text", ""), Path(c["render_path"]).name)
    console.print(t)


if __name__ == "__main__":
    app()
