"""Turn a scan Result into a text report, an HTML report and an anonymous JSON to send back."""
import html
import json
import os
import platform
import re
import shutil
from pathlib import PureWindowsPath

from . import __version__
from .scan import CATS

GB = 1024 ** 3


def gb(n):
    return round(n / GB, 2)


class Sanitizer:
    """Removes the Windows user name and profile path from anything shown or sent."""

    def __init__(self, ctx):
        self.ctx = ctx
        self.user = (ctx.env.get("USERNAME") or "").strip()
        prof = ctx.env.get("USERPROFILE") or ""
        self.prof = prof.rstrip("\\")

    def __call__(self, s):
        s = str(s)
        if self.prof:
            s = re.sub(re.escape(self.prof), "%USERPROFILE%", s, flags=re.I)
        s = re.sub(r"([A-Za-z]:\\Users\\)[^\\]+", r"\1<user>", s, flags=re.I)
        if len(self.user) >= 3:
            s = re.sub(re.escape(self.user), "<user>", s, flags=re.I)
        return s


def summarize(res, ctx):
    tot = {c: {"safe": 0, "check": 0, "items": 0} for c in CATS}
    for it in res.items:
        t = tot[it.cat]
        t["safe" if it.safe else "check"] += it.size
        t["items"] += 1
    safe_all = sum(t["safe"] for t in tot.values())
    permanent = safe_all - tot["shader"]["safe"]
    check_all = sum(t["check"] for t in tot.values())
    return tot, safe_all, permanent, check_all


def drives(res, ctx):
    out = {}
    roots = [r for l in res.launchers for r in l.roots]
    if ctx.root is None:
        roots.append((ctx.env.get("SYSTEMDRIVE") or "C:") + "\\")
    for r in roots:
        d = PureWindowsPath(ctx.display(r)).drive.upper() or "?"
        if d in out:
            continue
        try:
            u = shutil.disk_usage(r)
            out[d] = {"total_gb": gb(u.total), "free_gb": gb(u.free)}
        except OSError:
            pass
    return out


def lzx_fields(comp):
    m = (comp or {}).get("lzx")
    if not m:
        return {"lzx_measured_ratio": None, "lzx_estimate_gb": None}
    if "error" in m:
        return {"lzx_measured_ratio": None, "lzx_estimate_gb": None, "lzx_error": m["error"][:200]}
    return {"lzx_measured_ratio": round(m["ratio"], 4), "lzx_estimate_gb": gb(m["estimated_saving"]),
            "lzma_ratio_same_sample": round(m["lzma_ratio"], 4), "lzx_sample_mb": round(m["sample_bytes"] / 2 ** 20, 1),
            "lzx_sample_games": len(m["per_game"]), "lzx_seconds": m["seconds"]}


def to_json(res, ctx):
    s = Sanitizer(ctx)
    tot, safe_all, permanent, check_all = summarize(res, ctx)
    top = {}
    for c in CATS:
        its = sorted((i for i in res.items if i.cat == c), key=lambda i: -i.size)[:15]
        top[c] = [{"what": s(i.label), "gb": gb(i.size), "safe": i.safe, "launcher": i.launcher} for i in its]
    comp = res.compress or {}
    return {
        "tool": "game-space-reclaimer", "version": __version__,
        "windows": s(platform.platform()) if ctx.root is None else "fake-tree",
        "reclaimable_safe_gb": gb(safe_all),
        "reclaimable_safe_without_shader_gb": gb(permanent),
        "needs_check_gb": gb(check_all),
        "compression_estimate_gb": gb(comp.get("estimated_saving", 0)) if comp else None,
        **lzx_fields(comp),
        "categories": {c: {"safe_gb": gb(t["safe"]), "check_gb": gb(t["check"]), "items": t["items"]} for c, t in tot.items()},
        "top_items": top,
        "launchers": {l.name: {"found": l.found, "games": len(l.games), "libraries": len(l.roots)} for l in res.launchers},
        "installed_games_found": res.games,
        "installed_games_gb": gb(comp.get("games_bytes", 0)) if comp else None,
        "already_compressed_gb": gb(comp.get("already_compressed_bytes", 0)) if comp else None,
        "drives": drives(res, ctx),
        "scan_seconds": res.seconds,
    }


