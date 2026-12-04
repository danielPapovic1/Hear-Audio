"""`hear` command: turn audio files into numbers and pictures Claude can read.

Results go next to the audio: each sound gets <name>_hear/, and a folder run gets one
_hear_summary/ for the batch comparison.
"""

from __future__ import annotations

import argparse
import re
import sys
import warnings
from pathlib import Path

from . import loader
from .compare import compare
from .measure import measure
from .models import Stats
from .report import notes, sound_md, summary_md, table, write_csv

SUMMARY_DIR = "_hear_summary"
FOLDER_SUFFIX = "_hear"
LIST_MAX = 12  # list each output folder by name only for batches this small

COMMANDS = {
    "all": "everything: stats + images + batch comparison (default)",
    "stats": "numbers only: <name>_hear/<name>_stats.md per sound",
    "images": "waveform + spectrogram PNG per sound",
    "compare": "batch table (loudness vs group, similarity, clashes) in _hear_summary/",
    "loop": "loop seam check: <name>_hear/<name>_loop.md per sound",
}


def parse(argv: list[str] | None) -> argparse.Namespace:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or (argv[0] not in COMMANDS and argv[0] not in ("-h", "--help")):
        argv.insert(0, "all")  # bare `hear [path]` = `hear all [path]`

    p = argparse.ArgumentParser(
        prog="hear",
        description="Analyse game audio (.wav .mp3 .ogg .flac). Results are saved next to the "
                    "audio: <name>_hear/ per sound, _hear_summary/ for a folder.",
        epilog="`hear [path]` with no command runs `all`. Path defaults to the current folder.",
    )
    sub = p.add_subparsers(dest="cmd", metavar="COMMAND")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("target", nargs="?", default=".",
                        help="audio file or folder (default: current folder; subfolders ignored)")
    common.add_argument("--start", type=float, metavar="S", help="start at S seconds")
    common.add_argument("--end", type=float, metavar="S", help="stop at S seconds")
    for name, text in COMMANDS.items():
        sp = sub.add_parser(name, parents=[common], help=text, description=text)
        if name in ("all", "images"):
            sp.add_argument("--split", type=float, metavar="N", help="one image per N-second chunk")
        if name == "all":
            sp.add_argument("--no-summary", action="store_true",
                            help=f"skip the batch comparison ({SUMMARY_DIR}/)")

    a = p.parse_args(argv)
    if a.start is not None and a.start < 0:
        p.error("--start must be >= 0")
    if a.end is not None and a.end <= (a.start or 0):
        p.error("--end must be after --start")
    if getattr(a, "split", None) is not None and a.split <= 0:
        p.error("--split must be > 0")
    return a


def clear_images(folder: Path, name: str) -> None:
    """Remove this sound's PNGs from an earlier run (whole image or --split chunks)."""
    pattern = re.compile(re.escape(name) + r"(_\d{3})?\.png")
    for f in folder.glob("*.png"):
        if pattern.fullmatch(f.name):
            f.unlink()


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    warnings.filterwarnings("ignore")
    args = parse(argv)
    cmd = args.cmd

    target = Path(args.target).resolve()
    files = loader.find_files(target)
    if not files:
        print(f"hear: no .wav/.mp3/.ogg/.flac audio found at {target}", file=sys.stderr)
        return 1
    if cmd == "compare" and len(files) < 2:
        print("hear compare: needs a folder with at least 2 sounds", file=sys.stderr)
        return 2

    base = target if target.is_dir() else target.parent
    do_measure = cmd in ("all", "stats", "compare", "loop")
    do_images = cmd in ("all", "images")
    stats: list[Stats] = []
    folders: list[Path] = []
    n_png = 0

    for path, name in zip(files, loader.unique_names(files)):
        folder = path.parent / f"{name}{FOLDER_SUFFIX}"
        try:
            sound = loader.load(path, name, args.start, args.end)
        except Exception as e:  # unreadable file: report it, keep going
            stats.append(Stats(name, error=f"{type(e).__name__}: {e}"))
            continue

        st = None
        if do_measure:
            try:
                st = measure(sound, loop=cmd == "loop")
            except Exception as e:
                st = Stats(name, error=f"measure failed: {e}")
            stats.append(st)

        if cmd == "compare":
            continue  # batch output only: no per-sound folder
        folder.mkdir(exist_ok=True)
        folders.append(folder)
        if cmd in ("all", "stats"):
            (folder / f"{name}_stats.md").write_text(sound_md(st, path, "sound"), encoding="utf-8")
        if cmd == "loop":
            (folder / f"{name}_loop.md").write_text(sound_md(st, path, "loop"), encoding="utf-8")
        if do_images:
            try:
                from .plot import render_all  # matplotlib loads only when images are wanted

                clear_images(folder, name)
                n_png += len(render_all(sound, folder, st, getattr(args, "split", None)))
            except Exception as e:
                print(f"hear: image failed for {name}: {e}", file=sys.stderr)

    # Terminal output (and the batch summary)
    summary_dir = None
    want_summary = cmd == "compare" or (cmd == "all" and not args.no_summary)
    if want_summary and len(stats) >= 2:
        cmp = compare(stats)
        md = summary_md(stats, cmp, str(target))
        summary_dir = base / SUMMARY_DIR
        summary_dir.mkdir(exist_ok=True)
        (summary_dir / "summary.md").write_text(md, encoding="utf-8")
        write_csv(summary_dir / "summary.csv", stats)
        print(md)
    elif stats:
        kind = "loop" if cmd == "loop" else "sound"
        print(f"# hear {cmd}: {len(stats)} sound(s) from `{target}`\n")
        print(table(stats, kind))
        extra = notes(stats, kind)
        if extra:
            print("\n" + "\n".join(extra))
        print()
    else:
        print(f"# hear images: {n_png} PNG(s)\n")

    if folders:
        print(f"Per-sound results ({len(folders)}): " + (
            ", ".join(f"{f.name}/" for f in folders) if len(folders) <= LIST_MAX
            else f"*{FOLDER_SUFFIX}/") + f" in {base}")
    if n_png:
        print(f"Images: {n_png} PNG(s)")
    if summary_dir:
        print(f"Batch summary: {summary_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
