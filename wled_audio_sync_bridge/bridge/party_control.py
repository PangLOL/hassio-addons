"""HTTP + MQTT ways to call / stop party without making the add-on boot-on.

- HTTP (host network): GET/POST http://<ha-host>:8199/party/start|stop|status
- MQTT: publish ON/OFF (or start/stop) to <mqtt_topic>/bridge/party/set
- Starting the add-on also calls party once at process start.

HA sensor sensor.wled_party_mode is updated via Supervisor API when available.
"""

from __future__ import annotations

import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Optional
from urllib.parse import urlparse

log = logging.getLogger(__name__)

DEFAULT_PORT = 8199


class PartyHTTPServer:
    def __init__(
        self,
        party,
        *,
        host: str = "0.0.0.0",
        port: int = DEFAULT_PORT,
        on_call: Optional[Callable[[], Any]] = None,
    ) -> None:
        self.party = party
        self.host = host
        self.port = port
        self.on_call = on_call
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        party = self.party
        on_call = self.on_call

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args) -> None:  # noqa: A003
                log.debug("party-http " + fmt, *args)

            def _json(self, code: int, payload: dict) -> None:
                body = json.dumps(payload).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _status(self) -> dict:
                return {
                    "active": party.active,
                    "party_fx": party.party_fx,
                    "stop_reason": party.stop_reason,
                }

            def do_GET(self) -> None:  # noqa: N802
                path = urlparse(self.path).path.rstrip("/") or "/"
                if path in ("/party/status", "/status", "/"):
                    self._json(200, self._status())
                    return
                if path == "/party/start":
                    if on_call:
                        on_call()
                    else:
                        party.call_party()
                    self._json(200, self._status())
                    return
                if path == "/party/stop":
                    party.stop_party(reason="http_stop")
                    self._json(200, self._status())
                    return
                self._json(404, {"error": "not_found"})

            def do_POST(self) -> None:  # noqa: N802
                self.do_GET()

        self._httpd = ThreadingHTTPServer((self.host, self.port), Handler)
        self._thread = threading.Thread(
            target=self._httpd.serve_forever,
            name="party-http",
            daemon=True,
        )
        self._thread.start()
        log.info("party HTTP control on %s:%s (/party/start|/stop|/status)", self.host, self.port)

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None


def publish_party_ha_state(
    ha_entities,
    *,
    active: bool,
    party_fx: Optional[int],
    reason: str,
) -> None:
    """Best-effort HA sensor for party mode visibility."""
    if ha_entities is None:
        return
    state = "on" if active else "off"
    attrs = {
        "friendly_name": "WLED Party Mode",
        "party_fx": party_fx,
        "reason": reason,
        "icon": "mdi:party-popper" if active else "mdi:led-strip",
    }
    try:
        ha_entities._post_state("sensor.wled_party_mode", state, attrs)  # noqa: SLF001
        ha_entities._mqtt("party", state)  # noqa: SLF001
    except Exception as exc:  # noqa: BLE001
        log.warning("party HA state publish failed: %s", exc)


def parse_party_command(payload: bytes | str) -> Optional[str]:
    """Return 'start', 'stop', or None from an MQTT / HTTP body."""
    if isinstance(payload, bytes):
        text = payload.decode("utf-8", "replace")
    else:
        text = str(payload)
    text = text.strip().strip('"').lower()
    if text in ("1", "on", "true", "start", "call", "active"):
        return "start"
    if text in ("0", "off", "false", "stop", "end", "inactive"):
        return "stop"
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return parse_party_command(str(data.get("state") or data.get("command") or ""))
    except json.JSONDecodeError:
        pass
    return None
