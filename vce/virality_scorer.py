"""Virality scorer: Claude reads the timestamped transcript and proposes self-contained clips.

The model picks moments and writes hooks/titles; this module owns the timing. Every proposed
cut is snapped to real word boundaries and forced into the variant's duration window.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import anthropic
from rich.console import Console

from . import config, db

console = Console()
SENTENCE_END = (".", "?", "!")

SYSTEM = """You are a senior short-form video editor who has cut thousands of viral podcast clips for TikTok, YouTube Shorts and Instagram Reels.

You receive a transcript where each line starts with its start time in seconds, e.g. "[812.4] text".
Find the moments that will make the best standalone vertical clips.

A great clip:
- Hooks in the first 3 seconds: a bold claim, a surprising number, a conflict, or a question the viewer needs answered. Never starts on filler ("so", "um", "yeah", greetings) or mid-thought.
- Is standalone: makes sense with zero context. No unresolved "he", "that", "this thing" early on.
- Has an arc: setup → tension → payoff, and ends on the payoff or a strong closing line, never mid-sentence.
- Is dense: no long tangents, housekeeping, sponsor reads or intros.

Score each candidate 0-100 on:
- hook_strength: would the first 3 seconds stop a scroll?
- emotional_tension: stakes, conflict, vulnerability, surprise, humour
- information_density: insight or story per second
- standalone_completeness: understandable alone, with a satisfying ending

Be a harsh critic: most moments are 40-60. Reserve 85+ for moments you'd bet on.

For each candidate also write:
- hook_overlay_text: on-screen text for the first 3 seconds, max 8 words, punchy, no clickbait lies, no emojis
- title: platform title, max 70 characters
- description: 1-2 sentence caption that makes people watch to the end
- hashtags: 3-6 relevant hashtags without the # sign, mix broad and niche
- broll_keywords: 2-4 concrete visual nouns for stock B-roll
- emphasis_words: 3-8 single words from the clip worth a visual punch-in
- reasoning: one sentence on why it works

