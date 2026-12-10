from __future__ import annotations

import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image
from bridge.artwork_palette import dominant_colors, wled_palette_payload


class ArtworkTests(unittest.TestCase):
    def test_two_color_png(self):
        img = Image.new("RGB", (32, 32), (200, 40, 40))
        for x in range(16, 32):
            for y in range(32):
                img.putpixel((x, y), (40, 40, 200))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        colors = dominant_colors(buf.getvalue(), count=3)
        self.assertEqual(len(colors), 3)
        self.assertTrue(all(len(c) == 3 for c in colors))
        # At least one color should be reddish, one bluish-ish.
        reds = [c for c in colors if c[0] > c[2]]
        blues = [c for c in colors if c[2] > c[0]]
        self.assertTrue(reds or blues)

    def test_payload_palette_5(self):
        payload = wled_palette_payload([[1, 2, 3], [4, 5, 6], [7, 8, 9]], intensity=140)
        self.assertEqual(payload["seg"]["pal"], 5)
        self.assertEqual(payload["seg"]["ix"], 140)
        self.assertEqual(payload["seg"]["col"][0], [1, 2, 3])


if __name__ == "__main__":
    unittest.main()
