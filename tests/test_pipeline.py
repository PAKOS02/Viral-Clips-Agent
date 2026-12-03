"""Offline tests: no API keys needed. Renders a synthetic source through every layout."""
from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from vce import captions, config, db, editor, publisher, virality_scorer


def words_for(duration: float, pause_every: int = 25) -> list[dict]:
    out, t, i = [], 0.3, 0
    vocab = "this is the moment everything changed for our company and nobody saw it coming".split()
    while t < duration - 0.5:
        w = vocab[i % len(vocab)]
        i += 1
        if i % 12 == 0:
            w += "."
        out.append({"w": w, "s": round(t, 3), "e": round(t + 0.3, 3)})
        t += 0.38 + (0.9 if i % pause_every == 0 else 0)
    return out


@pytest.fixture(scope="module")
def source(tmp_path_factory) -> dict:
    tmp = tmp_path_factory.mktemp("src")
    video = tmp / "src.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=90",
                    "-f", "lavfi", "-i", "sine=frequency=220:duration=90", "-c:v", "libx264", "-preset", "ultrafast",
                    "-c:a", "aac", "-shortest", str(video)], check=True)
    words = words_for(90)
    transcript = tmp / "t.json"
    transcript.write_text(json.dumps({"source_id": "testsrc", "language": "en", "duration": 90, "words": words}))
    db.upsert("sources", "source_id", {"source_id": "testsrc", "url": str(video), "rights_basis": "own",
                                       "video_path": str(video), "transcript_path": str(transcript), "duration": 90})
    return {"video": video, "words": words}


def test_snap_respects_variant_window(source):
    cand = {"start_time": 10.2, "end_time": 70.0}
    out = virality_scorer.snap(cand, source["words"], 61, 75)
    assert out and 61 <= out["end_time"] - out["start_time"] <= 75
    assert out["end_time"] in [w["e"] for w in source["words"]]


def test_snap_rejects_impossible(source):
    assert virality_scorer.snap({"start_time": 85, "end_time": 89}, source["words"], 61, 75) is None


def test_weighted_score():
    w = config.load()["scoring"]["weights"]
    c = {"hook_strength": 90, "emotional_tension": 80, "information_density": 70, "standalone_completeness": 60}
    assert 60 <= virality_scorer.weighted_score(c, w) <= 90


def test_captions_chunking():
    ws = [{"w": f"w{i}", "s": i * 0.3, "e": i * 0.3 + 0.25} for i in range(10)]
    chunks = captions.chunk_words(ws, 3)
    assert all(len(c) <= 3 for c in chunks) and sum(map(len, chunks)) == 10
    ass = captions.build_ass(ws, config.load(), "Nobody saw this coming")
    assert "Style: Hook" in ass and "NOBODY SAW" in ass


def test_follow_keyframes_cut_on_speaker_switch():
    samples = [editor.Sample(t / 5, [(0.25, 0.4, 0.1)]) for t in range(20)] + \
              [editor.Sample(4 + t / 5, [(0.75, 0.4, 0.1)]) for t in range(20)]
    keys = editor.follow_keyframes(samples, 1920, 608)
    xs = [x for _, x in keys]
    assert xs[0] < 300 and xs[-1] > 1000          # moved to the right speaker
    assert editor.choose_layout(samples) == "one_speaker"


def test_two_speaker_layout_detected():
    samples = [editor.Sample(t / 5, [(0.25, 0.4, 0.1), (0.75, 0.4, 0.1)]) for t in range(30)]
    assert editor.choose_layout(samples) == "two_speakers"


@pytest.mark.parametrize("layout", ["one_speaker", "two_speakers", "no_face"])
def test_render_layouts(source, layout, monkeypatch):
    faces = {"one_speaker": [(0.3, 0.4, 0.12)], "two_speakers": [(0.25, 0.4, 0.1), (0.75, 0.4, 0.1)], "no_face": []}[layout]

    def fake_track(video, start, end, fps=5.0):
        return [editor.Sample(t / 5, faces) for t in range(int((end - start) * 5))], 1920, 1080
    monkeypatch.setattr(editor, "track_faces", fake_track)

    cand = virality_scorer.snap({"start_time": 5.0, "end_time": 72.0}, source["words"], 61, 75)
    cand.update({"variant": "tiktok_rewards", "hook_overlay_text": "This changed everything", "title": "t",
                 "emphasis_words": ["moment"], "virality_score": 80})
    clip_id = f"test-{layout}"
    db.upsert("clips", "clip_id", {"clip_id": clip_id, "source_id": "testsrc", "variant": "tiktok_rewards",
                                   "start_sec": cand["start_time"], "end_sec": cand["end_time"],
                                   "duration_sec": cand["end_time"] - cand["start_time"], "data": cand})
    out = editor.render(clip_id)
    check = db.get("clips", "clip_id", clip_id)["data"]["render_check"]
    assert (check["width"], check["height"]) == (1080, 1920)
    assert check["has_audio"]
    assert check["duration"] > 61, "TikTok variant must stay over 60s after silence cuts"
    assert out.stat().st_size > 100_000


