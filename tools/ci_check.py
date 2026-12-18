"""CI: scan a fake tree (python or the built exe) and compare with the bytes fake_tree.py planted.
Usage: python tools/ci_check.py FAKE_ROOT [RESULT_JSON_FROM_EXE]"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from gsr.ctx import Ctx  # noqa: E402
from gsr.scan import Scanner  # noqa: E402

root = sys.argv[1]
exp = json.load(open(os.path.join(root, "expected.json")))
ok = True
if len(sys.argv) > 2:
    got = json.load(open(sys.argv[2]))
    for c, v in exp.items():
        for k in ("safe", "check"):
            want = round(v[k] / 1024 ** 3, 2)
            have = got["categories"][c][f"{k}_gb"]
            if abs(want - have) > 0.011:
                print(f"::error::exe {c}.{k}: want {want} GB, got {have} GB"); ok = False
    print("exe result:", json.dumps({c: got["categories"][c] for c in exp}))
else:
    res = Scanner(Ctx(root)).run()
    got = {c: {"safe": 0, "check": 0} for c in exp}
    for it in res.items:
        got[it.cat]["safe" if it.safe else "check"] += it.size
    if got != exp:
        print(f"::error::python scan mismatch: want {exp} got {got}"); ok = False
    print("python scan bytes:", json.dumps(got))
sys.exit(0 if ok else 1)
