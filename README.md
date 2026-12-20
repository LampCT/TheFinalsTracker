# Finals Tracker

Saves your THE FINALS match stats automatically. It reads the after-match screens with screenshots and Windows' built-in text recognition. It never touches the game.

## Install

1. Install [Python 3](https://www.python.org/downloads/) (3.13 or newer) if you don't have it.
2. Make a new, empty folder, for example `Documents\Finals Tracker`.
3. Put `FinalsTracker.pyz` in it, by itself.
4. Double-click `FinalsTracker.pyz`. Type your in-game name and, if you have more than one monitor, pick the one the game runs on.

## Use

- Start the game from the **THE FINALS + Tracker** shortcut in that folder. The tracker closes when the game does.
- Open **Match history** to see your matches.

Everything stays in that folder. If you move the folder, double-click the .pyz again.

## Uninstall

Delete the folder. To remove only the shortcuts and keep your history, run `python FinalsTracker.pyz uninstall` in the folder.

---

Developers: `python build.py` builds `dist/FinalsTracker.pyz`; `python test_tracker.py` runs the tests. Notes are in RECOMMENDATION.md, RESEARCH.md and EDGE_CASES.md.
