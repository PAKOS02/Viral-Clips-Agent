#!/usr/bin/env python3
"""Environment check for the Viral Clip Engine.

Prints a table of what is installed and configured, and exits non-zero if
anything required for an MVP run is missing. Safe to run anytime: it only reads.
"""
from __future__ import annotations

import importlib
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OK, WARN, FAIL = "OK  ", "WARN", "FAIL"
results: list[tuple[str, str, str]] = []


def add(status: str, name: str, detail: str) -> None:
    results.append((status, name, detail))


def run(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=15).stdout
    except Exception:
        return ""


def load_env() -> dict[str, str]:
    env = dict(os.environ)
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            line = line.split("#", 1)[0].strip()
            if "=" in line:
                k, v = line.split("=", 1)
                env.setdefault(k.strip(), v.strip())
    return env


def check_system() -> None:
    add(OK, "OS", f"{platform.system()} {platform.release()} ({platform.machine()})")
    v = sys.version_info
    add(OK if (3, 11) <= (v.major, v.minor) < (3, 14) else WARN, "Python",
        f"{v.major}.{v.minor}.{v.micro}" + ("" if v.minor in (11, 12) else "  (3.11/3.12 recommended)"))

    if not shutil.which("ffmpeg"):
        add(FAIL, "ffmpeg", "not on PATH")
    else:
        ver = run(["ffmpeg", "-version"]).splitlines()[0]
        filters = run(["ffmpeg", "-hide_banner", "-filters"])
        encoders = run(["ffmpeg", "-hide_banner", "-encoders"])
        missing = [f for f in ("ass", "lut3d", "zoompan") if f" {f} " not in filters]
        add(FAIL if missing else OK, "ffmpeg", ver + (f"  missing filters: {missing}" if missing else ""))
        add(OK if "libx264" in encoders else FAIL, "libx264", "present" if "libx264" in encoders else "missing")

    if shutil.which("deno") or shutil.which("node"):
        add(OK, "JS runtime", "deno" if shutil.which("deno") else "node (yt-dlp YouTube extraction)")
    else:
        add(WARN, "JS runtime", "install deno: yt-dlp needs it for YouTube")

    gpu = run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"]).strip()
    if gpu:
        add(OK, "GPU", f"{gpu} → use local faster-whisper + h264_nvenc")
    elif platform.system() == "Darwin" and platform.machine() == "arm64":
        add(WARN, "GPU", "Apple Silicon: local whisper is slow; prefer Groq")
    else:
        add(WARN, "GPU", f"none ({os.cpu_count()} CPUs) → set TRANSCRIBE_BACKEND=groq")

    free_gb = shutil.disk_usage(ROOT).free / 1e9
    add(OK if free_gb > 30 else WARN, "Disk free", f"{free_gb:.0f} GB (≈2-4 GB per 2h 1080p source)")


def check_python_pkgs() -> None:
    for mod, label in [("yt_dlp", "yt-dlp"), ("faster_whisper", "faster-whisper"), 
                       ("cv2", "opencv"), ("anthropic", "anthropic"), ("yaml", "pyyaml"), ("httpx", "httpx"),
                       ("groq", "groq")]:
        try:
            m = importlib.import_module(mod)
            add(OK, label, getattr(m, "__version__", None) or getattr(getattr(m, "version", None), "__version__", "installed"))
        except Exception:
            add(FAIL, label, "pip install -r requirements.txt")


def check_keys(env: dict[str, str]) -> None:
    def has(k: str) -> bool:
        return bool(env.get(k, "").strip())

    ant_ok = has("ANTHROPIC_API_KEY") or bool(shutil.which("ant") and "(active)" in run(["ant", "auth", "status"]))
    if ant_ok:
        add(OK, "Clip picker", "Claude (claude-opus-5-5)")
    elif has("GROQ_API_KEY"):
        add(OK, "Clip picker", "free Groq model (add ANTHROPIC_API_KEY later for better picks)")
    else:
        add(FAIL, "Clip picker", "set GROQ_API_KEY (free) or ANTHROPIC_API_KEY")

    backend = env.get("TRANSCRIBE_BACKEND", "groq")
    need = {"groq": "GROQ_API_KEY", "openai": "OPENAI_API_KEY"}.get(backend)
    add(OK if (need is None or has(need)) else FAIL, "Transcription", f"{backend}" + (f" (needs {need})" if need and not has(need) else ""))

    add(OK if has("UPLOAD_POST_API_KEY") else WARN, "Upload-Post",
        "configured" if has("UPLOAD_POST_API_KEY") else "not set: rendering works, publishing is skipped")
    b44 = [k for k in ("BASE44_APP_URL", "PIPELINE_API_KEY") if not has(k)]
    add(WARN if b44 else OK, "Base44 bridge", "configured" if not b44 else f"missing {b44} (needed for `run`, not for `process`)")
    gh = [k for k in ("GITHUB_TOKEN", "GITHUB_REPOSITORY") if not has(k)]
    add(WARN if gh else OK, "Render storage", "GitHub Releases" if not gh else f"missing {gh} (automatic in GitHub Actions)")
    model = ROOT / "assets/models/face_detection_yunet_2023mar.onnx"
    add(OK if model.exists() else FAIL, "Face model", "YuNet present" if model.exists() else "assets/models/face_detection_yunet_2023mar.onnx missing")


def main() -> int:
    env = load_env()
    check_system()
    check_python_pkgs()
    check_keys(env)
    w = max(len(n) for _, n, _ in results)
    for status, name, detail in results:
        print(f"[{status}] {name:<{w}}  {detail}")
    fails = sum(s == FAIL for s, _, _ in results)
    print(f"\n{fails} blocking issue(s)." if fails else "\nAll required checks passed.")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
