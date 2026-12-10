"""Sample dominant colors from album artwork for WLED segment colors + palette 5.

WLED 0.15 color_from_palette: if segment palette == 0, returns the segment's own
color for that slot. Palette ids 2..5 are built from segment colors:
  2 primary only
  3 primary + secondary
  4 primary + secondary + tertiary
  5 primary + secondary (+ tertiary), more distinct

We set segment `col` to three dominant RGB triples and select palette 5 via JSON.
We do NOT upload /paletteN.json files to the Gledopto filesystem.
"""

from __future__ import annotations

import io
import logging
from typing import Optional

from PIL import Image

log = logging.getLogger(__name__)

NEAR_BLACK = 28
NEAR_WHITE = 230


def _is_near_black_or_white(rgb: tuple[int, int, int]) -> bool:
    r, g, b = rgb
    if r <= NEAR_BLACK and g <= NEAR_BLACK and b <= NEAR_BLACK:
        return True
    if r >= NEAR_WHITE and g >= NEAR_WHITE and b >= NEAR_WHITE:
        return True
    return False


def dominant_colors(image_bytes: bytes, count: int = 3) -> list[list[int]]:
    """Return up to `count` dominant RGB colors from artwork bytes.

    Uses Pillow quantize. Skips near-black / near-white when alternatives exist.
    Falls back to remaining colors, then a calm blue default.
    """
    if not image_bytes:
        return [[30, 80, 180], [20, 40, 90], [10, 20, 40]]
    try:
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    except Exception as exc:  # noqa: BLE001 — artwork from MQTT can be anything
        log.warning("artwork decode failed: %s", exc)
        return [[30, 80, 180], [20, 40, 90], [10, 20, 40]]

    # Shrink for speed, then quantize.
    img = img.copy()
    img.thumbnail((64, 64))
    quantized = img.quantize(colors=max(count * 4, 8), method=Image.Quantize.MEDIANCUT)
    palette = quantized.getpalette() or []
    color_counts = quantized.getcolors() or []
    # color_counts: list of (count, palette_index)
    color_counts.sort(key=lambda item: item[0], reverse=True)

    candidates: list[tuple[int, int, int]] = []
    for _, idx in color_counts:
        base = idx * 3
        if base + 2 >= len(palette):
            continue
        rgb = (palette[base], palette[base + 1], palette[base + 2])
        candidates.append(rgb)

    preferred = [c for c in candidates if not _is_near_black_or_white(c)]
    chosen = preferred if preferred else list(candidates)
    while len(chosen) < count:
        chosen.append((30, 80, 180) if not chosen else chosen[-1])
    result = [[int(r), int(g), int(b)] for r, g, b in chosen[:count]]
    log.info("dominant colors: %s", result)
    return result


def wled_palette_payload(colors: list[list[int]], intensity: Optional[int] = None) -> dict:
    """Build a /json/state segment patch: col + pal=5, optionally ix."""
    cols = colors[:3]
    while len(cols) < 3:
        cols.append(cols[-1] if cols else [30, 80, 180])
    seg: dict = {"col": cols, "pal": 5}
    if intensity is not None:
        seg["ix"] = int(max(0, min(255, intensity)))
    return {"seg": seg}
