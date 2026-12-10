"""Map Shairport Sync genre (asgn) text to WLED segment intensity (ix)."""

from __future__ import annotations

from typing import Optional

# Buckets documented in README / TEST_CHECKLIST.
LOW_GENRES = {
    "ambient",
    "classical",
    "jazz",
    "acoustic",
    "soundtrack",
    "chill",
    "downtempo",
    "new age",
    "lo-fi",
    "lofi",
}
MID_GENRES = {
    "pop",
    "indie",
    "folk",
    "soul",
    "r&b",
    "rnb",
    "country",
    "reggae",
    "blues",
}
HIGH_GENRES = {
    "rock",
    "metal",
    "electronic",
    "dance",
    "hip-hop",
    "hip hop",
    "punk",
    "edm",
    "techno",
    "trap",
}

IX_LOW = 80
IX_MID = 140
IX_HIGH = 210
IX_DEFAULT = 128


def normalize_genre(genre: Optional[str]) -> str:
    if not genre:
        return ""
    return " ".join(genre.strip().lower().split())


def intensity_for_genre(genre: Optional[str]) -> int:
    """Return WLED segment intensity ix (0..255) for a genre string."""
    g = normalize_genre(genre)
    if not g:
        return IX_DEFAULT
    # Prefer longest matching token phrase contained in the genre string.
    for bucket, ix in (
        (HIGH_GENRES, IX_HIGH),
        (MID_GENRES, IX_MID),
        (LOW_GENRES, IX_LOW),
    ):
        for token in sorted(bucket, key=len, reverse=True):
            if token in g:
                return ix
    return IX_DEFAULT
