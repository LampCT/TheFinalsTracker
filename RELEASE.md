Tag: v1.2.0
Title: Finals Tracker 1.2.0
Asset: dist/FinalsTracker.pyz (84 KB, SHA-256 e701b14da4e14cbbe06bb3423702ddefd7ebef6facf8c1149e119552684333e9)

---

**New in 1.2.0**
- Starts with THE FINALS however you launch it from Steam (library, tray menu, desktop): the installer gives you one line to paste into the game's Launch Options, and puts it on your clipboard. The game always starts, even if the tracker can't.
- Recognises the game whichever of its two programs it runs as.
- Fixed: a match still open when the game closed was not saved.

Saves your THE FINALS match stats automatically: result, mode, map, kills, deaths, assists, damage, support, objective, revives, XP, fans and Rank Score changes. It reads the after-match screens with screenshots and Windows' built-in OCR. It never touches the game's files or memory.

**Install**
1. Install Python 3.13 or newer from python.org.
2. Put `FinalsTracker.pyz` in a new, empty folder.
3. Double-click it, type your in-game name, and pick your game monitor if you have more than one.
4. In Steam, right-click THE FINALS → Properties → Launch Options, and paste the line the installer showed.
5. Play as usual. Open **Match history** in the folder to see your matches. (Without the launch option, start the game from the **THE FINALS + Tracker** shortcut instead.)

Portable: everything stays in that folder. To uninstall, clear the Launch Options in Steam, then delete the folder.

Requires Windows 10 or 11 and THE FINALS on Steam.
