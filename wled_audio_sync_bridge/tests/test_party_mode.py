from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bridge.party_mode import PartyController, snapshot_segment_fx
from bridge.party_control import parse_party_command
from bridge.audio_sync import AudioSyncSender, simulated_frames


class PartyModeTests(unittest.TestCase):
    def test_inactive_by_default(self):
        fx = {"value": 134}

        def get_effect():
            return fx["value"]

        party = PartyController(get_effect=get_effect, poll_interval_s=0.2)
        self.assertFalse(party.active)
        self.assertFalse(party.should_send())
        self.assertEqual(party.stop_reason, "inactive_default")

    def test_active_after_call(self):
        fx = {"value": 134}
        party = PartyController(get_effect=lambda: fx["value"], poll_interval_s=0.2)
        remembered = party.call_party(party_fx=134)
        self.assertEqual(remembered, 134)
        self.assertTrue(party.active)
        self.assertTrue(party.should_send())
        self.assertEqual(party.party_fx, 134)
        party.stop_watcher()

    def test_stops_when_effect_changes(self):
        fx = {"value": 134}
        party = PartyController(get_effect=lambda: fx["value"], poll_interval_s=0.05)
        party.call_party(party_fx=134)
        self.assertTrue(party.active)
        # User changes WLED to another effect
        fx["value"] = 5
        still = party.check_effect_once()
        self.assertFalse(still)
        self.assertFalse(party.active)
        self.assertFalse(party.should_send())
        self.assertEqual(party.stop_reason, "effect_changed")
        party.stop_watcher()

    def test_active_again_after_second_call(self):
        fx = {"value": 134}
        party = PartyController(get_effect=lambda: fx["value"], poll_interval_s=0.05)
        party.call_party(party_fx=134)
        fx["value"] = 12
        party.check_effect_once()
        self.assertFalse(party.active)

        # Call party again — snapshot/new fx
        fx["value"] = 156
        party.call_party(party_fx=156)
        self.assertTrue(party.active)
        self.assertTrue(party.should_send())
        self.assertEqual(party.party_fx, 156)
        # Same effect keeps it active
        self.assertTrue(party.check_effect_once())
        party.stop_watcher()

    def test_does_not_revert_user_effect(self):
        """Stopping party only clears the flag; caller must not rewrite WLED fx."""
        writes = []
        fx = {"value": 134}

        def get_effect():
            return fx["value"]

        party = PartyController(get_effect=get_effect, poll_interval_s=0.05)
        party.call_party(party_fx=134)
        fx["value"] = 42  # user change
        party.check_effect_once()
        self.assertFalse(party.active)
        self.assertEqual(fx["value"], 42)
        self.assertEqual(writes, [])
        party.stop_watcher()

    def test_audio_skips_when_inactive(self):
        party = PartyController(get_effect=lambda: 134, poll_interval_s=1.0)
        sender = AudioSyncSender(dry_run=True, should_send=party.should_send)
        # inactive: process frames but do not count as sent
        frames = list(simulated_frames(0.1))  # >=3 frames at 20ms
        for frame in frames[:3]:
            sender.process_frame(frame)
        self.assertEqual(sender.packets_sent, 0)
        self.assertGreaterEqual(sender.packets_skipped_inactive, 3)

        party.call_party(party_fx=134)
        for frame in frames[:2]:
            sender.process_frame(frame)
        self.assertEqual(sender.packets_sent, 2)
        party.stop_watcher()


    def test_latches_baseline_when_fx_unknown(self):
        fx = {"value": None}
        party = PartyController(get_effect=lambda: fx["value"], poll_interval_s=0.05)
        party.call_party(party_fx=None)
        self.assertTrue(party.active)
        self.assertIsNone(party.party_fx)
        fx["value"] = 134
        self.assertTrue(party.check_effect_once())
        self.assertEqual(party.party_fx, 134)
        fx["value"] = 5
        self.assertFalse(party.check_effect_once())
        self.assertFalse(party.active)
        party.stop_watcher()

    def test_snapshot_segment_fx(self):
        self.assertEqual(snapshot_segment_fx({"seg": [{"fx": 134}, {"fx": 1}]}), 134)
        self.assertEqual(snapshot_segment_fx({"seg": {"fx": 156}}), 156)
        self.assertIsNone(snapshot_segment_fx({}))

    def test_parse_party_command(self):
        self.assertEqual(parse_party_command("ON"), "start")
        self.assertEqual(parse_party_command(b"stop"), "stop")
        self.assertEqual(parse_party_command('{"state":"on"}'), "start")
        self.assertIsNone(parse_party_command("maybe"))


if __name__ == "__main__":
    unittest.main()
