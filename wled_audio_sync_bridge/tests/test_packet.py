"""Packet builder: 44 bytes, header 00002."""

from __future__ import annotations

import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bridge.audio_sync import HEADER, PACKET_SIZE, build_packet, describe, simulated_frames, AudioSyncSender
import numpy as np


class PacketTests(unittest.TestCase):
    def test_length_and_header(self):
        bands = list(range(16))
        pkt = build_packet(12.5, 10.0, 1, bands, 1.5, 440.0)
        self.assertEqual(len(pkt), PACKET_SIZE)
        self.assertEqual(len(pkt), 44)
        self.assertEqual(pkt[0:6], HEADER)
        self.assertEqual(pkt[0:5], b"00002")
        self.assertEqual(pkt[5], 0)
        raw, smth = struct.unpack_from("<ff", pkt, 8)
        self.assertAlmostEqual(raw, 12.5, places=3)
        self.assertAlmostEqual(smth, 10.0, places=3)
        self.assertEqual(pkt[16], 1)
        self.assertEqual(list(pkt[18:34]), bands)

    def test_describe(self):
        pkt = build_packet(1.0, 2.0, 0, [0] * 16, 0.0, 0.0)
        text = describe(pkt)
        self.assertIn("len=44", text)
        self.assertIn("00002", text)

    def test_simulate_dry_run_packets(self):
        sender = AudioSyncSender(dry_run=True)
        n = sender.run_frames(simulated_frames(0.2), simulate_pace=False, max_packets=5)
        self.assertEqual(n, 5)


if __name__ == "__main__":
    unittest.main()
