# Run the Game Space scan on your gaming PC (5 minutes)

It only **reads** your files: it deletes and changes nothing, needs no install and no admin rights, and sends nothing
anywhere. (To measure compression it copies a sample of at most 200 MB to your TEMP folder, compresses the copies and
deletes them.)
You send back one small file (no file paths, no user name in it).

1. **Download** `GameSpaceScan.exe` (about 8 MB): https://github.com/ArvtekEarn/game-space-scan/releases/latest/download/GameSpaceScan.exe
2. **Double-click it.** Windows will warn you, because the program is not signed (a code-signing certificate costs
   €100–300 a year; not worth it for a test):
   - Edge/Chrome may say "not commonly downloaded": choose **Keep** (Edge: "…" → Keep → Show more → Keep anyway).
   - The blue **"Windows protected your PC"** screen (SmartScreen): click **More info**, then **Run anyway**.
   - If your antivirus quarantines it: this happens to unsigned one-file Python programs (false positive). Skip the test
     rather than turning the antivirus off, and say so.
3. A black window opens and scans for 1–5 minutes (longer with many games: it samples game files for the compression
   estimate). Then the report opens in your browser and the window says where the files are.
4. **Send back** `gsr-result.json` (next to the exe), or copy the box at the top of the HTML report and paste it back to whoever asked you.
   That's all we need. Look at the report too: does the "safe" list look right to you? Anything wrongly flagged
   (an installed game called a leftover, a save folder) is the most useful thing you can tell us.
5. Delete the exe when done; it left nothing else behind except the three report files next to it.

Optional: if the scan is slow, run it from a terminal with `GameSpaceScan.exe --no-compress-estimate`.
