"""Watch the screen for THE FINALS after-match screens and record the match. Windows built-in OCR, plain screenshots only.
Run: python watch.py --player LAMP_POST --screen N [--res 1920x1080] [--lean] | --list
Default is full capture (every page/tab once, crops + OCR json saved under %LOCALAPPDATA%/FinalsTracker/runs) to calibrate;
--lean skips tabs whose data is already known."""
import argparse, difflib, json, os, re, shutil, subprocess, sys, threading, time
import tracker

HERE = os.path.dirname(os.path.abspath(__file__))
SELF = os.path.abspath(sys.argv[0])  # this script, or the .pyz it runs from
DATA = os.path.dirname(tracker.db_path())  # the folder of the .pyz (or %LOCALAPPDATA%\\FinalsTracker for a source run): db, runs, config

def resource(name):
    """a bundled file's bytes: next to the source, or inside the .pyz"""
    p = os.path.join(HERE, name)
    if os.path.exists(p): return open(p, "rb").read()
    import zipfile
    return zipfile.ZipFile(SELF).read(name)

def ocr_script():
    """PowerShell cannot run a file inside a zip: keep a copy in the data folder, rewritten only when it changed"""
    p, new = os.path.join(DATA, "ocr.ps1"), resource("ocr.ps1")
    if not os.path.exists(p) or open(p, "rb").read() != new: open(p, "wb").write(new)
    return p

WEB = os.path.join(DATA, "web")

def install_web():
    """history page files out of the .pyz (rewritten only when changed)"""
    os.makedirs(WEB, exist_ok=True)
    for n in ("index.html", "app.js", "style.css"):
        p, new = os.path.join(WEB, n), resource("web/" + n)
        if not os.path.exists(p) or open(p, "rb").read() != new: open(p, "wb").write(new)

def refresh_web(c=None):
    own = c is None; c = c or tracker.connect()
    try: install_web(); tracker.export_js(c, WEB)
    finally:
        if own: c.close()

def load_config():
    try: return json.load(open(os.path.join(DATA, "config.json"), encoding="utf-8"))
    except (OSError, ValueError): return {}
RESULT = {"VICTORY": "win", "WINNERS": "win", "DEFEATED": "loss", "1ST": "win", "2ND": "other", "3RD": "other", "4TH": "other", "DRAW": "other"}
# placement words are a guess for modes with more than two teams: unverified until one is seen  # header word; a win in team deathmatch says WINNERS
# regions in 1920x1080 pixels: x, y, w, h (scaled by the --res width)
STRIP = (90, 10, 1740, 50)       # top bar: result/map (after match) or SUMMARY + countdown (team page)
CARDS = (190, 190, 1540, 740)    # team page: 5 player cards, names on top, 8 stat rows below
TEAMTAB = (335, 138)             # team page: bright when TEAM PERFORMANCE (the cards) is the open tab
TABS = {"perf": (108, 138), "summary": (326, 138), "score": (493, 138), "prog": (627, 138)}  # pixel is bright when active
TABREG = {"perf": (150, 300, 1120, 540), "score": (130, 190, 1660, 580), "prog": (100, 595, 1720, 90)}
PERF = {"kills": (.333, .32), "kd": (.613, .32), "damage": (.322, .496), "support": (.335, .668), "assists": (.62, .668)}
CARD_X = (.175, .3375, .5, .662, .824)
ROWS = {"combat": .6446, "objective": .672, "support": .6995, "kills": .7257, "assists": .7535, "deaths": .7804, "revives": .808, "objectives": .836}

def num(t):
    if len(t) > 1 and sum(c.isdigit() for c in t) >= len(t) / 2:  # mostly digits: fix lookalikes
        t = t.translate(str.maketrans("OoIlSB", "001158"))
    t = t.replace(",", "")
    return float(t) if re.fullmatch(r"\d+(\.\d+)?", t) else None

def near(words, x, y, dx=.05, dy=.03):
    c = [(abs(w["x"] - x) + abs(w["y"] - y), num(w["t"])) for w in words
         if abs(w["x"] - x) < dx and abs(w["y"] - y) < dy and num(w["t"]) is not None]
    return min(c)[1] if c else None

def is_me(text, player):
    # OCR garbles names ("UMP" for LAMP): accept a word that contains a name part, or a 4+ letter piece of the name
    t, full = (re.sub(r"[^A-Z0-9]", "", v.upper()) for v in (text, player))
    parts = [re.sub(r"[^A-Z0-9]", "", p.upper()) for p in player.split("_")]
    return bool(t) and (any(len(p) >= 3 and p in t for p in parts) or (len(t) >= 4 and t in full))

# no official versioned list exists (no public API; the install folder has no readable text). Sources, checked 2026-12-19:
# Embark help center id.embark.games/the-finals/support/faq/60-game-modes (updated 2026-11-05), thefinals.wiki Gamemodes (2026-10-23),
# Limited_Time_Modes (2026-12-10, seasons 1-11) and Arenas (2026-08-05). New event: add its header spelling here.
MODES = ["Cashout", "Ranked Cashout", "Quick Cash", "Point Break", "Power Shift", "Team Deathmatch", "Solo Showdown", "Practice", "Private Match",
         "Blast Off", "Heavy Hitters", "Boom Brawl", "Slam-a-rama", "Sniper Standoff", "Winch Wars", "Turbo Tussle", "One and Gunned",  # Solo Showdown rounds
         "Jingle Blast", "Snowball Blitz", "Bunny Bash", "Bunny Hop", "Terminal Attack", "Head 2 Head", "Super Cashball", "Ghoul Rush", "Heaven or Else",
         "Risk & Reward", "Orbital Hitters", "Bank It", "Solo Bank It", "Dragon's Claim", "Close Quarters", "Steal The Spotlight", "Smoking Guns",
         "World Tour", "Final Round"]  # events and older names; the last two are not on the current pages
MAPS = ["Galaxy Estates", "Fangwai City", "Nozomi Citadel", "Las Vegas Stadium", "Bernal", "Fortune Stadium", "Kyoto", "SYS$HORIZON", "Las Vegas",
        "Skyway Stadium", "Seoul", "Monaco", "Starlight Hollow", "P.E.A.C.E. Center", "Practice Range",
        "Ca$hball Stadium", "Pop Drop Arena", "Final Stage Arena", "Old West Monaco"]  # last four: event-only

def closest(text, known):
    """OCR garbles stylized text: snap to a known name when close, else keep what was read"""
    norm = lambda v: re.sub(r"[^A-Z0-9$]", "", v.upper()).translate(str.maketrans("65014", "GSOIA"))  # spaces and digit lookalikes do not count
    m = difflib.get_close_matches(norm(text), [norm(k) for k in known], 1, .6)
    return next(k for k in known if norm(k) == m[0]) if m else text.title()

