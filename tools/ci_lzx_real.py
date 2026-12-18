"""CI: a fake PC whose one game holds REAL Windows data (DLLs/EXEs from System32 and the runner's Python install),
to compare Windows LZX with the LZMA stand-in on non-synthetic bytes. Usage: python tools/ci_lzx_real.py OUTDIR [MB]
Note: real games are mostly packed assets (.pak, textures, video), often already compressed; binaries compress
better, so this is an upper-side calibration of LZX vs LZMA, not a game number."""
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tests"))
import fake_tree  # noqa: E402

out, cap = sys.argv[1], int(sys.argv[2] if len(sys.argv) > 2 else 400) << 20
t = fake_tree.Tree(out)
S = r"C:\Program Files (x86)\Steam"
t.reg(r"HKCU\Software\Valve\Steam", SteamPath="c:/program files (x86)/steam")
t.text(S + r"\steamapps\libraryfolders.vdf", '"libraryfolders" { "0" { "path" "C:\\\\Program Files (x86)\\\\Steam" } }')
t.text(S + r"\steamapps\appmanifest_10.acf", fake_tree.acf(10, "RealData", "RealData"))
dst = os.path.join(out, "C", "Program Files (x86)", "Steam", "steamapps", "common", "RealData")
os.makedirs(dst, exist_ok=True)
total = 0
srcs = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32"), os.path.dirname(sys.executable)]
for src in srcs:
    for d, _, files in os.walk(src):
        for f in files:
            if total >= cap or not f.lower().endswith((".dll", ".exe", ".pyd", ".py", ".dat", ".mui")):
                continue
            p = os.path.join(d, f)
            try:
                s = os.path.getsize(p)
                if s < 64 << 10 or s > 64 << 20:
                    continue
                shutil.copyfile(p, os.path.join(dst, f"{total:012d}_{f}"))
                total += s
            except OSError:
                continue
with open(os.path.join(out, "fake.json"), "w", encoding="utf-8") as fh:
    json.dump({"registry": t.registry}, fh)
print(f"copied {total >> 20} MB of real Windows/Python files into the fake game")
