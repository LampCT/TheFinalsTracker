"""Watch the screen for THE FINALS after-match screens and record the match. Windows built-in OCR, plain screenshots only.
Run: python watch.py --player LAMP_POST --screen N [--res 1920x1080] [--lean] | --list
Pipeline per loop: look (a few pixels: summary bar, tab highlights, loading banner) -> which screen (header OCR, only on a change)
-> read the pages (capture first, OCR afterwards) -> close the match (all pages read, menu, loading screen or timeout).
Run from source it saves its captures in the runs folder to calibrate; --lean (and the game shortcut) saves only pictures of pages that keep failing."""
import argparse, collections, difflib, json, os, re, shutil, subprocess, sys, threading, time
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
# fast reads: my card is the middle one and my scoreboard row the top one; the full regions are the fallback
MYCARD = (810, 195, 300, 730)
MYROW = (350, 222, 1400, 58)
# RapidOCR reads only these rows (y, h at 1080p) of a region; recognition is 80-90% of a read and the rows between are never parsed.
# perf: the value rows, without the AVERAGE / SEASON BEST lines under each; my card: the name, then the 8 stat rows (not the career stats)
BANDS = {TABREG["perf"]: ((326, 40), (514, 40), (703, 40)), MYCARD: ((195, 70), (680, 240))}
RANKBOX = (200, 600, 1500, 460)  # ranked "Rank Score Update" block at the bottom of the Tournament Result tab
TABBAR = (100, 90, 800, 60)  # tab names; found by label because other modes have different tabs in other places
TABKEY = (("TOURN", "result"), ("ROUND", "round"), ("STANDOUT", "standout"), ("TEAM", "team"), ("PERS", "perf"), ("MATCH", "summary"), ("SCORE", "score"), ("PROG", "prog"))
ROWS = {"combat": .6446, "objective": .672, "support": .6995, "kills": .7257, "assists": .7535, "deaths": .7804, "revives": .808}  # an 8th row under revives is not stored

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

def parse_perf(words, player=None):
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
    m = re.fullmatch(r"([+\-*]?)(\d{1,5}|\d{1,2}[,.]\d{3})(?:R?[S5B])?", t)  # 1st place gives +1,0xx: the thousands comma
    return None if not m else -int(m[2].replace(",", "").replace(".", "")) if m[1] == "-" else int(m[2].replace(",", "").replace(".", ""))

def parse_rank(words):
    """Ranked Cashout, 'Tournament Result' tab (seen in real screens): a RANK SCORE UPDATE block at the bottom with rows
    FINISHING POSITION / TEAMMATE ABANDONS / PERFORMANCE BONUS, each with its RS change in a column at x~.5, and the signed total
    (+85 RS) beside the new Rank Score (53,550 RS, x .73-.75) on the right; the bracket's team scores sit at x .43 and .88. The league badge on that screen is not in the game's own layout."""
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
    big = next((_amount(w["t"]) for w in words if w["x"] >= .58 and w["y"] > top and w["t"][:1] in "+-\u2212\u2013\u2014" and _amount(w["t"]) is not None), None)
    delta = big if big is not None else sum(rows) if rows and row("FINISH") else None
    if delta is not None and abs(delta) <= 5000: out["rs_delta"] = delta
    for w in words:
        m = re.search(r"(\d{1,2}),(\d{3})", w["t"])
        if m and .65 < w["x"] < .82 and w["y"] > top and w["t"][:1] not in "+-\u2212\u2013\u2014": out["rs"] = int(m[1] + m[2]); break
    return out

def parse_prog(words, player=None):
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
# after a loading screen nothing is checked for this long. Evidence: the shortest summary-to-summary gap was 651 s (10 logged matches);
# ranked rounds took 633-700 s from loading screen to summary (3 rounds, 20 Dec), so 480 keeps a 150 s margin
NAP = {"loading": 180, "ranked": 480}

def parse_loading(words):
    """loading screen before a match (seen: 'BERNAL' over 'POINT BREAK' / 'RANKED TOURNAMENT/ KNOCKOUT ROUNDS') -> {map, mode} or {}"""
    line = lambda y0, y1: " ".join(w["t"] for w in sorted(words, key=lambda w: (round(w["y"], 2), w["x"])) if y0 < w["y"] < y1 and w["x"] < .5)
    mp = closest(line(.05, .27), MAPS)  # the weather / time line under the name sits at y .30
    if mp not in MAPS: return {}  # the map name is the proof it is a loading screen
    mode = line(.34, .40)
    mode = "Ranked Cashout" if re.search(r"RAN.ED|TOURN", mode.upper()) else closest(mode, MODES) if mode else ""  # RapidOCR: 'RANREDTOURN KOUT'
    return {"map": mp, "mode": mode if mode in MODES else ""}

# outside the summaries (screenshots, 20 Dec, read with the real OCR): the menu's bottom-right corner shows CHANGE GAME MODE (read as
# 'CHAN6f6AMfMODf'; the big PLAY / CANCEL above it is not readable), and while queueing the mode and a timer below it; in a match the HUD
# timer sits at top centre ('28:20', read '28.20'). Each is a small crop, read in place of the 1740 px header strip while the place is known
MENUCORNER = (1150, 905, 650, 155)
HUDTIME = (890, 36, 140, 40)
PLACE_WAIT = {"menu": 4.0, "queue": 1.0}  # menu: nothing loads before a queue; queue: the loading screen can come any second

