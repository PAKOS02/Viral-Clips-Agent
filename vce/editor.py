"""Editor: 16:9 → 9:16 with face-following reframing, silence jump-cuts, zoom punch-ins,
word-by-word captions, hook overlay, progress bar, grade and loudness → broadcast MP4.

Filter order (times): crop (source-clip time) → select silence cuts → speed → scale/zoom/captions (output time).
"""
from __future__ import annotations

import json
import random
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median

import cv2
from rich.console import Console

from . import captions, config, db

console = Console()
YUNET = config.ROOT / "assets/models/face_detection_yunet_2023mar.onnx"
OUT_W, OUT_H = 1080, 1920


# ── face tracking ─────────────────────────────────────────────
@dataclass
class Sample:
    t: float                                   # seconds from clip start
    faces: list[tuple[float, float, float]]   # (cx, cy, w) normalised 0-1, biggest first


def track_faces(video: Path, start: float, end: float, sample_fps: float = 5.0) -> tuple[list[Sample], int, int]:
    cap = cv2.VideoCapture(str(video))
    src_w, src_h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    step = max(1, round(fps / sample_fps))
    scale = 640 / src_w
    det_w, det_h = 640, int(src_h * scale)
    detector = cv2.FaceDetectorYN.create(str(YUNET), "", (det_w, det_h), 0.6, 0.3, 50)

    cap.set(cv2.CAP_PROP_POS_MSEC, start * 1000)
    samples: list[Sample] = []
    i = 0
    while True:
        t_abs = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
        if t_abs > end or not cap.grab():
            break
        if i % step == 0:
            ok, frame = cap.retrieve()
            if ok:
                _, dets = detector.detect(cv2.resize(frame, (det_w, det_h)))
                faces = []
                for d in (dets if dets is not None else []):
                    x, y, w, h = d[:4]
                    if w / det_w < 0.03:      # ignore tiny background faces
                        continue
                    faces.append(((x + w / 2) / det_w, (y + h / 2) / det_h, w / det_w))
                faces.sort(key=lambda f: -f[2])
                samples.append(Sample(round(t_abs - start, 3), faces))
        i += 1
    cap.release()
    return samples, src_w, src_h


def choose_layout(samples: list[Sample]) -> str:
    if not samples:
        return "no_face"
    with_face = sum(1 for s in samples if s.faces)
    if with_face / len(samples) < 0.3:
        return "no_face"
    two_apart = sum(1 for s in samples if len(s.faces) >= 2 and abs(s.faces[0][0] - s.faces[1][0]) > 0.35)
    return "two_speakers" if two_apart / len(samples) > 0.5 else "one_speaker"


def follow_keyframes(samples: list[Sample], src_w: int, crop_w: int, deadzone: float = 0.07,
                     jump: float = 0.22, pan_sec: float = 0.35) -> list[tuple[float, float]]:
    """Camera centre keyframes [(t, x_left_px)]: hold inside a dead zone, pan on drift, cut on speaker switch."""
    def left(cx: float) -> float:
        return min(max(cx * src_w - crop_w / 2, 0), src_w - crop_w)

    first = next((s.faces[0][0] for s in samples if s.faces), 0.5)
    cam = first
    keys = [(0.0, left(cam))]
    pending = 0
    for s in samples:
        if not s.faces:
            continue
        target = s.faces[0][0]
        delta = abs(target - cam)
        if delta <= deadzone:
            pending = 0
            continue
        pending += 1
        if pending < 2:                       # require 2 consecutive samples: ignore flicker
            continue
        pending = 0
        if delta >= jump:                     # camera switch / other speaker: hard cut
            keys.append((max(s.t - 0.001, keys[-1][0] + 0.001), keys[-1][1]))
            keys.append((s.t, left(target)))
        else:                                 # drift: smooth pan
            keys.append((s.t, keys[-1][1]))
            keys.append((s.t + pan_sec, left(target)))
        cam = target
    return keys[:120]


