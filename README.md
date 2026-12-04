# Hear Audio

Lets an agent "hear" game audio. It turns sound files (WAV, MP3, OGG, FLAC) into numbers and a
waveform/spectrogram image, so they can be checked and compared. Analysis only: it never edits
audio. The agent guide is `.claude/skills/hear-audio/SKILL.md`.

## Install

From this folder:

```
uv tool install -e .
```

`-e` links the tool to this folder, so code edits apply right away with no reinstall.

How it works:

1. uv creates a private virtual environment (an isolated Python with its own libraries) for the
   tool: `%APPDATA%\uv\tools\hear` on Windows, `~/.local/share/uv/tools/hear` on macOS/Linux.
2. It installs the dependencies from `pyproject.toml` (librosa, soundfile, numpy, matplotlib,
   pyloudnorm) into that environment.
3. Instead of copying the `hear` package into the environment's `site-packages`, it writes one
   file, `hear.pth`, that holds a single line: the path to this project's `src/` folder.
4. At startup, Python reads every `.pth` file in `site-packages` and adds the paths inside to
   `sys.path` (the list of folders it imports from). So `import hear` loads `src/hear/` directly.
5. It creates a launcher, `hear.exe` (`hear` on macOS/Linux), in `~/.local/bin`. That folder is
   on your PATH. The launcher runs `hear.cli:main`, as set in `[project.scripts]`.

Result: each run imports the current `.py` files, so edits show up on the next run.

Reinstall with `uv tool install -e . --force` only when `pyproject.toml` changes (a new
dependency or a renamed command), since those are set at install time. Without `-e`, the code is
copied, so every edit needs `uv tool install . --reinstall`.

## Set up your agent

The skill tells the agent when and how to use `hear`. Copy the `.claude/skills/hear-audio/`
folder to one of these:

| Where | Path | Agent sees it |
| --- | --- | --- |
| One project | `<project>/.claude/skills/hear-audio/` | only in that project |
| Global | `~/.claude/skills/hear-audio/`| in every project |

The tool must be installed first (see Install), since the skill only calls the `hear` command.

## Ask your agent

Name the command and the audio. Examples:

| Say | Agent runs | You get |
| --- | --- | --- |
| "Use hear on `sfx/hit.wav` and show me the spectrogram" | `hear sfx/hit.wav` | stats + waveform/spectrogram PNG, explained |
| "Use hear on `sfx/` and compare the sounds" | `hear sfx/` | stats + PNG per sound, comparison table (loudness, similarity, clashes) |
| "Run hear stats on `sfx/` and tell me which sound is too quiet" | `hear stats sfx/` | numbers only, quickest |
| "Run hear loop on `music/loop.ogg`, is it seamless?" | `hear loop music/loop.ogg` | clicks or jumps at the loop point |
| "Use hear on `music/theme.ogg` from 30 to 45 s" | `hear music/theme.ogg --start 30 --end 45` | close-up of that part |

## Commands

Path is a file or folder (default: current folder). Results go next to the audio:
`<name>_hear/` per sound, `_hear_summary/` for a folder of 2+ sounds.

| Command | What it does |
| --- | --- |
| `hear [path]` | same as `hear all` |
| `hear all [path]` | stats, images and the batch comparison |
| `hear stats [path]` | numbers only (`<name>_stats.md`) |
| `hear images [path]` | waveform + spectrogram PNG only |
| `hear compare [path]` | batch comparison only (needs 2+ sounds) |
| `hear loop [path]` | checks the loop point for clicks or jumps (use on loops only) |

| Option | What it does |
| --- | --- |
| `--start S` / `--end S` | analyse only part of the file (seconds) |
| `--split N` | one image per N-second chunk (`all`, `images`) |
| `--no-summary` | skip `_hear_summary/` (`all`) |
