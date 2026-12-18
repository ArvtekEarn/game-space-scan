import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import fake_tree  # noqa: E402
from gsr import vdf  # noqa: E402
from gsr.ctx import Ctx  # noqa: E402
from gsr.report import to_json, to_text, to_html, write_all, Sanitizer  # noqa: E402
from gsr.scan import Scanner  # noqa: E402


def snapshot(root):
    out = {}
    for d, _, files in os.walk(root):
        for f in files:
            p = os.path.join(d, f)
            st = os.stat(p)
            out[p] = (st.st_size, st.st_mtime_ns)
    return out


class TestVdf(unittest.TestCase):
    def test_new_and_old_libraryfolders(self):
        new = vdf.loads('"libraryfolders" { "0" { "path" "C:\\\\Steam" "apps" { "1" "2" } } "1" { "path" "D:\\\\Lib" } }')
        self.assertEqual(new["libraryfolders"]["1"]["path"], "D:\\Lib")
        old = vdf.loads('"LibraryFolders"\n{\n "TimeNextStatsReport" "1"\n "1" "E:\\\\Games"\n}')
        self.assertEqual(old.iget("libraryfolders")["1"], "E:\\Games")

    def test_comments_bom_case(self):
        kv = vdf.loads('\ufeff// hi\n"AppState" { "InstallDir" "X" }')
        self.assertEqual(kv.iget("appstate").iget("installdir"), "X")


class TestScan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = cls.tmp.name
        cls.expect = fake_tree.build(cls.root)
        cls.before = snapshot(cls.root)
        cls.ctx = Ctx(cls.root)
        cls.res = Scanner(cls.ctx).run()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def totals(self):
        got = {c: {"safe": 0, "check": 0} for c in self.expect}
        for it in self.res.items:
            got[it.cat]["safe" if it.safe else "check"] += it.size
        return got

    def labels(self):
        return {i.label: i for i in self.res.items}

    def test_category_totals_exact(self):
        self.assertEqual(self.totals(), self.expect, "\n".join(f"{i.cat} {i.safe} {i.size} {i.label}" for i in self.res.items))

    def test_launchers_found(self):
        f = {l.name: (l.found, len(l.games)) for l in self.res.launchers}
        self.assertEqual(f, {"Steam": (True, 2), "Epic Games": (True, 1), "GOG": (True, 1), "EA app": (True, 1),
                             "Ubisoft Connect": (True, 1), "Battle.net": (True, 1)})

    def test_installed_games_never_listed(self):
        for it in self.res.items:
            for g in ("Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta", "Diablo IV", "Manual"):
                if it.cat == "leftover":
                    self.assertFalse(it.path.rstrip("/\\").endswith(os.sep + g), it.path)

    def test_read_only(self):
        self.assertEqual(snapshot(self.root), self.before)

    def test_no_double_count(self):
        paths = [os.path.normcase(i.path) for i in self.res.items]
        for a in paths:
            for b in paths:
                self.assertFalse(a != b and b.startswith(a + os.sep), (a, b))

    def test_compression_estimate(self):
        c = self.res.compress
        self.assertGreater(c["games_bytes"], 0)
        # zero-filled pak compresses, random exe doesn't: saving between 0 and total
        self.assertGreater(c["estimated_saving"], 0)
        self.assertLess(c["estimated_saving"], c["games_bytes"])

    def test_json_has_no_user_or_paths(self):
        payload = to_json(self.res, self.ctx)
        s = json.dumps(payload)
        self.assertNotIn("tester", s)
        self.assertNotIn(":\\\\", s)
        self.assertNotIn(self.root, s)
        self.assertGreater(payload["reclaimable_safe_gb"], 0.2)
        self.assertEqual(sorted(payload["drives"]), ["C:", "D:"])

    def test_reports_written_and_sanitized(self):
        with tempfile.TemporaryDirectory() as out:
            payload, paths = write_all(self.res, self.ctx, out)
            for p in paths.values():
                with open(p, encoding="utf-8") as fh:
                    txt = fh.read()
                self.assertNotIn("tester", txt)
            with open(paths["GameSpaceReport.txt"], encoding="utf-8") as fh:
                self.assertIn("%USERPROFILE%\\AppData", fh.read())


