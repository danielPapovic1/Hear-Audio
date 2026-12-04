"""One PNG per sound: waveform on top, spectrogram below, same timeline."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from .measure import silence_bounds
from .models import Sound, Stats
from .report import num

FIG_W, FIG_H, DPI = 16, 9, 100  # 1600 x 900 px
WAVE_COLS = 3200  # above this many samples, draw a min/max band instead of every sample
SPEC_COLS = 1600  # max spectrogram columns (time is max-pooled down to this)
SPEC_ROWS = 300  # log-spaced frequency rows
FMIN = 20.0
PHONE_HZ = 200.0
DB_RANGE = 80.0
FREQ_TICKS = [50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000]


def _spectrogram(y: np.ndarray, sr: int):
    """Returns (time edges s, freq edges Hz, dB grid [rows, cols]) on a log-frequency grid."""
    import librosa

    # short sounds: ~3 ms steps; long: ~11 ms steps (at 48 kHz)
    n_fft, hop = (1024, 128) if y.size < sr else (2048, 512)
    if y.size < n_fft:
        y = np.pad(y, (0, n_fft - y.size))
    s = np.abs(librosa.stft(y.astype(np.float32), n_fft=n_fft, hop_length=hop)) ** 2
    k = max(1, math.ceil(s.shape[1] / SPEC_COLS))
    if k > 1:
        s = np.pad(s, ((0, 0), (0, (-s.shape[1]) % k)))
        s = s.reshape(s.shape[0], -1, k).max(axis=2)
    t_edges = (np.arange(s.shape[1] + 1) * k - 0.5) * hop / sr

    f_edges = np.geomspace(FMIN, sr / 2, SPEC_ROWS + 1)
    centers = np.sqrt(f_edges[:-1] * f_edges[1:])
    rows = np.clip(np.round(centers / (sr / n_fft)).astype(int), 0, s.shape[0] - 1)
    s = s[rows]
    ref = float(s.max()) or 1.0
    d = np.maximum(10 * np.log10(np.maximum(s, ref * 1e-12) / ref), -DB_RANGE)
    return t_edges, f_edges, d


def render(sound: Sound, path: Path, stats: Stats | None = None,
           t0: float = 0.0, t1: float | None = None) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    sr = sound.sr
    a = int(t0 * sr)
    b = sound.n if t1 is None else min(sound.n, int(t1 * sr))
    seg = sound.samples[:, a:b]
    n = seg.shape[1]
    dur = n / sr
    unit, scale = ("ms", 1000.0) if sound.duration < 2 else ("s", 1.0)
    origin = sound.offset_s + t0  # times shown as positions in the original file

    def tx(t):
        return (origin + np.asarray(t)) * scale

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(FIG_W, FIG_H), dpi=DPI, sharex=True,
                                   gridspec_kw={"height_ratios": [1, 1.6]})
    fig.subplots_adjust(left=0.06, right=0.93, top=0.93, bottom=0.07, hspace=0.06)

    # Waveform
    if n > WAVE_COLS:
        k = math.ceil(n / WAVE_COLS)
        pad = (-n) % k
        hi = np.pad(seg.max(axis=0), (0, pad), mode="edge").reshape(-1, k).max(axis=1)
        lo = np.pad(seg.min(axis=0), (0, pad), mode="edge").reshape(-1, k).min(axis=1)
        t = np.arange(hi.size) * k / sr
        ax1.fill_between(tx(t), lo, hi, color="#2b6cb0", lw=0, step="post")
    else:
        t = np.arange(n) / sr
        for ch in seg:
            ax1.plot(tx(t), ch, color="#2b6cb0", lw=0.8, alpha=0.85)
    for lvl in (-1, 1):
        ax1.axhline(lvl, color="#c53030", ls="--", lw=0.8)
    bounds = silence_bounds(seg)
    shade = [(0, dur)] if bounds is None else [(0, bounds[0] / sr), (bounds[1] / sr, dur)]
    for s0, s1 in shade:
        if s1 > s0:
            ax1.axvspan(*tx([s0, s1]), color="#a0aec0", alpha=0.35, lw=0)
    ax1.axhline(0, color="#718096", lw=0.5)
    ax1.set_ylim(-1.08, 1.08)
    ax1.set_ylabel("amplitude")
    ax1.grid(alpha=0.25)

    # Spectrogram
    t_edges, f_edges, d = _spectrogram(seg.mean(axis=0), sr)
    mesh = ax2.pcolormesh(tx(np.clip(t_edges, 0, dur)), f_edges, d, cmap="magma",
                          vmin=-DB_RANGE, vmax=0, shading="flat", rasterized=True)
    if stats is not None and stats.pitch_track is not None:
        tt, ff = stats.pitch_track  # seconds from the sound's start; NaN = no clear pitch (gap)
        keep = (tt >= t0) & (tt <= t0 + dur)
        if np.isfinite(ff[keep]).any():
            ax2.plot(tx(tt[keep] - t0), ff[keep], color="#00e5ff", lw=1.8, label="pitch (F0)")
            ax2.legend(loc="upper right", fontsize=9, facecolor="black", labelcolor="white",
                       framealpha=0.7, edgecolor="none")
    ax2.set_yscale("log")
    ax2.set_ylim(FMIN, sr / 2)
    ticks = [f for f in FREQ_TICKS if f <= sr / 2]
    ax2.set_yticks(ticks, [f"{f // 1000}k" if f >= 1000 else str(f) for f in ticks])
    ax2.minorticks_off()
    ax2.axhline(PHONE_HZ, color="#4fd1c5", ls="--", lw=1)
    ax2.text(0.004, PHONE_HZ * 1.08, "200 Hz: phone speakers drop below this", color="#4fd1c5",
             transform=ax2.get_yaxis_transform(), fontsize=9, va="bottom",
             bbox={"facecolor": "black", "alpha": 0.7, "edgecolor": "none", "pad": 2})
    ax2.set_ylabel("frequency (Hz)")
    ax2.set_xlabel(f"time ({unit})")
    ax2.set_xlim(*tx([0, dur]))
    pos = ax2.get_position()
    cax = fig.add_axes([0.94, pos.y0, 0.01, pos.height])
    fig.colorbar(mesh, cax=cax, label="dB (relative to loudest)")

    # Title
    bits = [sound.name]
    if t0 > 0 or t1 is not None:
        bits[0] += f"  [{origin:.1f}–{origin + dur:.1f} s]"
    bits.append(f"{num(dur * 1000, 0, sep=True)} ms" if unit == "ms" else f"{dur:.1f} s")
    if stats is not None and not stats.error:
        bits.append(f"peak {num(stats.peak_db)} dBFS")
        bits.append(f"{num(stats.lufs)} LUFS" + ("*" if stats.lufs_short else ""))
        if stats.flags:
            bits.append(" ".join(stats.flags))
    fig.suptitle("  ·  ".join(bits), fontsize=13, x=0.06, ha="left")

    fig.savefig(path, dpi=DPI)
    plt.close(fig)
    return path


def render_all(sound: Sound, out_dir: Path, stats: Stats | None = None,
               split: float | None = None) -> list[Path]:
    if not split or sound.duration <= split:
        return [render(sound, out_dir / f"{sound.name}.png", stats)]
    paths = []
    for i, t0 in enumerate(np.arange(0, sound.duration, split)):
        t1 = min(t0 + split, sound.duration)
        paths.append(render(sound, out_dir / f"{sound.name}_{i + 1:03d}.png", stats, t0, t1))
    return paths
