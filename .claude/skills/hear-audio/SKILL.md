---
name: hear-audio
description: Analyse game audio (WAV/MP3/OGG/FLAC) with the `hear` CLI, which turns sounds into numbers and waveform/spectrogram PNGs. Use to check, compare, judge or debug SFX, loops or music ("check this hit sound", "compare these SFX", "is this loop seamless").
---

# hear

`hear` lets you "hear" audio as measurements: level, loudness, timing, brightness, pitch, noise,
similarity. Analysis only: it never edits audio. The numbers are the evidence; PNGs are a visual check.

## Commands

Path = file or folder (default `.`). Folders: only `.wav .mp3 .ogg .flac` directly inside, no subfolders.
One path per run: `hear a.wav b.wav` fails. To compare chosen files, put them in their own folder.

| Command | Use |
| --- | --- |
| `hear [path]` | = `hear all`: stats + images + batch comparison |
| `hear stats [path]` | numbers only (fastest) |
| `hear images [path]` | PNGs only |
| `hear compare [path]` | batch comparison only (2+ sounds) |
| `hear loop [path]` | loop seam check; loop files only (one-shots fail it by design) |

Options: `--start S --end S` (zoom, seconds) · `--split N` (one PNG per N s; `all`, `images`) ·
`--no-summary` (skip batch comparison; `all`).

## Output

Written next to the audio, overwritten on rerun:
- `<name>_hear/`: `<name>_stats.md`, `<name>.png`, `<name>_loop.md`
- `_hear_summary/`: `summary.md` + `summary.csv` (2+ sounds: Δlufs, nearest, similarity grid, pitch clashes)

Stdout prints the same table. Read stdout first; open a PNG only to confirm something odd.

## Reading results

- `lufs`: loudness; variations should match within ~1–2 LU. `Δlufs` > ±3 vs batch = stands out.
- `start_ms` > 10: feels late. `attack_ms` < 10 punchy, > 30 soft.
- `low %` > 40: thin on phone speakers (energy under 200 Hz is lost).
- `centroid_hz`: < 1 kHz dull, > 4 kHz bright. `noise` ~0 tone, ~0.5 hiss. `tonal %` > 80 pitched.
- `pitch_hz` `a→b (+N st)`: rising = positive/reward, falling = negative.
- `nearest` 0–100 (volume ignored): 85–97 good variation, ≥ 98 near-duplicate, < 70 different family.
- Files > 10 s show `–` for attack, decay, tonal, pitch, formants.

Flags are hints, judge against the sound's purpose: `SILENT LATE CLIP HOT SOFT CUT TAIL BASSY ODD TWIN SEAM`
(`CUT` is normal on loops, `TAIL` on reverb, `SOFT` on whooshes).

## Report

State what is measurable, with numbers and plain words: "hit_03 starts 40 ms late and is 4 LU
quieter than the rest." Don't call a sound good or bad; that's the user's call.