def parse_menu(words):
    """menu corner -> ('queue', mode), ('menu', '') or (None, ''): queueing shows a timer (00:01) and the mode in the bar at y ~.955"""
    norm = lambda t: re.sub(r"[^A-Z]", "", t.upper().translate(str.maketrans("6015", "GOIS")))
    ws = sorted(words, key=lambda w: (round(w["y"], 2), w["x"]))
    runs = ("".join(w["t"] for w in ws[i:i + n]) for n in (1, 2, 3) for i in range(len(ws)))  # Windows OCR glues CHANGE GAME MODE, RapidOCR splits it
    if not any(difflib.SequenceMatcher(None, norm(t), "CHANGEGAMEMODE").ratio() > .7 for t in runs): return None, ""
    bar = [w for w in words if w["y"] > .92]
    if not any(re.fullmatch(r"\d{1,2}:\d{2}", w["t"]) for w in bar): return "menu", ""
    return "queue", parse_queue(bar)

def parse_queue(words):
    """bottom bar while queueing: 'QUICK CASH' 00:01 -> the queued mode, else ''"""
    text = " ".join(w["t"] for w in sorted(words, key=lambda w: w["x"]) if not re.search(r"\d", w["t"]))
    mode = "Ranked Cashout" if "RANKED" in text.upper() else closest(text, MODES) if text else ""
    return mode if mode in MODES else ""

def parse_hud(words):
    """the match timer at top centre ('28:20'): a match is being played"""
    return any(re.fullmatch(r"\d{1,2}[:.]\d{2}", w["t"]) for w in words)

def banner(cols):
    """loading screen cue from the bar probe points: one flat colour across the top (measured 0/127/47 on 13 of 14; a logo covers x 1850, y 56).
    Not the summary bar and not black; a plain sky passes too, so parse_loading confirms"""
    ref = cols[3]  # x 1000, y 8
    return max(ref) > 60 and not bar_pixel(*ref) and sum(all(abs(a - b) <= 8 for a, b in zip(c, ref)) for c in cols) >= 12

LIMITS = {"kills": 150, "deaths": 150, "assists": 150, "revives": 100, "damage": 60000, "combat": 60000,
          "support": 40000, "objective": 40000, "xp": 30000, "fans": 30000, "rs": 99999, "rs_delta": 5000}  # beyond this it is an OCR slip, not a score

Page = collections.namedtuple("Page", "screen header name region full parse need trust")
# the pages read, in screen order. region: the fast crop; full: the wider fallback (read live only); need: the numbers of a complete read;
# trust: who wins a disagreement. The team card holds all 8 stats in one clean block and beat the scoreboard's misread (combat 7349 vs 7249)
PAGES = {"team": Page("team", "End of Match", "team performance", MYCARD, CARDS, parse_team, {"kills", "deaths", "combat"}, 3),
         "perf": Page("after", "After Match", "personal performance", TABREG["perf"], None, parse_perf, {"damage", "kills"}, 1),
         "score": Page("after", "After Match", "scoreboard", MYROW, TABREG["score"], parse_score, {"kills", "deaths", "combat"}, 2),
         "prog": Page("after", "After Match", "progression", TABREG["prog"], None, parse_prog, {"xp", "fans"}, 3)}
RANK = {**{k: p.trust for k, p in PAGES.items()}, "rank": 0}  # rank 0: FINISHING POSITION (7/8) differs from the header's 6TH PLACE (seen twice); the header decides

class Session:
    """merge what each screen gave"""
    def __init__(self): self.data, self.ts, self.src, self.notes = {}, 0, {}, []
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
    def flush(self):
        if not self.data: return None
        out = dict(self.data, ts=self.ts, note="; ".join(dict.fromkeys(self.notes))[:200])
        self.data, self.src, self.notes = {}, {}, []
        return out

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # no console flash when started from pythonw
GAME = "Discovery-*"  # THE FINALS runs as Discovery-d.exe (seen in tasklist); the install also holds Discovery-e.exe. Not the Discovery.exe launcher

def shown_at(x, y):
    """what window covers that screen point: "game" | "other" | None (cannot tell). The point, not the focus: with two monitors the game stays
    visible while another screen has the focus. The title carries invisible characters, so it is compared with those removed, and exactly:
    a browser tab about the game (this tool's own history page too) must not pass. Reads the window title only; the game process is not opened."""
    import ctypes, unicodedata
    from ctypes import wintypes
    try:
        u = ctypes.windll.user32; u.WindowFromPoint.argtypes, u.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
        u.GetAncestor.argtypes, u.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
        h = u.GetAncestor(u.WindowFromPoint(wintypes.POINT(x, y)), 2); buf = ctypes.create_unicode_buffer(256)
        if not h: return None
        u.GetWindowTextW(wintypes.HWND(h), buf, 256)
    except (OSError, AttributeError): return None
    return "game" if "".join(c for c in buf.value if unicodedata.category(c) != "Cf" and not c.isspace()).upper() == "THEFINALS" else "other"

