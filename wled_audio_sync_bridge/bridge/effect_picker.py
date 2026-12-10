"""Pick a calm WLED effect once per AirPlay session."""

from __future__ import annotations

import json
import logging
import os
import random
from dataclasses import dataclass
from typing import Optional

log = logging.getLogger(__name__)

# Verified in WLED 0.15 fx.h — all five are volume-reactive (1v).
CALM_EFFECTS = {
    "Plasmoid": 133,
    "Puddles": 134,
    "Midnoise": 135,
    "Noisemeter": 136,
    "Gravcenter": 156,
}
DEFAULT_FIRST_EFFECT = "Puddles"
DEFAULT_STATE_PATH = "/data/effect_picker_state.json"


@dataclass
class EffectChoice:
    name: str
    fx_id: int


class EffectPicker:
    """Randomize among calm effects on each new session; first run defaults to Puddles."""

    def __init__(self, state_path: str = DEFAULT_STATE_PATH) -> None:
        self.state_path = state_path
        self._session_effect: Optional[EffectChoice] = None
        self._last_name: Optional[str] = None
        self._ever_picked = False
        self._load()

    def _load(self) -> None:
        try:
            with open(self.state_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            self._ever_picked = bool(data.get("ever_picked", False))
            self._last_name = data.get("last_effect")
        except FileNotFoundError:
            self._ever_picked = False
            self._last_name = None
        except (OSError, json.JSONDecodeError) as exc:
            log.warning("effect picker state load failed: %s", exc)
            self._ever_picked = False
            self._last_name = None

    def _save(self) -> None:
        directory = os.path.dirname(self.state_path) or "."
        try:
            os.makedirs(directory, exist_ok=True)
            tmp = self.state_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(
                    {
                        "ever_picked": self._ever_picked,
                        "last_effect": self._last_name,
                    },
                    fh,
                )
            os.replace(tmp, self.state_path)
        except OSError as exc:
            log.warning("effect picker state save failed: %s", exc)

    @property
    def session_effect(self) -> Optional[EffectChoice]:
        return self._session_effect

    def on_session_start(self) -> EffectChoice:
        """Pick once for this AirPlay session. First-ever run -> Puddles."""
        if not self._ever_picked:
            choice = EffectChoice(DEFAULT_FIRST_EFFECT, CALM_EFFECTS[DEFAULT_FIRST_EFFECT])
            self._ever_picked = True
        else:
            names = list(CALM_EFFECTS.keys())
            if self._last_name in names and len(names) > 1:
                candidates = [n for n in names if n != self._last_name]
            else:
                candidates = names
            name = random.choice(candidates)
            choice = EffectChoice(name, CALM_EFFECTS[name])
        self._session_effect = choice
        self._last_name = choice.name
        self._save()
        log.info("session effect -> %s (fx=%s)", choice.name, choice.fx_id)
        return choice