def word(t):
    """header word with the header font's OCR slips undone: E read as f ('TfAMDfATHMATCH'), digit lookalikes, stray marks"""
    return re.sub(r"[^A-Z0-9]", "", t.upper()).translate(str.maketrans("F65014", "EGSOIA"))
RES = {word(k): v for k, v in RESULT.items()}

def parse_strip(words):
    """-> ('after', {result, mode, map}) | ('team', {result?}) | (None, {})"""
    rw = next((w for w in words if word(w["t"]) in RES), None)
    if rw and rw["x"] < .3:  # header on the left; on the team page the result sits at the right
        rest = " ".join(w["t"] for w in sorted(words, key=lambda w: w["x"]) if w["x"] > rw["x"])
        mode, _, mp = rest.partition("/")  # OCR sometimes glues the slash to a word
        mode, mp = mode.replace(" ", ""), mp.replace("/", "").replace(" ", "")
        if not mp and closest(mode, MAPS) in MAPS: mode, mp = "", mode  # the mode and slash were dropped: what is left is the map
        place = re.fullmatch(r"(\d)(?:ST|ND|RD|TH)", rw["t"].upper())
        return "after", {"result": RES[word(rw["t"])], "place": int(place[1]) if place else None, "mode": closest(mode, MODES) if mode else "", "map": closest(mp, MAPS) if mp else ""}
    if any(w["t"].upper() == "SUMMARY" and w["x"] < .2 for w in words):
        pl = next((int(m[1]) for w in words if w["x"] < .6 and (m := re.match(r"(\d)(?:ST|ND|RD|TH)", w["t"].upper()))), None)
        if pl and any("TOURN" in w["t"].upper() or "PLACE" in w["t"].upper() for w in words): return "team", {"place": pl}  # ranked: "3RD PLACE IN THE TOURNAMENT"
        win = any(RES.get(word(w["t"])) == "win" for w in words)
        lost = any(word(w["t"]).startswith("ELIMIN") for w in words)
        return "team", ({"result": "win"} if win else {"result": "loss"} if lost else {})
    return None, {}

OTHER = ("OBJECT", "REVIV", "STREAK")  # labels of stats we do not read from this page

def parse_perf(words):
    p = {k: near(words, *a) for k, a in PERF.items()}
    for k, (x, y) in PERF.items():  # ranked has OBJECTIVE where other modes have ASSISTS (real: assists=1700): the label beside it decides
        if any(abs(w["y"] - y) < .02 and x - .25 < w["x"] < x - .08 and w["t"].upper().startswith(OTHER) for w in words): p[k] = None
    if p["damage"] is None and p["kd"] is None: return {}
    d = {k: int(p[k]) for k in ("damage", "assists", "support") if p[k] is not None}  # a missing number is unread (OCR drops zeros), not 0
    if p["kills"] is not None:
        d["kills"] = int(p["kills"])
        if p["kd"]: d["deaths"] = round(d["kills"] / p["kd"])
    return d

def parse_score(words, player):
    me = [w for w in words if .2 < w["x"] < .45 and is_me(w["t"], player)]
    if not me: return {}
    y = me[0]["y"]; at = lambda x: near(words, x, y, .03, .012)
    k, de = at(.469), at(.562)
    if k is None or de is None: return {}
    d = {"kills": k, "deaths": de, "assists": at(.515), "revives": at(.609), "combat": at(.683), "support": at(.783), "objective": at(.88)}
    return {key: int(v) for key, v in d.items() if v is not None}

def _amount(tok):
    """'-23' '85' 'ORS' (the zero read as the letter O) '+85B' -> signed int, else None"""
    t = tok.upper().replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-").replace(" ", "")
    if re.fullmatch(r"[O0]R?[S5B]?", t): return 0
    m = re.fullmatch(r"([+\-*]?)(\d{1,5})(?:R?[S5B])?", t)
    return None if not m else -int(m[2]) if m[1] == "-" else int(m[2])

def parse_rank(words):
    """Ranked Cashout, 'Tournament Result' tab (seen in real screens): a RANK SCORE UPDATE block at the bottom with rows
    FINISHING POSITION / TEAMMATE ABANDONS / PERFORMANCE BONUS, each with its RS change in a column at x~.5, and the signed total
    (+85 RS) beside the new Rank Score (53,550 RS) on the right. The league badge on that screen is not in the game's own layout."""
    up = next((w["y"] for w in words if "UPDAT" in w["t"].upper() and .3 < w["x"] < .7), None)  # centred header; the status box overlaps RANKBOX bottom-left
    top = up if up is not None else .5
    row = lambda p: next((w for w in words if w["t"].upper().startswith(p) and w["y"] > top), None)
    out, rows = {}, []
    for key in ("FINISH", "TEAMMATE", "BONUS"):
        lab = row(key)
        if not lab: continue
        cells = sorted((w for w in words if abs(w["y"] - lab["y"]) < .02 and w["x"] > lab["x"]), key=lambda w: w["x"])
        if key == "FINISH":
            p = next((int(w["t"][0]) for w in cells if re.fullmatch(r"[1-8](?:/[1-8])?", w["t"]) and .33 < w["x"] < .47), None)
            if p: out["place"] = p
        v = next((a for w in cells if .45 < w["x"] < .58 and (a := _amount(w["t"])) is not None), None)
        if v is not None: rows.append(v)
    big = next((int(m[1]) for w in words if w["x"] >= .58 and w["y"] > top
                and (m := re.fullmatch(r"([+\-\u2212]\d{1,4})\s?(?:R?[S5B])?", w["t"].upper().replace("\u2212", "-")))), None)
    delta = big if big is not None else sum(rows) if rows and row("FINISH") else None
    if delta is not None and abs(delta) <= 5000: out["rs_delta"] = delta; out["sure"] = big is not None  # a row sum loses the sign if OCR drops the "-"
    for w in words:
        m = re.search(r"(\d{1,2}),(\d{3})", w["t"])
        if m and w["x"] >= .58 and w["y"] > top: out["rs"] = int(m[1] + m[2]); break
    return out

def parse_prog(words):
    d = {}
    for w in words:
        m = re.fullmatch(r"\+(\d[\d,]*)", w["t"])
        if m and .55 < w["y"] < .65: d["xp" if w["x"] < .35 else "fans"] = int(m[1].replace(",", ""))
    return d