Use start_time/end_time values that exist in the transcript timeline. Candidates must not overlap."""

CANDIDATE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "candidates": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "variant": {"type": "string", "enum": ["tiktok_rewards", "shorts_reels"]},
                    "start_time": {"type": "number"},
                    "end_time": {"type": "number"},
                    "hook_strength": {"type": "integer"},
                    "emotional_tension": {"type": "integer"},
                    "information_density": {"type": "integer"},
                    "standalone_completeness": {"type": "integer"},
                    "hook_overlay_text": {"type": "string"},
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "hashtags": {"type": "array", "items": {"type": "string"}},
                    "broll_keywords": {"type": "array", "items": {"type": "string"}},
                    "emphasis_words": {"type": "array", "items": {"type": "string"}},
                    "reasoning": {"type": "string"},
                },
                "required": ["variant", "start_time", "end_time", "hook_strength", "emotional_tension",
                             "information_density", "standalone_completeness", "hook_overlay_text", "title",
                             "description", "hashtags", "broll_keywords", "emphasis_words", "reasoning"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["candidates"],
    "additionalProperties": False,
}


def score(source_id: str, variants: list[str] | None = None) -> list[dict]:
    cfg = config.load()
    src = db.get("sources", "source_id", source_id)
    if not src:
        raise KeyError(f"unknown source {source_id}; ingest it first")
    transcript = json.loads(Path(src["transcript_path"]).read_text())
    words = transcript["words"]
    variants = variants or list(cfg["clips"]["variants"])

    provider = scorer_provider(cfg)
    console.print(f"scoring with {provider}")
    if provider == "claude":
        raw = ask_claude(format_transcript(words), variants, cfg)
    else:
        raw = ask_groq(words, variants, cfg)
    clips: list[dict] = []
    for cand in raw:
        if cand["variant"] not in variants:
            continue
        v = cfg["clips"]["variants"][cand["variant"]]
        fixed = snap(cand, words, v["min_sec"], v["max_sec"])
        if not fixed:
            continue
        fixed["virality_score"] = weighted_score(fixed, cfg["scoring"]["weights"])
        clips.append(fixed)

    clips = dedupe(sorted(clips, key=lambda c: -c["virality_score"]))
    for c in clips:
        c["clip_id"] = hashlib.sha1(f"{source_id}:{c['variant']}:{c['start_time']:.2f}".encode()).hexdigest()[:12]
        c["source_id"] = source_id
        db.upsert("clips", "clip_id", {
            "clip_id": c["clip_id"], "source_id": source_id, "campaign_id": src.get("campaign_id"),
            "variant": c["variant"], "start_sec": c["start_time"], "end_sec": c["end_time"],
            "duration_sec": round(c["end_time"] - c["start_time"], 2), "virality_score": c["virality_score"],
            "data": c, "status": "scored",
        })
    out = config.data_dir("candidates") / f"{source_id}.json"
    out.write_text(json.dumps(clips, indent=2))
    return clips


def format_transcript(words: list[dict], max_words: int = 28) -> str:
    """One line per sentence (or every max_words words), prefixed with its start time."""
    lines, cur = [], []
    for w in words:
        cur.append(w)
        if w["w"].endswith(SENTENCE_END) or len(cur) >= max_words:
            lines.append(f"[{cur[0]['s']:.1f}] " + " ".join(x["w"] for x in cur))
            cur = []
    if cur:
        lines.append(f"[{cur[0]['s']:.1f}] " + " ".join(x["w"] for x in cur))
    return "\n".join(lines)


def scorer_provider(cfg: dict) -> str:
    """claude | groq. 'auto' uses Claude when an Anthropic key is set, otherwise the free Groq model."""
    choice = (config.env("SCORER") or cfg["scoring"].get("provider") or "auto").lower()
    if choice == "auto":
        return "claude" if config.env("ANTHROPIC_API_KEY") else "groq"
    if choice not in ("claude", "groq"):
        raise ValueError(f"scoring provider must be auto, claude or groq, got {choice!r}")
    return choice


def _request_text(transcript_text: str, variants: list[str], cfg: dict, n: int) -> str:
    vcfg = cfg["clips"]["variants"]
    wanted = "\n".join(f"- {v}: {vcfg[v]['min_sec']}-{vcfg[v]['max_sec']} seconds long" for v in variants)
    return (f"Propose up to {n} candidates in total, spread across these variants:\n{wanted}\n"
            f"The {vcfg.get('tiktok_rewards', {}).get('min_sec', 61)}s minimum for tiktok_rewards is strict "
            "(TikTok only pays for videos over one minute).\n\n<transcript>\n" + transcript_text + "\n</transcript>")


def transcript_windows(words: list[dict], max_chars: int, overlap_sec: float) -> list[list[dict]]:
    """Split words into consecutive windows of about max_chars of transcript text, overlapping by
    overlap_sec so a moment that straddles a boundary still appears whole in one window."""
    windows: list[list[dict]] = []
    i = 0
    while i < len(words):
        chars, j = 0, i
        while j < len(words) and chars < max_chars:
            chars += len(words[j]["w"]) + 1
            j += 1
        windows.append(words[i:j])
        if j >= len(words):
            break
        back_to = words[j - 1]["e"] - overlap_sec
        k = j
        while k > i + 1 and words[k - 1]["s"] > back_to:
            k -= 1
        i = k
    return windows


def ask_groq(words: list[dict], variants: list[str], cfg: dict) -> list[dict]:
    """Free tier: Groq's open model reads the episode window by window (8K tokens/minute cap),
    each window proposing its best few moments. Lower judgement quality than Claude."""
    import time

    import groq

    g = cfg["scoring"]["groq"]
    client = groq.Groq(max_retries=0)  # GROQ_API_KEY; retries handled below so long waits fail fast
    windows = transcript_windows(words, g["window_chars"], g["overlap_sec"])
    console.print(f"[dim]groq: {len(windows)} transcript windows[/]")
    schema = {"name": "clip_candidates", "strict": True, "schema": CANDIDATE_SCHEMA}
    out: list[dict] = []
    for n, win in enumerate(windows, 1):
        # gpt-oss works best with every instruction in the user turn (no system prompt)
        prompt = SYSTEM + "\n\n" + _request_text(format_transcript(win), variants, cfg, g["candidates_per_window"])
        for attempt in range(6):
            try:
                resp = client.chat.completions.create(
                    model=g["model"],
                    messages=[{"role": "user", "content": prompt}],
                    response_format={"type": "json_schema", "json_schema": schema},
                    reasoning_effort=g.get("reasoning_effort", "medium"),
                    max_completion_tokens=g["max_completion_tokens"],
                    temperature=0.4,
                )
                out += json.loads(resp.choices[0].message.content or "{}").get("candidates", [])
                console.print(f"[dim]groq window {n}/{len(windows)}: ok[/]")
                break
            except groq.RateLimitError as e:
                wait = float(e.response.headers.get("retry-after") or 30)
                if wait > 180:
                    raise RuntimeError(f"Groq free daily token limit reached (retry in {wait / 3600:.1f}h). "
                                       "The job is marked failed; re-queue it tomorrow, or add an Anthropic key.") from e
                console.print(f"[dim]groq rate limit, waiting {wait:.0f}s[/]")
                time.sleep(wait + 1)
            except groq.APIStatusError as e:
                if e.status_code == 413 or attempt == 5:
                    raise RuntimeError(f"Groq rejected window {n}: {e.status_code} {str(e)[:300]} "
                                       "(lower scoring.groq.window_chars)") from e
                time.sleep(5 * (attempt + 1))
        time.sleep(g.get("pause_sec", 0))
    return out


def ask_claude(transcript_text: str, variants: list[str], cfg: dict) -> list[dict]:
    sc = cfg["scoring"]
    user = _request_text(transcript_text, variants, cfg, cfg["clips"]["candidates_per_source"])

    client = anthropic.Anthropic()
    with client.beta.messages.stream(
        model=sc["model"],
        max_tokens=32000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        thinking={"type": "adaptive"},
        output_config={"effort": sc.get("effort", "medium"),
                       "format": {"type": "json_schema", "schema": CANDIDATE_SCHEMA}},
        system=SYSTEM,
        messages=[{"role": "user", "content": user}],
    ) as stream:
        msg = stream.get_final_message()

    if msg.stop_reason == "refusal":
        raise RuntimeError(f"Claude declined to score this transcript: {msg.stop_details}")
    if msg.stop_reason == "max_tokens":
        raise RuntimeError("Scoring output was cut off (max_tokens); lower candidates_per_source")
    text = next(b.text for b in msg.content if b.type == "text")
    u = msg.usage
    console.print(f"[dim]claude: {u.input_tokens} in / {u.output_tokens} out tokens[/]")
    return json.loads(text)["candidates"]


def weighted_score(c: dict, weights: dict[str, float]) -> float:
    total = sum(max(0, min(100, int(c[k]))) * w for k, w in weights.items())
    return round(total / sum(weights.values()), 1)


def snap(cand: dict, words: list[dict], min_sec: float, max_sec: float) -> dict | None:
    """Move cuts onto word boundaries and sentence ends, inside [min_sec, max_sec]."""
    if not words:
        return None
    start_i = min(range(len(words)), key=lambda i: abs(words[i]["s"] - cand["start_time"]))
    # start on a sentence beginning if one is within 1.5s before
    for j in range(start_i, max(-1, start_i - 12), -1):
        if j == 0 or words[j - 1]["w"].endswith(SENTENCE_END):
            if words[start_i]["s"] - words[j]["s"] <= 1.5:
                start_i = j
            break
    t0 = words[start_i]["s"]

    ends = [i for i in range(start_i, len(words)) if min_sec <= words[i]["e"] - t0 <= max_sec]
    if not ends:
        return None
    sentence_ends = [i for i in ends if words[i]["w"].endswith(SENTENCE_END)]
    pool = sentence_ends or ends
    end_i = min(pool, key=lambda i: abs(words[i]["e"] - cand["end_time"]))
    return {**cand, "start_time": round(t0, 3), "end_time": round(words[end_i]["e"], 3)}


def dedupe(clips: list[dict], max_overlap: float = 0.4) -> list[dict]:
    kept: list[dict] = []
    for c in clips:
        clash = False
        for k in kept:
            if k["variant"] != c["variant"]:
                continue
            inter = min(k["end_time"], c["end_time"]) - max(k["start_time"], c["start_time"])
            if inter > max_overlap * (c["end_time"] - c["start_time"]):
                clash = True
                break
        if not clash:
            kept.append(c)
    return kept
