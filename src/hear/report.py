"""Tables and files: per-sound stats, loop results and the batch summary."""

from __future__ import annotations

import csv
import math
from pathlib import Path

from .compare import Comparison
from .models import Stats

MATRIX_MAX = 12  # full similarity matrix only for batches this small

FLAG_HELP = {
    "SILENT": "nothing above -60 dBFS",
    "LATE": "silence before the sound > 10 ms",
    "CLIP": "samples hit max volume (distortion)",
    "HOT": "peak above -0.3 dBFS (no headroom)",
    "SOFT": "attack > 30 ms (soft start)",
    "CUT": "last 5 ms still above -40 dBFS (click / abrupt end)",
    "TAIL": "silence after the sound > 200 ms",
    "BASSY": "> 40 % energy below 200 Hz (thin on phones)",
    "ODD": "> 3 LU from the batch median loudness",
    "TWIN": "similarity >= 98 with another sound (near-identical)",
    "SEAM": "loop wrap clicks or bumps more than anything inside the loop",
}


# --- Cell formatting ---------------------------------------------------------------
def num(v: float, nd: int = 1, signed: bool = False, sep: bool = False) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "–"
    if math.isinf(v):
        return "-inf" if v < 0 else "inf"
    spec = ("+" if signed else "") + ("," if sep else "") + f".{nd}f"
    return format(v, spec)


def hz(v: float) -> str:
    return num(v, 0, sep=True)


def md_cell(text: str) -> str:
    return text.replace("|", "\\|")


def pitch_cell(s: Stats) -> str:
    """'440' for a steady pitch, '300→600 (+12 st)' when it moves at least a semitone."""
    if math.isnan(s.pitch_hz):
        return "–"
    if abs(s.pitch_move_st) >= 1:
        return f"{hz(s.pitch_start_hz)}→{hz(s.pitch_end_hz)} ({s.pitch_move_st:+.0f} st)"
    return hz(s.pitch_hz)


def _lufs(s: Stats) -> str:
    return num(s.lufs) + ("*" if s.lufs_short and math.isfinite(s.lufs) else "")


def _split(s: Stats) -> str:
    return "–" if math.isnan(s.low_pct) else f"{s.low_pct:.0f}/{s.mid_pct:.0f}/{s.high_pct:.0f}"


def _band(s: Stats) -> str:
    return "–" if math.isnan(s.band_lo_hz) else f"{hz(s.band_lo_hz)}–{hz(s.band_hi_hz)}"


def _formants(s: Stats) -> str:
    return "–" if s.formants_hz is None else "/".join(hz(f) for f in s.formants_hz)


# --- Columns: (header, cell function) ------------------------------------------------
SOUND_COLS = [
    ("len_ms", lambda s: num(s.len_ms, 0, sep=True)),
    ("peak_db", lambda s: num(s.peak_db)),
    ("clip", lambda s: str(s.clip)),
    ("rms_db", lambda s: num(s.rms_db)),
    ("lufs", _lufs),
    ("start_ms", lambda s: num(s.start_ms)),
    ("end_ms", lambda s: num(s.end_ms)),
    ("attack_ms", lambda s: num(s.attack_ms)),
    ("decay_ms", lambda s: num(s.decay_ms, 0, sep=True)),
    ("centroid_hz", lambda s: hz(s.centroid_hz)),
    ("low/mid/high %", _split),
    ("band_hz", _band),
    ("noise", lambda s: num(s.noise, 2)),
    ("tonal %", lambda s: num(s.tonal_pct, 0)),
    ("pitch_hz", pitch_cell),
    ("formants_hz", _formants),
]
DLUFS_COL = ("Δlufs", lambda s: num(s.dlufs, signed=True))
NEAREST_COL = ("nearest", lambda s: f"{s.nearest} ({s.nearest_score:.0f})" if s.nearest else "–")
LOOP_COLS = [
    ("len_ms", lambda s: num(s.len_ms, 0, sep=True)),
    ("seam_db", lambda s: num(s.seam_db, signed=True)),
    ("seam_lvl", lambda s: num(s.seam_lvl, signed=True)),
    ("seam_limit", lambda s: "±" + num(s.seam_limit)),
]
FLAGS_COL = ("flags", lambda s: " ".join(s.flags) or "–")


def columns(kind: str) -> list:
    """kind: 'sound' (per-sound stats), 'batch' (+ Δlufs, nearest) or 'loop'."""
    if kind == "loop":
        return LOOP_COLS + [FLAGS_COL]
    if kind == "batch":
        return SOUND_COLS[:5] + [DLUFS_COL] + SOUND_COLS[5:] + [NEAREST_COL, FLAGS_COL]
    return SOUND_COLS + [FLAGS_COL]