def test_publish_plan_respects_spacing_and_caps():
    now = datetime(2026, 12, 4, 6, 0, tzinfo=timezone.utc)
    q = {
        "approved": [{"id": f"c{i}", "video_url": "https://x/v.mp4", "variant": v, "virality_score": 90 - i,
                      "title": f"clip {i}", "hashtags": "#a #b"}
                     for i, v in enumerate(["tiktok_rewards"] * 6 + ["shorts_reels"] * 2)],
        "accounts": [{"id": "a1", "handle": "@tt", "platform": "tiktok", "pipeline_account_id": "prof1", "daily_post_limit": 3},
                     {"id": "a2", "handle": "@yt", "platform": "youtube_shorts", "pipeline_account_id": "prof1"},
                     {"id": "a3", "handle": "@ig", "platform": "instagram_reels", "pipeline_account_id": "prof1"}],
        "recent_posts": [],
    }
    slots = publisher.plan(q, now=now, seed=1)
    assert len(slots) == 8
    tt = sorted(s.when for s in slots if "tiktok" in s.platforms)
    spacing = config.load()["publishing"]["spacing_hours"]
    assert all((b - a).total_seconds() >= spacing * 3600 - 60 for a, b in zip(tt, tt[1:]))
    per_day: dict = {}
    for t in tt:
        per_day[t.date()] = per_day.get(t.date(), 0) + 1
    assert max(per_day.values()) <= 3
    yt = [s for s in slots if "youtube_shorts" in s.platforms]
    assert all(set(s.platforms) == {"youtube_shorts", "instagram_reels"} for s in yt)


def test_caption_adds_required_campaign_tags():
    title, cap = publisher.caption_for({"title": "T", "caption": "Watch this", "hashtags": "#money"},
                                       {"required_tags": "#money @brand #ad"})
    assert "@brand" in cap and "#ad" in cap and cap.count("#money") == 1


def test_ingest_refuses_without_rights():
    from vce import ingest
    with pytest.raises(ValueError):
        ingest.ingest("https://example.com/v", rights_basis="")


def test_groq_windows_cover_transcript_with_overlap():
    words = words_for(1800)                       # 30 minutes
    wins = virality_scorer.transcript_windows(words, 3000, 60)
    assert len(wins) > 3
    assert wins[0][0] is words[0] and wins[-1][-1] is words[-1]
    for a, b in zip(wins, wins[1:]):
        assert b[0]["s"] < a[-1]["e"]            # overlap
        assert a[-1]["e"] - b[0]["s"] <= 70


def test_provider_auto(monkeypatch):
    cfg = config.load()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("SCORER", "")
    assert virality_scorer.scorer_provider(cfg) == "groq"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    assert virality_scorer.scorer_provider(cfg) == "claude"


def test_groq_scoring_merges_windows(monkeypatch):
    """Fake Groq client: every window returns one candidate; scoring must merge, snap and dedupe."""
    import types

    import groq

    calls = []

    class FakeCompletions:
        def create(self, **kw):
            calls.append(kw)
            assert kw["response_format"]["json_schema"]["strict"] is True
            text = kw["messages"][0]["content"]
            first = float(text.split("<transcript>\n[")[1].split("]")[0])
            cand = {"variant": "shorts_reels", "start_time": first + 5, "end_time": first + 50,
                    "hook_strength": 80, "emotional_tension": 70, "information_density": 70,
                    "standalone_completeness": 75, "hook_overlay_text": "x", "title": "t", "description": "d",
                    "hashtags": ["a"], "broll_keywords": ["b"], "emphasis_words": ["c"], "reasoning": "r"}
            msg = types.SimpleNamespace(content=json.dumps({"candidates": [cand]}))
            return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg)])

    class FakeGroq:
        def __init__(self, **kw):
            self.chat = types.SimpleNamespace(completions=FakeCompletions())

    monkeypatch.setattr(groq, "Groq", FakeGroq)
    cfg = config.load()
    cfg["scoring"]["groq"]["pause_sec"] = 0
    words = words_for(1200)
    raw = virality_scorer.ask_groq(words, ["shorts_reels"], cfg)
    assert len(raw) == len(calls) > 1
    snapped = [virality_scorer.snap(c, words, 30, 58) for c in raw]
    assert all(s and 30 <= s["end_time"] - s["start_time"] <= 58 for s in snapped)


def test_variants_follow_connected_accounts():
    from vce import cli
    acc = [{"platform": "youtube_shorts", "pipeline_account_id": "p"}, {"platform": "instagram_reels", "pipeline_account_id": "p"}]
    assert cli.variants_for_accounts(acc) == ["shorts_reels"]
    assert set(cli.variants_for_accounts(acc + [{"platform": "tiktok", "pipeline_account_id": "p"}])) == {"tiktok_rewards", "shorts_reels"}
    assert len(cli.variants_for_accounts([])) == 2
