"""The scan. Read-only: it lists folders and file sizes, and reads a few samples for the compression estimate."""
import os
import time
import lzma
from dataclasses import dataclass, field

from . import launchers as L
from .fs import dir_size, has_exe, norm, subdirs, walk_files

CATS = {
    "shader": "Shader caches (rebuilt by games over time)",
    "redist": "Installers left inside game folders",
    "leftover": "Leftovers of uninstalled games",
    "cache": "Launcher caches, crash dumps, old driver installers",
}

# Folder names inside a game that hold only installers. Strong: always installers. Weak: usually, check.
REDIST_STRONG = {"_commonredist", "commonredist", "__installer", "_installer", "vcredist", "directx_redist",
                 "dxredist", "redist_dx", "__redist", "installers", "prerequisites", "prereqs", "_redist"}
REDIST_WEAK = {"redist", "redists", "redistributable", "redistributables", "directx", "dotnet", "support", "physx"}
_LZ = [{"id": lzma.FILTER_LZMA2, "preset": 1}]
INSTALLER_EXT = (".exe", ".msi", ".cab", ".msu")


@dataclass
class Item:
    cat: str
    label: str
    path: str
    size: int
    files: int
    safe: bool
    why: str
    launcher: str = ""


@dataclass
class Result:
    items: list = field(default_factory=list)
    launchers: list = field(default_factory=list)
    games: int = 0
    game_bytes: int = 0
    compress: dict = field(default_factory=dict)
    seconds: float = 0.0
    warnings: list = field(default_factory=list)