def parse_team(words, player):
    """my card = the one whose name matches; rows are matched by y because OCR drops zeros"""
    me = [w for w in words if .15 < w["y"] < .25 and is_me(w["t"], player)]
    if not me: return {}
    cx = min(CARD_X, key=lambda c: abs(c - me[0]["x"]))
    d = {k: 0 for k in ROWS}
    got = 0
    for w in words:
        v = num(w["t"])
        if v is None or abs(w["x"] - (cx + .06)) > .07: continue
        k = min(ROWS, key=lambda r: abs(ROWS[r] - w["y"]))
        if abs(ROWS[k] - w["y"]) < .012: d[k] = int(v); got += 1
    return d if got >= 2 else {}

MENU = ("HOME", "MODES", "CONTESTANTS", "EQUIPMENT", "SPONSOR", "BATTLE", "PASS", "STORE", "ACADEMY")

def is_menu(words):
    """main menu: its top navigation bar (Home, Modes, Contestants, Equipment, Sponsor, Battle Pass, Store, Academy); 3 of them is enough"""
    got = {m[0] for w in words if w["y"] < .08 and (m := difflib.get_close_matches(re.sub(r"[^A-Z]", "", w["t"].upper()), MENU, 1, .75))}
    return len(got) >= 3

def parse_round(words):
    """ranked tournament header 'ROUND 2/3' -> (2, 3) or None"""
    text = " ".join(w["t"] for w in sorted(words, key=lambda w: w["x"]) if w["y"] < .1).upper()
    m = re.search(r"ROUND\s*(\d)\s*/\s*(\d)", text)
    return (int(m[1]), int(m[2])) if m else None

LOADREG = (40, 80, 960, 350)  # loading screen: the map in big letters on the top banner, the mode title just under the banner
SLEEP = 180  # after a loading screen nothing is checked for this long; the shortest real gap from one summary to the next was 651 s (10 logged matches)

def parse_loading(words):
    """loading screen before a match (seen: 'BERNAL' over 'POINT BREAK' / 'RANKED TOURNAMENT/ KNOCKOUT ROUNDS') -> {map, mode} or {}"""
    line = lambda y0, y1: " ".join(w["t"] for w in sorted(words, key=lambda w: (round(w["y"], 2), w["x"])) if y0 < w["y"] < y1 and w["x"] < .5)
    mp = closest(line(.05, .27), MAPS)  # the weather / time line under the name sits at y .30
    if mp not in MAPS: return {}  # the map name is the proof it is a loading screen
    mode = line(.34, .40)
    mode = "Ranked Cashout" if "RANKED" in mode.upper() else closest(mode, MODES) if mode else ""
    return {"map": mp, "mode": mode if mode in MODES else ""}

def banner(cols):
    """loading screen cue from the bar probe points: one flat colour across the top (measured 0/127/47 on 13 of 14; a logo covers x 1850, y 56).
    Not the summary bar and not black; a plain sky passes too, so parse_loading confirms"""
    ref = cols[3]  # x 1000, y 8
    return max(ref) > 60 and not bar_pixel(*ref) and sum(all(abs(a - b) <= 8 for a, b in zip(c, ref)) for c in cols) >= 12

LIMITS = {"kills": 150, "deaths": 150, "assists": 150, "revives": 100, "objectives": 150, "damage": 60000, "combat": 60000,
          "support": 40000, "objective": 40000, "xp": 30000, "fans": 30000, "rs": 99999, "rs_delta": 5000}  # beyond this it is an OCR slip, not a score

RANK = {"team": 3, "score": 2, "perf": 1, "rank": 0}  # rank 0: FINISHING POSITION (7/8) differs from the header's 6TH PLACE (seen twice); the header decides

class Session:
    """merge what each screen gave; commit when the after-match screens have been gone for 8 polls"""
    def __init__(self): self.data, self.ts, self.gone, self.src, self.notes = {}, 0, 0, {}, []
    def add(self, d, src=""):
        """src ranks the screens: the team page (all 8 stats from one card) beats the scoreboard, which beats personal performance;
        a disagreement is kept in the note instead of silently picking one"""
        if not self.data: self.ts = int(time.time())
        for k, v in d.items():
            if v in (None, ""): continue
            if k == "mode" and self.data.get("mode") == "Ranked Cashout": continue  # the ranked screens decide the mode; the after-match header must not overwrite it
            if isinstance(v, int) and not (-LIMITS[k] if k == "rs_delta" else 0) <= v <= LIMITS.get(k, 10 ** 9): self.notes.append(f"{src} {k}={v} ignored"); continue
            old = self.data.get(k)
            if isinstance(v, int) and old is not None and old != v: self.notes.append(f"{src} {k} {v} vs {old}")
            if k not in self.src or RANK.get(src, 3) >= self.src[k] or (old == 0 and k != "rs_delta"):  # a 0 is often a dropped digit (parse_team fills unread rows with 0)
                self.data[k] = v; self.src[k] = RANK.get(src, 3)
        self.gone = 0
    def flush(self):
        if not self.data: return None
        out = dict(self.data, ts=self.ts, note="; ".join(dict.fromkeys(self.notes))[:200])
        self.data, self.src, self.notes = {}, {}, []
        return out
    def miss(self):
        if not self.data: return None
        self.gone += 1
        if self.gone < 8: return None  # the screen can be gone ~10 s while the after-match page loads
        return self.flush()

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # no console flash when started from pythonw
GAME = "Discovery-d.exe"  # THE FINALS' process name (seen in tasklist)

def game_in_front():
    """True/False/None: is THE FINALS the foreground window? Its title carries invisible characters and its window class changes every launch,
    so the title is compared with those removed. Reads the window title only; the game process is not opened."""
    import ctypes, unicodedata
    try:
        u = ctypes.windll.user32; h = u.GetForegroundWindow(); buf = ctypes.create_unicode_buffer(256); u.GetWindowTextW(h, buf, 256)
    except OSError: return None
    t = "".join(c for c in buf.value if unicodedata.category(c) != "Cf" and not c.isspace()).upper()
    return "THEFINALS" in t

def game_running(name=GAME):
    r = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {name}", "/NH"], capture_output=True, text=True, creationflags=NOWIN)
    return name.lower() in r.stdout.lower()

def prune_runs(root, keep=5):
    """picture folders pile up: keep the newest few"""
    runs = sorted(d for d in os.listdir(root)) if os.path.isdir(root) else []
    for d in runs[:-keep]: shutil.rmtree(os.path.join(root, d), ignore_errors=True)

APPID = "2073850"  # THE FINALS on Steam (appmanifest_2073850.acf)

