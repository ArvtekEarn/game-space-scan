"""Find the game libraries and installed games of Steam, Epic, GOG, EA app, Ubisoft Connect and Battle.net."""
import glob
import json
import os
from dataclasses import dataclass, field

from . import vdf
from .fs import norm

UNINSTALL_KEYS = [
    r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
    r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall",
]


@dataclass
class Game:
    launcher: str
    name: str
    path: str
    appid: str = ""
    exe: str = ""                                   # program the launcher's manifest points to, if it says


@dataclass
class Launcher:
    name: str
    found: bool = False
    roots: list = field(default_factory=list)       # library folders whose subfolders are games
    games: list = field(default_factory=list)
    leftover_reliable: bool = True                  # False: installed list may be incomplete
    notes: list = field(default_factory=list)
    extra: dict = field(default_factory=dict)


def _exists(p):
    return p is not None and os.path.isdir(p)


def _add_root(l, p):
    if _exists(p) and norm(p) not in {norm(r) for r in l.roots}:
        l.roots.append(str(p))


def uninstall_entries(ctx):
    out = []
    for key in UNINSTALL_KEYS:
        for sub in ctx.registry.subkeys(key):
            v = ctx.registry.values(key + "\\" + sub)
            if v:
                out.append(v)
    return out


# ---------------------------------------------------------------- Steam
def steam(ctx):
    l = Launcher("Steam")
    cands = [ctx.registry.values(r"HKCU\Software\Valve\Steam").get("SteamPath"),
             ctx.registry.values(r"HKLM\SOFTWARE\WOW6432Node\Valve\Steam").get("InstallPath"),
             (ctx.env.get("PROGRAMFILES(X86)") or r"C:\Program Files (x86)") + r"\Steam"]
    steam_dir = next((ctx.p(c) for c in cands if c and _exists(ctx.p(c))), None)
    if not steam_dir:
        return l
    l.found = True
    l.extra["steam_dir"] = str(steam_dir)
    libs = [str(steam_dir)]
    lf = vdf.load_file(os.path.join(steam_dir, "steamapps", "libraryfolders.vdf"))
    top = lf.iget("libraryfolders") or lf.iget("LibraryFolders") or {}
    for k, v in top.items():
        if not k.isdigit():
            continue
        path = v.iget("path") if isinstance(v, vdf.KV) else v
        lp = ctx.p(path) if path else None
        if _exists(lp) and norm(lp) not in {norm(x) for x in libs}:
            libs.append(str(lp))
    l.extra["libraries"] = libs
    installed_appids = set()
    for lib in libs:
        common = os.path.join(lib, "steamapps", "common")
        _add_root(l, common)
        l.extra.setdefault("home", []).append(common)
        for acf in glob.glob(os.path.join(glob.escape(lib), "steamapps", "appmanifest_*.acf")):
            st = vdf.load_file(acf).iget("AppState") or vdf.KV()
            appid = st.iget("appid") or os.path.basename(acf)[12:-4]
            installdir = st.iget("installdir")
            installed_appids.add(str(appid))
            l.extra.setdefault("names", {})[str(appid)] = st.iget("name") or installdir or str(appid)
            if installdir:
                l.games.append(Game("Steam", st.iget("name") or installdir, os.path.join(common, installdir), str(appid)))
    l.extra["installed_appids"] = installed_appids
    return l


# ---------------------------------------------------------------- Epic
EPIC_SKIP = {"launcher", "directxredist", "epic online services", "epicgameslauncher"}


def epic(ctx):
    l = Launcher("Epic Games")
    pd = ctx.envp("PROGRAMDATA")
    mdir = os.path.join(pd, "Epic", "EpicGamesLauncher", "Data", "Manifests") if pd else None
    if not _exists(mdir):
        return l
    l.found = True
    for item in glob.glob(os.path.join(glob.escape(mdir), "*.item")):
        try:
            with open(item, encoding="utf-8", errors="replace") as f:
                m = json.load(f)
        except (OSError, ValueError):
            continue
        loc = ctx.p(m.get("InstallLocation"))
        if not loc:
            continue
        exe = m.get("LaunchExecutable") or ""
        l.games.append(Game("Epic Games", m.get("DisplayName") or m.get("AppName") or os.path.basename(str(loc)),
                            str(loc), m.get("AppName", ""), os.path.join(str(loc), exe) if exe else ""))
        _add_root(l, os.path.dirname(str(loc)))
    if ctx.envp("PROGRAMFILES"):
        _add_root(l, os.path.join(ctx.envp("PROGRAMFILES"), "Epic Games"))
        l.extra["home"] = [os.path.join(ctx.envp("PROGRAMFILES"), "Epic Games")]
    l.extra["skip"] = EPIC_SKIP
    return l


# ---------------------------------------------------------------- GOG
def gog(ctx):
    l = Launcher("GOG")
    key = r"HKLM\SOFTWARE\WOW6432Node\GOG.com\Games"
    for sub in ctx.registry.subkeys(key):
        v = ctx.registry.values(key + "\\" + sub)
        p = ctx.p(v.get("path") or v.get("PATH"))
        if p:
            l.found = True
            exe = ctx.p(v.get("exe") or v.get("EXE"))
            l.games.append(Game("GOG", v.get("gameName") or v.get("GAMENAME") or os.path.basename(str(p)), str(p), sub,
                                str(exe) if exe else ""))
            _add_root(l, os.path.dirname(str(p)))
    pf86 = ctx.envp("PROGRAMFILES(X86)")
    if pf86:
        galaxy = os.path.join(pf86, "GOG Galaxy")
        if _exists(galaxy):
            l.found = True
        _add_root(l, os.path.join(galaxy, "Games"))
        l.extra.setdefault("home", []).append(os.path.join(galaxy, "Games"))
    _add_root(l, ctx.p(r"C:\GOG Games"))
    l.extra.setdefault("home", []).append(str(ctx.p(r"C:\GOG Games")))
    l.found = l.found or bool(l.roots)
    l.leftover_reliable = False
    return l


