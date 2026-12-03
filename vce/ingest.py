"""Ingest: download a source we have rights to, then transcribe it with word-level timestamps.

Transcript JSON written to data/transcripts/<source_id>.json:
    {"source_id", "language", "duration", "words": [{"w": str, "s": float, "e": float}]}
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from rich.console import Console

from . import config, db

console = Console()
RIGHTS = {"campaign", "license", "own"}
CHUNK_SEC = 600  # 10 min audio chunks: ~4.8 MB each, under Groq's 25 MB upload cap


@dataclass
class Source:
    source_id: str
    url: str
    rights_basis: str
    campaign_id: str | None = None
    title: str = ""
    video_path: str = ""
    transcript_path: str = ""
    duration: float = 0.0


def source_id_for(url: str) -> str:
    return hashlib.sha1(url.strip().encode()).hexdigest()[:12]


def ingest(url: str, *, rights_basis: str, campaign_id: str | None = None, title: str = "") -> Source:
    if rights_basis not in RIGHTS:
        raise ValueError(f"Refusing source without rights basis (got {rights_basis!r}; need one of {sorted(RIGHTS)}). "
                         "Clip only campaign briefs, licensed footage or your own content.")
    src = Source(source_id=source_id_for(url), url=url, rights_basis=rights_basis, campaign_id=campaign_id, title=title)
    existing = db.get("sources", "source_id", src.source_id)
    if existing and existing.get("transcript_path") and Path(existing["transcript_path"]).exists():
        console.print(f"[dim]already ingested {src.source_id}[/]")
        return Source(**{k: existing[k] for k in asdict(src) if k in existing and existing[k] is not None})

    src.video_path, src.title = download(url, src.source_id, title)
    src.duration = probe_duration(Path(src.video_path))
    db.upsert("sources", "source_id", {**asdict(src), "status": "downloaded"})

    src.transcript_path = str(transcribe(Path(src.video_path), src.source_id))
    db.upsert("sources", "source_id", {**asdict(src), "status": "transcribed"})
    return src


# ── download ──────────────────────────────────────────────────
def download(url: str, source_id: str, title: str = "") -> tuple[str, str]:
    out_dir = config.data_dir("raw")
    target = out_dir / f"{source_id}.mp4"
    if target.exists():
        return str(target), title or source_id

    local = Path(url).expanduser()
    if local.exists():
        shutil.copy(local, target)
        return str(target), title or local.stem

    import yt_dlp

    opts = {
        "outtmpl": str(out_dir / f"{source_id}.%(ext)s"),
        "format": "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]/b",
        "merge_output_format": "mp4",
        "quiet": True,
        "noprogress": True,
    }
    if cookies := config.env("YTDLP_COOKIES_FILE"):
        opts["cookiefile"] = cookies
    console.print(f"downloading {url}")
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
    if not target.exists():  # merged into another container; normalise to mp4
        produced = next(out_dir.glob(f"{source_id}.*"))
        _run(["ffmpeg", "-y", "-v", "error", "-i", str(produced), "-c", "copy", str(target)])
        produced.unlink()
    return str(target), title or info.get("title") or source_id


def probe_duration(path: Path) -> float:
    out = _run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)])
    return float(out.strip() or 0)


# ── transcription ─────────────────────────────────────────────
def transcribe(video: Path, source_id: str) -> Path:
    out = config.data_dir("transcripts") / f"{source_id}.json"
    if out.exists():
        return out
    backend = config.env("TRANSCRIBE_BACKEND", "groq")
    console.print(f"transcribing with {backend}")
    if backend == "groq":
        words, lang = _transcribe_groq(video)
    elif backend == "local":
        words, lang = _transcribe_local(video)
    else:
        raise ValueError(f"TRANSCRIBE_BACKEND must be groq or local, got {backend!r}")
    out.write_text(json.dumps({"source_id": source_id, "language": lang,
                               "duration": probe_duration(video), "words": words}))
    console.print(f"[green]{len(words)} words[/]")
    return out


def _transcribe_groq(video: Path) -> tuple[list[dict], str]:
    from groq import Groq

    client = Groq()  # GROQ_API_KEY
    total = probe_duration(video)
    words: list[dict] = []
    lang = ""
    with tempfile.TemporaryDirectory() as tmp:
        start = 0.0
        while start < total:
            chunk = Path(tmp) / f"c{int(start)}.mp3"
            _run(["ffmpeg", "-y", "-v", "error", "-ss", str(start), "-t", str(CHUNK_SEC), "-i", str(video),
                  "-vn", "-ac", "1", "-ar", "16000", "-b:a", "64k", str(chunk)])
            resp = client.audio.transcriptions.create(
                file=(chunk.name, chunk.read_bytes()),
                model="whisper-large-v3-turbo",
                response_format="verbose_json",
                timestamp_granularities=["word", "segment"],
            )
            data = resp.to_dict() if hasattr(resp, "to_dict") else dict(resp)
            lang = lang or data.get("language", "")
            for w in data.get("words") or []:
                words.append({"w": w["word"].strip(), "s": round(w["start"] + start, 3), "e": round(w["end"] + start, 3)})
            start += CHUNK_SEC
    return _add_punctuation(words), lang


def _transcribe_local(video: Path) -> tuple[list[dict], str]:
    from faster_whisper import WhisperModel

    name = config.env("WHISPER_LOCAL_MODEL", "small")
    gpu = shutil.which("nvidia-smi") is not None
    model = WhisperModel(name, device="cuda" if gpu else "cpu", compute_type="float16" if gpu else "int8")
    segments, info = model.transcribe(str(video), word_timestamps=True, vad_filter=True)
    words = [{"w": w.word.strip(), "s": round(w.start, 3), "e": round(w.end, 3)}
             for seg in segments for w in (seg.words or [])]
    return words, info.language


def _add_punctuation(words: list[dict]) -> list[dict]:
    """Groq word lists can drop punctuation; mark long pauses as sentence ends so cuts snap cleanly."""
    for a, b in zip(words, words[1:]):
        if b["s"] - a["e"] > 0.7 and a["w"] and a["w"][-1] not in ".?!,":
            a["w"] += "."
    return words


def _run(cmd: list[str]) -> str:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"{cmd[0]} failed: {r.stderr.strip()[-800:]}")
    return r.stdout
