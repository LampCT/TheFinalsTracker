Tag: v1.1.0
Title: Finals Tracker 1.1.0
Asset: dist/FinalsTracker.pyz (80 KB, SHA-256 32ba85db6bc67eb6a1707a675ca82a0f489580ddd3bb989a0e16eb38d8338a9a)

---

**New in 1.1.0**
- Recognises the loading screen before a match: the tracker sleeps for the first 3 minutes, and the map and mode shown there fill in when the after-match header can't be read.
- Stats that couldn't be read are left blank instead of saved as 0, and the history page averages only what was read.
- Removed the podium placement read, which could save an impossible place (3rd in a two-team match).
- A page that keeps failing saves one picture in the `failed` folder, to help fix it later.
- The K/D graph on the history page is no longer squashed or stretched.
- Debug pictures save correctly in folders whose path has a space.

Saves your THE FINALS match stats automatically: result, mode, map, kills, deaths, assists, damage, support, objective, revives, XP, fans and Rank Score changes. It reads the after-match screens with screenshots and Windows' built-in OCR. It never touches the game's files or memory.

**Install**
1. Install Python 3.13 or newer from python.org.
2. Put `FinalsTracker.pyz` in a new, empty folder.
3. Double-click it, type your in-game name, and pick your game monitor if you have more than one.
4. Start the game from the **THE FINALS + Tracker** shortcut in that folder. Open **Match history** to see your matches.

Portable: everything stays in that folder. Delete the folder to uninstall.

Requires Windows 10 or 11 and THE FINALS on Steam.
