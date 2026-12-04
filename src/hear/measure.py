"""Per-sound measurements. Every tunable limit is a constant below."""

from __future__ import annotations

import math
import warnings

import numpy as np

from .models import Sound, Stats

# --- Detection ---------------------------------------------------------------
SILENCE_DB = -60.0  # sample level (dBFS) below which audio counts as silence
CLIP_LEVEL = 0.999  # |sample| at or above this counts as clipped
LONG_S = 10.0  # longer files skip attack/decay (meaningless for music)
ENV_WIN_S = 0.005  # envelope: 5 ms RMS window...
ENV_HOP_S = 0.001  # ...every 1 ms
DECAY_DROP_DB = 40.0  # decay = envelope peak until it last sits within 40 dB of it
LOW_HZ, HIGH_HZ = 200.0, 4000.0  # energy split edges (200 Hz ~ phone speaker cutoff)
BAND_PCT = (0.10, 0.90)  # main pitch range = central 80 % of energy
STATS_NFFT = 4096  # fine frequency resolution for the spectral stats
TIMBRE_RANGE_DB = 40.0  # fingerprint covers audio within 40 dB of the sound's own peak
MFCC_FMAX = 11025.0  # same top frequency for every file, so mixed sample rates compare fairly
LUFS_BLOCK_S = 0.4  # BS.1770 block; shorter sounds get an ungated estimate
NOISE_BAND = (50.0, 12000.0)  # flatness measured here (lossy files are empty above ~16 kHz)
PITCH_SR = 16000  # pitch tracking runs on a 16 kHz copy (fast, plenty for F0)
PITCH_FMIN, PITCH_FMAX = 50.0, 4000.0
PITCH_FRAME, PITCH_HOP = 1024, 160  # 64 ms frames every 10 ms
PITCH_MIN_PROB = 0.1  # pYIN confidence needed to count a frame as pitched (noise sits ~0.01)
PITCH_STRONG_DB = 20.0  # pitch stats use voiced frames within 20 dB of the loudest frame
PITCH_MIN_TONAL = 20.0  # below this % tonal energy, no pitch is reported
FORMANT_SR = 11025  # formants (F1-F3) live below ~5 kHz
FORMANT_ORDER = 12  # LPC order (~2 + kHz of FORMANT_SR)
FORMANT_MIN_TONAL = 50.0  # formants only for clearly pitched sounds...
FORMANT_MAX_F0 = 600.0  # ...in the voice range
FORMANT_FRAMES = 100  # analyse at most the 100 loudest voiced frames
SEAM_EDGE_S = 0.05  # loop seam: compare level of last vs first 50 ms
SEAM_STEP_S = 0.02  # loop seam: "normal" sample step measured over 20 ms each side

# --- Flags -------------------------------------------------------------------
LATE_MS = 10.0
HOT_DB = -0.3
SOFT_MS = 30.0
CUT_MS = 5.0
CUT_DB = -40.0
TAIL_MS = 200.0
BASSY_PCT = 40.0
SEAM_JUMP_DB = 6.0
SEAM_LVL_DB = 3.0


def db(x: float) -> float:
    """Linear amplitude -> dB (20·log10). Zero -> -inf."""
    return 20.0 * math.log10(x) if x > 0 else -math.inf


def silence_bounds(samples: np.ndarray, rel_db: float | None = None) -> tuple[int, int] | None:
    """Index of the first loud sample and one past the last. None if the whole sound is silent.

    Loud = above SILENCE_DB (dBFS), or with rel_db, above (own peak + rel_db).
    """
    level = np.abs(samples).max(axis=0)
    thr = 10 ** (SILENCE_DB / 20) if rel_db is None else level.max() * 10 ** (rel_db / 20)
    loud = np.flatnonzero(level > thr)
    if loud.size == 0:
        return None
    return int(loud[0]), int(loud[-1]) + 1