class Scanner:
    def __init__(self, ctx, compress_estimate=True, sample_bytes=8 << 20, lzx=None, lzx_budget=200 << 20,
                 lzx_kwargs=None):
        self.ctx = ctx
        self.compress_estimate = compress_estimate
        # Real LZX on temp copies: on by default on Windows only (needs compact.exe and NTFS)
        self.lzx = (os.name == "nt") if lzx is None else lzx
        self.lzx_budget = lzx_budget
        self.lzx_kwargs = lzx_kwargs or {}
        self.sample_bytes = sample_bytes
        self.res = Result()
        self.seen = []

    def _covered(self, p):
        n = norm(p)
        return any(n == s or n.startswith(s + os.sep) for s in self.seen)

    def add(self, cat, label, path, safe, why, launcher=""):
        if not path or not os.path.isdir(path) or self._covered(path):
            return None
        size, files = dir_size(path)
        if size == 0:
            return None
        self.seen.append(norm(path))
        it = Item(cat, label, str(path), size, files, safe, why, launcher)
        self.res.items.append(it)
        return it

    # ------------------------------------------------------------ shader caches
    def shader_caches(self, steam):
        lad, low = self.ctx.envp("LOCALAPPDATA"), self.ctx.localappdata_low()
        pd = self.ctx.envp("PROGRAMDATA")
        why = "Rebuilt automatically; first launch of a game may stutter while it recompiles."
        pairs = []
        if lad:
            pairs += [("NVIDIA DirectX cache", lad / "NVIDIA" / "DXCache"),
                      ("NVIDIA OpenGL cache", lad / "NVIDIA" / "GLCache"),
                      ("NVIDIA compute cache", lad / "NVIDIA" / "ComputeCache"),
                      ("NVIDIA legacy cache", lad / "NVIDIA Corporation" / "NV_Cache"),
                      ("AMD DirectX cache", lad / "AMD" / "DxCache"),
                      ("AMD DXC cache", lad / "AMD" / "DxcCache"),
                      ("AMD OpenGL cache", lad / "AMD" / "GLCache"),
                      ("AMD Vulkan cache", lad / "AMD" / "VkCache"),
                      ("DirectX shader cache (Windows)", lad / "D3DSCache")]
        if low:
            pairs += [("NVIDIA per-driver cache", low / "NVIDIA" / "PerDriverVersion"),
                      ("Intel shader cache", low / "Intel" / "ShaderCache")]
        if pd:
            pairs.append(("NVIDIA cache (all users)", pd / "NVIDIA Corporation" / "NV_Cache"))
        for label, p in pairs:
            self.add("shader", label, p, True, why)
        if steam.found:
            installed = steam.extra.get("installed_appids", set())
            for lib in steam.extra.get("libraries", []):
                sc = os.path.join(lib, "steamapps", "shadercache")
                for e in subdirs(sc):
                    if e.name in installed:
                        self.add("shader", f"Steam shader cache: {steam.extra['names'].get(e.name, e.name)}", e.path, True, why, "Steam")
                    else:
                        self.add("leftover", f"Steam shader cache of uninstalled app {e.name}", e.path, True,
                                 "The game is no longer installed.", "Steam")

    # ------------------------------------------------------------ installers inside games
    def redists(self, games):
        for g in games:
            if not os.path.isdir(g.path):
                continue
            stack = [(g.path, 0)]
            while stack:
                d, depth = stack.pop()
                for e in subdirs(d):
                    n = e.name.lower()
                    strong, weak = n in REDIST_STRONG, n in REDIST_WEAK
                    if n == "__installer":
                        # EA: only its runtime installer subfolders, not the game's own install data
                        for s in subdirs(e.path):
                            if s.name.lower() in ("directx", "vc", "dotnet", "vcredist", "punkbuster"):
                                self.add("redist", f"{g.name}: __Installer\\{s.name}", s.path, True,
                                         "Runtime installers; Windows already has them after first launch.", g.launcher)
                        continue
                    if (strong or weak) and self._only_installers(e.path, strict=weak):
                        self.add("redist", f"{g.name}: {e.name}", e.path, strong,
                                 "Runtime installers (DirectX, VC++, .NET) run once at first launch." if strong else
                                 "Looks like installers only; check before removing.", g.launcher)
                    elif depth < 2:
                        stack.append((e.path, depth + 1))

    @staticmethod
    def _only_installers(path, strict):
        inst = other = 0
        for p, _, _ in walk_files(path, max_depth=4):
            pl = p.lower()
            if pl.endswith(INSTALLER_EXT):
                inst += 1
            elif pl.endswith((".dll", ".pak", ".dat", ".bin", ".so")) or strict and not pl.endswith(
                    (".txt", ".ini", ".inf", ".xml", ".htm", ".html", ".rtf", ".url", ".json", ".manifest", ".cat")):
                other += 1
        if not strict:
            return inst > 0
        return inst > 0 and other == 0

    # ------------------------------------------------------------ leftovers
    def leftovers(self, ls, protected, exes=frozenset()):
        # Installed games of ALL launchers: a shared folder (D:\Games with Epic and Ubisoft games) must not make one
        # launcher's game look like another's leftover.
        inst = {norm(g.path) for x in ls for g in x.games} | set(protected)
        exes = set(exes)
        # Each folder once, with every launcher whose library holds it (a root can be shared).
        cands = {}
        for l in ls:
            if not l.found:
                continue
            skip = l.extra.get("skip", set())
            home = {norm(h) for h in l.extra.get("home", ())}
            for root in l.roots:
                for e in subdirs(root):
                    if e.name.lower() in skip:
                        continue
                    c = cands.setdefault(norm(e.path), [e, [], []])
                    if l.name not in c[1]:
                        c[1].append(l.name)
                    if norm(root) in home and l.name not in c[2]:
                        c[2].append(l.name)  # the launcher's own default library folder
        for n, (e, names, homes) in cands.items():
            if len(names) > 1 and len(homes) == 1:
                names = homes
            if n in inst or any(i.startswith(n + os.sep) for i in inst):
                continue  # installed, or parent of an installed game
            if any(x.startswith(n + os.sep) for x in exes):
                continue  # holds a program some launcher or Windows says is installed
            exe = has_exe(e.path)
            marker = L.install_marker(e.path)
            owner = marker or " / ".join(names)
            if not exe:
                why = ("No installed game uses this folder and it holds no program: saves/config/mod leftovers "
                       "(check for saves you want to keep).")
            elif marker and marker not in names:
                why = (f"Holds a {marker} game that {marker} does not list as installed: open {marker} first "
                       "(it may only need to locate it). Check.")
            elif len(names) > 1 and not marker:
                why = (f"Folder shared by {owner}; none of them lists this game, but it holds a program: "
                       "an old copy, or a game added by hand. Check.")
            else:
                why = f"Not registered with {owner} but holds a program: an old copy, or a game added by hand. Check."
            self.add("leftover", f"{owner}: {e.name}", e.path, not exe, why, marker or names[0])
        for l in ls:
            if l.name == "Steam":
                installed = l.extra.get("installed_appids", set())
                for lib in l.extra.get("libraries", []):
                    for e in subdirs(os.path.join(lib, "steamapps", "workshop", "content")):
                        if e.name not in installed:
                            self.add("leftover", f"Steam Workshop items of uninstalled app {e.name}", e.path, True,
                                     "Mods/workshop content of a game that is no longer installed.", "Steam")

    # ------------------------------------------------------------ caches and old installers
    def caches(self, ls):
        lad, pd, sysd = self.ctx.envp("LOCALAPPDATA"), self.ctx.envp("PROGRAMDATA"), self.ctx.system_drive()
        byname = {l.name: l for l in ls}
        st = byname["Steam"]
        if st.found:
            sd = st.extra["steam_dir"]
            self.add("cache", "Steam web cache", os.path.join(sd, "appcache", "httpcache"), True,
                     "Store/library images; downloaded again when needed.", "Steam")
            self.add("cache", "Steam depot cache", os.path.join(sd, "depotcache"), True,
                     "Download manifests; Steam fetches them again.", "Steam")
            self.add("cache", "Steam dumps", os.path.join(sd, "dumps"), True, "Crash dumps.", "Steam")
            self.add("cache", "Steam logs", os.path.join(sd, "logs"), True, "Log files.", "Steam")
            for lib in st.extra.get("libraries", []):
                self.add("cache", "Steam unfinished downloads", os.path.join(lib, "steamapps", "downloading"), False,
                         "Partial downloads; may be an update in progress. Check.", "Steam")
                self.add("cache", "Steam temp", os.path.join(lib, "steamapps", "temp"), True, "Temporary files.", "Steam")
        if lad:
            self.add("cache", "Epic launcher web cache", lad / "EpicGamesLauncher" / "Saved" / "webcache", True,
                     "Launcher browser cache.", "Epic Games")
            for p in (lad / "EpicGamesLauncher" / "Saved").glob("webcache_*") if (lad / "EpicGamesLauncher" / "Saved").is_dir() else []:
                self.add("cache", "Epic launcher web cache", p, True, "Launcher browser cache.", "Epic Games")
            self.add("cache", "Epic launcher logs", lad / "EpicGamesLauncher" / "Saved" / "Logs", True, "Log files.", "Epic Games")
            self.add("cache", "Windows crash dumps", lad / "CrashDumps", True, "Crash dumps of programs and games.")
            self.add("cache", "EA app cache", lad / "Electronic Arts" / "EA Desktop" / "cache", True, "Launcher cache.", "EA app")
        if pd:
            self.add("cache", "Battle.net cache", pd / "Battle.net" / "Agent" / "data" / "cache", True, "Launcher cache.", "Battle.net")
            self.add("cache", "Blizzard launcher cache", pd / "Blizzard Entertainment" / "Battle.net" / "Cache", True,
                     "Launcher cache.", "Battle.net")
            self.add("cache", "GOG Galaxy installer cache", pd / "GOG.com" / "Galaxy" / "redists", False,
                     "Runtime installers Galaxy keeps; it may download them again.", "GOG")
            self.add("cache", "GOG Galaxy web cache", pd / "GOG.com" / "Galaxy" / "webcache", True, "Launcher cache.", "GOG")
        ub = byname["Ubisoft Connect"].extra.get("launcher_dir")
        if ub:
            self.add("cache", "Ubisoft Connect logs", os.path.join(ub, "logs"), True, "Log files.", "Ubisoft Connect")
        if sysd:
            self.add("cache", "Old NVIDIA driver installer files", sysd / "NVIDIA", True,
                     "C:\\NVIDIA: unpacked driver installers, not used after install.")
            self.add("cache", "Old AMD driver installer files", sysd / "AMD", True,
                     "C:\\AMD: unpacked driver installers, not used after install.")

    # ------------------------------------------------------------ compression estimate
    def compression(self, games):
        """Size-weighted sample per game, 32 KiB chunks compressed with LZMA as a stand-in for Windows' LZX.
        An estimate only; nothing is compressed on disk."""
        tot = est = already = 0
        per = []
        sampleable = []
        t0 = time.time()
        for g in games:
            if not os.path.isdir(g.path):
                continue
            files = [(p, s) for p, s, _ in walk_files(g.path)]
            size = sum(s for _, s in files)
            if size == 0:
                continue
            tot += size
            raw, comp, ondisk_ratio = self._sample(files, size)
            ratio = comp / raw if raw else 1.0
            if ondisk_ratio < 0.92:
                already += size
                saving = 0
            else:
                saving = int(size * max(0.0, 1 - ratio))
                sampleable.append((g.name, files, size))
            est += saving
            per.append({"name": g.name, "launcher": g.launcher, "size": size, "saving": saving,
                        "already_compressed": ondisk_ratio < 0.92})
        per.sort(key=lambda x: -x["saving"])
        self.res.compress = {"games_bytes": tot, "estimated_saving": est, "already_compressed_bytes": already,
                             "per_game": per, "seconds": round(time.time() - t0, 1)}
        if self.lzx and sampleable:
            from .lzx import measure
            m = measure(sampleable, self.lzx_budget, **self.lzx_kwargs)
            if "error" not in m:
                ratio = m["lzx_bytes"] / m["sample_bytes"]
                m["ratio"] = ratio
                m["lzma_ratio"] = m["lzma_bytes"] / m["sample_bytes"]
                m["estimated_saving"] = int((tot - already) * (1 - ratio))
            self.res.compress["lzx"] = m

    def _sample(self, files, total):
        n = max(1, min(32, len(files)))
        step = total / n
        picks, acc, k = [], 0, 0
        for p, s in files:
            acc += s
            while k < n and acc > k * step + step / 2:
                picks.append((p, s))
                k += 1
        per_file = max(32768, self.sample_bytes // max(1, len(picks)))
        raw = comp = 0
        disk_sz = logical = 0
        for p, s in dict(picks).items():
            try:
                with open(p, "rb") as f:
                    f.seek(max(0, s // 2 - per_file // 2))
                    left = per_file
                    while left > 0:
                        chunk = f.read(min(32768, left))
                        if not chunk:
                            break
                        left -= len(chunk)
                        raw += len(chunk)
                        comp += min(len(chunk), len(lzma.compress(chunk, format=lzma.FORMAT_RAW, filters=_LZ)))
            except OSError:
                continue
            d = _on_disk(p)
            if d is not None:
                disk_sz += d
                logical += s
        return raw, comp, (disk_sz / logical) if logical else 1.0

    # ------------------------------------------------------------ run
    def run(self):
        t0 = time.time()
        ls, protected, exes = L.detect(self.ctx)
        self.res.launchers = ls
        games = [g for l in ls for g in l.games]
        self.shader_caches(ls[0])
        self.redists(games)
        self.leftovers(ls, protected, exes)
        self.caches(ls)
        self.res.games = sum(1 for g in games if os.path.isdir(g.path))
        if self.compress_estimate:
            self.compression(games)
        self.res.seconds = round(time.time() - t0, 1)
        return self.res


def _on_disk(path):
    """Size on disk (after NTFS/WOF compression) on Windows; None elsewhere."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes
    f = ctypes.windll.kernel32.GetCompressedFileSizeW
    f.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
    f.restype = wintypes.DWORD
    high = wintypes.DWORD(0)
    low = f(path, ctypes.byref(high))
    if low == 0xFFFFFFFF and ctypes.GetLastError() != 0:
        return None
    return (high.value << 32) + low
