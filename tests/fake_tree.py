"""Builds a fake gaming PC (6 launchers, 2 drives) and returns the bytes the scan must find per category.
Usage: python tests/fake_tree.py OUTDIR  -> writes the tree and OUTDIR/expected.json"""
import json
import os
import sys

MB = 1 << 20


class Tree:
    def __init__(self, root):
        self.root = root
        self.expect = {c: {"safe": 0, "check": 0} for c in ("shader", "redist", "leftover", "cache")}
        self.registry = {}

    def f(self, winpath, size, cat=None, safe=True, rand=False):
        drive, rest = winpath.split(":\\", 1)
        p = os.path.join(self.root, drive.upper(), *rest.split("\\"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as fh:
            if rand:
                fh.write(os.urandom(size))
            else:
                fh.truncate(size)
        if cat:
            self.expect[cat]["safe" if safe else "check"] += size

    def text(self, winpath, content):
        drive, rest = winpath.split(":\\", 1)
        p = os.path.join(self.root, drive.upper(), *rest.split("\\"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(content)

    def reg(self, key, **values):
        self.registry[key] = values


def acf(appid, name, installdir, key="installdir"):
    return f'"AppState"\n{{\n\t"appid"\t\t"{appid}"\n\t"name"\t\t"{name}"\n\t"{key}"\t\t"{installdir}"\n}}\n'


def build(root):
    t = Tree(root)
    S = r"C:\Program Files (x86)\Steam"
    t.reg(r"HKCU\Software\Valve\Steam", SteamPath="c:/program files (x86)/steam")
    t.text(S + r"\steamapps\libraryfolders.vdf", '"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"C:\\\\Program Files (x86)\\\\Steam"\n'
           '\t\t"apps"\t{ "10" "123" }\n\t}\n\t"1"\n\t{\n\t\t"path"\t\t"D:\\\\SteamLibrary"\n\t}\n}\n')
    # library C: Alpha installed
    t.text(S + r"\steamapps\appmanifest_10.acf", acf(10, "Alpha", "Alpha"))
    t.f(S + r"\steamapps\common\Alpha\alpha.exe", 2 * MB, rand=True)
    t.f(S + r"\steamapps\common\Alpha\data.pak", 20 * MB)
    t.f(S + r"\steamapps\common\Alpha\_CommonRedist\vcredist\2019\VC_redist.x64.exe", 30 * MB, "redist")
    t.f(S + r"\steamapps\common\Alpha\_CommonRedist\DirectX\Jun2010\DXSETUP.exe", 20 * MB, "redist")
    t.f(S + r"\steamapps\common\OldGame\saves\slot1.sav", 40 * MB, "leftover")              # uninstalled, no exe
    t.f(S + r"\steamapps\common\Copied\copied.exe", 25 * MB, "leftover", safe=False)        # no manifest, has exe
    t.f(S + r"\steamapps\shadercache\10\fozpipelinesv6\steam_pipeline_cache.foz", 15 * MB, "shader")
    t.f(S + r"\steamapps\shadercache\999\DXCache\a.bin", 8 * MB, "leftover")
    t.f(S + r"\steamapps\workshop\content\999\12345\mod.pak", 12 * MB, "leftover")
    t.f(S + r"\steamapps\workshop\content\10\777\mod.pak", 3 * MB)                           # installed game: kept
    t.f(S + r"\appcache\httpcache\00\abc", 6 * MB, "cache")
    t.f(S + r"\steamapps\downloading\20\chunk", 10 * MB, "cache", safe=False)
    # library D: Beta installed, manifest uses "InstallDir"
    t.text(r"D:\SteamLibrary\steamapps\appmanifest_20.acf", acf(20, "Beta", "Beta", key="InstallDir"))
    t.f(r"D:\SteamLibrary\steamapps\common\Beta\beta.exe", 1 * MB, rand=True)
    t.f(r"D:\SteamLibrary\steamapps\common\Beta\Engine\Extras\Redist\en-us\UEPrereqSetup_x64.exe", 9 * MB, "redist", safe=False)
    t.f(r"D:\SteamLibrary\steamapps\common\Beta\Support\steam_api64.dll", 1 * MB)          # weak name with dlls: kept
    t.f(r"D:\SteamLibrary\steamapps\shadercache\20\a.bin", 5 * MB, "shader")
    # Epic
    t.text(r"C:\ProgramData\Epic\EpicGamesLauncher\Data\Manifests\ABC.item",
           json.dumps({"DisplayName": "Gamma", "AppName": "gamma", "InstallLocation": "D:\\Epic Games\\Gamma"}))
    t.f(r"D:\Epic Games\Gamma\gamma.exe", 1 * MB, rand=True)
    t.f(r"D:\Epic Games\Removed\Saved\Config\x.ini", 7 * MB, "leftover")
    t.f(r"D:\Epic Games\DirectXRedist\DXSETUP.exe", 2 * MB)                                 # skipped by name
    t.f(r"C:\Users\tester\AppData\Local\EpicGamesLauncher\Saved\webcache_4430\data", 3 * MB, "cache")
    # GOG
    t.reg(r"HKLM\SOFTWARE\WOW6432Node\GOG.com\Games\1207", path="C:\\GOG Games\\Delta", gameName="Delta")
    t.f(r"C:\GOG Games\Delta\delta.exe", 1 * MB, rand=True)
    t.f(r"C:\GOG Games\Delta\__redist\DirectX\dxsetup.exe", 9 * MB, "redist")
    t.f(r"C:\GOG Games\Gone\save\s.dat", 5 * MB, "leftover")
    t.f(r"C:\GOG Games\Manual\manual.exe", 4 * MB)                                          # in Uninstall: protected
    t.reg(r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Manual",
          DisplayName="Manual", InstallLocation="C:\\GOG Games\\Manual")
    # EA app
    t.reg(r"HKLM\SOFTWARE\WOW6432Node\EA Games\Epsilon", **{"Install Dir": "C:\\Program Files\\EA Games\\Epsilon\\"})
    t.f(r"C:\Program Files\EA Games\Epsilon\eps.exe", 1 * MB, rand=True)
    t.f(r"C:\Program Files\EA Games\Epsilon\__Installer\vc\vc2019\redist\VC_redist.x64.exe", 11 * MB, "redist")
    t.f(r"C:\Program Files\EA Games\Epsilon\__Installer\Data\core.cab", 13 * MB)            # game data: kept
    # Ubisoft
    U = r"C:\Program Files (x86)\Ubisoft\Ubisoft Game Launcher"
    t.reg(r"HKLM\SOFTWARE\WOW6432Node\Ubisoft\Launcher\Installs\55",
          InstallDir="C:/Program Files (x86)/Ubisoft/Ubisoft Game Launcher/games/Zeta/")
    t.f(U + r"\games\Zeta\zeta.exe", 1 * MB, rand=True)
    t.f(U + r"\games\OldUbi\old.exe", 6 * MB, "leftover", safe=False)
    t.f(U + r"\logs\launcher.log", 1 * MB, "cache")
    # Battle.net
    t.reg(r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Diablo IV",
          DisplayName="Diablo IV", Publisher="Blizzard Entertainment", InstallLocation="D:\\Diablo IV")
    t.f(r"D:\Diablo IV\Diablo IV.exe", 1 * MB, rand=True)
    t.f(r"C:\ProgramData\Battle.net\Agent\data\cache\x", 4 * MB, "cache")
    # GPU shader caches, crash dumps, driver installers
    L = r"C:\Users\tester\AppData\Local"
    t.f(L + r"\NVIDIA\DXCache\a.nvph", 50 * MB, "shader")
    t.f(L + r"\D3DSCache\b\c.idx", 10 * MB, "shader")
    t.f(L + r"Low\NVIDIA\PerDriverVersion\DXCache\d.bin", 20 * MB, "shader")
    t.f(L + r"\CrashDumps\game.exe.123.dmp", 5 * MB, "cache")
    t.f(r"C:\NVIDIA\DisplayDriver\581.80\setup.exe", 30 * MB, "cache")
    with open(os.path.join(root, "fake.json"), "w", encoding="utf-8") as fh:
        json.dump({"registry": t.registry}, fh, indent=1)
    return t.expect


if __name__ == "__main__":
    out = sys.argv[1]
    exp = build(out)
    with open(os.path.join(out, "expected.json"), "w") as fh:
        json.dump(exp, fh, indent=1)
    print(json.dumps(exp))
