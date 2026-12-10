"""Party-mode controller: call to activate; stop sending when WLED effect changes.

Party is inactive by default. Calling party (add-on start, HTTP re-arm, or MQTT)
activates it. While inactive, audio-sync packets must not be transmitted.
When active, the controller remembers the WLED effect in use. If a later poll
sees a different effect (user changed WLED), party clears itself and stops
sending — without changing the user's chosen effect back.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Optional

log = logging.getLogger(__name__)


class PartyController:
    """Thread-safe party-active flag with WLED effect watch."""

    def __init__(
        self,
        *,
        get_effect: Optional[Callable[[], Optional[int]]] = None,
        poll_interval_s: float = 2.0,
        on_state_change: Optional[Callable[[bool, Optional[int], str], None]] = None,
    ) -> None:
        self._get_effect = get_effect
        self._poll_interval_s = max(0.2, float(poll_interval_s))
        self._on_state_change = on_state_change
        self._lock = threading.RLock()
        self._active = False
        self._party_fx: Optional[int] = None
        self._stop_reason = "inactive_default"
        self._watcher: Optional[threading.Thread] = None
        self._stop_watcher = threading.Event()

    @property
    def active(self) -> bool:
        with self._lock:
            return self._active

    @property
    def party_fx(self) -> Optional[int]:
        with self._lock:
            return self._party_fx

    @property
    def stop_reason(self) -> str:
        with self._lock:
            return self._stop_reason

    def should_send(self) -> bool:
        """True only while party is active (dry_run is enforced separately)."""
        return self.active

    def call_party(self, party_fx: Optional[int] = None) -> int:
        """Activate party mode. Remembers party_fx (or snapshots WLED now).

        Returns the remembered fx id (may be -1 if unknown / unavailable).
        """
        fx = party_fx
        if fx is None and self._get_effect is not None:
            try:
                fx = self._get_effect()
            except Exception as exc:  # noqa: BLE001
                log.warning("party snapshot effect failed: %s", exc)
                fx = None
        if fx is None:
            remembered = -1
        else:
            remembered = int(fx)

        with self._lock:
            self._active = True
            self._party_fx = remembered if remembered >= 0 else None
            self._stop_reason = "active"
            active = True
            party_fx_out = self._party_fx

        log.info("party called: active=True party_fx=%s", party_fx_out)
        self._emit(active, party_fx_out, "active")
        self._ensure_watcher()
        return remembered

    def stop_party(self, reason: str = "stopped") -> None:
        """Deactivate party. Does not modify WLED effects."""
        with self._lock:
            was = self._active
            self._active = False
            self._stop_reason = reason
            party_fx = self._party_fx
        if was:
            log.info("party stopped: reason=%s (left WLED effect alone)", reason)
            self._emit(False, party_fx, reason)

    def check_effect_once(self) -> bool:
        """Poll WLED once. If effect differs from party_fx, stop party.

        If party is active but party_fx was unknown at call time, latch the first
        successful read as the baseline, then watch for later changes.

        Returns True if still active after the check.
        """
        with self._lock:
            if not self._active:
                return False
            expected = self._party_fx

        if self._get_effect is None:
            return self.active

        try:
            current = self._get_effect()
        except Exception as exc:  # noqa: BLE001
            log.warning("party effect poll failed: %s", exc)
            return self.active

        if current is None:
            return self.active

        if expected is None:
            with self._lock:
                if self._active and self._party_fx is None:
                    self._party_fx = int(current)
                    log.info("party latched baseline fx=%s", self._party_fx)
            return self.active

        if int(current) != int(expected):
            log.info(
                "WLED effect changed %s -> %s; stopping party send",
                expected,
                current,
            )
            self.stop_party(reason="effect_changed")
            return False
        return True

    def start_watcher(self) -> None:
        self._ensure_watcher()

    def stop_watcher(self) -> None:
        self._stop_watcher.set()
        watcher = self._watcher
        if watcher and watcher.is_alive() and watcher is not threading.current_thread():
            watcher.join(timeout=2.0)
        self._watcher = None

    def _ensure_watcher(self) -> None:
        if self._get_effect is None:
            return
        if self._watcher is not None and self._watcher.is_alive():
            return
        self._stop_watcher.clear()
        self._watcher = threading.Thread(
            target=self._watch_loop,
            name="party-effect-watch",
            daemon=True,
        )
        self._watcher.start()

    def _watch_loop(self) -> None:
        while not self._stop_watcher.is_set():
            if self.active:
                self.check_effect_once()
            self._stop_watcher.wait(self._poll_interval_s)

    def _emit(self, active: bool, party_fx: Optional[int], reason: str) -> None:
        if self._on_state_change is None:
            return
        try:
            self._on_state_change(active, party_fx, reason)
        except Exception as exc:  # noqa: BLE001
            log.warning("party on_state_change failed: %s", exc)


def snapshot_segment_fx(state: dict) -> Optional[int]:
    """Extract main segment fx from a WLED /json/state payload."""
    if not isinstance(state, dict):
        return None
    seg = state.get("seg")
    if isinstance(seg, list) and seg:
        first = seg[0]
        if isinstance(first, dict) and "fx" in first:
            return int(first["fx"])
    if isinstance(seg, dict) and "fx" in seg:
        return int(seg["fx"])
    return None
