"""Batch comparison: loudness vs the group, similarity, overlapping pitch ranges."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from statistics import median

import numpy as np

from .models import Stats

ODD_LU = 3.0  # |LUFS - batch median| above this -> ODD
TWIN_SCORE = 98.0  # similarity at or above this -> TWIN (near-identical)
CLASH_OVERLAP = 0.80  # pitch ranges sharing >= 80 % (in octaves) -> listed as a clash
CLASH_MAX = 10  # list at most this many clash pairs


@dataclass
class Comparison:
    names: list[str] = field(default_factory=list)
    matrix: np.ndarray | None = None  # similarity 0-100, same order as names
    clashes: list[tuple[str, str, float, float, float]] = field(default_factory=list)
    # (sound a, sound b, overlap %, shared low Hz, shared high Hz)


def similarity(vectors: list[np.ndarray]) -> np.ndarray:
    """Cosine similarity of timbre fingerprints, scaled to 0-100 (negative -> 0)."""
    v = np.stack(vectors)
    v = v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)
    return np.clip(v @ v.T, 0.0, 1.0) * 100


def compare(stats: list[Stats]) -> Comparison:
    ok = [s for s in stats if s.error is None and s.mfcc_vec is not None]
    out = Comparison(names=[s.name for s in ok])

    # Loudness vs the group median
    vals = [s.lufs for s in ok if math.isfinite(s.lufs)]
    if vals:
        mid = median(vals)
        for s in ok:
            if math.isfinite(s.lufs):
                s.dlufs = s.lufs - mid
                if len(vals) >= 2 and abs(s.dlufs) > ODD_LU:
                    s.flags.append("ODD")

    if len(ok) < 2:
        return out

    # Similarity: nearest neighbour per sound
    m = similarity([s.mfcc_vec for s in ok])
    out.matrix = m
    for i, s in enumerate(ok):
        row = m[i].copy()
        row[i] = -1
        j = int(np.argmax(row))
        s.nearest, s.nearest_score = ok[j].name, float(row[j])
        if s.nearest_score >= TWIN_SCORE:
            s.flags.append("TWIN")

    # Clash: main pitch ranges that mostly overlap (measured in octaves)
    def octaves(lo: float, hi: float) -> float:
        return math.log2(hi / lo) if lo > 0 and hi > lo else 0.0

    for i in range(len(ok)):
        for j in range(i + 1, len(ok)):
            a, b = ok[i], ok[j]
            ranges = [(a.band_lo_hz, a.band_hi_hz), (b.band_lo_hz, b.band_hi_hz)]
            if not all(math.isfinite(x) for r in ranges for x in r):
                continue
            ranges = [(max(lo, 20.0), hi) for lo, hi in ranges]
            lo, hi = max(r[0] for r in ranges), min(r[1] for r in ranges)
            narrow = min(octaves(*r) for r in ranges)
            if narrow <= 0 or hi <= lo:
                continue
            share = octaves(lo, hi) / narrow
            if share >= CLASH_OVERLAP:
                out.clashes.append((a.name, b.name, min(share, 1.0) * 100, lo, hi))
    out.clashes.sort(key=lambda c: -c[2])
    out.clashes = out.clashes[:CLASH_MAX]
    return out