def launch(args, game):
    """what the shortcut runs: start the watcher (it waits for the game and ends with it), then ask Steam to start the game"""
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    subprocess.Popen([exe if os.path.exists(exe) else sys.executable, SELF, "--stop-with-game", "--game", game] + args,
                     creationflags=NOWIN | subprocess.DETACHED_PROCESS, close_fds=True)
    if not game_running(game): os.startfile(f"steam://rungameid/{APPID}")

def single_instance():
    """one watcher at a time (two would save every match twice): a named mutex that dies with the process"""
    import ctypes
    h = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\FinalsTrackerWatcher")
    return ctypes.windll.kernel32.GetLastError() != 183, h  # keep h alive

class Ocr:
    def __init__(self, screen=-1, save=None):
        self.save = save; self.n = 0; self.last = []; self.settled = True; self.banner = False; self.screen = screen; self.p = None; self.start()
    def start(self):
        if self.p:  # a dead or stuck helper: end it and drop its pipes (an unflushed pipe would raise again when collected)
            if self.p.poll() is None: self.p.kill()
            for f in (self.p.stdin, self.p.stdout):
                try: f.close()
                except OSError: pass
        self.p = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ocr_script(), "-Screen", str(self.screen)],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
                                  creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | NOWIN)
        sw, sh, self.sx, self.sy = (int(v) for v in self.ask("s").split()); self.res = (sw, sh); self.s = sw / 1920
    def alive(self): return self.p.poll() is None
    def ask(self, line):
        self.p.stdin.write(line + "\n"); self.p.stdin.flush(); out = self.p.stdout.readline()
        if not out: raise OSError("OCR helper exited")  # EOF: a dead helper must not read as an empty screen
        return out.strip().lstrip("\ufeff")
    def region(self, name, r, scale=2, settle=False):
        x, y, w, h = (round(v * self.s) for v in r); path = ""
        if self.save:
            self.n += 1; path = os.path.join(self.save, f"{self.n:03d}_{time.strftime('%H%M%S')}_{name}.png")
        got = json.loads(self.ask(f"r {x} {y} {w} {h} {scale} {int(settle)} {path}".strip()) or '{"s":false,"w":[]}')
        words, self.settled = got["w"], got["s"]; self.last = words
        if self.save: open(path[:-4] + ".json", "w", encoding="utf-8").write(json.dumps(words))
        return words
    def grab(self, key, r):
        x, y, w, h = (round(v * self.s) for v in r); self.ask(f"g {key} {x} {y} {w} {h}")
    def read_frame(self, key, scale=2, name=None):
        path = ""
        if self.save:
            self.n += 1; path = os.path.join(self.save, f"{self.n:03d}_{time.strftime('%H%M%S')}_{name or key}.png")
        got = json.loads(self.ask(f"o {key} {scale} {path}".strip()) or '{"s":false,"w":[]}')
        self.last, self.settled = got["w"], got["s"]
        if self.save and got["s"]: open(path[:-4] + ".json", "w", encoding="utf-8").write(json.dumps(got["w"]))
        return got["w"]
    def drop(self, key): self.ask(f"d {key}")
    def probe(self, tabs):
        """one round trip: which tab points are bright, and is the summary bar on screen (>= 10 of its 14 points)"""
        pts = list(tabs) + BARPTS
        cols = [tuple(int(v) for v in c.split(",")) for c in self.ask("c " + " ".join(f"{round(x * self.s)} {round(y * self.s)}" for x, y in pts)).split()]
        n = len(tabs); self.banner = banner(cols[n:])
        return tuple(sum(c) / 3 > 120 for c in cols[:n]), sum(bar_pixel(*c) for c in cols[n:]) >= 10
    def lit(self, pt):  # tab highlight: bright pixel on a dark bar
        return int(self.ask(f"p {round(pt[0] * self.s)} {round(pt[1] * self.s)}") or 0) > 120

TABPTS = (TEAMTAB, (497, 138)) + tuple(TABS.values())
BARPTS = [(x, y) for y in (8, 56) for x in (150, 400, 700, 1000, 1300, 1600, 1850)]  # the dark top bar of every summary and after-match screen

def bar_pixel(r, g, b):
    """that bar is one flat dark purple (measured on 6 screens: 14 of 14 points); the menu and two gameplay frames matched 0 to 2 of 14"""
    return 20 <= g <= 27 and 26 <= b <= 33 and 24 <= r <= 45

STEPS = [("team", "End of Match", "team performance"), ("perf", "After Match", "personal performance"),
         ("score", "After Match", "scoreboard"), ("prog", "After Match", "progression")]
NEED = {"team", "perf", "score", "prog"}
LAST = {"perf": "damage", "prog": "fans"}  # the block each page draws last; a read without it is taken again
# fast reads: my card is the middle one and my scoreboard row the top one; the full regions are the fallback
MYCARD = (810, 195, 300, 730)
RANKBOX = (200, 600, 1500, 460)  # ranked "Rank Score Update" block at the bottom of the Tournament Result tab
PODIUM = (760, 640, 400, 160)  # "2ND" under the podium character
MYROW = (350, 222, 1400, 58)
TABBAR = (100, 90, 800, 60)       # tab names; found by label because other modes have different tabs in other places
WANT = {"team": ("team",), "after": ("perf", "score", "prog")}  # the tabs we read on each page
TABKEY = (("TOURN", "result"), ("ROUND", "round"), ("STANDOUT", "standout"), ("TEAM", "team"), ("PERS", "perf"), ("MATCH", "summary"), ("SCORE", "score"), ("PROG", "prog"))

