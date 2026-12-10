"""PulseAudio capture and WLED Audio Sync v2 multicast packets.

Packet layout matches WLED 0.15 audioreactive/audio_reactive.h (packed, 44 bytes):
  char    header[6];       offset 0   "00002\\0"
  uint8_t reserved1[2];    offset 6
  float   sampleRaw;       offset 8
  float   sampleSmth;      offset 12
  uint8_t samplePeak;      offset 16
  uint8_t reserved2;       offset 17
  uint8_t fftResult[16];   offset 18
  uint16_t reserved3;      offset 34
  float   FFT_Magnitude;   offset 36
  float   FFT_MajorPeak;   offset 40
"""

from __future__ import annotations

import logging
import math
import socket
import struct
import subprocess
import time
from typing import Callable, Iterable, Iterator, Optional

import numpy as np

log = logging.getLogger(__name__)

HEADER = b"00002\0"
PACKET_SIZE = 44
NUM_BANDS = 16
SAMPLE_RATE = 44100
FRAME_SAMPLES = 1024  # ~23 ms at 44.1 kHz
SEND_INTERVAL_S = 0.020
# Healthy music RMS (~0.05–0.3) -> tens to low hundreds, capped at 255.
# Prototype used *100 (too quiet for Puddles volumeRaw > 1 flashes).
LEVEL_SCALE = 900.0
PEAK_THRESHOLD = 0.20


def build_packet(
    sample_raw: float,
    sample_smth: float,
    sample_peak: int,
    bands: list[int],
    magnitude: float,
    major_peak_hz: float,
) -> bytes:
    if len(bands) != NUM_BANDS:
        raise ValueError("need 16 fft bands")
    bands_b = bytes(max(0, min(254, int(b))) for b in bands)
    packet = struct.pack(
        "<6s2xffBB16sHff",
        HEADER,
        float(sample_raw),
        float(sample_smth),
        1 if sample_peak else 0,
        0,
        bands_b,
        0,
        float(magnitude),
        float(major_peak_hz),
    )
    if len(packet) != PACKET_SIZE:
        raise RuntimeError(f"packet size {len(packet)} != {PACKET_SIZE}")
    return packet


def describe(packet: bytes) -> str:
    header = packet[0:6]
    sample_raw, sample_smth = struct.unpack_from("<ff", packet, 8)
    sample_peak = packet[16]
    bands = list(packet[18:34])
    magnitude, major_peak = struct.unpack_from("<ff", packet, 36)
    return (
        f"len={len(packet)} header={header!r} "
        f"sampleRaw={sample_raw:.3f} sampleSmth={sample_smth:.3f} peak={sample_peak} "
        f"fft={bands} magnitude={magnitude:.3f} majorPeakHz={major_peak:.1f}"
    )


def fft_bands(samples: np.ndarray) -> tuple[list[int], float, float]:
    """Hann-windowed rFFT into 16 log-spaced bands (~40 Hz .. 12 kHz)."""
    n = int(samples.shape[0])
    if n == 0:
        return [0] * NUM_BANDS, 0.0, 0.0
    window = 0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(n) / max(1, n - 1))
    windowed = samples * window
    spectrum = np.fft.rfft(windowed)
    mags = np.abs(spectrum) / n
    half = len(mags)

    f_lo, f_hi = 40.0, 12000.0
    edges = [f_lo * (f_hi / f_lo) ** (i / NUM_BANDS) for i in range(NUM_BANDS + 1)]
    bands: list[float] = []
    for b in range(NUM_BANDS):
        k0 = max(1, int(edges[b] * n / SAMPLE_RATE))
        k1 = max(k0 + 1, int(edges[b + 1] * n / SAMPLE_RATE))
        k1 = min(k1, half)
        chunk = mags[k0:k1]
        bands.append(float(np.mean(chunk)) if chunk.size else 0.0)

    if half > 1:
        peak_k = int(np.argmax(mags[1:]) + 1)
    else:
        peak_k = 0
    major_peak_hz = peak_k * SAMPLE_RATE / n
    magnitude = float(mags[peak_k]) if half else 0.0

    top = max(bands) if bands else 0.0
    if top <= 1e-9:
        scaled = [0] * NUM_BANDS
    else:
        scaled = [int(max(0.0, min(254.0, 254.0 * (v / top)))) for v in bands]
    return scaled, magnitude, major_peak_hz


def rms_level(samples: np.ndarray) -> float:
    if samples.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(samples * samples)))


def scale_level(rms: float) -> float:
    return min(255.0, max(0.0, rms * LEVEL_SCALE))


def simulated_frames(seconds: float) -> Iterator[np.ndarray]:
    total = int(seconds / SEND_INTERVAL_S)
    t0 = 0
    for i in range(total):
        amp = 0.35 + 0.35 * math.sin(2 * math.pi * 0.5 * i * SEND_INTERVAL_S)
        t = (t0 + np.arange(FRAME_SAMPLES)) / SAMPLE_RATE
        frame = (amp * np.sin(2 * np.pi * 440.0 * t)).astype(np.float64)
        t0 += FRAME_SAMPLES
        yield frame


