# THE FINALS match tracker: feasibility and recommendation

## Safety line
No memory reading, no injection, no hooks, no touching game files. Anything like that risks an Easy Anti-Cheat ban. Only sanctioned or passive options are considered.

## What is obtainable
1. **Overwolf Game Events (GEP)** - Overwolf's page for THE FINALS lists only three events: `match_end`, `elimination`, `death`
   (https://dev.overwolf.com/ow-native/live-game-data-gep/supported-games/the-finals). I could not confirm any `match_info`
   feature (mode, map, result, team, damage). Verify the live page before relying on this. It is Overwolf-sanctioned, so ban risk is low,
   but it needs an Overwolf app (JS, Overwolf runtime, store/dev-mode install). It would give kills, deaths and match end time only,
   not win/loss, map, mode or damage.
2. **Official API** - I found no public Embark API for per-match data. Only leaderboards (website, top 10k). Third-party trackers
   (thefinals.gg) cover aggregate profile stats, not a private history, and one runs a desktop app whose method is unclear. I would not use that.
3. **Screenshot + OCR of the end-of-match scoreboard** - passive, no game interaction (Windows screen capture is fine under EAC; borderless/windowed mode needed).
   Gets result, kills/deaths/assists, damage, even map if on screen. Costs: layout-dependent, breaks on UI updates, needs an OCR engine
   (Windows 11 has built-in WinRT OCR, reachable without pip via PowerShell, but fiddly) or Tesseract (a dependency).
4. **Manual entry** - 10 seconds per match, 100% reliable.

## Not obtainable
Opponents, full-lobby stats and exact match IDs. Nothing sanctioned exposes them.

## What is built (smallest viable core)
`tracker.py`: stdlib-only, SQLite in `%LOCALAPPDATA%\FinalsTracker`, page at http://127.0.0.1:7100 with an add form, history list and totals
(W/L, win rate, K/D, damage). `POST /api/match` accepts JSON (`result`, `mode`, `map`, `kills`, `deaths`, `assists`, `damage`, `ts`, `note`),
so any capture source (Overwolf app, OCR script) can feed it later without changing the store. Test: `python test_tracker.py`.
Run: `python tracker.py`.

## Decision for the user
Which capture method to add on top of manual entry?
- A: Overwolf app (auto kills/deaths/end; you still enter result/map/mode) - needs Overwolf installed.
- B: Screenshot OCR via Windows built-in OCR (most data, fragile) - needs a sample scoreboard screenshot to build against.
- C: Stay manual.

## Update: screenshot OCR built (after seeing the user's scoreboard screenshots)
`python watch.py --player LAMP_POST` polls the screen every 3 s with Windows' built-in OCR (`ocr.ps1`, plain screenshot, no game access).
The after-match header gives result and map, the "PLAY AGAIN - <MODE>" button gives the mode, Personal Performance gives
eliminations/damage/assists/support, Scoreboard gives your exact deaths (row found by player name), Progression gives XP and fans.
Whichever tabs you leave open are merged; the match is saved when the screen disappears. Needs a 16:9 display, borderless/windowed game.
Limits: OCR drops some zeros (assumed 0), positions are tuned to one 1920x1080 layout, only team-deathmatch screens were seen.
