"""python FinalsTracker.pyz install [--player NAME] [--screen N]   |   uninstall [--purge]
Portable: everything lives in the folder the .pyz is in (config.json, matches.db, ocr.ps1, runs\\, the shortcut). Nothing is written elsewhere."""
import argparse, json, os, shutil, subprocess, sys
import tracker, watch

def shortcut_path(): return os.path.join(watch.DATA, "THE FINALS + Tracker.lnk")

def make_link(path, target, args, icon):
    # values go in through the environment: a quote or $ in a folder name (Bob's Games) must not break the script
    ps = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:FT_PATH); $s.TargetPath = $env:FT_TARGET; "
          "$s.Arguments = $env:FT_ARGS; $s.WorkingDirectory = $env:FT_DIR; $s.IconLocation = $env:FT_ICON; $s.Save()")
    env = dict(os.environ, FT_PATH=path, FT_TARGET=target, FT_ARGS=args, FT_DIR=watch.DATA, FT_ICON=icon)
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, env=env, creationflags=watch.NOWIN)

def make_shortcut():
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    game = os.path.join(os.environ.get("ProgramFiles(x86)", ""), r"Steam\steamapps\common\The Finals\Discovery.exe")
    make_link(shortcut_path(), exe, f'"{watch.SELF}" --launch', game)
    make_link(history_link(), os.path.join(watch.WEB, "index.html"), "", game)  # opens in the default browser

def history_link(): return os.path.join(watch.DATA, "Match history.lnk")

def main(cmd, argv):
    ap = argparse.ArgumentParser(prog=f"FinalsTracker {cmd}")
    ap.add_argument("--player"); ap.add_argument("--screen", type=int); ap.add_argument("--res"); ap.add_argument("--purge", action="store_true")
    a = ap.parse_args(argv)
    if cmd == "uninstall":
        for p in (shortcut_path(), history_link()):
            if os.path.exists(p): os.remove(p)
        if a.purge:  # only our own files: the folder may hold other things
            for n in ("matches.db", "config.json", "ocr.ps1"): 
                if os.path.exists(os.path.join(watch.DATA, n)): os.remove(os.path.join(watch.DATA, n))
            for d in ("runs", "failed", "ranked_samples"): shutil.rmtree(os.path.join(watch.DATA, d), ignore_errors=True)
            shutil.rmtree(watch.WEB, ignore_errors=True)
        print("shortcut removed" + ("; history, settings and pictures deleted (the .pyz is left)" if a.purge else f"; data kept in {watch.DATA}")); return
    if not watch.SELF.lower().endswith(".pyz"): sys.exit("run install from the built FinalsTracker.pyz (python build.py)")
    cfg = watch.load_config()
    player = a.player or cfg.get("player")
    while not player:  # an empty name would make the shortcut fail silently later (--player is required)
        player = input("Your in-game name as shown on the scoreboard (e.g. LAMP_POST): ").strip()
    screen = a.screen if a.screen is not None else cfg.get("screen")
    if screen is None:
        o = watch.Ocr(-1); screens = o.ask("l").split("; "); o.p.stdin.write("q\n"); o.p.stdin.flush()
        if len(screens) == 1: screen = 0
        else: print("Screens:\n  " + "\n  ".join(screens))
        while screen is None:
            n = input("Which screen runs the game (number)? ").strip()
            if n.isdigit() and int(n) < len(screens): screen = int(n)
    res = a.res or cfg.get("res", "1920x1080")
    with open(os.path.join(watch.DATA, "config.json"), "w", encoding="utf-8") as f: json.dump({"player": player, "screen": screen, "res": res}, f)
    watch.ocr_script(); watch.refresh_web(); make_shortcut()
    line = watch.wrap_line(); copied = sys.stdout.isatty() and copy_text(line)  # a person is reading (not a test or a pipe)
    print(f"installed in {watch.DATA} (keep the .pyz there; move the folder and run install again)\nhistory page: {os.path.join(watch.WEB, 'index.html')} (also the Match history shortcut)\nplayer {player}, screen {screen}, {res}\n"
          f"\nTo track every launch (library, tray menu, desktop): in Steam, right-click THE FINALS > Properties > Launch Options, and paste{' (it is on your clipboard)' if copied else ''}:\n\n  {line}\n"
          f"\nOr start the game from the shortcut in this folder: {shortcut_path()}\nThe tracker ends with the game.")

def copy_text(text):
    """put the launch line on the clipboard (through the environment: quotes in a path must not break the command)"""
    try: return subprocess.run(["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value $env:FT_TEXT"], env=dict(os.environ, FT_TEXT=text), creationflags=watch.NOWIN).returncode == 0
    except OSError: return False
