Read-only scanner: shows how much space your games and launchers waste on a Windows PC. Deletes and changes nothing,
sends nothing. See the [README](https://github.com/ArvtekEarn/game-space-scan#readme) for exactly what it reads.

**0.1.1**
- Leftovers are now cross-checked against the installed games of *every* launcher (an Epic game in a folder shared
  with Ubisoft Connect was wrongly listed as a Ubisoft leftover).
- Real compression measurement: Windows' own LZX on temporary copies of a ≤200 MB sample (deleted afterwards), next
  to the previous LZMA estimate. `--no-lzx` skips it.

Unsigned: Windows SmartScreen will warn you (More info → Run anyway).