def md_table(rows: list[list[str]], head: list[str]) -> str:
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(lines)


def table(stats: list[Stats], kind: str) -> str:
    cols = columns(kind)
    rows = []
    for s in stats:
        if s.error:
            rows.append([s.name] + ["–"] * (len(cols) - 1) + [f"ERROR: {s.error}"])
        else:
            rows.append([s.name] + [cell(s) for _, cell in cols])
    return md_table([[md_cell(c) for c in r] for r in rows], ["file"] + [h for h, _ in cols])


def notes(stats: list[Stats], kind: str) -> list[str]:
    out = []
    if kind != "loop":
        if any(s.lufs_short and math.isfinite(s.lufs) for s in stats):
            out.append("`*` LUFS of a sound < 400 ms: ungated estimate.")
        if any(math.isnan(s.attack_ms) and not s.error and "SILENT" not in s.flags for s in stats):
            out.append("Attack, decay, tonal %, pitch and formants `–` on files > 10 s "
                       "(not meaningful for music).")
        if any(not math.isnan(s.tonal_pct) for s in stats):
            out.append("Pitch `–` = no clear pitch (tonal < 20 %). Formants only for clearly "
                       "pitched, voice-range sounds (tonal ≥ 50 %, pitch ≤ 600 Hz).")
    else:
        out.append("`seam_db` > +6 = click at the wrap. `seam_lvl` beyond `seam_limit` (the "
                   "largest level jump inside the file) = audible bump.")
    used = [f for f in FLAG_HELP if any(f in s.flags for s in stats)]
    if used:
        out.append("Flags: " + "; ".join(f"`{f}` {FLAG_HELP[f]}" for f in used) + ".")
    return out


# --- Documents -----------------------------------------------------------------------
def sound_md(s: Stats, source: Path, kind: str) -> str:
    """One sound's results as a two-column table (kind: 'sound' or 'loop')."""
    title = "loop check" if kind == "loop" else "stats"
    lines = [f"# {s.name}: {title}", "", f"Source: `{source}`", ""]
    if s.error:
        return "\n".join(lines + [f"ERROR: {s.error}"]) + "\n"
    cols = [c for c in columns(kind) if c[0] != "flags"]
    lines.append(md_table([[md_cell(h), md_cell(cell(s))] for h, cell in cols], ["measure", "value"]))
    lines += ["", "Flags: " + (", ".join(f"`{f}` {FLAG_HELP[f]}" for f in s.flags) or "none")]
    lines += [n for n in notes([s], kind) if not n.startswith("Flags:")]
    return "\n".join(lines) + "\n"


def summary_md(stats: list[Stats], cmp: Comparison, source: str) -> str:
    parts = [f"# hear: {len(stats)} sound(s) from `{source}`", ""]
    parts.append(table(stats, "batch"))
    n = notes(stats, "batch")
    if n:
        parts += [""] + n

    if cmp.matrix is not None and len(cmp.names) <= MATRIX_MAX:
        parts += ["", "## Similarity (0–100, tone colour, volume ignored)", ""]
        rows = [[md_cell(name)] + [f"{v:.0f}" if i != j else "·" for j, v in enumerate(cmp.matrix[i])]
                for i, name in enumerate(cmp.names)]
        parts.append(md_table(rows, [""] + [md_cell(x) for x in cmp.names]))

    if cmp.clashes:
        parts += ["", "## Pitch-range overlap (may clash if played together)", ""]
        parts += [f"- {a} ↔ {b}: {pct:.0f}% shared ({hz(lo)}–{hz(hi)} Hz)"
                  for a, b, pct, lo, hi in cmp.clashes]
    return "\n".join(parts) + "\n"


def write_csv(path: Path, stats: list[Stats]) -> None:
    cols = ["file", "error", "len_ms", "peak_db", "clip", "rms_db", "lufs", "lufs_short", "dlufs",
            "start_ms", "end_ms", "attack_ms", "decay_ms", "centroid_hz", "low_pct", "mid_pct",
            "high_pct", "band_lo_hz", "band_hi_hz", "noise", "tonal_pct", "pitch_hz",
            "pitch_start_hz", "pitch_end_hz", "pitch_move_st", "f1_hz", "f2_hz", "f3_hz",
            "nearest", "nearest_score", "flags"]

    def val(v):
        if isinstance(v, float):
            return "" if math.isnan(v) else round(v, 3)
        return v

    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for s in stats:
            d = {c: getattr(s, c, None) for c in cols}
            d["file"], d["error"], d["flags"] = s.name, s.error or "", ";".join(s.flags)
            d["f1_hz"], d["f2_hz"], d["f3_hz"] = s.formants_hz or (math.nan,) * 3
            w.writerow([val(d[c]) for c in cols])