# ---------------------------------------------------------------- EA app
def ea(ctx):
    l = Launcher("EA app")
    for base in (r"HKLM\SOFTWARE\WOW6432Node\EA Games", r"HKLM\SOFTWARE\WOW6432Node\Electronic Arts",
                 r"HKLM\SOFTWARE\EA Games", r"HKLM\SOFTWARE\Electronic Arts"):
        for sub in ctx.registry.subkeys(base):
            if sub.lower() in ("ea desktop", "ea core", "origin"):
                continue
            v = ctx.registry.values(base + "\\" + sub)
            p = ctx.p(v.get("Install Dir") or v.get("InstallDir"))
            if p:
                l.games.append(Game("EA app", sub, str(p).rstrip("\\/")))
                _add_root(l, os.path.dirname(str(p).rstrip("\\/")))
    pf = ctx.envp("PROGRAMFILES")
    if pf:
        _add_root(l, os.path.join(pf, "EA Games"))
        l.extra["home"] = [os.path.join(pf, "EA Games")]
        if _exists(os.path.join(pf, "Electronic Arts", "EA Desktop")):
            l.found = True
    l.found = l.found or bool(l.games) or bool(l.roots)
    l.leftover_reliable = False
    return l


# ---------------------------------------------------------------- Ubisoft Connect
def ubisoft(ctx):
    l = Launcher("Ubisoft Connect")
    key = r"HKLM\SOFTWARE\WOW6432Node\Ubisoft\Launcher\Installs"
    for sub in ctx.registry.subkeys(key):
        p = ctx.p(ctx.registry.values(key + "\\" + sub).get("InstallDir"))
        if p:
            p = str(p).rstrip("\\/")
            l.games.append(Game("Ubisoft Connect", os.path.basename(p), p, sub))
            _add_root(l, os.path.dirname(p))
    pf86 = ctx.envp("PROGRAMFILES(X86)")
    if pf86:
        lp = os.path.join(pf86, "Ubisoft", "Ubisoft Game Launcher")
        if _exists(lp):
            l.found = True
            l.extra["launcher_dir"] = lp
        _add_root(l, os.path.join(lp, "games"))
        l.extra["home"] = [os.path.join(lp, "games")]
    l.found = l.found or bool(l.games)
    l.leftover_reliable = False
    return l


# ---------------------------------------------------------------- Battle.net
def battlenet(ctx, uninstall):
    l = Launcher("Battle.net")
    for v in uninstall:
        if "blizzard" in str(v.get("Publisher", "")).lower() and v.get("InstallLocation"):
            p = str(ctx.p(v["InstallLocation"])).rstrip("\\/")
            if os.path.basename(p).lower() == "battle.net":
                l.found = True
                continue
            l.games.append(Game("Battle.net", v.get("DisplayName") or os.path.basename(p), p))
    pd = ctx.envp("PROGRAMDATA")
    if pd and _exists(os.path.join(pd, "Battle.net")):
        l.found = True
    l.found = l.found or bool(l.games)
    l.notes.append("Battle.net games have no shared library folder: leftovers are not checked.")
    return l


# Files a launcher leaves inside every game it installs: tell whose game a folder is, whatever folder it sits in.
def install_marker(path):
    """Name of the launcher whose install marker is inside path (top level), or None."""
    try:
        names = os.listdir(path)
    except OSError:
        return None
    low = {n.lower() for n in names}
    if ".egstore" in low:
        return "Epic Games"
    if any(n.startswith("goggame-") and n.endswith(".info") for n in low):
        return "GOG"
    if "uplay_install.state" in low:
        return "Ubisoft Connect"
    if ".product.db" in low or ".build.info" in low:
        return "Battle.net"
    if "__installer" in low and os.path.isfile(os.path.join(path, next(n for n in names if n.lower() == "__installer"),
                                                             "installerdata.xml")):
        return "EA app"
    if "steam_appid.txt" in low:
        return "Steam"
    return None


def _icon_exe(ctx, v):
    """Program path from an Uninstall entry's DisplayIcon ("C:\\x\\game.exe",0)."""
    s = str(v.get("DisplayIcon") or "").strip()
    if not s:
        return None
    s = s.split(",")[0].strip().strip('"')
    return norm(ctx.p(s)) if s.lower().endswith(".exe") else None


def detect(ctx):
    """Launchers, the folders some program says are installed, and the programs manifests point to."""
    un = uninstall_entries(ctx)
    ls = [steam(ctx), epic(ctx), gog(ctx), ea(ctx), ubisoft(ctx), battlenet(ctx, un)]
    protected = {norm(ctx.p(v["InstallLocation"])) for v in un if v.get("InstallLocation")}
    exes = {norm(g.exe) for l in ls for g in l.games if g.exe}
    exes |= {e for e in (_icon_exe(ctx, v) for v in un) if e}
    return ls, protected, exes