class Run:
    """one watching session: screen detection (cheap pixel probes first, OCR only on a change), reads, saving, status box"""
    def __init__(self, o, player, log, ui):
        self.o, self.player, self.log, self.ui = o, player, log, ui
        self.s, self.st, self.kind, self.pat, self.t_strip, self.saved, self.gone_at = Session(), set(), None, None, 0, False, None
        self.linger, self.gate, self.wait, self.idle_n, self.t_full, self.idle, self.fg_seen = 0, True, .25, 0, 0, False, False
        self.partial, self.hdr_try, self.t_hdr = {}, 0, 0
        self.acc, self.t_first, self.nsnap, self.unread, self.prev, self.t_snap = {}, {}, {}, {}, {}, {}
        self.ranked, self.rank_last, self.round, self.tourney, self.final, self.gap, self.wait_ui = False, None, None, False, False, 0, False
        self.fail, self.retry_at, self.place_read, self.bar, self.bar_kind, self.t_bar, self.gone_steps, self.t_podium = {}, {}, False, None, None, 0, set(), 0
        self.lit_now, self.probed, self.down, self.restarted = set(), set(), False, False
        self.pre, self.t_pre, self.t_load, self.sleep_until = None, 0, 0, 0  # pre: map/mode from the loading screen; reset() keeps it

    def steps(self, cur=None):
        return tuple("active" if k == cur else "done" if k in self.st else "skip" if self.fail.get(k) or k in self.gone_steps else "todo" for k, _, _ in STEPS)

    def tab_points(self):
        """where each tab of this page sits, read from its label: {key: (x, y)} in 1920 px, probed just below the text"""
        o = self.o; pts = {}
        for w in sorted(o.region("tabbar", TABBAR, 2), key=lambda w: w["x"]):
            key = next((k for p, k in TABKEY if w["t"].upper().startswith(p)), None)
            if key and key not in pts: pts[key] = (w["x"] * 1920, 138)
        return pts

    def bar_missing(self):
        return self.bar_kind != self.kind or any(k not in self.bar for k in WANT[self.kind])

    def lit_tab(self, keys):
        for k in keys:
            if k in (self.bar or {}) and (k in self.lit_now if k in self.probed else self.o.lit(self.bar[k])): return k

    def failed(self, name):
        """a read gave nothing: retry quickly three times, then every 3 s for as long as the screen is open (chat, overlay, toast)"""
        self.fail[name] = n = self.fail.get(name, 0) + 1
        self.retry_at[name] = time.time() + (0 if n < 3 else 3 if n < 10 else 10)
        return n

    def reset(self):
        self.saved = False; self.st.clear(); self.fail.clear(); self.retry_at.clear(); self.gone_steps.clear()
        self.place_read, self.bar, self.bar_kind, self.kind = False, None, None, None
        self.rank_last, self.round, self.tourney, self.final, self.gap, self.wait_ui = None, None, False, False, 0, False
        self.partial, self.hdr_try = {}, 0
        for k in list(self.t_first): self.o.drop(k)
        self.acc, self.t_first, self.nsnap, self.unread, self.prev, self.t_snap = {}, {}, {}, {}, {}, {}
        if self.ranked: self.ranked, self.o.save = False, self.save0

    def header_retry(self, words, d):
        """the header's first or last word (mode / map) is often dropped at the first read; look again at a tight crop of just that part, enlarged"""
        rw = next((w for w in words if word(w["t"]) in RES), None)
        if rw is None: return {}
        sl = next((w for w in words if "/" in w["t"]), None)
        slash_x = sl["x"] * 1920 + (len(sl["t"]) - 1) * 5.5 if sl else None  # a glued 'CASHOUT/' has its slash at the right end
        out = {}
        if not d.get("map"):
            x0 = (slash_x - 30) if slash_x else rw["x"] * 1920 + 150
            text = " ".join(w["t"] for w in sorted(self.o.region("hdr2", (x0, 10, 440, 50), 4), key=lambda w: w["x"]))
            text = text.rsplit("/", 1)[-1].replace(" ", "")
            if closest(text, MAPS) in MAPS: out["map"] = closest(text, MAPS)
        if not d.get("mode"):  # the slash may be lost too (seen: "WINNERS  <nothing>  / MONACO" read as just the map): then take a generous crop
            x0 = rw["x"] * 1920 + 55
            text = "".join(w["t"] for w in sorted(self.o.region("hdr2", (x0, 10, (slash_x - x0 + 70) if slash_x else 460, 50), 4), key=lambda w: w["x"])).partition("/")[0]
            if closest(text, MODES) in MODES: out["mode"] = closest(text, MODES)
        return out

    def is_idle(self, bar, lit, now):
        """no match screen and nothing pending (gameplay, loading, queue, menu): look again later, with growing gaps (0.5 s to 2 s; 4 s while another
        window is in front). A full header read every 10 s stays as a safety net in case the bar ever changes colour."""
        pending = bar or any(self.unread.values()) or self.kind is not None or self.saved or self.s.data or self.st or self.tourney
        if pending:
            if self.idle: self.idle = False; self.log("watching closely")
            self.idle_n, self.wait = 0, (.12 if bar and not self.saved else .25)  # summary open: the player may skip a page within a second
            return False
        if now - self.t_full > 10: self.t_full = now; return False  # the safety-net read
        self.gone_at = None  # a safety-net read with nothing pending must not leave a 'screen gone' timer running
        if not self.idle: self.idle = True; self.log("no match screen: checking lightly")
        self.idle_n += 1; self.wait = min(2.0, .5 * 1.5 ** self.idle_n)
        front = game_in_front()
        self.fg_seen = self.fg_seen or bool(front)
        if self.fg_seen and front is False: self.wait = 4.0
        return True

    def gone_limit(self):
        """how long 'no summary screen' may last before the match is closed: the team page and the after-match page are one summary,
        with a loading gap between them (Quick Cash took longer than 6 s), so wait long until the after-match page has been seen"""
        if self.open_tournament(): return 1500  # rounds are played between the summaries, the tournament is one match
        if "hdr" in self.st or "team" in self.gone_steps: return 15  # inside the after-match pages: skipping between tabs and loading can blank the strip for a while
        return 300 if self.st & {"team", "rank_result"} or self.final else 45  # team page read: a loading screen of variable length (minutes) comes before the after-match report

    def open_tournament(self):
        """a multi-round tournament (header 'ROUND 2/3') whose final summary has not been seen: later round summaries belong to the same match"""
        return self.tourney and not self.saved and not self.final and "hdr" not in self.st and "rs_delta" not in self.s.data

    def start_ranked(self):
        """a ranked match: keep every picture and read the whole screen on each tab, so the first real example can teach us the layout"""
        self.ranked, self.save0 = True, self.o.save
        d = os.path.join(DATA, "ranked_samples", time.strftime("%Y%m%d_%H%M%S")); prune_runs(os.path.dirname(d), 10); os.makedirs(d)
        self.o.save = d; self.log("ranked match: keeping pictures in " + d)

    def rank_read(self, tab):
        if not self.ranked or f"rank_{tab}" in self.st or not self.due(f"rank_{tab}"): return
        if self.rank_last is None: self.say("team", "Reading Rank Score update…", sub="Ranked · Tournament Result")
        words = self.o.region(f"rank_{tab}", RANKBOX, 2, True)
        got = parse_rank(words) if self.o.settled else {}
        sure = got.pop("sure", False) or ("rs_delta" in got and got["rs_delta"] == self.rank_last)  # no signed total on some layouts: two equal reads
        self.rank_last = got.get("rs_delta")
        if "rs_delta" in got: self.s.add(dict(got, mode="Ranked Cashout"), "rank"); self.log(f"rank on {tab}", got); self.say("team", f"Rank Score {got['rs_delta']:+d}" + (f" · now {got['rs']:,}" if got.get("rs") else ""), "ok" if got["rs_delta"] >= 0 else "err", sub="Next: team performance")
        if sure: self.st.add(f"rank_{tab}")
        else: self.retry_at[f"rank_{tab}"] = time.time() + 1.5  # counting up, or only the row sum was read: look again for the signed total

    def due(self, name): return time.time() >= self.retry_at.get(name, 0)

    def dot_state(self):
        """the corner dot: dead = OCR helper down, warn = a page keeps failing, watch = a summary is up or a match is open, idle = light checking"""
        if self.down: return "dead"
        if any(n >= 3 for n in self.fail.values()): return "warn"
        return "watch" if self.kind is not None or self.s.data else "idle"

    def on_error(self, e):
        """a capture failed; if the OCR helper died, start it again once (the dot is red while it is down)"""
        if self.o.alive(): self.log("capture failed: " + type(e).__name__); return
        if not self.down: self.log(f"OCR helper stopped ({type(e).__name__})" + ("; not restarting it again" if self.restarted else "; restarting it"))
        self.down = True; self.wait = 5
        if self.restarted: return
        self.restarted = True
        try: self.o.start(); self.down = False; self.log("OCR helper restarted")
        except (OSError, ValueError) as e2: self.log("OCR helper restart failed: " + type(e2).__name__)

    def say(self, cur, line, kind="info", sub=None):
        i = next(n for n, (k, _, _) in enumerate(STEPS) if k == cur)
        rest = [t for k, _, t in STEPS if k not in self.st and k != cur and k not in self.gone_steps]
        sub = sub if sub is not None else (f"Next: {rest[0]}" if rest else "Next: leave the summary to save")
        if self.ranked:  # ranked phase: say so, and keep the rank score change in view
            sub = " · ".join(x for x in (f"RS {self.rank_last:+d}" if self.rank_last is not None else "", sub) if x)
        self.ui(f"{'Ranked · ' if self.ranked else ''}{STEPS[i][1]} ({i + 1} of 4)", line, sub, kind, self.steps(cur))

    def read(self, name, region, parse, scale=2, fallback=None):
        """settled read of one screen, with the wider region when the fast one gives nothing; retried on later loops"""
        o = self.o; t = time.time()
        words = o.region(name, region, scale, True)
        if not o.settled: return None
        got = parse(words)
        if not got and fallback: got = parse(o.region(name + "_full", fallback, scale, True))
        self.log(f"{name} {int((time.time() - t) * 1000)} ms", got)
        return got

    def step(self):
        """one loop (~0.3 s): -> a match to save, or None"""
        o, s, st = self.o, self.s, self.st
        if time.time() < self.sleep_until:  # a match is being played: no screen checks at all
            self.wait = min(5.0, self.sleep_until - time.time()); return None
        keys = list(self.bar or ())  # this page's tab points ride along in the same grab: no extra round trip per tab
        flags, bar = o.probe(list(TABPTS) + [self.bar[k] for k in keys])
        probes, self.probed, self.lit_now = flags[:len(TABPTS)], set(keys), {k for k, f in zip(keys, flags[len(TABPTS):]) if f}
        lit = any(probes)
        now = time.time()
        if o.banner and not bar and now - self.t_load > 3:  # one OCR at most every 3 s, for a sky that looks like a banner
            self.t_load = now; got = parse_loading(o.region("loading", LOADREG, 2))
            if got: return self.loading(got, now)
        if self.gate and self.is_idle(bar, lit, now): return None
        # an unrecognised header is looked at again even while tabs are lit (a garbled first read must not stall the whole page)
        if (probes, bar) != self.pat or ((not lit or self.kind is None) and now - self.t_strip > 2) or (self.kind == "after" and "hdr" not in st and now - self.t_strip > 1.5):
            self.pat, self.t_strip = (probes, bar), now  # the summary bar appearing is a change too: read the header at once, not up to 2 s later
            words = o.region("strip", STRIP, 2); kind, d = parse_strip(words)
            if kind != self.kind: self.log(f"screen: {kind or 'none'}", {k: v for k, v in d.items() if k in ("result", "mode", "map")})
            self.kind = kind
            if kind == "after":
                if not self.saved and "hdr" not in st:  # after saving, the same screen must not start a second match
                    if not (d.get("map") and d.get("mode")) and self.hdr_try < 3:  # real: "RANKED CASHOUT /" with SEOUL lost on every full-strip read
                        self.hdr_try += 1; d.update(self.header_retry(words, d))
                    known = lambda k: s.data.get(k) in (MODES if k == "mode" else MAPS)
                    s.add({k: v for k, v in d.items() if not (k in ("mode", "map") and known(k))})  # a known name is not overwritten by a later garbled read
                if "hdr" not in st and s.data.get("map") and s.data.get("mode"): st.add("hdr")
            elif kind == "team":
                rnd = parse_round(words)
                if rnd: self.round, self.tourney = rnd, True
                if d.get("place") or d.get("result"): self.final = True  # "6TH PLACE IN THE TOURNAMENT" / WINNERS: the last summary
                if "hdr" in st or self.saved or ("team" in st and self.gap > 20 and not self.tourney):  # a new podium while the old summary is open: that match is over
                    m = None if self.saved else s.flush()
                    self.reset(); self.kind = "team"; s.add(d)
                    if m: return m
                else: s.add(d)
            elif is_menu(words):  # main menu: the match is over, whatever is still open is saved now
                return self.finish()
            elif not lit:
                if not self.gone_at and self.open_tournament(): self.ui(None)  # between rounds: nothing to show
                elif "team" in st and "hdr" not in st and not self.wait_ui and not self.saved:  # the loading screen before the after-match report
                    self.wait_ui = True; self.say("perf", "Loading · waiting for the after-match report", "info", "This can take a minute or more")
                self.gone_at = self.gone_at or now
                if now - self.gone_at > self.gone_limit(): return self.finish(timeout=True)
        if self.kind == "after" and "team" not in st: self.gone_steps.add("team")  # the team page is over once this one shows
        lit_scan = None  # the tab being shown now; frames of tabs already left are still read
        if self.kind == "team": lit_scan = "team" if (("team" in self.lit_now) if (self.bar_kind == "team" and self.bar and "team" in self.bar) else (probes[0] and probes[1])) else None
        elif self.kind == "after":
            if self.bar_kind == "after": lit_scan = next((k for k in ("perf", "score", "prog") if k in self.lit_now), None)
            else: lit_scan = next((k for k, f in zip(("perf", "summary", "score", "prog"), probes[2:6]) if f and k != "summary"), None)  # labels not read yet: the usual tab positions
        for k in ("team", "perf", "score", "prog"):
            if self.scan(k, k == lit_scan, now): return self.done_check()
        if self.kind is None: return None
        if self.gone_at: self.gap = now - self.gone_at  # how long the screen was away (loading screen, next match)
        self.gone_at, self.wait_ui = None, False
        if self.saved: return None
        if self.kind == "after": self.gone_steps.add("team") if "team" not in st else None  # the team page is over once this one shows
        # tab names -> positions, once per page; again each second while a tab we read is missing (a label OCR dropped, seen in real runs)
        if self.bar_missing() and (self.t_bar == 0 or now - self.t_bar > .3):
            pts = self.tab_points()
            if self.bar_kind == self.kind: pts = {**pts, **self.bar}  # same page: keep the labels found before
            if pts and pts != self.bar:
                self.bar, self.bar_kind = pts, self.kind; self.log("tabs", {k: round(v[0]) for k, v in pts.items()})
                if {"team", "result"} & set(pts): self.final = True  # round summaries have only Standout + Round Results
                if "result" in pts and not self.ranked: self.start_ranked()  # a Tournament Result tab only exists in ranked
            self.t_bar = now if self.bar_missing() else 0
        if self.kind == "team" and self.tourney and not self.final and self.bar_kind == "team" and "round" in self.bar and not ({"team", "result"} & set(self.bar)):
            r_, n_ = self.round or (0, 0)  # a round summary (Standout + Round Results only): the match goes on, nothing to read here
            self.ui(f"Round {r_} of {n_} done", "Tournament continues", "Tracking the whole tournament as one match", "info", (), 6)
            return None
        if self.kind == "team":
            team_open = self.lit_tab(("team",)) if self.bar_kind == "team" and "team" in self.bar else (probes[0] and probes[1])
            if self.ranked and self.bar_kind == "team" and self.lit_tab(("result",)): self.rank_read("result")
            if not team_open:
                if not self.place_read and now - self.t_podium > 1.5:  # podium: "2ND" in the middle of the screen
                    self.t_podium = now; w = o.region("podium", PODIUM, 2)  # no settle: the characters there keep moving; the word regex is strict
                    p = next((int(m[1]) for x in w if (m := re.fullmatch(r"(\d)(?:ST|ND|RD|TH)", x["t"].upper()))), None)
                    if p: s.add({"place": p}); self.place_read = True; self.log("placement", {"place": p})
                if "team" not in st: self.say("team", "Podium · waiting for the team performance tab", sub="")
                return None
            return None
        if self.bar_kind != "after": return None  # tab names not read yet
        return self.done_check()

    SCAN_REQ = {"team": {"kills", "deaths", "combat"}, "perf": {"damage", "kills"}, "score": {"kills", "deaths", "combat"}, "prog": {"xp", "fans"}}

    def spec(self, tab):
        return {"team": (MYCARD, lambda w: parse_team(w, self.player), CARDS), "perf": (TABREG["perf"], parse_perf, None),
                "score": (MYROW, lambda w: parse_score(w, self.player), TABREG["score"]), "prog": (TABREG["prog"], parse_prog, None)}[tab]

    def scan(self, tab, lit, now):
        """capture first, read afterwards: while the tab is open a frame of its region is kept every 0.3 s (~10 ms); the slow OCR then reads the newest
        kept frame, also after the page was skipped. A page counts as read when its required numbers are all present (complete) and either two reads
        agree, the frame is >= 0.6 s after the tab lit (fade-in over), or the tab was left. Returns True when it spent time on an OCR read."""
        if tab in self.st or self.saved: return False  # after the save nothing may start a second match
        region, parse, fb = self.spec(tab); o = self.o
        if lit and now - self.t_snap.get(tab, 0) >= .3 and self.nsnap.get(tab, 0) < 60:
            o.grab(tab, region); self.t_snap[tab] = now; self.nsnap[tab] = self.nsnap.get(tab, 0) + 1; self.unread[tab] = True
            if tab not in self.t_first:
                self.t_first[tab] = now; self.say(tab, f"Scanning {dict((k, t) for k, _, t in STEPS)[tab]}…")
        if self.unread.get(tab) and self.due(tab):
            t0 = time.time(); words = o.read_frame(tab, 2); self.unread[tab] = False
            got = parse(words) if o.settled else {}
            if not got and fb and lit: got = parse(o.region(tab + "_full", fb, 2)) or {}  # the wider region, live: only while the page is still open
            self.log(f"{tab} {int((time.time() - t0) * 1000)} ms", got)
            acc = self.acc.setdefault(tab, {}); acc.update(got)
            req = self.SCAN_REQ[tab]; vals = tuple(acc.get(k) for k in sorted(req))
            complete = req <= set(acc) and None not in vals
            ok = complete and (vals == self.prev.get(tab) or self.t_snap[tab] - self.t_first[tab] >= .6 or not lit)
            self.prev[tab] = vals if complete else None
            if ok: return self.finish_scan(tab, False) or True
            if not got: self.failed(tab)
            else: self.fail.pop(tab, None)
            return True
        if not lit and tab in self.t_first and not self.unread.get(tab) and self.acc.get(tab):
            return self.finish_scan(tab, True) or True  # left the page and every kept frame is read: take what there is
        return False

    def finish_scan(self, tab, partial):
        acc = self.acc.pop(tab, {}); self.s.add(acc, tab); self.st.add(tab); self.fail.pop(tab, None); self.o.drop(tab)
        self.t_first.pop(tab, None); self.unread.pop(tab, None)
        if partial and not self.SCAN_REQ[tab] <= set(acc): self.log(f"{tab} left before complete", acc)
        if tab == "team": self.say("team", f"Scanned · {acc.get('kills', 0)} elims · {acc.get('assists', 0)} assists · {acc.get('deaths', 0)} deaths", "ok")
        else: self.say(tab, "Scanned · " + " · ".join(f"{v:,} {k}" for k, v in list(acc.items())[:3]), "ok" if not partial else "warn")

    def done_check(self):  # everything read: save now, the user need not wait for the menu
        ready = NEED - self.gone_steps <= self.st and ("hdr" in self.st or self.hdr_try >= 3)
        return self.finish() if ready and self.kind == "after" else None

    def loading(self, got, now):
        """a match is loading: the summary still open (if any) is over, its map and mode are kept as a fallback, and checking sleeps"""
        self.log("loading screen", got)
        m = None
        if not self.open_tournament(): m = self.finish(); self.reset()  # a tournament's later rounds belong to the same match
        self.pre, self.t_pre = got, now
        if self.gate: self.sleep_until = now + SLEEP; self.ui(None)
        return m

    def finish(self, timeout=False):
        for k in ('team', 'perf', 'score', 'prog'):  # pictures kept but not read yet (page skipped): read them before the match is closed
            for _ in range(3):
                if self.unread.get(k) and k not in self.st and not self.saved: self.scan(k, False, time.time())
        m = self.s.flush()
        if m and self.pre and self.t_pre <= m["ts"] < self.t_pre + 3600:  # shortcut: an hour bounds a stale loading screen (a missed summary); a tournament fits
            m.update({k: v for k, v in self.pre.items() if v and not m.get(k)}); self.pre = None  # the after-match header decides, the loading screen fills gaps
        if timeout and not m: self.gone_at = None
        if not m and self.saved: self.ui("", "", "", "hide", (), 3); self.linger = time.time() + 4  # left the summary: the saved message goes in 3 s
        elif not m and time.time() > self.linger: self.ui(None)  # left with nothing to save: the box must not linger
        if not m: self.reset()  # screen left: ready for the next match
        if not m: return None
        self.saved = True
        return m

    def after_save(self, m, ok):
        r = m.get("result", "")
        rs = f"RS {m['rs_delta']:+d}" if m.get("rs_delta") is not None else ""
        sub = " · ".join(x for x in (rs, f"{m.get('kills', 0)} elims", f"{m.get('assists', 0)} assists", f"{m.get('deaths', 0)} deaths", f"{m.get('damage', 0):,} dmg") if x)
        note = m.get("note")
        self.ui(f"Match saved · {r.upper()}" if ok else "Not saved", " · ".join(x for x in (m.get("mode"), m.get("map")) if x) or ("no result read" if not ok else ""),
                f"Screens disagreed: {note}" if note else sub, ("ok" if r == "win" else "err") if ok else "warn", self.steps(), 15)

