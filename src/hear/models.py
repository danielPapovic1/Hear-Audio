"""Data passed between pipeline stages."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

NAN = math.nan


@dataclass
class Sound:
    name: str
    path: Path
    sr: int
    samples: np.ndarray  # float32, shape (channels, n), native sample rate
    offset_s: float = 0.0  # where samples[0] sits in the original file (after --start)

    @property
    def mono(self) -> np.ndarray:
        return self.samples.mean(axis=0)

    @property
    def n(self) -> int:
        return self.samples.shape[1]

    @property
    def duration(self) -> float:
        return self.n / self.sr


@dataclass
class Stats:
    name: str
    error: str | None = None
    len_ms: float = NAN
    peak_db: float = NAN
    clip: int = 0
    rms_db: float = NAN
    lufs: float = NAN
    lufs_short: bool = False  # True = ungated estimate for sounds < 400 ms
    dlufs: float = NAN
    start_ms: float = NAN
    end_ms: float = NAN
    attack_ms: float = NAN
    decay_ms: float = NAN
    centroid_hz: float = NAN
    low_pct: float = NAN
    mid_pct: float = NAN
    high_pct: float = NAN
    band_lo_hz: float = NAN
    band_hi_hz: float = NAN
    noise: float = NAN  # spectral flatness: ~0 pure tone .. ~0.5 white noise (aperiodicity)
    tonal_pct: float = NAN  # share of the energy that has a clear pitch
    pitch_hz: float = NAN  # median F0 (fundamental frequency) of the pitched part
    pitch_start_hz: float = NAN
    pitch_end_hz: float = NAN
    pitch_move_st: float = NAN  # end vs start, in semitones (+12 = up an octave)
    formants_hz: tuple[float, float, float] | None = None  # F1/F2/F3, voice-like sounds only
    pitch_track: tuple[np.ndarray, np.ndarray] | None = None  # (s from sound start, Hz or NaN)
    seam_db: float = NAN
    seam_lvl: float = NAN
    seam_limit: float = NAN  # |seam_lvl| above this counts as a bump (largest jump inside the file)
    nearest: str = ""
    nearest_score: float = NAN
    flags: list[str] = field(default_factory=list)
    mfcc_vec: np.ndarray | None = None  # timbre fingerprint, for similarity