def game_running(name=GAME):
    r = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {name}", "/NH"], capture_output=True, text=True, creationflags=NOWIN)
    return name.rstrip("*").lower() in r.stdout.lower()  # tasklist takes a trailing * as a wildcard

def prune_runs(root, keep=5):
    """picture folders (or pictures) pile up: keep the newest few"""
    for d in (sorted(os.listdir(root)) if os.path.isdir(root) else [])[:-keep]:
        p = os.path.join(root, d); shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) else os.remove(p)

APPID = "2073850"  # THE FINALS on Steam (appmanifest_2073850.acf)

def launch(args, game=GAME, start_game=True):
    """what the shortcut runs: start the watcher (it waits for the game and ends with it), then ask Steam to start the game"""
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    subprocess.Popen([exe if os.path.exists(exe) else sys.executable, SELF, "--stop-with-game", "--game", game] + args,
                     creationflags=NOWIN | subprocess.DETACHED_PROCESS, close_fds=True)
    if start_game and not game_running(game): os.startfile(f"steam://rungameid/{APPID}")

def wrap_line():
    """what to paste into Steam: THE FINALS > Properties > Launch Options. Steam puts its own game command where %command% is"""
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return f'"{exe if os.path.exists(exe) else sys.executable}" "{SELF}" --wrap %command%'

def split_command(rest):
    """Steam's command, rejoined where it was split at spaces: if %command% arrives unquoted, 'C:\\Program' 'Files' '(x86)\\...' is one path"""
    for i in range(1, len(rest) + 1):
        if os.path.isfile(" ".join(rest[:i])): return [" ".join(rest[:i])] + rest[i:]
    return rest

def wrap(rest):
    """Steam launch option '... --wrap %command%': start the watcher, then run the game exactly as Steam asked and wait for it.
    The game always starts: nothing that goes wrong with the tracker may stop it"""
    cmd, note = split_command(rest), ""
    try:
        cfg = load_config()
        if cfg.get("player"): launch(["--player", cfg["player"], "--screen", str(cfg.get("screen", -1))], start_game=False)
        else: note = "no player set: run install"
    except Exception as e: note = f"watcher not started: {type(e).__name__}: {e}"
    try:  # one line, rewritten each launch: how Steam passed its command, and whether the watcher started
        with open(os.path.join(DATA, "wrap.log"), "w", encoding="utf-8") as f: f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {rest!r} -> {cmd!r} {note}\n")
    except OSError: pass
    if cmd: raise SystemExit(subprocess.call(cmd))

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
    def region(self, name, r, scale=2):
        x, y, w, h = (round(v * self.s) for v in r); path = ""
        if self.save:
            self.n += 1; path = os.path.join(self.save, f"{self.n:03d}_{time.strftime('%H%M%S')}_{name}.png")
        words = self.last = json.loads(self.ask(f"r {x} {y} {w} {h} {scale} {path}".strip()) or "[]")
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
    def keep(self, key):
        """save the newest kept frame of a page that keeps failing (newest 20), also in lean mode: the evidence for a fix"""
        d = os.path.join(DATA, "failed"); os.makedirs(d, exist_ok=True); prune_runs(d, 19)
        self.ask(f"k {key} {os.path.join(d, time.strftime('%Y%m%d_%H%M%S_') + key + '.png')}")
    def probe(self, tabs):
        """one round trip: which tab points are bright, and is the summary bar on screen (>= 10 of its 14 points)"""
        cols = self.pixels([(round(x * self.s), round(y * self.s)) for x, y in list(tabs) + BARPTS])
        n = len(tabs); self.banner = banner(cols[n:])
        return tuple(sum(c) / 3 > 120 for c in cols[:n]), sum(bar_pixel(*c) for c in cols[n:]) >= 10
    def pixels(self, pts): return [tuple(int(v) for v in c.split(",")) for c in self.ask("c " + " ".join(f"{x} {y}" for x, y in pts)).split()]

class RapidOcr(Ocr):
    """RapidOCR in this process (rapid.py): frames stay numpy arrays in RAM and words come back as lists; no helper process, no text protocol.
    Files are written only in debug runs (every read, for calibration) and for a page that keeps failing (keep). Needs its packages, see rapid.py"""
    def start(self):
        import rapid; self.rapid = rapid; self.h = rapid.Helper(self.screen); self.frames = {}
        self.res, (self.sx, self.sy) = self.h.res, self.h.origin; self.s = self.res[0] / 1920
    def alive(self): return True  # in-process: nothing to restart
    def px(self, r): return tuple(round(v * self.s) for v in r)
    def bands(self, r): return [(round((y - r[1]) * self.s), round(h * self.s)) for y, h in BANDS.get(r, ())]  # relative to the region
    def read(self, name, img, x, y, bands=()):
        words = self.last = self.h.words(img, x, y, bands)
        if self.save:  # the whole region is kept, bands or not
            self.n += 1; p = os.path.join(self.save, f"{self.n:03d}_{time.strftime('%H%M%S')}_{name}")
            self.rapid.save(img, p + ".png"); open(p + ".json", "w", encoding="utf-8").write(json.dumps(words))
        return words
    def region(self, name, r, scale=2): x, y, w, h = self.px(r); return self.read(name, self.h.grab(x, y, w, h), x, y, self.bands(r))
    def grab(self, key, r): x, y, w, h = self.px(r); self.frames[key] = (self.h.grab(x, y, w, h), x, y, self.bands(r))  # only the newest frame is ever read
    def read_frame(self, key, scale=2, name=None):
        f = self.frames.get(key); self.settled = f is not None
        if f is None: self.last = []; return []
        return self.read(name or key, *f)
    def drop(self, key): self.frames.pop(key, None)
    def keep(self, key):
        if key not in self.frames: return
        d = os.path.join(DATA, "failed"); os.makedirs(d, exist_ok=True); prune_runs(d, 19)
        self.rapid.save(self.frames[key][0], os.path.join(d, time.strftime("%Y%m%d_%H%M%S_") + key + ".png"))
    def pixels(self, pts): return self.h.pixels(pts)

