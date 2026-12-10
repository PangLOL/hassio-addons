"""Subscribe to Shairport Sync MQTT metadata topics.

Does NOT enable MQTT on the AirPlay 2 add-on. That switch stays off until the
user flips it. This module only subscribes; if the broker or topics are silent,
it logs clearly and keeps running (audio sync still works).

Parsed topics under the configured prefix (default airplay2):
  artist, album, title, genre, cover (binary), play_start, play_end,
  active_start, active_end

Genre core code is asgn; parsed topic is `genre`.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

log = logging.getLogger(__name__)

try:
    import paho.mqtt.client as mqtt_mod
except ImportError:  # pragma: no cover
    mqtt_mod = None  # type: ignore


@dataclass
class TrackMeta:
    title: str = ""
    artist: str = ""
    album: str = ""
    genre: str = ""
    cover: bytes = field(default_factory=bytes)


OnSessionStart = Callable[[], None]
OnTrack = Callable[[TrackMeta], None]
OnSessionEnd = Callable[[], None]
OnPartyCommand = Callable[[bytes], None]


def _make_client(client_id: str = "wled-audio-sync-bridge"):
    if mqtt_mod is None:
        return None
    # paho-mqtt 2.x uses CallbackAPIVersion; 1.x does not.
    if hasattr(mqtt_mod, "CallbackAPIVersion"):
        return mqtt_mod.Client(
            callback_api_version=mqtt_mod.CallbackAPIVersion.VERSION1,
            client_id=client_id,
        )
    return mqtt_mod.Client(client_id=client_id)


class MetadataMQTT:
    def __init__(
        self,
        host: str,
        port: int = 1883,
        username: str = "",
        password: str = "",
        topic_prefix: str = "airplay2",
        on_session_start: Optional[OnSessionStart] = None,
        on_track: Optional[OnTrack] = None,
        on_session_end: Optional[OnSessionEnd] = None,
        on_party_command: Optional[OnPartyCommand] = None,
        silence_warn_s: float = 60.0,
    ) -> None:
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.topic_prefix = topic_prefix.rstrip("/")
        self.on_session_start = on_session_start
        self.on_track = on_track
        self.on_session_end = on_session_end
        self.on_party_command = on_party_command
        self.silence_warn_s = silence_warn_s
        self._client = None
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._last_message_at = 0.0
        self._pending = TrackMeta()
        self._got_message = False
        self._warn_logged = False

    def _topic(self, name: str) -> str:
        return f"{self.topic_prefix}/{name}"

    def start(self) -> bool:
        if mqtt_mod is None:
            log.error("paho-mqtt not installed; metadata subscription disabled")
            return False
        if not self.host:
            log.warning(
                "MQTT host empty — metadata/artwork/genre/session hooks idle. "
                "Audio sync still runs. Enable MQTT on the AirPlay 2 add-on later "
                "and set mqtt_host (or rely on services: mqtt:want)."
            )
            return False

        client = _make_client()
        self._client = client
        if self.username:
            client.username_pw_set(self.username, self.password or None)

        def on_connect(client, userdata, flags, rc):  # noqa: ANN001
            log.info(
                "MQTT connected host=%s rc=%s; subscribing under %s/#",
                self.host,
                rc,
                self.topic_prefix,
            )
            for name in (
                "artist",
                "album",
                "title",
                "genre",
                "cover",
                "play_start",
                "play_end",
                "active_start",
                "active_end",
            ):
                client.subscribe(self._topic(name))
            # Bridge-owned re-arm topic (does not touch AirPlay 2 add-on config).
            client.subscribe(f"{self.topic_prefix}/bridge/party/set")

        def on_message(client, userdata, msg):  # noqa: ANN001
            self._handle_message(msg.topic, msg.payload)

        client.on_connect = on_connect
        client.on_message = on_message
        try:
            client.connect(self.host, self.port, keepalive=60)
        except OSError as exc:
            log.warning(
                "MQTT connect failed (%s:%s): %s. "
                "Broker unreachable or AirPlay add-on MQTT still off. "
                "Audio sync continues; now-playing/genre/palette wait for metadata.",
                self.host,
                self.port,
                exc,
            )
            return False

        self._last_message_at = time.time()
        self._thread = threading.Thread(target=self._loop, name="metadata-mqtt", daemon=True)
        self._thread.start()
        return True

    def _loop(self) -> None:
        assert self._client is not None
        self._client.loop_start()
        try:
            while not self._stop.wait(10.0):
                if not self._got_message and (time.time() - self._last_message_at) >= self.silence_warn_s:
                    if not self._warn_logged:
                        log.warning(
                            "MQTT topics under %s/# are silent for %.0fs. "
                            "Likely cause: AirPlay 2 add-on MQTT enabled=no / "
                            "mqtt_publish_cover=no. Do not change that add-on from "
                            "this bridge — enable it yourself when ready.",
                            self.topic_prefix,
                            self.silence_warn_s,
                        )
                        self._warn_logged = True
        finally:
            self._client.loop_stop()
            try:
                self._client.disconnect()
            except Exception:  # noqa: BLE001
                pass

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5)

    def publish(self, topic: str, payload: str, retain: bool = True) -> None:
        if self._client is None:
            return
        self._client.publish(topic, payload, retain=retain)

    def _decode_text(self, payload: bytes) -> str:
        return payload.decode("utf-8", "replace").strip()

    def _emit_track(self, reason: str) -> None:
        log.info(
            "%s title=%r artist=%r album=%r genre=%r cover=%sB",
            reason,
            self._pending.title,
            self._pending.artist,
            self._pending.album,
            self._pending.genre,
            len(self._pending.cover),
        )
        if self.on_track:
            self.on_track(
                TrackMeta(
                    title=self._pending.title,
                    artist=self._pending.artist,
                    album=self._pending.album,
                    genre=self._pending.genre,
                    cover=self._pending.cover,
                )
            )

    def _handle_message(self, topic: str, payload: bytes) -> None:
        self._got_message = True
        self._last_message_at = time.time()
        self._warn_logged = False
        suffix = topic[len(self.topic_prefix) + 1 :] if topic.startswith(self.topic_prefix + "/") else topic
        log.debug("MQTT %s (%s bytes)", suffix, len(payload))

        if suffix == "bridge/party/set":
            if self.on_party_command:
                self.on_party_command(payload)
            return
        if suffix == "active_start":
            log.info("AirPlay session active_start")
            if self.on_session_start:
                self.on_session_start()
            return
        if suffix == "active_end":
            log.info("AirPlay session active_end")
            if self.on_session_end:
                self.on_session_end()
            return
        if suffix == "play_start":
            # Track prep starts the moment metadata for this track is in hand.
            self._emit_track("play_start")
            return
        if suffix == "play_end":
            return
        if suffix == "title":
            self._pending.title = self._decode_text(payload)
            self._emit_track("title")
            return
        if suffix == "artist":
            self._pending.artist = self._decode_text(payload)
            self._emit_track("artist")
            return
        if suffix == "album":
            self._pending.album = self._decode_text(payload)
            self._emit_track("album")
            return
        if suffix == "genre":
            self._pending.genre = self._decode_text(payload)
            self._emit_track("genre")
            return
        if suffix == "cover":
            self._pending.cover = payload or b""
            # Artwork often arrives after play_start — apply as soon as it lands.
            if self._pending.cover:
                self._emit_track("cover")
            return