class TestSanitizer(unittest.TestCase):
    def test_strips(self):
        class C:
            env = {"USERNAME": "Alexandre", "USERPROFILE": r"C:\Users\Alexandre"}
        s = Sanitizer(C())
        self.assertEqual(s(r"C:\Users\Alexandre\AppData\Local\X"), r"%USERPROFILE%\AppData\Local\X")
        self.assertEqual(s(r"D:\Users\bob\x"), r"D:\Users\<user>\x")
        self.assertEqual(s(r"E:\alexandre-games\y"), r"E:\<user>-games\y")


class TestCrossLauncherLeftovers(unittest.TestCase):
    """Regression, PC 1 scan 18 Dec 2026: Epic's Alan Wake 2 (107 GB) was listed as "Ubisoft Connect: AlanWake2".
    Leftovers were checked against the installed games of the folder's own launcher only."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        t = fake_tree.Tree(cls.tmp.name)
        MB = fake_tree.MB
        U = r"C:\Program Files (x86)\Ubisoft\Ubisoft Game Launcher"
        E = r"C:\ProgramData\Epic\EpicGamesLauncher\Data\Manifests"
        # one shared folder D:\Games: a Ubisoft game and an Epic game side by side
        t.reg(r"HKLM\SOFTWARE\WOW6432Node\Ubisoft\Launcher\Installs\1", InstallDir="D:/Games/UbiGame/")
        t.f(r"D:\Games\UbiGame\ubi.exe", 1 * MB)
        t.f(r"D:\Games\UbiGame\uplay_install.state", 1)
        t.text(E + r"\AW2.item", json.dumps({"DisplayName": "Alan Wake 2", "AppName": "Dill",
                                              "InstallLocation": "D:\\Games\\AlanWake2",
                                              "LaunchExecutable": "AlanWake2.exe"}))
        t.f(r"D:\Games\AlanWake2\AlanWake2.exe", 2 * MB)
        t.f(r"D:\Games\AlanWake2\.egstore\x.manifest", 1)
        # an Epic game installed inside Ubisoft's own games folder
        t.text(E + r"\Other.item", json.dumps({"DisplayName": "Other", "AppName": "oth",
                                                "InstallLocation": U + r"\games\OtherEpic"}))
        t.f(U + r"\games\OtherEpic\Bin\other.exe", 1 * MB)
        # Epic files with no manifest (Epic lost track): still Epic's, never "Ubisoft Connect"
        t.f(U + r"\games\LostEpic\lost.exe", 3 * MB)
        t.f(U + r"\games\LostEpic\.egstore\y.manifest", 1)
        # a program Windows lists by its icon only (no InstallLocation)
        t.reg(r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Indie",
              DisplayName="Indie", DisplayIcon='"D:\\Games\\Indie\\bin\\indie.exe",0')
        t.f(r"D:\Games\Indie\bin\indie.exe", 1 * MB)
        # a real Ubisoft leftover: must still be found
        t.f(U + r"\games\OldUbi\old.exe", 4 * MB)
        # unknown program in the shared folder: named after both launchers, not one at random
        t.f(r"D:\Games\Mystery\m.exe", 1 * MB)
        with open(os.path.join(cls.tmp.name, "fake.json"), "w", encoding="utf-8") as fh:
            json.dump({"registry": t.registry}, fh)
        cls.res = Scanner(Ctx(cls.tmp.name), compress_estimate=False).run()
        cls.left = {i.label: i for i in cls.res.items if i.cat == "leftover"}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_installed_games_of_other_launchers_not_leftovers(self):
        names = {os.path.basename(i.path.rstrip("/\\")) for i in self.left.values()}
        for g in ("AlanWake2", "UbiGame", "OtherEpic", "Indie"):
            self.assertNotIn(g, names, self.left)

    def test_lost_epic_game_labelled_epic(self):
        self.assertIn("Epic Games: LostEpic", self.left)
        self.assertFalse(self.left["Epic Games: LostEpic"].safe)
        self.assertNotIn("Ubisoft Connect: LostEpic", self.left)

    def test_real_leftover_still_found(self):
        self.assertIn("Ubisoft Connect: OldUbi", self.left)
        self.assertEqual(set(self.left), {"Epic Games: LostEpic", "Ubisoft Connect: OldUbi",
                                          "Epic Games / Ubisoft Connect: Mystery"})


def _lzx_game_tree(root):
    """A fake Steam game with mixed content: text-like (compresses), random (doesn't), zeros (compresses a lot)."""
    t = fake_tree.Tree(root)
    S = r"C:\Program Files (x86)\Steam"
    t.reg(r"HKCU\Software\Valve\Steam", SteamPath="c:/program files (x86)/steam")
    t.text(S + r"\steamapps\libraryfolders.vdf", '"libraryfolders" { "0" { "path" "C:\\\\Program Files (x86)\\\\Steam" } }')
    t.text(S + r"\steamapps\appmanifest_10.acf", fake_tree.acf(10, "Alpha", "Alpha"))
    G = S + r"\steamapps\common\Alpha"
    t.f(G + r"\alpha.exe", 4 * fake_tree.MB, rand=True)
    t.text(G + r"\data\strings.txt", "".join(f"line {i}: the quick brown fox jumps over item {i % 977}\n" for i in range(200000)))
    t.f(G + r"\data\zeros.pak", 6 * fake_tree.MB)
    with open(os.path.join(root, "fake.json"), "w", encoding="utf-8") as fh:
        json.dump({"registry": t.registry}, fh)
    return os.path.join(root, "C", "Program Files (x86)", "Steam", "steamapps", "common", "Alpha")


class TestLzx(unittest.TestCase):
    def test_plan_budget_and_weights(self):
        from gsr.lzx import plan
        big = [(f"/b/{i}", 1 << 30) for i in range(20)]
        small = [("/s/0", 10 << 20)]
        sl = plan([("Big", big, 20 << 30), ("Small", small, 10 << 20)], 200 << 20)
        self.assertLessEqual(sum(x[3] for x in sl), 200 << 20)
        self.assertEqual({x[0] for x in sl}, {"Big"})  # Small's share (0.1 MB) is under the minimum slice
        self.assertTrue(all(x[2] + x[3] <= 1 << 30 for x in sl))

    def test_measure_with_fake_compactor_cleans_up(self):
        from gsr.lzx import measure
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as tmp:
            game = _lzx_game_tree(root)
            before = snapshot(root)
            seen = []
            m = measure([("Alpha", [(p, s) for p, s, _ in __import__("gsr.fs").fs.walk_files(game)], 20 << 20)],
                        budget=8 << 20, compactor=lambda ps: seen.extend(ps), on_disk=lambda p: os.path.getsize(p) // 2,
                        tmp_root=tmp)
            self.assertNotIn("error", m)
            self.assertAlmostEqual(m["lzx_bytes"] / m["sample_bytes"], 0.5, places=2)
            self.assertLess(m["lzma_bytes"], m["sample_bytes"])
            self.assertTrue(seen and all(p.startswith(tmp) for p in seen))  # only copies in TEMP are compressed
            self.assertEqual(os.listdir(tmp), [])                           # copies deleted
            self.assertEqual(snapshot(root), before)                        # game files untouched

    @unittest.skipUnless(os.name == "nt", "needs Windows compact.exe")
    def test_real_lzx_on_windows(self):
        from gsr.scan import _on_disk
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as tmp:
            game = _lzx_game_tree(root)
            before = snapshot(root)
            res = Scanner(Ctx(root), lzx=True, lzx_budget=16 << 20, lzx_kwargs={"tmp_root": tmp}).run()
            m = res.compress["lzx"]
            self.assertNotIn("error", m, m)
            self.assertGreater(m["ratio"], 0.0)
            self.assertLess(m["ratio"], 0.9)
            self.assertEqual(os.listdir(tmp), [])
            self.assertEqual(snapshot(root), before)
            for p, s, _ in __import__("gsr.fs").fs.walk_files(game):
                self.assertEqual(_on_disk(p), s, p)  # game files not compressed
            print(f"\nLZX-RUNNER fake game: lzx ratio {m['ratio']:.4f}, lzma ratio {m['lzma_ratio']:.4f}, "
                  f"sample {m['sample_bytes']} B", file=sys.stderr)


class TestEmptyPc(unittest.TestCase):
    def test_nothing_installed(self):
        with tempfile.TemporaryDirectory() as root:
            res = Scanner(Ctx(root)).run()
            self.assertEqual(res.items, [])
            self.assertFalse(any(l.found for l in res.launchers))
            json.dumps(to_json(res, Ctx(root)))
            to_text(res, Ctx(root)); to_html(res, Ctx(root), {})


if __name__ == "__main__":
    unittest.main()
