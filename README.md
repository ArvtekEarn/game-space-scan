# Game Space Scan

A small, read-only Windows program that tells you how much disk space your games and launchers waste:
shader caches, runtime installers left inside game folders (`_CommonRedist`, `__Installer`...), leftovers of
uninstalled games, launcher caches and crash dumps, plus how much Windows' built-in compression could save.

**Download:** [GameSpaceScan.exe](https://github.com/ArvtekEarn/game-space-scan/releases/latest/download/GameSpaceScan.exe)
(sha256 in the [release notes](https://github.com/ArvtekEarn/game-space-scan/releases/latest)). Built by GitHub
Actions from this code; you can read every line of it in [`gsr/`](gsr/).

## What it does, and what it doesn't

- **Reads only.** It lists folders and file sizes, reads launcher manifests (Steam, Epic, GOG, EA app, Ubisoft Connect,
  Battle.net) and the registry entries that say where games are installed. It **deletes, moves and changes nothing**,
  and needs no install and no admin rights.
- **Compression measurement.** To measure what Windows' LZX compression would save, it copies a small sample of your
  game files (200 MB at most, a slice of a few files per game) to your `%TEMP%` folder, runs Windows' own
  `compact /c /exe:lzx` on **those copies only**, reads their size, and deletes them. Your game files are only read.
  Skip it with `GameSpaceScan.exe --no-lzx`.
- **Sends nothing.** No network access at all. It writes three files next to the program: `GameSpaceReport.html`
  (opens in your browser), `GameSpaceReport.txt` and `gsr-result.json`.
- `gsr-result.json` holds totals in GB, the largest items by label ("Steam: OldGame"), launcher counts and drive sizes:
  **no file paths and no Windows user name.** Open it in Notepad to see exactly what it says.

## Run it (5 minutes)

1. Download `GameSpaceScan.exe` and double-click it.
2. It is not code-signed, so Windows warns you: Edge/Chrome "not commonly downloaded" → **Keep**; the blue
   "Windows protected your PC" screen → **More info** → **Run anyway**. If your antivirus quarantines it (a known false
   positive with unsigned one-file Python programs), skip it rather than turning the antivirus off.
3. It scans for 1–5 minutes, then opens the report.

## Sending your result back

If someone asked you to run it: send them **`gsr-result.json`** (next to the exe), or copy the box at the top of the
HTML report and paste it in a message. Tell them too if anything in the report looks wrong (an installed game called
a leftover, a save folder marked safe): that's the most useful feedback.

Then delete the exe and the three report files; nothing else was left on your PC.

## For developers

Python 3.12, standard library only. `python -m gsr --root FAKE` scans a fake tree; `python -m unittest discover -s tests`
runs the tests (a fake PC with six launchers on two drives, and checks that the scan changes no file).
CI on `windows-latest` builds the exe with PyInstaller, runs it on the fake PC and on the runner, and measures LZX on
temporary copies of real Windows files.