def envelope(samples: np.ndarray, sr: int) -> tuple[np.ndarray, np.ndarray]:
    """RMS loudness over time: (times in s, linear amplitude). Channels are power-averaged."""
    power = (samples.astype(np.float64) ** 2).mean(axis=0)
    n = power.size
    c = np.concatenate(([0.0], np.cumsum(power)))
    win = max(1, round(sr * ENV_WIN_S))
    hop = max(1, round(sr * ENV_HOP_S))
    centers = np.arange(0, n, hop)
    lo = np.clip(centers - win // 2, 0, n - 1)
    hi = np.clip(centers - win // 2 + win, lo + 1, n)
    amp = np.sqrt(np.maximum(c[hi] - c[lo], 0.0) / (hi - lo))
    return centers / sr, amp


def loudness(samples: np.ndarray, sr: int) -> tuple[float, bool]:
    """Perceived loudness in LUFS. Returns (value, is_short_estimate)."""
    import pyloudnorm as pyln

    x = samples.T.astype(np.float64)  # (n, channels)
    meter = pyln.Meter(sr)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        if x.shape[0] >= LUFS_BLOCK_S * sr:
            return float(meter.integrated_loudness(x)), False
        # Too short for gating: K-weighting + mean square, as BS.1770 does per block.
        for f in meter._filters.values():
            for ch in range(x.shape[1]):
                x[:, ch] = f.apply_filter(x[:, ch])
    ms = float((x**2).mean(axis=0).sum())  # channel gain 1.0 for L/R/C
    return (-0.691 + 10 * math.log10(ms) if ms > 0 else -math.inf), True


def spectral(y: np.ndarray, sr: int) -> dict[str, float]:
    """Brightness, energy split and main pitch range of a mono signal."""
    import librosa

    y = y.astype(np.float64) - y.mean()  # drop DC offset so it doesn't count as bass
    if y.size < STATS_NFFT:
        y = np.pad(y, (0, STATS_NFFT - y.size))
    spec = np.abs(librosa.stft(y, n_fft=STATS_NFFT, hop_length=STATS_NFFT // 4)) ** 2
    p = spec.sum(axis=1)
    f = librosa.fft_frequencies(sr=sr, n_fft=STATS_NFFT)
    total = p.sum()
    if total <= 0:
        return {}
    low = p[f < LOW_HZ].sum() / total * 100
    high = p[f >= HIGH_HZ].sum() / total * 100
    cum = np.cumsum(p) / total
    i_lo = min(int(np.searchsorted(cum, BAND_PCT[0])), f.size - 1)
    i_hi = min(int(np.searchsorted(cum, BAND_PCT[1])), f.size - 1)

    # Noisiness = spectral flatness per frame (geometric / arithmetic mean of the spectrum),
    # averaged with each frame weighted by its energy, so silent padding doesn't count.
    band = spec[(f >= NOISE_BAND[0]) & (f <= min(NOISE_BAND[1], sr / 2))] + 1e-20
    flat = np.exp(np.log(band).mean(axis=0)) / band.mean(axis=0)
    w = spec.sum(axis=0)
    noise = float((flat * w).sum() / w.sum()) if w.sum() > 0 else math.nan
    return {
        "noise": noise,
        "centroid_hz": float((f * p).sum() / total),
        "low_pct": float(low),
        "high_pct": float(high),
        "mid_pct": float(100 - low - high),
        "band_lo_hz": float(f[i_lo]),
        "band_hi_hz": float(f[i_hi]),
    }


def timbre(y: np.ndarray, sr: int) -> np.ndarray:
    """MFCC fingerprint (tone colour), loudness-independent: mean + std of coefficients 1-19."""
    import librosa

    n_fft = 2048  # fine enough in frequency that all 40 mel bands get energy
    y = y.astype(np.float32)
    if y.size < n_fft:
        y = np.pad(y, (0, n_fft - y.size))
    m = librosa.feature.mfcc(
        y=y, sr=sr, n_mfcc=20, n_fft=n_fft, hop_length=n_fft // 8, n_mels=40,
        fmax=min(MFCC_FMAX, sr / 2),
    )[1:]  # coefficient 0 is overall loudness: drop it
    return np.concatenate([m.mean(axis=1), m.std(axis=1)])


def pitch(y: np.ndarray, sr: int) -> dict:
    """F0 (fundamental frequency) with pYIN on a 16 kHz copy.

    Returns tonal_pct always; pitch_* values, the track and the strong voiced frames only when
    enough of the sound has a clear pitch.
    """
    import librosa

    y = y.astype(np.float32)
    if sr != PITCH_SR:
        y = librosa.resample(y, orig_sr=sr, target_sr=PITCH_SR)
    if y.size < PITCH_FRAME:
        y = np.pad(y, (0, PITCH_FRAME - y.size))
    f0, voiced, prob = librosa.pyin(y, fmin=PITCH_FMIN, fmax=PITCH_FMAX, sr=PITCH_SR,
                                    frame_length=PITCH_FRAME, hop_length=PITCH_HOP)
    rms = librosa.feature.rms(y=y, frame_length=PITCH_FRAME, hop_length=PITCH_HOP)[0]
    m = min(f0.size, rms.size)
    # pYIN's voiced flag alone is fooled by noise (it marks hiss "voiced" at ~1 % confidence),
    # so a frame only counts as pitched when pYIN is also reasonably confident.
    voiced = voiced[:m] & np.isfinite(f0[:m]) & (prob[:m] >= PITCH_MIN_PROB)
    f0, e = f0[:m], rms[:m].astype(np.float64) ** 2
    total = e.sum()
    out: dict = {"tonal_pct": float(e[voiced].sum() / total * 100) if total > 0 else 0.0}

    strong = voiced & (e >= e.max() * 10 ** (-PITCH_STRONG_DB / 10))
    idx = np.flatnonzero(strong)
    if out["tonal_pct"] < PITCH_MIN_TONAL or idx.size < 3:
        return out
    fv = f0[idx]
    start, end = float(np.median(fv[:3])), float(np.median(fv[-3:]))
    times = np.arange(m) * PITCH_HOP / PITCH_SR
    out.update(
        pitch_hz=float(np.median(fv)),
        pitch_start_hz=start,
        pitch_end_hz=end,
        pitch_move_st=12 * math.log2(end / start),
        track=(times, np.where(strong, f0, np.nan)),
        frames=(times[idx], e[idx]),
    )
    return out


def formants(y: np.ndarray, sr: int, times: np.ndarray, energy: np.ndarray):
    """F1-F3 (mouth-shape peaks) via LPC on the loudest voiced frames. None if not found."""
    import librosa

    y = y.astype(np.float32)
    if sr != FORMANT_SR:
        y = librosa.resample(y, orig_sr=sr, target_sr=FORMANT_SR)
    y = np.append(y[:1], y[1:] - 0.97 * y[:-1]).astype(np.float64)  # pre-emphasis
    win = int(0.025 * FORMANT_SR)
    order = np.argsort(energy)[::-1][:FORMANT_FRAMES]
    starts = np.round(times[order] * FORMANT_SR).astype(int) - win // 2
    starts = starts[(starts >= 0) & (starts + win <= y.size)]
    if starts.size == 0:
        return None
    frames = y[starts[:, None] + np.arange(win)[None, :]] * np.hamming(win)
    frames = frames[np.abs(frames).max(axis=1) > 1e-6]
    if frames.shape[0] == 0:
        return None
    coeffs = librosa.lpc(frames, order=FORMANT_ORDER, axis=-1)

    found = []
    for c in coeffs:
        if not np.all(np.isfinite(c)):
            continue
        r = np.roots(c)
        r = r[np.imag(r) > 0.01]  # one of each conjugate pair
        f = np.angle(r) * FORMANT_SR / (2 * np.pi)
        bw = -FORMANT_SR / np.pi * np.log(np.abs(r))
        f = np.sort(f[(f > 90) & (bw < 400)])  # real resonances are narrow
        if f.size >= 3:
            found.append(f[:3])
    if len(found) < 3:
        return None
    f1, f2, f3 = np.median(np.array(found), axis=0)
    return float(f1), float(f2), float(f3)


def seam(y: np.ndarray, sr: int) -> tuple[float, float, float]:
    """Loop seam: (jump at the wrap vs a normal sample step, dB; level end vs start, dB;
    the level change that counts as unusual for this file, dB).

    The limit is the largest level change between neighbouring 50 ms windows anywhere inside the
    file (10 ms steps, 100 ms edges excluded so an end fade can't excuse itself), never below
    SEAM_LVL_DB. So a drum loop that starts on a kick isn't flagged, but a wrap that is bumpier
    than anything inside the loop is.
    """
    y = y.astype(np.float64)
    k = max(2, min(int(SEAM_STEP_S * sr), y.size // 2))
    steps = np.concatenate([np.abs(np.diff(y[-k:])), np.abs(np.diff(y[:k]))])
    normal = float(np.percentile(steps, 95))
    jump = abs(float(y[0] - y[-1]))
    jump_db = max(-60.0, 20 * math.log10(max(jump, 1e-9) / max(normal, 1e-6)))

    e = max(1, min(int(SEAM_EDGE_S * sr), y.size // 2))
    floor = 10 ** (SILENCE_DB / 20)
    r_end = max(math.sqrt(float((y[-e:] ** 2).mean())), floor)
    r_start = max(math.sqrt(float((y[:e] ** 2).mean())), floor)
    lvl = db(r_end) - db(r_start)  # both silent -> 0

    limit = SEAM_LVL_DB
    edge, hop = int(0.1 * sr), max(1, int(0.01 * sr))
    if y.size >= 2 * edge + 2 * e:
        c = np.concatenate(([0.0], np.cumsum(y**2)))
        t = np.arange(edge + e, y.size - edge - e + 1, hop)  # boundaries between window pairs
        before = (c[t] - c[t - e]) / e
        after = (c[t + e] - c[t]) / e
        f2 = floor**2
        changes = np.abs(10 * np.log10(np.maximum(before, f2) / np.maximum(after, f2)))
        limit = max(limit, float(changes.max()) + 1.0)
    return jump_db, lvl, limit


def measure(sound: Sound, loop: bool = False) -> Stats:
    s = Stats(sound.name)
    x, sr, n = sound.samples, sound.sr, sound.n
    ax = np.abs(x)
    s.len_ms = sound.duration * 1000
    s.peak_db = db(float(ax.max()))
    s.clip = int((ax >= CLIP_LEVEL).sum())

    bounds = silence_bounds(x)
    if bounds is None:
        s.flags.append("SILENT")
        return s
    a, b = bounds
    s.start_ms = a / sr * 1000
    s.end_ms = (n - b) / sr * 1000
    active = x[:, a:b]
    s.rms_db = db(math.sqrt(float((active.astype(np.float64) ** 2).mean())))
    s.lufs, s.lufs_short = loudness(active, sr)

    if sound.duration <= LONG_S:
        t, amp = envelope(x, sr)
        p = int(np.argmax(amp))
        peak = amp[p]
        i10 = int(np.argmax(amp >= 0.1 * peak))
        i90 = int(np.argmax(amp >= 0.9 * peak))
        s.attack_ms = (t[i90] - t[i10]) * 1000
        last = int(np.flatnonzero(amp >= peak * 10 ** (-DECAY_DROP_DB / 20))[-1])
        s.decay_ms = (t[last] - t[p]) * 1000

    mono_active = active.mean(axis=0)
    for k, v in spectral(mono_active, sr).items():
        setattr(s, k, v)

    # Pitch, tonality and formants: short sounds only (music pitch is out of scope). Optional
    # extras: if they fail, the rest of the row still stands.
    if sound.duration <= LONG_S:
        try:
            p = pitch(mono_active, sr)
            s.tonal_pct = p["tonal_pct"]
            if "track" in p:
                s.pitch_hz, s.pitch_start_hz = p["pitch_hz"], p["pitch_start_hz"]
                s.pitch_end_hz, s.pitch_move_st = p["pitch_end_hz"], p["pitch_move_st"]
                tt, ff = p["track"]
                s.pitch_track = (tt + a / sr, ff)  # times from the sound's start
                if s.tonal_pct >= FORMANT_MIN_TONAL and s.pitch_hz <= FORMANT_MAX_F0:
                    s.formants_hz = formants(mono_active, sr, *p["frames"])
        except Exception:
            pass
    ta, tb = silence_bounds(x, rel_db=-TIMBRE_RANGE_DB)  # volume-independent region
    s.mfcc_vec = timbre(x[:, ta:tb].mean(axis=0), sr)
    lvl_limit = math.inf
    if loop:
        s.seam_db, s.seam_lvl, lvl_limit = seam(sound.mono, sr)
        s.seam_limit = lvl_limit

    # Per-sound flags (ODD and TWIN need the whole batch: see compare.py)
    tail = x[:, -max(1, int(CUT_MS / 1000 * sr)) :].astype(np.float64)
    checks = [
        ("LATE", s.start_ms > LATE_MS),
        ("CLIP", s.clip > 0),
        ("HOT", s.clip == 0 and s.peak_db > HOT_DB),
        ("SOFT", s.attack_ms > SOFT_MS),  # NaN for long files -> False
        ("CUT", db(math.sqrt(float((tail**2).mean()))) > CUT_DB),
        ("TAIL", s.end_ms > TAIL_MS),
        ("BASSY", s.low_pct > BASSY_PCT),
        ("SEAM", loop and (s.seam_db > SEAM_JUMP_DB or abs(s.seam_lvl) > lvl_limit)),
    ]
    s.flags += [name for name, hit in checks if hit]
    return s
