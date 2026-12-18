"""Real LZX measurement on temporary COPIES of a small sample of game files (never the game files themselves).

1. Pick a size-weighted sample (<= budget bytes, default 200 MB) across the installed games: each game gets a share
   proportional to its size, split over a few files picked by size, a slice from the middle of each file.
2. Copy those slices into a new folder under %TEMP% (only reads the game files).
3. Run Windows' own `compact /c /exe:lzx` on the copies only, read their size on disk, delete the folder.
The same bytes also go through the LZMA stand-in, so both ratios are measured on identical data.
"""
import lzma
import os
import shutil
import subprocess
import tempfile
import time

_LZ = [{"id": lzma.FILTER_LZMA2, "preset": 1}]
CHUNK = 32768  # WOF compresses in 32 KiB chunks
MIN_SLICE = 256 * 1024


def _lzma_size(data):
    out = 0
    for i in range(0, len(data), CHUNK):
        c = data[i:i + CHUNK]
        out += min(len(c), len(lzma.compress(c, format=lzma.FORMAT_RAW, filters=_LZ)))
    return out


def plan(games, budget):
    """games: [(name, [(path, size)], total_size)] -> [(name, path, offset, length)], at most `budget` bytes."""
    games = [g for g in games if g[2] > 0]
    total = sum(g[2] for g in games)
    out = []
    if not total:
        return out
    for name, files, size in sorted(games, key=lambda g: -g[2]):
        share = int(budget * size / total)
        if share < MIN_SLICE:
            continue
        n = max(1, min(16, len(files), share // MIN_SLICE))
        step = size / n
        picks, acc, k = [], 0, 0
        for p, s in files:
            acc += s
            while k < n and acc > k * step + step / 2:
                picks.append((p, s))
                k += 1
        per = share // max(1, len(set(picks)))
        for p, s in dict(picks).items():
            ln = min(s, per)
            if ln < CHUNK:
                continue
            ln -= ln % CHUNK
            out.append((name, p, max(0, s // 2 - ln // 2), ln))
    return out


def run_compact(paths):
    """Compress the given files with WOF LZX (Windows `compact`). Returns an error string or None."""
    for i in range(0, len(paths), 40):
        r = subprocess.run(["compact", "/c", "/exe:lzx", "/i", "/q"] + paths[i:i + 40],
                           capture_output=True, text=True, errors="replace")
        if r.returncode != 0:
            return f"compact exit {r.returncode}: {(r.stdout + r.stderr).strip()[-300:]}"
    return None


def measure(games, budget=200 << 20, compactor=run_compact, on_disk=None, tmp_root=None):
    """Returns a dict: sample bytes, LZX on-disk bytes, LZMA bytes on the same data, per game; or {"error": ...}."""
    if on_disk is None:
        from .scan import _on_disk as on_disk
    t0 = time.time()
    tmp_root = tmp_root or tempfile.gettempdir()
    try:
        if shutil.disk_usage(tmp_root).free < 2 * budget + (1 << 30):
            return {"error": "not enough free space in TEMP for the sample; skipped"}
    except OSError as e:
        return {"error": f"TEMP not usable: {e}"}
    slices = plan(games, budget)
    if not slices:
        return {"error": "no game data to sample"}
    d = tempfile.mkdtemp(prefix="gsr-lzx-", dir=tmp_root)
    try:
        copies = []
        for i, (name, src, off, ln) in enumerate(slices):
            try:
                with open(src, "rb") as f:
                    f.seek(off)
                    data = f.read(ln)
            except OSError:
                continue
            if not data:
                continue
            dst = os.path.join(d, f"s{i:04d}.bin")
            with open(dst, "wb") as f:
                f.write(data)
            copies.append((name, dst, len(data), _lzma_size(data)))
        if not copies:
            return {"error": "could not read any sample"}
        err = compactor([c[1] for c in copies])
        if err:
            return {"error": err}
        per = {}
        raw = lzx = lz = 0
        for name, dst, n, lzn in copies:
            disk = on_disk(dst)
            if disk is None:
                return {"error": "size on disk unavailable"}
            disk = min(disk, n)
            g = per.setdefault(name, {"name": name, "sample": 0, "lzx": 0, "lzma": 0})
            g["sample"] += n
            g["lzx"] += disk
            g["lzma"] += lzn
            raw += n
            lzx += disk
            lz += lzn
        return {"sample_bytes": raw, "lzx_bytes": lzx, "lzma_bytes": lz, "files": len(copies),
                "per_game": sorted(per.values(), key=lambda g: -g["sample"]), "seconds": round(time.time() - t0, 1)}
    finally:
        shutil.rmtree(d, ignore_errors=True)
