---
description: Check environment, tools and API keys for the clip pipeline, and fix what's missing
---
Run `.venv/bin/python scripts/doctor.py` (fall back to `python scripts/doctor.py` if there is no venv).

For every FAIL or WARN line:
- Missing tool or package: give the exact install command for this OS and offer to run it.
- Missing key: name the `.env` variable and where to get it (see docs/SETUP.md §2). Never ask me to paste a secret into chat; I put it in `.env` myself.
- No GPU: confirm `TRANSCRIBE_BACKEND=groq`.

End with a one-line verdict: ready to `/process-video`, or the shortest list of what's still blocking.
