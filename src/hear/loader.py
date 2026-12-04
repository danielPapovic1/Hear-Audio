"""Find audio files and decode them."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf

from .models import Sound

EXTS = {".wav", ".mp3", ".ogg", ".flac"}


def find_files(target: Path) -> list[Path]:
    """One file, or the supported files directly inside a folder (sorted by name)."""
    if target.is_file():
        return [target] if target.suffix.lower() in EXTS else []
    if target.is_dir():
        files = [p for p in target.iterdir() if p.is_file() and p.suffix.lower() in EXTS]
        return sorted(files, key=lambda p: p.name.lower())
    return []


def unique_names(paths: list[Path]) -> list[str]:
    """File stems, made unique when two files share one (slap.wav + slap.mp3 -> slap_wav, slap_mp3)."""
    stems = [p.stem for p in paths]
    return [
        f"{p.stem}_{p.suffix.lstrip('.').lower()}" if stems.count(p.stem) > 1 else p.stem
        for p in paths
    ]


def load(path: Path, name: str, start: float | None = None, end: float | None = None) -> Sound:
    """Decode at the native sample rate, keep all channels, trim to [start, end) seconds."""
    data, sr = sf.read(str(path), dtype="float32", always_2d=True)  # (n, channels)
    samples = data.T
    n = samples.shape[1]
    if n == 0:
        raise ValueError("file is empty")
    a = min(n, int(round(start * sr))) if start else 0
    b = min(n, int(round(end * sr))) if end is not None else n
    if b <= a:
        raise ValueError("no audio left after --start/--end")
    return Sound(name, path, sr, np.ascontiguousarray(samples[:, a:b]), offset_s=a / sr)
