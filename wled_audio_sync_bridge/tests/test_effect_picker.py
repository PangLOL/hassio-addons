from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bridge.effect_picker import CALM_EFFECTS, EffectPicker


class EffectPickerTests(unittest.TestCase):
    def test_first_run_puddles(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "state.json")
            picker = EffectPicker(state_path=path)
            choice = picker.on_session_start()
            self.assertEqual(choice.name, "Puddles")
            self.assertEqual(choice.fx_id, 134)

            # Second session should not crash; preferably avoid immediate repeat.
            picker2 = EffectPicker(state_path=path)
            choice2 = picker2.on_session_start()
            self.assertIn(choice2.name, CALM_EFFECTS)
            self.assertNotEqual(choice2.name, "Puddles")  # avoid last when possible


if __name__ == "__main__":
    unittest.main()