def piecewise_expr(keys: list[tuple[float, float]]) -> str:
    """ffmpeg expression of t that linearly interpolates between keyframes."""
    if len(keys) == 1:
        return f"{keys[0][1]:.1f}"
    expr = f"{keys[-1][1]:.1f}"
    for (t0, x0), (t1, x1) in reversed(list(zip(keys, keys[1:]))):
        seg = f"{x0:.1f}" if abs(x1 - x0) < 0.5 or t1 - t0 <= 0.002 else \
              f"{x0:.1f}+({x1 - x0:.1f})*(t-{t0:.3f})/{t1 - t0:.3f}"
        expr = f"if(lt(t,{t1:.3f}),{seg},{expr})"
    return expr


# ── timeline: silence cuts + time remapping ───────────────────
@dataclass
class Timeline:
    keep: list[tuple[float, float]]      # clip-relative source intervals kept
    speed: float = 1.0

    def map(self, t: float) -> float:
        """clip-relative source time → output time (None-safe: clamps into nearest kept interval)."""
        out = 0.0
        for a, b in self.keep:
            if t < a:
                return out / self.speed
            if t <= b:
                return (out + t - a) / self.speed
            out += b - a
        return out / self.speed

    @property
    def duration(self) -> float:
        return sum(b - a for a, b in self.keep) / self.speed


def build_timeline(words: list[dict], clip_len: float, min_gap_ms: int, speed: float, pad: float = 0.15) -> Timeline:
    keep, cur_start = [], 0.0
    if min_gap_ms > 0:
        for a, b in zip(words, words[1:]):
            gap = b["s"] - a["e"]
            if gap * 1000 > min_gap_ms:
                keep.append((cur_start, a["e"] + pad))
                cur_start = b["s"] - pad
    keep.append((cur_start, clip_len))
    keep = [(max(0, a), min(clip_len, b)) for a, b in keep if b - a > 0.05]
    return Timeline(keep=keep, speed=speed)


