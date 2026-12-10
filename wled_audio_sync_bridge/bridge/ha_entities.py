"""Expose now-playing sensors via the Supervisor Home Assistant API.

POST http://supervisor/core/api/states/sensor.<name>
Authorization: Bearer $SUPERVISOR_TOKEN

Requires homeassistant_api: true in the add-on config.yaml.
Also optionally republishes the same fields over MQTT when a broker is available.
"""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request
from typing import Any, Optional

log = logging.getLogger(__name__)

ENTITY_PREFIX = "sensor.airplay_now_playing_"
ENTITY_KEYS = ("title", "artist", "album", "genre", "artwork")


class HAEntities:
    def __init__(
        self,
        base_url: Optional[str] = None,
        token: Optional[str] = None,
        mqtt_publish=None,
        mqtt_topic_prefix: str = "airplay2/bridge",
    ) -> None:
        self.base_url = (base_url or os.environ.get("HA_URL") or "http://supervisor/core").rstrip("/")
        self.token = token if token is not None else os.environ.get("SUPERVISOR_TOKEN", "")
        self.mqtt_publish = mqtt_publish
        self.mqtt_topic_prefix = mqtt_topic_prefix.rstrip("/")
        self._state: dict[str, Any] = {
            "title": "",
            "artist": "",
            "album": "",
            "genre": "",
            "artwork": "unavailable",
            "dominant_colors": [],
        }

    def _post_state(self, entity_id: str, state: str, attributes: Optional[dict] = None) -> bool:
        if not self.token:
            log.debug("no SUPERVISOR_TOKEN; skip HA state update for %s", entity_id)
            return False
        url = f"{self.base_url}/api/states/{entity_id}"
        body = {"state": state if state != "" else "unknown", "attributes": attributes or {}}
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            method="POST",
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                resp.read()
            return True
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            log.warning("HA state update failed for %s: %s", entity_id, exc)
            return False

    def _mqtt(self, suffix: str, payload: str, retain: bool = True) -> None:
        if self.mqtt_publish is None:
            return
        try:
            self.mqtt_publish(f"{self.mqtt_topic_prefix}/{suffix}", payload, retain=retain)
        except Exception as exc:  # noqa: BLE001
            log.warning("MQTT republish failed for %s: %s", suffix, exc)

    def update_track(
        self,
        *,
        title: Optional[str] = None,
        artist: Optional[str] = None,
        album: Optional[str] = None,
        genre: Optional[str] = None,
    ) -> None:
        if title is not None:
            self._state["title"] = title
        if artist is not None:
            self._state["artist"] = artist
        if album is not None:
            self._state["album"] = album
        if genre is not None:
            self._state["genre"] = genre

        for key in ("title", "artist", "album", "genre"):
            value = str(self._state.get(key) or "unknown")
            attrs = {
                "friendly_name": f"AirPlay Now Playing {key.title()}",
                "source": "airplay2",
            }
            self._post_state(f"{ENTITY_PREFIX}{key}", value, attrs)
            self._mqtt(key, value)

    def update_artwork(self, available: bool, dominant_colors: Optional[list] = None) -> None:
        self._state["artwork"] = "available" if available else "unavailable"
        if dominant_colors is not None:
            self._state["dominant_colors"] = dominant_colors
        attrs = {
            "friendly_name": "AirPlay Now Playing Artwork",
            "source": "airplay2",
            "dominant_colors": self._state.get("dominant_colors") or [],
        }
        self._post_state(f"{ENTITY_PREFIX}artwork", self._state["artwork"], attrs)
        self._mqtt("artwork", self._state["artwork"])

    def clear(self) -> None:
        self.update_track(title="", artist="", album="", genre="")
        self.update_artwork(False, [])
