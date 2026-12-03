"""Editor: 16:9 → 9:16 reframing (face tracking), animated ASS captions, hook overlay,
zoom cuts, progress bar, grade, loudness normalisation, final MP4 render via FFmpeg.

Contract:
    render(candidate: Candidate, variant: str) -> Path   # data/renders/<clip_id>.mp4
    build_ass(words, style) -> str                       # word-by-word karaoke captions in safe zone
    track_faces(video, start, end) -> CropPlan           # 1-speaker follow / 2-speaker split / blur-fit

Phase 1 scaffold: interface only. Implemented in Phase 2.
"""
from __future__ import annotations