def main():
    cfg = load_config()
    ap = argparse.ArgumentParser(prog="FinalsTracker"); ap.add_argument("--player", default=cfg.get("player", "")); ap.add_argument("--res", default=cfg.get("res", "1920x1080"))
    ap.add_argument("--screen", type=int, default=cfg.get("screen", -1), help="monitor index, see --list"); ap.add_argument("--list", action="store_true")
    ap.add_argument("--lean", action="store_true", help="do not save the captured pictures"); ap.add_argument("--no-box", action="store_true"); ap.add_argument("--no-dot", action="store_true", help="no tracker-running dot at the top right"); ap.add_argument("--poll-always", action="store_true", help="check the screen every 0.3 s all the time (no light checking while no match screen is up)")
    ap.add_argument("--launch", action="store_true", help="start the watcher, then the game (what the shortcut runs)")
    ap.add_argument("--stop-with-game", action="store_true"); ap.add_argument("--game", default=GAME)
    ap.add_argument("--debug", action="store_true", help="save the captured pictures (default off when launched with the game)")
    a = ap.parse_args()
    if a.list: print(Ocr().ask("l").replace("; ", "\n")); raise SystemExit
    if not a.player: ap.error("--player is required")
    if a.launch: launch(["--player", a.player, "--screen", str(a.screen)] + (["--res", a.res] if a.res != "1920x1080" else []) + (["--debug"] if a.debug else []), a.game); raise SystemExit
    ok, _mutex = single_instance()
    if not ok: print("another watcher is already running"); raise SystemExit
    try: refresh_web()
    except OSError: pass
    lean = a.lean or a.stop_with_game and not a.debug  # unattended runs do not fill the disk with pictures
    run = os.path.join(DATA, "runs", time.strftime("%Y%m%d_%H%M%S"))
    prune_runs(os.path.dirname(run)); os.makedirs(run); logf = open(os.path.join(run, "timeline.log"), "a", encoding="utf-8")
    def log(msg, d=None):
        line = f"{time.strftime('%H:%M:%S')} {msg} {json.dumps(d) if d else ''}"; print(line); logf.write(line + "\n"); logf.flush()
    o = Ocr(a.screen, None if lean else run)
    log(f"watching screen {a.screen} {o.res}, captures in {run}; Ctrl+C to stop")
    if o.res != tuple(int(v) for v in a.res.split("x")): log(f"WARNING: screen is {o.res}, expected {a.res}: wrong --screen?")
    box = None
    if not a.no_box:
        import box as boxmod; box = boxmod.Box(o.sx, o.sy, *o.res, dot=not a.no_dot)
    def ui(header, line="", sub="", kind="info", steps=(), hide_after=0):
        if box: box.post(header, line, sub, kind, steps, hide_after)
    r = Run(o, a.player, log, ui); r.gate = not a.poll_always; stop = threading.Event()
    def record(m):
        c = tracker.connect(); ok = True
        if not m.get("result"):  # unread result is still a match, if any stat was read
            if not any(k in m for k in ("kills", "combat", "damage", "xp")): log("ignored: nothing read", m); c.close(); return
            m["result"] = "other"; m["note"] = ("result unread; " + m.get("note", ""))[:200]
        try: tracker.add_match(c, m); log("recorded", m)
        except ValueError as e: ok = False; log("skipped: " + str(e), m)
        try: refresh_web(c)
        except OSError as e: log("history page not updated: " + type(e).__name__)
        c.close(); r.after_save(m, ok)
    def work():
        try: watch_loop()
        except Exception:  # pythonw has no console: keep the reason, and close the box so the process ends instead of lingering
            import traceback; log("watcher stopped: " + traceback.format_exc())
            if box: box.close()
    def watch_loop():
        t_game, t_start, seen, dot = time.time(), time.time(), False, [None]
        while not stop.is_set():
            if a.stop_with_game and time.time() - t_game > 5:  # ends with the game; gives it 3 min to start first
                t_game = time.time(); up = game_running(a.game); seen = seen or up
                if (seen and not up) or (not seen and time.time() - t_start > 180): break
            try: m = r.step()
            except (OSError, ValueError) as e: r.on_error(e); m = None
            if m: record(m)
            if box and (d := r.dot_state()) != dot[0]: dot[0] = d; box.state(d)  # only on a change
            time.sleep(r.wait)
        m = r.s.flush()  # Ctrl+C or the game closing mid-summary still saves what was read
        if m and not r.saved: record(m)
        if box and a.stop_with_game: time.sleep(3); box.close()  # let the last message be seen, then end the app
    t = threading.Thread(target=work); t.start()
    try:
        if box: box.run()
        else:
            while t.is_alive(): t.join(.5)
    except KeyboardInterrupt: pass
    stop.set(); t.join()

if __name__ == "__main__": main()
