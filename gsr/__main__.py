"""Command line: GameSpaceScan.exe [--root FAKE] [--out DIR] [--no-compress-estimate] [--no-lzx] [--no-open] [--no-pause]"""
import argparse
import os
import sys

from . import __version__
from .ctx import Ctx
from .report import to_text, write_all
from .scan import Scanner


def main(argv=None):
    ap = argparse.ArgumentParser(prog="GameSpaceScan", description="Read-only scan of reclaimable space on a gaming PC.")
    ap.add_argument("--root", help="scan a fake tree (tests): folder with C/, D/... and fake.json")
    ap.add_argument("--out", help="where to write the reports (default: next to the program, else Documents)")
    ap.add_argument("--no-compress-estimate", action="store_true", help="skip the compression estimate (faster)")
    ap.add_argument("--no-lzx", action="store_true",
                    help="skip the real LZX measurement (it copies <=200 MB of game data to TEMP, compresses the copies, deletes them)")
    ap.add_argument("--no-open", action="store_true", help="don't open the HTML report")
    ap.add_argument("--no-pause", action="store_true", help="don't wait for Enter at the end")
    ap.add_argument("--version", action="version", version=__version__)
    a = ap.parse_args(argv)
    frozen = getattr(sys, "frozen", False)
    if not frozen:
        a.no_pause = True
    print(f"Game Space Reclaimer {__version__}: read-only scan, your files will not be changed. This takes 1-5 minutes...")
    if not a.no_lzx and not a.no_compress_estimate and os.name == "nt":
        print("(To measure compression it copies a small sample, max 200 MB, to your TEMP folder, compresses the copies and deletes them.)")
    ctx = Ctx(a.root)
    res = Scanner(ctx, compress_estimate=not a.no_compress_estimate, lzx=False if a.no_lzx else None).run()
    out = a.out or (os.path.dirname(sys.executable) if frozen else os.getcwd())
    try:
        payload, paths = write_all(res, ctx, out)
    except OSError:
        out = os.path.join(os.path.expanduser("~"), "Documents")
        payload, paths = write_all(res, ctx, out)
    print()
    print(to_text(res, ctx))
    print()
    print("Reports written:")
    for p in paths.values():
        print("  " + p)
    print("Send back the file gsr-result.json (or the box at the top of the HTML report).")
    if os.name == "nt" and not a.no_open:
        try:
            os.startfile(paths["GameSpaceReport.html"])
        except OSError:
            pass
    if not a.no_pause:
        try:
            input("\nPress Enter to close.")
        except EOFError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
