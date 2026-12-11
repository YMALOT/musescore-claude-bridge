"""Load the editable validator configuration from config/*.yaml (repo root)."""

import os
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

import yaml

from musescore_bridge.pitch import pitch_to_midi_tpc

# server/src/musescore_bridge/validator/config.py -> repo root
DEFAULT_CONFIG_DIR = Path(__file__).resolve().parents[4] / "config"


@dataclass
class Config:
    ranges: dict[str, dict] = field(default_factory=dict)  # name -> {practical: (lo, hi), extreme: (lo, hi)} MIDI
    low_limits: dict[int, int] = field(default_factory=dict)  # semitones -> lowest MIDI for the lower note
    low_limit_names: dict[int, str] = field(default_factory=dict)
    inner_leap: int = 7
    max_leap: int = 12
    short_note: Fraction = Fraction(1, 8)
    approach_max_duration: Fraction = Fraction(1, 4)
    max_upper_spacing: int = 12
    doubled_section_share: float = 0.5
    doubled_line_slices: int = 3
    low_tension_below: int = 52  # MIDI
    low_tension_name: str = "E3"
    severity: dict[str, str] = field(default_factory=dict)


def _midi(name: str) -> int:
    return pitch_to_midi_tpc(str(name))[0]


def load_config(config_dir: Path | None = None) -> Config:
    config_dir = Path(config_dir or os.environ.get("MUSESCORE_BRIDGE_CONFIG_DIR") or DEFAULT_CONFIG_DIR)
    ranges_raw = yaml.safe_load((config_dir / "ranges.yaml").read_text(encoding="utf-8")) or {}
    limits_raw = yaml.safe_load((config_dir / "low_interval_limits.yaml").read_text(encoding="utf-8")) or {}
    settings = yaml.safe_load((config_dir / "validator.yaml").read_text(encoding="utf-8")) or {}

    cfg = Config()
    for name, r in ranges_raw.items():
        cfg.ranges[name] = {
            "practical": tuple(_midi(p) for p in r["practical"]),
            "extreme": tuple(_midi(p) for p in r["extreme"]),
            "names": {"practical": r["practical"], "extreme": r["extreme"]},
            "section": r.get("section"),
            "transposition": tuple(r.get("transposition") or (0, 0)),
            "zones": [
                {
                    "lo": _midi(z["range"][0]),
                    "hi": _midi(z["range"][1]),
                    "character": z.get("character", ""),
                    **{k: z[k] for k in ("severity", "soft", "lead", "bottom") if k in z},
                }
                for z in r.get("zones") or []
            ],
        }
    for semis, name in (limits_raw.get("limits") or {}).items():
        cfg.low_limits[int(semis)] = _midi(name)
        cfg.low_limit_names[int(semis)] = str(name)
    cfg.inner_leap = int(settings.get("inner_leap_semitones", cfg.inner_leap))
    cfg.max_leap = int(settings.get("max_leap_semitones", cfg.max_leap))
    cfg.short_note = Fraction(str(settings.get("short_note", cfg.short_note)))
    cfg.approach_max_duration = Fraction(str(settings.get("approach_max_duration", cfg.approach_max_duration)))
    cfg.max_upper_spacing = int(settings.get("max_upper_spacing_semitones", cfg.max_upper_spacing))
    cfg.doubled_section_share = float(settings.get("doubled_section_share", cfg.doubled_section_share))
    cfg.doubled_line_slices = int(settings.get("doubled_line_slices", cfg.doubled_line_slices))
    cfg.low_tension_name = str(settings.get("low_tension_below", cfg.low_tension_name))
    cfg.low_tension_below = _midi(cfg.low_tension_name)
    cfg.severity = dict(settings.get("severity") or {})
    return cfg
