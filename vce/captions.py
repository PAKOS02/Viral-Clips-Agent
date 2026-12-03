"""ASS subtitle builder: word-by-word highlighted captions plus the 3-second hook overlay.

All times passed in are OUTPUT-timeline seconds (after silence cuts and speed change).
"""
from __future__ import annotations

import textwrap


def _ts(t: float) -> str:
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _esc(text: str) -> str:
    return text.replace("\\", "").replace("{", "(").replace("}", ")")


def build_ass(words: list[dict], cfg: dict, hook_text: str = "", width: int = 1080, height: int = 1920) -> str:
    cap, hook = cfg["captions"], cfg["hook_overlay"]
    font = cap["font"]
    y = int(height * cap["vertical_position_pct"] / 100)
    hook_y = int(height * cap["safe_zone"]["top_pct"] / 100) + 150
    margin_l = int(width * cap["safe_zone"]["left_pct"] / 100)
    margin_r = int(width * cap["safe_zone"]["right_pct"] / 100)

    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},{cap['font_size']},{cap['primary_color']},&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,1,0,1,{cap['outline']},3,5,{margin_l},{margin_r},0,1
Style: Hook,{font},72,&H00111111,&H000000FF,&H00FFFFFF,&H00FFFFFF,0,0,0,0,100,100,0,0,3,18,0,5,{margin_l},{margin_r},0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []
    if hook.get("enabled") and hook_text.strip():
        lines = textwrap.wrap(_esc(hook_text.strip().upper()), width=18)[:3]
        events.append(f"Dialogue: 1,{_ts(0)},{_ts(hook['duration_sec'])},Hook,,0,0,0,,"
                      f"{{\\an5\\pos({width // 2},{hook_y})\\fad(80,150)}}" + "\\N".join(lines))

    hl = cap["highlight_color"]
    for chunk in chunk_words(words, cap["max_words_per_line"]):
        texts = [_esc(w["w"].upper().strip(",")) for w in chunk]
        for i, w in enumerate(chunk):
            start = w["s"]
            end = chunk[i + 1]["s"] if i + 1 < len(chunk) else w["e"] + 0.12
            if end <= start:
                continue
            parts = []
            for j, t in enumerate(texts):
                if j == i:
                    parts.append(f"{{\\c{hl}\\fscx100\\fscy100\\t(0,90,\\fscx114\\fscy114)}}{t}{{\\c{cap['primary_color']}\\fscx100\\fscy100}}")
                else:
                    parts.append(t)
            events.append(f"Dialogue: 0,{_ts(start)},{_ts(end)},Cap,,0,0,0,,{{\\an5\\pos({width // 2},{y})}}" + " ".join(parts))
    return head + "\n".join(events) + "\n"


def chunk_words(words: list[dict], max_words: int, max_gap: float = 0.35) -> list[list[dict]]:
    """Group words into short caption lines, breaking on punctuation and pauses."""
    chunks: list[list[dict]] = []
    cur: list[dict] = []
    for w in words:
        if cur and (len(cur) >= max_words or w["s"] - cur[-1]["e"] > max_gap or cur[-1]["w"].endswith((".", "?", "!", ","))):
            chunks.append(cur)
            cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    return chunks