def zoom_intervals(out_words: list[dict], duration: float, every: float, emphasis: set[str]) -> list[tuple[float, float]]:
    """Punch-in windows on output time, snapped to word starts so a zoom never lands mid-word."""
    starts = [w["s"] for w in out_words] or [0.0]

    def snap(t: float) -> float:
        return min(starts, key=lambda s: abs(s - t))

    raw = [(k * every, (k + 1) * every) for k in range(1, int(duration // every), 2)]
    for w in out_words:
        if w["w"].lower().strip(".,!?") in emphasis:
            raw.append((w["s"], w["s"] + 1.2))
    snapped = sorted((snap(a), snap(b) if snap(b) > snap(a) else b) for a, b in raw)
    merged: list[list[float]] = []
    for a, b in snapped:
        if merged and a <= merged[-1][1] + 0.3:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [(a, min(b, duration)) for a, b in merged if b - a >= 0.6]


# ── render ────────────────────────────────────────────────────
@dataclass
class RenderPlan:
    layout: str
    filter_complex: str
    ass_path: Path
    duration: float
    extra_inputs: list[str] = field(default_factory=list)


def render(clip_id: str) -> Path:
    cfg = config.load()
    clip = db.get("clips", "clip_id", clip_id)
    if not clip:
        raise KeyError(clip_id)
    src = db.get("sources", "source_id", clip["source_id"])
    video = Path(src["video_path"])
    cand = clip["data"]
    start, end = clip["start_sec"], clip["end_sec"]
    out = config.data_dir("renders") / f"{clip_id}.mp4"

    all_words = json.loads(Path(src["transcript_path"]).read_text())["words"]
    words = [{**w, "s": w["s"] - start, "e": w["e"] - start}
             for w in all_words if w["s"] >= start - 0.05 and w["e"] <= end + 0.05]

    plan = plan_render(video, start, end, words, cand, cfg, clip_id, cfg["clips"]["variants"][clip["variant"]]["min_sec"])
    r = cfg["render"]
    cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(video),
           *plan.extra_inputs,
           "-filter_complex", plan.filter_complex, "-map", "[vout]", "-map", "[aout]",
           "-c:v", r["video_codec"], "-preset", r["preset"], "-crf", str(r["crf"]), "-profile:v", "high",
           "-pix_fmt", "yuv420p", "-r", str(r["fps"]),
           "-c:a", "aac", "-b:a", r["audio_bitrate"], "-ar", "48000",
           "-movflags", "+faststart", str(out)]
    log = config.data_dir("logs") / f"{clip_id}.ffmpeg.txt"
    log.write_text(" ".join(cmd))
    console.print(f"rendering {clip_id} ({plan.layout}, {plan.duration:.1f}s)")
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        db.upsert("clips", "clip_id", {"clip_id": clip_id, "status": "failed"})
        raise RuntimeError(f"ffmpeg failed for {clip_id}: {res.stderr[-1500:]}")
    check = verify(out, clip["variant"], cfg)
    db.upsert("clips", "clip_id", {"clip_id": clip_id, "render_path": str(out), "status": "rendered",
                                   "data": {**cand, "layout": plan.layout, "render_check": check}})
    return out


def plan_render(video: Path, start: float, end: float, words: list[dict], cand: dict, cfg: dict,
                clip_id: str, min_sec: float = 0.0) -> RenderPlan:
    enh, rf = cfg["enhancements"], cfg["reframe"]
    samples, src_w, src_h = track_faces(video, start, end, rf["sample_fps"])
    layout = choose_layout(samples)

    speed = float(enh["speed"]["factor"] or 1.0)
    tl = build_timeline(words, end - start, int(enh["speed"].get("remove_silences_over_ms") or 0), speed)
    if tl.duration < min_sec + 0.5:       # cuts would drop a TikTok clip under 61s: keep the pauses
        tl = build_timeline(words, end - start, 0, speed)
    if tl.duration < min_sec + 0.5:
        tl = build_timeline(words, end - start, 0, 1.0)
    out_words = [{**w, "s": tl.map(w["s"]), "e": tl.map(w["e"])} for w in words]
    out_words = [w for w in out_words if w["e"] > w["s"]]

    ass_path = config.data_dir("renders") / f"{clip_id}.ass"
    ass_path.write_text(captions.build_ass(out_words, cfg, cand.get("hook_overlay_text", "")))

    # 1) reframe in source-clip time
    crop_h = src_h - src_h % 2
    crop_w = int(crop_h * 9 / 16) // 2 * 2
    if layout == "one_speaker" and src_w > crop_w:
        x_expr = piecewise_expr(follow_keyframes(samples, src_w, crop_w))
        v = f"[0:v]fps={cfg['render']['fps']},crop=w={crop_w}:h={crop_h}:x='{x_expr}':y=0,scale={OUT_W}:{OUT_H},setsar=1[framed]"
    elif layout == "two_speakers":
        lx = median(min(s.faces[0][0], s.faces[1][0]) for s in samples if len(s.faces) >= 2)
        rx = median(max(s.faces[0][0], s.faces[1][0]) for s in samples if len(s.faces) >= 2)
        cy = median(s.faces[0][1] for s in samples if s.faces)
        pw = min(src_w // 2, int(src_h * 9 / 8)) // 2 * 2
        ph = int(pw * 8 / 9) // 2 * 2

        def box(cx: float) -> tuple[int, int]:
            x = int(min(max(cx * src_w - pw / 2, 0), src_w - pw))
            y = int(min(max(cy * src_h - ph * 0.42, 0), src_h - ph))
            return x, y
        (x1, y1), (x2, y2) = box(lx), box(rx)
        v = (f"[0:v]fps={cfg['render']['fps']},split[l][r];"
             f"[l]crop={pw}:{ph}:{x1}:{y1},scale={OUT_W}:{OUT_H // 2}[top];"
             f"[r]crop={pw}:{ph}:{x2}:{y2},scale={OUT_W}:{OUT_H // 2}[bot];"
             f"[top][bot]vstack,setsar=1[framed]")
    else:
        v = (f"[0:v]fps={cfg['render']['fps']},split[bg][fg];"
             f"[bg]scale={OUT_W}:{OUT_H}:force_original_aspect_ratio=increase,crop={OUT_W}:{OUT_H},boxblur=24:6[bgb];"
             f"[fg]scale={OUT_W}:-2[fgs];[bgb][fgs]overlay=(W-w)/2:(H-h)/2,setsar=1[framed]")

    # 2) silence cuts + speed
    sel = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in tl.keep)
    v += f";[framed]select='{sel}',setpts=N/FRAME_RATE/TB"
    a = f"[0:a]aselect='{sel}',asetpts=N/SR/TB"
    if speed != 1.0:
        v += f",setpts=PTS/{speed}"
        a += f",atempo={speed}"

    # 3) grade
    lut = config.ROOT / enh["color_grade"]["lut"]
    if enh["color_grade"]["enabled"]:
        v += f",lut3d='{lut}'" if lut.exists() else ",eq=contrast=1.06:saturation=1.15:gamma=0.98,unsharp=5:5:0.4"
    v += "[graded]"

    # 4) zoom punch-ins (output time)
    if enh["zoom_cuts"]["enabled"]:
        z = enh["zoom_cuts"]["scale_range"][1]
        zw, zh = int(OUT_W * z) // 2 * 2, int(OUT_H * z) // 2 * 2
        emphasis = {e.lower() for e in cand.get("emphasis_words", [])} if enh["zoom_cuts"]["on_emphasis_words"] else set()
        zones = zoom_intervals(out_words, tl.duration, enh["zoom_cuts"]["every_sec"], emphasis)
        if zones and layout != "two_speakers":
            en = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in zones)
            v += (f";[graded]split[base][zsrc];[zsrc]scale={zw}:{zh},crop={OUT_W}:{OUT_H}:{(zw - OUT_W) // 2}:{int((zh - OUT_H) * 0.35)}[zoomed];"
                  f"[base][zoomed]overlay=enable='{en}'[graded2]")
        else:
            v += ";[graded]null[graded2]"
    else:
        v += ";[graded]null[graded2]"

    # 5) captions + progress bar
    fonts = config.ROOT / "assets/fonts"
    v += f";[graded2]ass='{ass_path}':fontsdir='{fonts}'"
    pb = enh["progress_bar"]
    if pb["enabled"]:
        color = pb["color"].replace("#", "0x")
        v += f",drawbox=x=0:y=0:w='iw*t/{tl.duration:.3f}':h={pb['height_px']}:color={color}@1:t=fill"
    v += "[vout]"

    # audio: loudness (+ optional ducked music)
    extra: list[str] = []
    lufs = cfg["render"]["loudness_lufs"]
    music = enh["music"]
    tracks = sorted((config.ROOT / music["dir"]).glob("*.mp3")) if music["enabled"] else []
    if tracks:
        extra = ["-stream_loop", "-1", "-i", str(random.choice(tracks))]
        a += (f",loudnorm=I={lufs}:TP=-1.5:LRA=11,asplit[voice][side];"
              f"[1:a]volume={music['volume_db']}dB[mus];[mus][side]sidechaincompress=threshold=0.03:ratio=8:release=400[duck];"
              f"[voice][duck]amix=inputs=2:duration=first:normalize=0[aout]")
    else:
        a += f",loudnorm=I={lufs}:TP=-1.5:LRA=11[aout]"
    return RenderPlan(layout, v + ";" + a, ass_path, tl.duration, extra)


def verify(path: Path, variant: str, cfg: dict) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate:format=duration",
                          "-of", "json", str(path)], capture_output=True, text=True).stdout
    info = json.loads(out)
    vstream = next(s for s in info["streams"] if s["codec_type"] == "video")
    dur = float(info["format"]["duration"])
    v = cfg["clips"]["variants"][variant]
    check = {"width": vstream["width"], "height": vstream["height"], "duration": round(dur, 2),
             "has_audio": any(s["codec_type"] == "audio" for s in info["streams"]),
             "duration_ok": v["min_sec"] <= dur <= v["max_sec"] + 0.5}
    if not check["duration_ok"]:
        console.print(f"[yellow]warning: {path.name} is {dur:.1f}s, outside {v['min_sec']}-{v['max_sec']}s "
                      "(silence cuts shortened it; widen the cut or lower remove_silences_over_ms)[/]")
    return check
