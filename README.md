# Finals Tracker

Saves your THE FINALS match stats automatically. It reads the after-match screens with screenshots and Windows' built-in text recognition. It never touches the game, and does not read the screen while another window covers the game.

## Install

1. Install [Python 3](https://www.python.org/downloads/) (3.13 or newer) if you don't have it.
2. Make a new, empty folder, for example `Documents\Finals Tracker`.
3. Put `FinalsTracker.pyz` in it, by itself.
4. Double-click `FinalsTracker.pyz`. Type your in-game name and, if you have more than one monitor, pick the one the game runs on.
5. In Steam, right-click THE FINALS → **Properties** → **Launch Options**, and paste the line the installer showed (it's already on your clipboard).

## Use

- Start THE FINALS from Steam as usual (library, tray menu or desktop). The tracker starts with it and closes when the game does.
- Without the launch option, start the game from the **THE FINALS + Tracker** shortcut in the folder instead.
- Open **Match history** to see your matches.

Everything stays in that folder. If you move the folder, double-click the .pyz again and paste the new line into Steam.

## Uninstall

Clear THE FINALS' Launch Options in Steam, then delete the folder. To remove only the shortcuts and keep your history, run `python FinalsTracker.pyz uninstall` in the folder.

---

Developers: `python build.py` builds `dist/FinalsTracker.pyz`; `python test_tracker.py` runs the tests.
