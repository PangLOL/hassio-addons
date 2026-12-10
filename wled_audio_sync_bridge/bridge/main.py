"""Main AirPlay → WLED audio-sync bridge."""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import time
from typing import Optional

from .audio_sync import (
    AudioSyncSender,
    parec_frames,
    resolve_monitor_source,
    simulated_frames,
)
from .artwork_palette import dominant_colors
from .effect_picker import EffectPicker
from .genre_intensity import intensity_for_genre
from .ha_entities import HAEntities
from .metadata_mqtt import MetadataMQTT, TrackMeta
from .party_control import (
    DEFAULT_PORT,
    PartyHTTPServer,
    parse_party_command,
    publish_party_ha_state,
)
from .party_mode import PartyController
from .wled_http import WLEDClient

log = logging.getLogger(__name__)


def setup_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stdout,
    )


class Bridge:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        state_path = args.state_path
        self.effects = EffectPicker(state_path=state_path)
        self.wled = WLEDClient(args.gledopto_ip, enabled=args.apply_wled_controls)
        self.party = PartyController(
            get_effect=self.wled.get_segment_fx,
            poll_interval_s=args.party_poll_interval,
            on_state_change=self._on_party_state,
        )
        self.audio = AudioSyncSender(
            multicast=args.multicast,
            port=args.port,
            dry_run=args.dry_run,
            gledopto_ip=args.gledopto_ip,
            should_send=self.party.should_send,
        )
        self.ha = HAEntities(
            mqtt_topic_prefix=f"{args.mqtt_topic.rstrip('/')}/bridge",
        )
        self.meta: Optional[MetadataMQTT] = None
        self.party_http: Optional[PartyHTTPServer] = None
        self._stop = False
        self._last_track_key: Optional[tuple] = None

    def _on_party_state(self, active: bool, party_fx: Optional[int], reason: str) -> None:
        publish_party_ha_state(
            self.ha,
            active=active,
            party_fx=party_fx,
            reason=reason,
        )

    def call_party(self) -> int:
        """Activate party: pick/apply calm effect when controls enabled, else snapshot."""
        party_fx: Optional[int] = None
        if self.args.apply_wled_controls:
            choice = self.effects.on_session_start()
            self.wled.set_effect(choice.fx_id)
            party_fx = choice.fx_id
        else:
            # Do not change WLED; remember whatever is on the strip now.
            party_fx = self.wled.get_segment_fx()
            log.info(
                "party call without apply_wled_controls; snapshot fx=%s",
                party_fx,
            )
        return self.party.call_party(party_fx=party_fx)

    def on_session_start(self) -> None:
        # AirPlay session start also (re)arms party so a new cast resumes sending.
        self.call_party()

    def on_session_end(self) -> None:
        self.ha.clear()
        self._last_track_key = None

    def on_track(self, track: TrackMeta) -> None:
        """Per-track prep: HA entities, genre → ix, artwork → palette colors."""
        key = (track.title, track.artist, track.album, track.genre, len(track.cover))
        self.ha.update_track(
            title=track.title,
            artist=track.artist,
            album=track.album,
            genre=track.genre,
        )
        ix = intensity_for_genre(track.genre)
        log.info("genre %r -> intensity ix=%s", track.genre, ix)

        if track.cover:
            colors = dominant_colors(track.cover, count=3)
            self.ha.update_artwork(True, colors)
            if self.party.active:
                self.wled.set_palette_and_intensity(colors, intensity=ix, palette=5)
        else:
            self.ha.update_artwork(False, [])
            if self.party.active:
                self.wled.post_state({"seg": {"ix": ix}})

        self._last_track_key = key

    def _on_party_mqtt(self, payload: bytes) -> None:
        cmd = parse_party_command(payload)
        if cmd == "start":
            self.call_party()
        elif cmd == "stop":
            self.party.stop_party(reason="mqtt_stop")

    def start_metadata(self) -> None:
        host = self.args.mqtt_host
        if not host:
            host = os.environ.get("MQTT_HOST", "")

        def mqtt_publish(topic, payload, retain=True):  # noqa: ANN001
            if self.meta:
                self.meta.publish(topic, payload, retain=retain)

        self.ha.mqtt_publish = mqtt_publish
        self.meta = MetadataMQTT(
            host=host,
            port=self.args.mqtt_port,
            username=self.args.mqtt_username,
            password=self.args.mqtt_password,
            topic_prefix=self.args.mqtt_topic,
            on_session_start=self.on_session_start,
            on_track=self.on_track,
            on_session_end=self.on_session_end,
            on_party_command=self._on_party_mqtt,
        )
        ok = self.meta.start()
        if not ok:
            log.warning(
                "Metadata MQTT not active. Prerequisites (unchanged by this add-on): "
                "AirPlay 2 add-on MQTT is currently enabled=no and mqtt_publish_cover=no. "
                "Enable those yourself later for now-playing, artwork palette, genre intensity, "
                "and session effect randomization. Party re-arm still works via HTTP "
                "(/party/start) or by restarting this add-on."
            )

    def start_party_http(self) -> None:
        if self.args.party_http_port <= 0:
            log.info("party HTTP control disabled (port<=0)")
            return
        self.party_http = PartyHTTPServer(
            self.party,
            port=self.args.party_http_port,
            on_call=self.call_party,
        )
        try:
            self.party_http.start()
        except OSError as exc:
            log.warning("party HTTP control failed to bind: %s", exc)
            self.party_http = None

    def run_audio(self) -> int:
        source = self.args.source
        if source == "simulate":
            frames = simulated_frames(self.args.seconds)
            return self.audio.run_frames(
                frames,
                simulate_pace=True,
                max_packets=self.args.max_packets,
            )

        resolved = resolve_monitor_source(source)
        log.info("monitor source configured=%r resolved=%r", source, resolved)
        frames = parec_frames(resolved)
        self.audio.start()
        try:
            for frame in frames:
                if self._stop:
                    break
                self.audio.process_frame(frame)
                if self.args.max_packets and self.audio.packets_sent >= self.args.max_packets:
                    break
        finally:
            self.audio.stop()
        return self.audio.packets_sent

    def stop(self, *_args) -> None:
        self._stop = True
        if self.meta:
            self.meta.stop()
        self.party.stop_watcher()
        if self.party_http:
            self.party_http.stop()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="AirPlay → WLED Audio Sync bridge")
    p.add_argument("--source", default="auto", help="PulseAudio monitor, 'auto', or 'simulate'")
    p.add_argument("--multicast", default="239.0.0.1")
    p.add_argument("--port", type=int, default=11988)
    p.add_argument("--gledopto-ip", default="192.168.0.142")
    p.add_argument("--dry-run", action="store_true", default=True)
    p.add_argument("--no-dry-run", action="store_true", help="Send multicast packets")
    p.add_argument("--apply-wled-controls", action="store_true", default=False)
    p.add_argument("--seconds", type=float, default=1.0, help="Simulate duration")
    p.add_argument("--max-packets", type=int, default=0)
    p.add_argument("--mqtt-host", default="")
    p.add_argument("--mqtt-port", type=int, default=1883)
    p.add_argument("--mqtt-username", default="")
    p.add_argument("--mqtt-password", default="")
    p.add_argument("--mqtt-topic", default="airplay2")
    p.add_argument("--state-path", default="/data/effect_picker_state.json")
    p.add_argument("--party-http-port", type=int, default=DEFAULT_PORT)
    p.add_argument("--party-poll-interval", type=float, default=2.0)
    p.add_argument(
        "--no-auto-party",
        action="store_true",
        help="Do not call party on process start (HTTP/MQTT/session can still arm it)",
    )
    p.add_argument("--verbose", action="store_true")
    return p


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.no_dry_run:
        args.dry_run = False
    elif not args.dry_run and "--dry-run" not in (argv or sys.argv):
        pass
    setup_logging(args.verbose)
    log.info(
        "bridge starting dry_run=%s apply_wled_controls=%s source=%s boot=manual party_default=inactive",
        args.dry_run,
        args.apply_wled_controls,
        args.source,
    )
    bridge = Bridge(args)
    signal.signal(signal.SIGTERM, bridge.stop)
    signal.signal(signal.SIGINT, bridge.stop)
    bridge.start_party_http()
    bridge.start_metadata()
    # Starting the add-on is the primary "call party" action (boot remains manual).
    if not args.no_auto_party:
        bridge.call_party()
    try:
        if args.source == "simulate":
            return 0 if bridge.run_audio() >= 0 else 1
        bridge.run_audio()
        return 0
    finally:
        bridge.stop()
        time.sleep(0.1)


if __name__ == "__main__":
    sys.exit(main())
