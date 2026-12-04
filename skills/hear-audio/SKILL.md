---
name: hear-audio
description: Analyse audio files (WAV/MP3/OGG/FLAC) with the `hear` CLI to "hear" them as numbers and waveform/spectrogram images. Use whenever asked to check, compare, judge or debug sound effects, jingles, loops or music in a game (e.g. "check this slap sound", "compare these SFX", "is this loop seamless", "will this work on phones").
---

# hear: audio analysis for game sounds

`hear` is installed globally (uv tool). It turns sounds into a stats table and one PNG per sound.
The **numbers are the evidence**; images are a rough visual check.

## Run it

```
hear [COMMAND] [path] [--start S] [--end S] [--split N]
```

| Command | Use for |
| --- | --- |
| `hear [path]` / `hear all` | everything: stats, images, batch comparison (default) |
| `hear stats` | numbers only (fastest) |
| `hear images` | PNGs only (no pitch line, no flags in the title) |
| `hear compare` | batch table only (needs 2+ sounds) |
| `hear loop` | seam check: run it on loop files only (a one-shot "fails" by design) |

- Path = a file or folder; defaults to the current folder. Only `.wav .mp3 .ogg .flac` directly
  inside it are used (not subfolders).
- **Results are written next to the audio**, so it changes the folder it reads:
  - `<name>_hear/`: `<name>.png`, `<name>_stats.md`, `<name>_loop.md`
  - `_hear_summary/`: `summary.md` + `summary.csv` (2+ sounds)
  
  Reruns overwrite them. In a game repo, these should be git-ignored (`*_hear/`, `_hear_summary/`).
- Stdout has the table, then where things were saved. Read stdout first.
- `--start/--end` zoom in. `--split N` (`all`, `images`) cuts long audio into N-second images.
- `hear all --no-summary`: per-sound results only, no `_hear_summary/`.

## Workflow

1. Run `hear` on the folder (batch = one table, best for comparing).
2. Read the table and the flags. Compare rows against each other, not just against the rules.
3. Open a PNG from `<name>_hear/` (Read tool) only to confirm something odd: a flag, an outlier,
   a seam.
4. Report in plain words with numbers: "slap_03 starts 40 ms late, is 4 LUFS quieter than the
   others and has 55 % of its energy below 200 Hz, so it'll sound thin on phones."
5. Never claim a sound is good or bad; say what is measurably there. Taste is the user's call.

## Columns

| Column | Meaning | Rule of thumb (SFX) |
| --- | --- | --- |
| `len_ms` | length | |
| `peak_db` | loudest sample, dBFS (0 = max) | −1 to −3 is healthy headroom |
| `clip` | samples at max volume | > 0 = distortion |
| `rms_db` | average level of the audible part | |
| `lufs` | perceived loudness; `*` = sound < 400 ms (ungated estimate) | match variations within ~1–2 LU |
| `Δlufs` | vs batch median | > ±3 = stands out |
| `start_ms` | silence before the sound | hits/UI: < 5 ms ideal, > 10 ms feels late |
| `end_ms` | silence after the sound | wasted length, delays loop/retrigger |
| `attack_ms` | 10 → 90 % rise (≈5 ms resolution) | < 10 punchy, > 30 soft |
| `decay_ms` | peak until it falls 40 dB | how long it rings |
| `centroid_hz` | brightness | < ~1 kHz dull/warm, > ~4 kHz bright/harsh |
| `low/mid/high %` | energy < 200 Hz / 200–4k / > 4k | low > 40 % = thin on phone speakers |
| `band_hz` | range holding the central 80 % of energy | overlapping bands may clash |
| `noise` | spectral flatness: ~0 pure tone, ~0.5 white noise (breathiness/hiss) | whooshes, hits high; beeps, chimes near 0 |
| `tonal %` | share of the energy with a clear pitch | < 20 = noise-like, > 80 = clearly pitched |
| `pitch_hz` | median F0 (the note); `300→600 (+12 st)` = moves (st = semitones, 12 = octave) | rising pitch reads "up/positive" (rewards, UI confirm); falling reads "down/negative" |
| `formants_hz` | F1/F2/F3, the mouth-shape peaks; only for voice-like sounds | higher formants = smaller/cartoonier voice; compare voice lines meant to be the same character |
| `nearest` | most similar other sound, 0–100 (tone colour, volume ignored) | variations: ~85–97 good; ≥ 98 near-identical; < 70 not the same family |
| `seam_db` | `loop` cmd: wrap jump vs a normal sample step | > +6 = click at loop point |
| `seam_lvl` | `loop` cmd: level of last vs first 50 ms | flagged only if beyond `seam_limit`, the largest level jump inside the file (so drum loops starting on a kick pass) |

Attack, decay, tonal %, pitch and formants show `–` for files > 10 s (music). Pitch `–` on a
short sound means it has no clear pitch. Formants need tonal ≥ 50 % and pitch ≤ 600 Hz.

In `_hear_summary/summary.md`, below the table: a similarity matrix (≤ 12 sounds) and a pitch-range overlap list (pairs that may
clash when played together; only matters if they actually play at the same time).

## Flags

`SILENT` nothing above −60 dBFS · `LATE` start > 10 ms · `CLIP` hits max · `HOT` peak > −0.3 dBFS ·
`SOFT` attack > 30 ms · `CUT` last 5 ms above −40 dBFS (click/abrupt end) · `TAIL` end silence >
200 ms · `BASSY` low > 40 % · `ODD` > 3 LU from batch median · `TWIN` similarity ≥ 98 · `SEAM`
loop wrap clicks (`seam_db` > +6) or bumps more than anything inside the loop.

Flags are hints. `SOFT` is fine for whooshes/swells, `TAIL` is fine for reverb tails, and `CUT`
is expected on loops. Judge them against what the sound is for.

## Images

The waveform (top) has dashed clip lines at ±1 and grey shading over the silence at the start and
end. The spectrogram (bottom) has a log pitch axis: bright = loud. The dashed line at 200 Hz is the
phone-speaker cutoff. Energy under it disappears on phones. A cyan line, when present, is the
pitch (F0) over time. It can sit below the bright lines with no energy under it: overtones at 2×
and 3× a note are heard as that note (the "missing fundamental"), so the pitch is still right.

## Limits

- It sees only the file, not in-game playback (distance falloff, mixing, engine volume).
- It can't measure fit or quality. It doesn't do music theory (key, chords).
- Analysis only: it never edits audio (no pitch or formant shifting).