def to_text(res, ctx):
    s = Sanitizer(ctx)
    tot, safe_all, permanent, check_all = summarize(res, ctx)
    comp = res.compress or {}
    lines = [f"Game Space Reclaimer {__version__} - read-only scan (nothing was deleted or changed)", "",
             f"  Safe to reclaim now:        {gb(safe_all):8.1f} GB",
             f"    of which shader caches:   {gb(tot['shader']['safe']):8.1f} GB  (games rebuild these over time)",
             f"  Worth a look (check first): {gb(check_all):8.1f} GB"]
    if comp:
        lines.append(f"  Compression estimate:       {gb(comp.get('estimated_saving', 0)):8.1f} GB  "
                     f"(rough, LZMA stand-in; if your {gb(comp.get('games_bytes', 0)):.0f} GB of games were compressed)")
        m = comp.get("lzx")
        if m and "error" not in m:
            lines.append(f"  Measured with Windows LZX:  {gb(m['estimated_saving']):8.1f} GB  "
                         f"(LZX on a {m['sample_bytes'] / 2 ** 20:.0f} MB sample copied to TEMP, then deleted: "
                         f"{100 * (1 - m['ratio']):.0f}% smaller; LZMA on the same sample: {100 * (1 - m['lzma_ratio']):.0f}%)")
        elif m:
            lines.append(f"  LZX measurement skipped: {m['error'][:120]}")
    found = ", ".join(f"{l.name} ({len(l.games)} game{'' if len(l.games) == 1 else 's'})" for l in res.launchers if l.found)
    lines += ["", "Launchers: " + (found or "none found")]
    for c, title in CATS.items():
        its = sorted((i for i in res.items if i.cat == c), key=lambda i: -i.size)
        if not its:
            continue
        lines += ["", f"== {title}: {gb(tot[c]['safe']):.1f} GB safe, {gb(tot[c]['check']):.1f} GB to check"]
        for i in its[:40]:
            lines.append(f"  {gb(i.size):7.2f} GB  {'safe ' if i.safe else 'CHECK'}  {s(i.label)}")
            lines.append(f"                    {s(ctx.display(i.path))}")
        if len(its) > 40:
            lines.append(f"  ... and {len(its) - 40} more")
    if comp and comp.get("per_game"):
        lines += ["", "== Compression estimate per game (top 15; nothing was compressed)"]
        for g in comp["per_game"][:15]:
            tag = "already compressed" if g["already_compressed"] else f"~{gb(g['saving']):.1f} GB of {gb(g['size']):.1f} GB"
            lines.append(f"  {s(g['name'])}: {tag}")
    for l in res.launchers:
        lines += [f"Note: {n}" for n in l.notes if l.found]
    lines += ["", f"Scan took {res.seconds} s."]
    return "\n".join(lines)


def to_html(res, ctx, payload):
    s = Sanitizer(ctx)
    tot, safe_all, permanent, check_all = summarize(res, ctx)
    comp = res.compress or {}
    e = html.escape
    rows = []
    for c, title in CATS.items():
        its = sorted((i for i in res.items if i.cat == c), key=lambda i: -i.size)
        rows.append(f"<h2>{e(title)} <small>{gb(tot[c]['safe']):.1f} GB safe · {gb(tot[c]['check']):.1f} GB to check</small></h2>")
        if not its:
            rows.append("<p class=m>Nothing found.</p>")
            continue
        rows.append("<table>")
        for i in its[:60]:
            rows.append(f"<tr><td class=n>{gb(i.size):.2f} GB</td><td class={'s' if i.safe else 'c'}>{'safe' if i.safe else 'check'}</td>"
                        f"<td>{e(s(i.label))}<div class=p>{e(s(ctx.display(i.path)))}</div><div class=m>{e(i.why)}</div></td></tr>")
        rows.append("</table>")
    comp_html = ""
    if comp:
        comp_html = (f"<div class=k><b>{gb(comp.get('estimated_saving', 0)):.1f} GB</b>compression estimate "
                     f"(of {gb(comp.get('games_bytes', 0)):.0f} GB of games)</div>")
        m = comp.get("lzx")
        if m and "error" not in m:
            comp_html += (f"<div class=k><b>{gb(m['estimated_saving']):.1f} GB</b>measured with Windows LZX "
                          f"({100 * (1 - m['ratio']):.0f}% on a {m['sample_bytes'] / 2 ** 20:.0f} MB sample)</div>")
    js = e(json.dumps(payload, indent=1))
    return f"""<!doctype html><html><head><meta charset=utf-8><title>Game Space Reclaimer - scan</title><style>
body{{font:15px system-ui,Segoe UI,sans-serif;background:#111418;color:#e6e6e6;max-width:980px;margin:24px auto;padding:0 16px}}
h1{{font-size:22px}} h2{{font-size:17px;margin-top:28px}} small{{color:#9aa4ad;font-weight:normal}}
.ks{{display:flex;gap:12px;flex-wrap:wrap}} .k{{background:#1c2128;border-radius:10px;padding:14px 18px;min-width:180px;color:#9aa4ad}}
.k b{{display:block;font-size:26px;color:#7ee787}} table{{border-collapse:collapse;width:100%}}
td{{padding:6px 8px;border-top:1px solid #262c34;vertical-align:top}} .n{{white-space:nowrap;text-align:right;width:90px}}
.s{{color:#7ee787}} .c{{color:#e3b341}} .p{{color:#6e7681;font-size:12px;word-break:break-all}} .m{{color:#8b949e;font-size:13px}}
textarea{{width:100%;height:160px;background:#0d1117;color:#c9d1d9;border:1px solid #30363d}} button{{padding:8px 14px}}
</style></head><body><h1>What your gaming PC could reclaim</h1>
<p class=m>Read-only scan: nothing was deleted, moved or changed.</p>
<div class=ks><div class=k><b>{gb(safe_all):.1f} GB</b>safe to reclaim now</div>
<div class=k><b>{gb(permanent):.1f} GB</b>of it stays free (not shader caches)</div>
<div class=k><b style="color:#e3b341">{gb(check_all):.1f} GB</b>worth a look</div>{comp_html}</div>
<h2>Send this back <small>no file paths, no user name</small></h2>
<textarea id=j readonly>{js}</textarea><br><button onclick="j.select();document.execCommand('copy')">Copy</button>
{''.join(rows)}
<p class=m>Scan took {res.seconds} s. Game Space Reclaimer {__version__}.</p></body></html>"""


def write_all(res, ctx, outdir):
    payload = to_json(res, ctx)
    os.makedirs(outdir, exist_ok=True)
    paths = {}
    for name, content in (("GameSpaceReport.txt", to_text(res, ctx)),
                          ("GameSpaceReport.html", to_html(res, ctx, payload)),
                          ("gsr-result.json", json.dumps(payload, indent=1))):
        p = os.path.join(outdir, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(content)
        paths[name] = p
    return payload, paths