def make_ocr(kind, screen=-1, save=None):
    """auto: RapidOCR when its packages import (the plain .pyz on Python 3.15 has none), else Windows OCR"""
    if kind != "windows":
        try: return RapidOcr(screen, save)
        except ImportError:
            if kind == "rapid": raise
    return Ocr(screen, save)

TABPTS = (TEAMTAB, (497, 138)) + tuple(TABS.values())
BARPTS = [(x, y) for y in (8, 56) for x in (150, 400, 700, 1000, 1300, 1600, 1850)]  # the dark top bar of every summary and after-match screen

def bar_pixel(r, g, b):
    """that bar is one flat dark purple (measured on 6 screens: 14 of 14 points); the menu and two gameplay frames matched 0 to 2 of 14"""
    return 20 <= g <= 27 and 26 <= b <= 33 and 24 <= r <= 45

class Match(Session):
    """the summary being read now: merged numbers (Session) plus the reading progress. A new one replaces it when the screen is left,
    so nothing of one match can leak into the next"""
    def __init__(self):
        super().__init__()
        self.st, self.gone_steps, self.fail, self.retry_at = set(), set(), {}, {}  # st: pages read ("hdr", "rank" and the PAGES keys)
        self.kind = self.bar = self.bar_kind = self.rank_last = self.round = None  # bar: {tab: (x, y)} read from the tab labels of this page
        self.saved = self.ranked = self.tourney = self.final = self.wait_ui = False
        self.gap = self.hdr_try = 0
        self.acc, self.t_first, self.nsnap, self.unread, self.prev, self.t_snap = {}, {}, {}, {}, {}, {}  # per page: the capture-then-read state

