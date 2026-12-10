from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bridge.genre_intensity import intensity_for_genre, IX_LOW, IX_MID, IX_HIGH, IX_DEFAULT


class GenreTests(unittest.TestCase):
    def test_buckets(self):
        self.assertEqual(intensity_for_genre("Ambient Drone"), IX_LOW)
        self.assertEqual(intensity_for_genre("Lo-Fi Beats"), IX_LOW)
        self.assertEqual(intensity_for_genre("Indie Pop"), IX_MID)
        self.assertEqual(intensity_for_genre("R&B"), IX_MID)
        self.assertEqual(intensity_for_genre("Hip-Hop"), IX_HIGH)
        self.assertEqual(intensity_for_genre("Techno"), IX_HIGH)
        self.assertEqual(intensity_for_genre(""), IX_DEFAULT)
        self.assertEqual(intensity_for_genre(None), IX_DEFAULT)
        self.assertEqual(intensity_for_genre("Spoken Word"), IX_DEFAULT)


if __name__ == "__main__":
    unittest.main()
