"""POST effect / palette / intensity to WLED /json/state.

Does NOT touch AudioReactive receive mode or sync port — only segment fx/pal/ix/col.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from typing import Any, Optional

log = logging.getLogger(__name__)


class WLEDClient:
    def __init__(self, ip: str, enabled: bool = False, timeout: float = 3.0) -> None:
        self.ip = ip
        self.enabled = enabled
        self.timeout = timeout
        self.base = f"http://{ip}"

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled

    def post_state(self, payload: dict[str, Any]) -> bool:
        if not self.enabled:
            log.info("WLED control dry (apply_wled_controls=false): %s", payload)
            return False
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base}/json/state",
            data=data,
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = resp.read()
            log.info("WLED state ok: %s -> %s", payload, body[:200])
            return True
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            log.warning("WLED state POST failed: %s", exc)
            return False

    def set_effect(self, fx_id: int) -> bool:
        return self.post_state({"seg": {"fx": int(fx_id)}})

    def set_palette_and_intensity(
        self,
        colors: list[list[int]],
        intensity: Optional[int] = None,
        palette: int = 5,
    ) -> bool:
        seg: dict[str, Any] = {"col": colors, "pal": int(palette)}
        if intensity is not None:
            seg["ix"] = int(max(0, min(255, intensity)))
        return self.post_state({"seg": seg})

    def get_state(self) -> Optional[dict[str, Any]]:
        """GET /json/state (read-only). Works even when apply_wled_controls is false."""
        req = urllib.request.Request(
            f"{self.base}/json/state",
            method="GET",
            headers={"Accept": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = resp.read()
            return json.loads(body.decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            log.warning("WLED state GET failed: %s", exc)
            return None

    def get_segment_fx(self, segment_index: int = 0) -> Optional[int]:
        """Return the fx id of one segment, or None if unavailable."""
        state = self.get_state()
        if not state:
            return None
        seg = state.get("seg")
        if isinstance(seg, list):
            if segment_index < 0 or segment_index >= len(seg):
                return None
            entry = seg[segment_index]
            if isinstance(entry, dict) and "fx" in entry:
                return int(entry["fx"])
            return None
        if isinstance(seg, dict) and "fx" in seg:
            return int(seg["fx"])
        return None