class Run:
    """one watching session: screen detection (cheap pixel probes first, OCR only on a change), reads, saving, status box"""
    def __init__(self, o, player, log, ui):
        self.o, self.player, self.log, self.ui, self.m = o, player, log, ui, Match()
        self.pat, self.t_strip, self.gone_at, self.linger, self.t_bar = None, 0, None, 0, 0
        self.gate, self.wait, self.idle_n, self.t_full, self.idle, self.fg_seen = True, .25, 0, 0, False, False
        self.front, self.t_start = lambda: None, time.time()  # front: what covers the game's screen (see shown_at); main() sets it
        self.lit_now, self.down, self.restarted = set(), False, False
        self.pre, self.t_pre, self.t_load, self.sleep_until = None, 0, 0, 0  # pre: map/mode from the loading screen; reset() keeps it
        self.place, self.queued, self.t_loadfail = None, "", 0  # place: menu | queue | match | None (unknown: the header read decides)

    def reset(self):
        for k in self.m.t_first: self.o.drop(k)
        self.m = Match()

    def steps(self, cur=None):
        m = self.m
        return tuple("active" if k == cur else "done" if k in m.st else "skip" if m.fail.get(k) or k in m.gone_steps else "todo" for k in PAGES)

    def due(self, name): return time.time() >= self.m.retry_at.get(name, 0)

    def failed(self, name):
        """a read gave nothing: retry quickly three times, then every 3 s for as long as the screen is open (chat, overlay, toast)"""
        self.m.fail[name] = n = self.m.fail.get(name, 0) + 1
        self.m.retry_at[name] = time.time() + (0 if n < 3 else 3 if n < 10 else 10)
        return n

    # ---- stage 1: look (pixels only) ----
    def step(self):
        """one loop (~0.3 s): -> a match to save, or None"""
        if time.time() < self.sleep_until:  # a match is being played: no screen checks at all
            self.wait = min(5.0, self.sleep_until - time.time()); return None
        if self.covered(): # another window is there: its text is not ours to read. Only frames already captured from the game are read
            self.wait = 1.0
            for k in PAGES:
                if self.m.unread.get(k) and self.scan(k, False, time.time()): return self.done_check()
            if not self.m.data or self.m.saved: return None
            self.gone_at = self.gone_at or time.time()  # an open match still closes, so the history page shows it when you switch to it
            return self.finish(timeout=True) if time.time() - self.gone_at > self.gone_limit() else None
        keys = list(self.m.bar or ())  # this page's tab points ride along in the same grab: no extra round trip per tab
        flags, bar = self.o.probe(list(TABPTS) + [self.m.bar[k] for k in keys])
        probes, self.lit_now = flags[:len(TABPTS)], {k for k, f in zip(keys, flags[len(TABPTS):]) if f}
        lit, now = any(probes), time.time()
        if self.o.banner and not bar and now - self.t_load > 3:  # one OCR at most every 3 s, for a sky that looks like a banner
            self.t_load = now; got = parse_loading(self.o.region("loading", LOADREG, 2))
            if got: return self.loading(got, now)
            if self.o.last and now - self.t_loadfail > 60:  # a banner with text but no map: keep the evidence (20 Dec: ~7 loading screens went unlogged)
                self.t_loadfail = now; self.log("loading banner, map unread", {"words": " ".join(w["t"] for w in self.o.last)[:120]})
                self.o.grab("loadfail", LOADREG); self.o.keep("loadfail"); self.o.drop("loadfail")
        if self.gate and self.is_idle(bar, now): return None
        # stage 2: which screen (header OCR, only on a change)
        if (probes, bar) != self.pat or ((not lit or self.m.kind is None) and now - self.t_strip > 2) or (self.m.kind == "after" and "hdr" not in self.m.st and now - self.t_strip > 1.5):
            stop, out = self.header(probes, bar, lit, now)
            if stop: return out
        # stage 3: read the pages (capture first, read afterwards)
        m = self.m
        if m.kind == "after" and "team" not in m.st: m.gone_steps.add("team")  # the team page is over once this one shows
        shown = self.shown_tab(probes)
        for k in PAGES:
            if self.scan(k, k == shown, now): return self.done_check()
        if m.kind is None: return None
        if self.gone_at: m.gap = now - self.gone_at  # how long the screen was away (loading screen, next match)
        self.gone_at, m.wait_ui = None, False
        if m.saved: return None
        self.read_tabs(now)
        if m.kind == "team": self.team_page(probes); return None
        return self.done_check() if m.bar_kind == "after" else None  # tab names not read yet: wait

    def covered(self):
        """another window over the game's screen. Before the game was ever seen (it is still starting) this holds for 10 minutes only:
        shortcut: if the game's title ever changes, reading resumes by itself instead of recording nothing"""
        w = self.front()
        if w == "game" and not self.fg_seen: self.fg_seen = True; self.log("game window seen: other windows are not read")
        return w == "other" and (self.fg_seen or time.time() - self.t_start < 600)

    def is_idle(self, bar, now):
        """no match screen and nothing pending (gameplay, loading, queue, menu): look again later, with growing gaps (0.5 s to 2 s). A full header read every 10 s stays as a safety net in case the bar ever changes colour."""
        m = self.m
        between = self.open_tournament() and m.kind is None and not any(m.unread.values())  # between ranked rounds: ~10 min of play, nothing to read
        if bar or not between and (any(m.unread.values()) or m.kind is not None or m.saved or m.data or m.st or m.tourney):
            if self.idle: self.idle = False; self.log("watching closely")
            self.idle_n, self.wait = 0, (.12 if bar and not m.saved else .25)  # summary open: the player may skip a page within a second
            return False
        if now - self.t_full > (5 if self.place in PLACE_WAIT else 10):  # the safety-net read; a known place is confirmed by its small crop instead
            self.t_full = now
            if not (self.place and self.look_place()): return False
        if not between: self.gone_at = None  # a safety-net read with nothing pending must not leave a 'screen gone' timer running; a tournament keeps its 1500 s one
        if not self.idle: self.idle = True; self.log("no match screen: checking lightly")
        self.idle_n = min(self.idle_n + 1, 8); self.wait = PLACE_WAIT.get(self.place, min(2.0, .5 * 1.5 ** self.idle_n))  # capped: an hour idle overflowed the power and stopped the watcher
        return True

    def look_place(self):
        """the small read for a known place -> True when it still holds; False: unknown, so the header read decides"""
        if self.place == "match": return parse_hud(self.o.region("hud", HUDTIME, 2))  # dead or spectating hides it: the header read then
        p, mode = parse_menu(self.o.region("menu", MENUCORNER, 2))
        if p == "queue" and self.place != "queue": self.queued = mode
        self.set_place(p); return p is not None

    def set_place(self, p):
        if p != self.place: self.log(f"place: {p or 'unknown'}", {"mode": self.queued} if p == "queue" and self.queued else None)
        self.place = p

    # ---- stage 2: the header strip decides the screen ----
    def header(self, probes, bar, lit, now):
        """-> (stop, result): stop ends this loop with result (a match or None)"""
        m = self.m
        self.pat, self.t_strip = (probes, bar), now  # the summary bar appearing is a change too: read the header at once, not up to 2 s later
        words = self.o.region("strip", STRIP, 2); kind, d = parse_strip(words)
        if kind != m.kind: self.log(f"screen: {kind or 'none'}", {k: v for k, v in d.items() if k in ("result", "mode", "map")})
        m.kind = kind
        if kind: self.set_place(None)  # a summary: the match is over
        if kind == "after":
            if not m.saved and "hdr" not in m.st:  # after saving, the same screen must not start a second match
                if not (d.get("map") and d.get("mode")) and m.hdr_try < 3:  # real: "RANKED CASHOUT /" with SEOUL lost on every full-strip read
                    m.hdr_try += 1; d.update(self.header_retry(words, d))
                known = lambda k: m.data.get(k) in (MODES if k == "mode" else MAPS)
                m.add({k: v for k, v in d.items() if not (k in ("mode", "map") and known(k))})  # a known name is not overwritten by a later garbled read
            if "hdr" not in m.st and m.data.get("map") and m.data.get("mode"): m.st.add("hdr")
        elif kind == "team":
            rnd = parse_round(words)
            if rnd: m.round, m.tourney = rnd, True
            if d.get("place") or d.get("result"): m.final = True  # "6TH PLACE IN THE TOURNAMENT" / WINNERS: the last summary
            if "hdr" in m.st or m.saved or ("team" in m.st and m.gap > 20 and not m.tourney):  # a new podium while the old summary is open: that match is over
                out = None if m.saved else m.flush()
                self.reset(); self.m.kind = "team"; self.m.add(d)
                if out: return True, out
            else: m.add(d)
        elif is_menu(words):  # main menu: the match is over, whatever is still open is saved now
            self.set_place("menu"); return True, self.finish()
        elif not lit:
            if not self.gone_at and self.open_tournament(): self.ui(None)  # between rounds: nothing to show
            elif "team" in m.st and "hdr" not in m.st and not m.wait_ui and not m.saved:  # the loading screen before the after-match report
                m.wait_ui = True; self.say("perf", "Loading · waiting for the after-match report", "info", "This can take a minute or more")
            self.gone_at = self.gone_at or now
            if now - self.gone_at > self.gone_limit(): return True, self.finish(timeout=True)
        return False, None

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

    def gone_limit(self):
        """how long 'no summary screen' may last before the match is closed: the team page and the after-match page are one summary,
        with a loading gap between them (Quick Cash took longer than 6 s), so wait long until the after-match page has been seen"""
        m = self.m
        if self.open_tournament(): return 1500  # rounds are played between the summaries, the tournament is one match
        if "hdr" in m.st or "team" in m.gone_steps: return 15  # inside the after-match pages: skipping between tabs and loading can blank the strip for a while
        return 300 if m.st & {"team", "rank"} or m.final else 45  # team page read: a loading screen of variable length (minutes) comes before the after-match report

    def open_tournament(self):
        """a multi-round tournament (header 'ROUND 2/3') whose final summary has not been seen: later round summaries belong to the same match"""
        m = self.m
        return m.tourney and not m.saved and not m.final and "hdr" not in m.st and "rs_delta" not in m.data

    # ---- stage 3: the pages ----
    def shown_tab(self, probes):
        """the page tab being shown now, from the tab labels once read, else from the usual tab positions"""
        m = self.m
        if m.kind == "team": return "team" if (("team" in self.lit_now) if (m.bar_kind == "team" and "team" in m.bar) else (probes[0] and probes[1])) else None
        if m.kind != "after": return None
        if m.bar_kind == "after": return next((k for k in ("perf", "score", "prog") if k in self.lit_now), None)
        return next((k for k, f in zip(("perf", "summary", "score", "prog"), probes[2:6]) if f and k != "summary"), None)

    def read_tabs(self, now):
        """tab names -> positions, once per page; again every 0.3 s while a tab we read is missing (a label OCR dropped, seen in real runs)"""
        m = self.m
        missing = lambda: m.bar_kind != m.kind or any(k not in m.bar for k, p in PAGES.items() if p.screen == m.kind)
        if not missing() or (self.t_bar and now - self.t_bar <= .3): return
        pts = {}
        for w in sorted(self.o.region("tabbar", TABBAR, 2), key=lambda w: w["x"]):
            key = next((k for p, k in TABKEY if w["t"].upper().startswith(p)), None)
            if key and key not in pts: pts[key] = (w["x"] * 1920, 138)  # probed just below the label
        if m.bar_kind == m.kind: pts = {**pts, **m.bar}  # same page: keep the labels found before
        if pts and pts != m.bar:
            m.bar, m.bar_kind = pts, m.kind; self.log("tabs", {k: round(v[0]) for k, v in pts.items()})
            if {"team", "result"} & set(pts): m.final = True  # round summaries have only Standout + Round Results
            if "result" in pts and not m.ranked: m.ranked = True; self.log("ranked match")  # a Tournament Result tab only exists in ranked
        self.t_bar = now if missing() else 0

    def team_page(self, probes):
        m = self.m
        if m.tourney and not m.final and m.bar_kind == "team" and "round" in m.bar and not ({"team", "result"} & set(m.bar)):
            r_, n_ = m.round or (0, 0)  # a round summary (Standout + Round Results only): the match goes on, nothing to read here
            self.ui(f"Round {r_} of {n_} done", "Tournament continues", "Tracking the whole tournament as one match", "info", (), 6); return
        if m.ranked and m.bar_kind == "team" and "result" in self.lit_now: self.rank_read()
        if "team" not in m.st and self.shown_tab(probes) != "team": self.say("team", "Podium · waiting for the team performance tab", sub="")

    def rank_read(self):
        """ranked Tournament Result tab: the Rank Score block counts up, so a value counts once two reads 1.5 s apart agree"""
        m = self.m
        if "rank" in m.st or not self.due("rank"): return
        if m.rank_last is None: self.say("team", "Reading Rank Score update…", sub="Ranked · Tournament Result")
        got = parse_rank(self.o.region("rank", RANKBOX, 2))
        sure = "rs_delta" in got and got["rs_delta"] == m.rank_last
        m.rank_last = got.get("rs_delta")
        if "rs_delta" in got:
            old = m.data.get("rs_delta")  # the block counts from 0 to the final change: a smaller one is a frame of the count (seen: -242 / 20,683, then 0 / 20,924)
            if old is None or abs(got["rs_delta"]) >= abs(old): m.add(dict(got, mode="Ranked Cashout"), "rank")
            self.log("rank", got); d = m.data
            self.say("team", f"Rank Score {d['rs_delta']:+d}" + (f" · now {d['rs']:,}" if d.get("rs") else ""), "ok" if d["rs_delta"] >= 0 else "err", sub="Next: team performance")
        if sure: m.st.add("rank")
        else: m.retry_at["rank"] = time.time() + 1.5

    def scan(self, tab, lit, now):
        """capture first, read afterwards: while the tab is open a frame of its region is kept every 0.3 s (~10 ms); the slow OCR then reads the newest
        kept frame, also after the page was skipped. A page counts as read when its required numbers are all present (complete) and either two reads
        agree, the frame is >= 0.6 s after the tab lit (fade-in over), or the tab was left. Returns True when it spent time on an OCR read."""
        m, p, o = self.m, PAGES[tab], self.o
        if tab in m.st or m.saved: return False  # after the save nothing may start a second match
        if lit and now - m.t_snap.get(tab, 0) >= .3 and m.nsnap.get(tab, 0) < 60:
            o.grab(tab, p.region); m.t_snap[tab] = now; m.nsnap[tab] = m.nsnap.get(tab, 0) + 1; m.unread[tab] = True
            if tab not in m.t_first: m.t_first[tab] = now; self.say(tab, f"Scanning {p.name}…")
        if m.unread.get(tab) and self.due(tab):
            t0 = time.time(); words = o.read_frame(tab, 2); m.unread[tab] = False
            got = p.parse(words, self.player) if o.settled else {}
            if not got and p.full and lit: got = p.parse(o.region(tab + "_full", p.full, 2), self.player) or {}  # the wider region, live: only while the page is still open
            self.log(f"{tab} {int((time.time() - t0) * 1000)} ms", got)
            acc = m.acc.setdefault(tab, {}); acc.update(got)
            vals = tuple(acc.get(k) for k in sorted(p.need))
            complete = None not in vals
            if complete and (vals == m.prev.get(tab) or m.t_snap[tab] - m.t_first[tab] >= .6 or not lit): return self.finish_scan(tab, False) or True
            m.prev[tab] = vals if complete else None
            if got: m.fail.pop(tab, None)
            elif self.failed(tab) == 3 and not o.save: o.keep(tab)  # keeps failing: keep that picture so the cause can be seen later
            return True
        if not lit and tab in m.t_first and not m.unread.get(tab) and m.acc.get(tab):
            return self.finish_scan(tab, True) or True  # left the page and every kept frame is read: take what there is
        return False

    def finish_scan(self, tab, partial):
        m = self.m; acc = m.acc.pop(tab, {}); m.add(acc, tab); m.st.add(tab); m.fail.pop(tab, None); self.o.drop(tab)
        m.t_first.pop(tab, None); m.unread.pop(tab, None)
        if partial and not PAGES[tab].need <= set(acc): self.log(f"{tab} left before complete", acc)
        if tab == "team": self.say("team", f"Scanned · {acc.get('kills', 0)} elims · {acc.get('assists', 0)} assists · {acc.get('deaths', 0)} deaths", "ok")
        else: self.say(tab, "Scanned · " + " · ".join(f"{v:,} {k}" for k, v in list(acc.items())[:3]), "ok" if not partial else "warn")

    # ---- stage 4: close the match ----
    def done_check(self):  # everything read: save now, the user need not wait for the menu
        m = self.m
        ready = set(PAGES) - m.gone_steps <= m.st and ("hdr" in m.st or m.hdr_try >= 3)
        return self.finish() if ready and m.kind == "after" else None

    def loading(self, got, now):
        """a match is loading: the summary still open (if any) is over, its map and mode are kept as a fallback, and checking sleeps"""
        if not got.get("mode") and self.queued: got = dict(got, mode=self.queued)  # the mode line was lost: the queue said it
        self.queued = ""
        nap = NAP["ranked" if self.open_tournament() or got.get("mode") == "Ranked Cashout" else "loading"]
        self.log("loading screen", dict(got, sleep=nap if self.gate else 0)); self.set_place("match")
        out = None
        if not self.open_tournament(): out = self.finish(); self.reset()  # a tournament's later rounds belong to the same match
        self.pre, self.t_pre = got, now
        if self.gate: self.sleep_until = now + nap; self.ui(None)
        return out

    def finish(self, timeout=False):
        m = self.m
        for k in PAGES:  # pictures kept but not read yet (page skipped): read them before the match is closed
            for _ in range(3):
                if m.unread.get(k) and k not in m.st and not m.saved: self.scan(k, False, time.time())
        out = m.flush()
        if out and self.pre and self.t_pre <= out["ts"] < self.t_pre + 3600:  # shortcut: an hour bounds a stale loading screen (a missed summary); a tournament fits
            out.update({k: v for k, v in self.pre.items() if v and not out.get(k)}); self.pre = None  # the after-match header decides, the loading screen fills gaps
        if out: m.saved = True; return out
        if timeout: self.gone_at = None
        if m.saved: self.ui("", "", "", "hide", (), 3); self.linger = time.time() + 4  # left the summary: the saved message goes in 3 s
        elif time.time() > self.linger: self.ui(None)  # left with nothing to save: the box must not linger
        self.reset()  # screen left: ready for the next match
        return None

    # ---- status box ----
    def say(self, cur, line, kind="info", sub=None):
        m, keys = self.m, list(PAGES)
        rest = [p.name for k, p in PAGES.items() if k not in m.st and k != cur and k not in m.gone_steps]
        sub = sub if sub is not None else (f"Next: {rest[0]}" if rest else "Next: leave the summary to save")
        if m.ranked:  # ranked phase: say so, and keep the rank score change in view
            sub = " · ".join(x for x in (f"RS {m.rank_last:+d}" if m.rank_last is not None else "", sub) if x)
        self.ui(f"{'Ranked · ' if m.ranked else ''}{PAGES[cur].header} ({keys.index(cur) + 1} of {len(keys)})", line, sub, kind, self.steps(cur))

    def dot_state(self):
        """the corner dot: dead = OCR helper down, warn = a page keeps failing, watch = a summary is up or a match is open, idle = light checking"""
        if self.down: return "dead"
        if any(n >= 3 for n in self.m.fail.values()): return "warn"
        return "watch" if self.m.kind is not None or self.m.data else "idle"

    def on_error(self, e):
        """a capture failed; if the OCR helper died, start it again once (the dot is red while it is down)"""
        if self.o.alive(): self.log("capture failed: " + type(e).__name__); return
        if not self.down: self.log(f"OCR helper stopped ({type(e).__name__})" + ("; not restarting it again" if self.restarted else "; restarting it"))
        self.down = True; self.wait = 5
        if self.restarted: return
        self.restarted = True
        try: self.o.start(); self.down = False; self.log("OCR helper restarted")
        except (OSError, ValueError) as e2: self.log("OCR helper restart failed: " + type(e2).__name__)

    def leftover(self):
        """the watcher is stopping (game closed, Ctrl+C): the match still open, if any, so what was read is saved"""
        return None if self.m.saved else self.m.flush()

    def after_save(self, m, ok):
        r = m.get("result", "")
        parts = (f"RS {m['rs_delta']:+d}" if m.get("rs_delta") is not None else "",) + tuple(f"{m[k]:,} {n}" for k, n in (("kills", "elims"), ("assists", "assists"), ("deaths", "deaths"), ("damage", "dmg")) if m.get(k) is not None)
        note = m.get("note")
        self.ui(f"Match saved · {r.upper()}" if ok else "Not saved", " · ".join(x for x in (m.get("mode"), m.get("map")) if x) or ("no result read" if not ok else ""),
                f"Screens disagreed: {note}" if note else " · ".join(x for x in parts if x), ("ok" if r == "win" else "err") if ok else "warn", self.steps(), 15)