def list_pulse_sources() -> list[str]:
    try:
        out = subprocess.check_output(
            ["pactl", "list", "short", "sources"],
            stderr=subprocess.STDOUT,
            text=True,
            timeout=5,
        )
    except (FileNotFoundError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        log.warning("pactl list short sources failed: %s", exc)
        return []
    names: list[str] = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            names.append(parts[1])
    return names


def resolve_monitor_source(configured: str) -> str:
    """Resolve PulseAudio monitor. 'auto' prefers shairport-ish, else default sink monitor, else auto_null.monitor."""
    if configured and configured not in ("auto", "simulate"):
        return configured
    sources = list_pulse_sources()
    log.info("pulse sources: %s", sources or "(none)")
    lower = [s.lower() for s in sources]
    for i, name in enumerate(lower):
        if "shairport" in name and "monitor" in name:
            return sources[i]
    for i, name in enumerate(lower):
        if "shairport" in name:
            return sources[i]
    for i, name in enumerate(lower):
        if name.endswith(".monitor") and "null" not in name:
            return sources[i]
    for i, name in enumerate(lower):
        if name == "auto_null.monitor" or name.endswith("auto_null.monitor"):
            return sources[i]
    return "auto_null.monitor"


def parec_frames(source: str) -> Iterator[np.ndarray]:
    cmd = [
        "parec",
        f"--device={source}",
        "--format=s16le",
        "--rate=44100",
        "--channels=1",
        "--latency-msec=20",
    ]
    log.info("starting parec: %s", " ".join(cmd))
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdout is not None
    nbytes = FRAME_SAMPLES * 2
    try:
        while True:
            raw = proc.stdout.read(nbytes)
            if not raw or len(raw) < nbytes:
                err = proc.stderr.read().decode("utf-8", "replace") if proc.stderr else ""
                raise RuntimeError(f"parec ended: {err.strip()}")
            ints = np.frombuffer(raw, dtype="<i2")
            yield ints.astype(np.float64) / 32768.0
    finally:
        proc.kill()


def open_sender() -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    return sock


class AudioSyncSender:
    """Read frames and emit WLED Audio Sync v2 packets."""

    def __init__(
        self,
        multicast: str = "239.0.0.1",
        port: int = 11988,
        dry_run: bool = True,
        gledopto_ip: str = "192.168.0.142",
        should_send: Optional[Callable[[], bool]] = None,
    ) -> None:
        self.multicast = multicast
        self.port = port
        self.dry_run = dry_run
        self.gledopto_ip = gledopto_ip
        # When set, return False to skip UDP send (party inactive). Dry-run is separate.
        self.should_send = should_send
        self._sock: Optional[socket.socket] = None
        self._smooth = 0.0
        self.packets_sent = 0
        self.packets_skipped_inactive = 0

    def start(self) -> None:
        if not self.dry_run:
            self._sock = open_sender()
        log.info(
            "audio sync mode=%s multicast=%s:%s gledopto_ip=%s (label only; packets are multicast)",
            "dry-run" if self.dry_run else "send",
            self.multicast,
            self.port,
            self.gledopto_ip,
        )

    def stop(self) -> None:
        if self._sock is not None:
            self._sock.close()
            self._sock = None

    def process_frame(self, frame: np.ndarray) -> bytes:
        raw_rms = rms_level(frame)
        raw = scale_level(raw_rms)
        self._smooth = 0.8 * self._smooth + 0.2 * raw
        bands, magnitude, major = fft_bands(frame)
        peak = 1 if raw_rms > PEAK_THRESHOLD else 0
        # Scale magnitude into a useful float range for consumers; keep Hz as-is.
        packet = build_packet(raw, self._smooth, peak, bands, magnitude * LEVEL_SCALE, major)
        party_ok = True if self.should_send is None else bool(self.should_send())
        if not party_ok:
            self.packets_skipped_inactive += 1
            if self.packets_skipped_inactive <= 5 or self.packets_skipped_inactive % 50 == 0:
                log.info("SKIP party_inactive %s", describe(packet))
            return packet
        if self.dry_run:
            if self.packets_sent < 5 or self.packets_sent % 50 == 0:
                log.info("DRY %s", describe(packet))
        else:
            assert self._sock is not None
            self._sock.sendto(packet, (self.multicast, self.port))
            if self.packets_sent < 5 or self.packets_sent % 50 == 0:
                log.info("SENT %s", describe(packet))
        self.packets_sent += 1
        return packet

    def run_frames(
        self,
        frames: Iterable[np.ndarray],
        *,
        simulate_pace: bool = False,
        max_packets: int = 0,
    ) -> int:
        self.start()
        try:
            for frame in frames:
                self.process_frame(frame)
                if max_packets and self.packets_sent >= max_packets:
                    break
                if simulate_pace:
                    time.sleep(SEND_INTERVAL_S)
        finally:
            self.stop()
        log.info("packets=%s", self.packets_sent)
        return self.packets_sent
