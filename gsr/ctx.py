"""Where the scan looks: the real PC, or a fake tree (tests and CI) whose root holds C/, D/... and fake.json."""
import json
import os
import sys
from pathlib import Path, PureWindowsPath

ENV_KEYS = ["LOCALAPPDATA", "APPDATA", "USERPROFILE", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)",
            "SYSTEMDRIVE", "USERNAME", "WINDIR"]
FAKE_ENV = {
    "LOCALAPPDATA": r"C:\Users\tester\AppData\Local",
    "APPDATA": r"C:\Users\tester\AppData\Roaming",
    "USERPROFILE": r"C:\Users\tester",
    "PROGRAMDATA": r"C:\ProgramData",
    "PROGRAMFILES": r"C:\Program Files",
    "PROGRAMFILES(X86)": r"C:\Program Files (x86)",
    "SYSTEMDRIVE": "C:",
    "USERNAME": "tester",
    "WINDIR": r"C:\Windows",
}


class EmptyRegistry:
    def values(self, key):
        return {}

    def subkeys(self, key):
        return []


class FakeRegistry:
    """fake.json "registry": {"HKLM\\SOFTWARE\\...\\Key": {"value": "data"}}; parents exist implicitly."""

    def __init__(self, data):
        self.data = {k.lower(): (k, v) for k, v in data.items()}

    def values(self, key):
        return dict(self.data.get(key.lower(), (None, {}))[1])

    def subkeys(self, key):
        pre = key.lower().rstrip("\\") + "\\"
        out = []
        for low, (orig, _) in self.data.items():
            if low.startswith(pre):
                name = orig[len(pre):].split("\\")[0]
                if name not in out:
                    out.append(name)
        return out


class WinRegistry:
    """Read-only access (KEY_READ), 64-bit view so WOW6432Node paths are taken literally."""

    def __init__(self):
        import winreg
        self.w = winreg
        self.hives = {"HKLM": winreg.HKEY_LOCAL_MACHINE, "HKCU": winreg.HKEY_CURRENT_USER}

    def _open(self, key):
        hive, _, sub = key.partition("\\")
        return self.w.OpenKey(self.hives[hive], sub, 0, self.w.KEY_READ | self.w.KEY_WOW64_64KEY)

    def values(self, key):
        out = {}
        try:
            with self._open(key) as k:
                i = 0
                while True:
                    try:
                        name, data, _ = self.w.EnumValue(k, i)
                    except OSError:
                        break
                    out[name] = data
                    i += 1
        except OSError:
            pass
        return out

    def subkeys(self, key):
        out = []
        try:
            with self._open(key) as k:
                i = 0
                while True:
                    try:
                        out.append(self.w.EnumKey(k, i))
                    except OSError:
                        break
                    i += 1
        except OSError:
            pass
        return out


class Ctx:
    def __init__(self, root=None):
        self.root = Path(root).resolve() if root else None
        if self.root:
            cfg_file = self.root / "fake.json"
            cfg = json.loads(cfg_file.read_text(encoding="utf-8")) if cfg_file.exists() else {}
            self.env = dict(FAKE_ENV, **{k.upper(): v for k, v in cfg.get("env", {}).items()})
            self.registry = FakeRegistry(cfg.get("registry", {}))
        else:
            self.env = {k: os.environ.get(k, "") for k in ENV_KEYS}
            self.registry = WinRegistry() if sys.platform == "win32" else EmptyRegistry()

    def p(self, winpath):
        """Windows path string -> local Path (mapped into the fake root when there is one)."""
        if not winpath:
            return None
        winpath = str(winpath).replace("/", "\\")
        if self.root is None:
            return Path(winpath)
        w = PureWindowsPath(winpath)
        drive = (w.drive or "C:").rstrip(":").upper()
        return self.root.joinpath(drive, *w.parts[1:])

    def envp(self, name):
        return self.p(self.env.get(name))

    def localappdata_low(self):
        lad = self.env.get("LOCALAPPDATA")
        return self.p(lad + "Low") if lad else None

    def system_drive(self):
        return self.p((self.env.get("SYSTEMDRIVE") or "C:") + "\\")

    def display(self, path):
        """Local Path -> Windows-style string for reports (fake root removed)."""
        s = str(path)
        if self.root is not None:
            try:
                rel = Path(path).resolve().relative_to(self.root)
                parts = rel.parts
                s = parts[0] + ":\\" + "\\".join(parts[1:]) if parts else s
            except ValueError:
                pass
        return s