def main():
    if "--wrap" in sys.argv: return wrap(sys.argv[sys.argv.index("--wrap") + 1:])  # before anything that could fail: the game must start
    cfg = load_config()
    ap = argparse.ArgumentParser(prog="FinalsTracker"); ap.add_argument("--player", default=cfg.get("player", "")); ap.add_argument("--res", default=cfg.get("res", "1920x1080"))
    ap.add_argument("--screen", type=int, default=cfg.get("screen", -1), help="monitor index, see --list"); ap.add_argument("--list", action="store_true")
    ap.add_argument("--ocr", choices=("auto", "rapid", "windows"), default=cfg.get("ocr", "auto"), help="text recognition: RapidOCR if installed (auto), or Windows' built-in")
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
    o = make_ocr(a.ocr, a.screen, None if lean else run)
    log(f"watching screen {a.screen} {o.res} with {'RapidOCR' if isinstance(o, RapidOcr) else 'Windows OCR'}, captures in {run}; Ctrl+C to stop")
    if o.res != tuple(int(v) for v in a.res.split("x")): log(f"WARNING: screen is {o.res}, expected {a.res}: wrong --screen?")
    box = None
    if not a.no_box:
        import box as boxmod; box = boxmod.Box(o.sx, o.sy, *o.res, dot=not a.no_dot)
    def ui(header, line="", sub="", kind="info", steps=(), hide_after=0):
        if box: box.post(header, line, sub, kind, steps, hide_after)
    r = Run(o, a.player, log, ui); r.gate = not a.poll_always; r.front = lambda: shown_at(o.sx + o.res[0] // 2, o.sy + o.res[1] // 2); stop = threading.Event()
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
        m = r.leftover()
        if m: record(m)
        if box and a.stop_with_game: time.sleep(3); box.close()  # let the last message be seen, then end the app
    t = threading.Thread(target=work); t.start()
    try:
        if box: box.run()
        else:
            while t.is_alive(): t.join(.5)
    except KeyboardInterrupt: pass
    stop.set(); t.join()

if __name__ == "__main__": main()
