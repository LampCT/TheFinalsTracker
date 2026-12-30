import json, os, tempfile, time
import tracker

def test_all():
    """the store: result and numbers are checked at the boundary, and an unread number stays empty instead of becoming 0"""
    c = tracker.connect(os.path.join(tempfile.mkdtemp(), "t.db"))
    tracker.add_match(c, dict(result="win", kills=10, deaths=2, damage=5000)); tracker.add_match(c, dict(result="loss", kills=2, deaths=4, assists=3))
    for bad, err in ((dict(result="draw"), ValueError), (dict(result="win", kills=1e999), OverflowError), (dict(result="win", kills="x"), ValueError)):
        try: tracker.add_match(c, bad); assert False, bad
        except err: pass
    assert c.execute("select damage, xp, assists from matches order by id").fetchall() == [(5000, None, None), (None, None, 3)]

def test_podium():
    """ranked cashout top 3 is a win: on save, and on export for rows saved before the rule"""
    d = tempfile.mkdtemp(); c = tracker.connect(os.path.join(d, "t.db"))
    m = dict(result="loss", mode="Ranked Cashout", place=2); tracker.add_match(c, m); assert m["result"] == "win"
    tracker.add_match(c, dict(result="loss", mode="Ranked Cashout", place=4)); tracker.add_match(c, dict(result="other", mode="Quick Cash", place=2))
    c.execute("update matches set result='loss' where id=1"); tracker.export_js(c, d)
    js = open(os.path.join(d, "data.js"), encoding="utf-8").read(); assert [r["result"] for r in json.loads(js[js.index("=") + 1:-1])["matches"]] == ["win", "loss", "other"]

def test_rapid():
    """RapidOCR's word splits pass the parsers; with its packages and the local screenshots, every curated screen parses (else skipped)"""
    import watch
    W = lambda t, x, y: {"t": t, "x": x, "y": y}
    assert watch.parse_menu([W("CHANGE", .66, .87), W("GAME", .7, .87), W("MODE", .73, .87)]) == ("menu", "")
    assert watch.parse_loading([W("BERNAL", .1, .18), W("RANREDTOURN", .1, .37), W("KOUT", .2, .37)])["mode"] == "Ranked Cashout"
    d = "rapidocr_handoff/screens"
    try: import rapid
    except ImportError: print("test_rapid: RapidOCR not installed, screens skipped"); return
    if not os.path.isdir(d): return
    P = "LAMP_POST"; me = {"kills": 19, "deaths": 13, "combat": 9420}; h = rapid.Helper(image=os.path.join(d, "01_menu_idle.png"))  # one engine, screens swapped in
    for f, r, parse, want in (("01_menu_idle", watch.MENUCORNER, watch.parse_menu, ("queue", "Quick Cash")), ("02_menu_queue", watch.MENUCORNER, watch.parse_menu, ("menu", "")),
            ("03_loading_ranked", watch.LOADREG, watch.parse_loading, {"map": "Bernal", "mode": "Ranked Cashout"}),
            ("04_loading_pointbreak", watch.LOADREG, watch.parse_loading, {"map": "Bernal", "mode": "Point Break"}),
            ("06_hud_match", watch.HUDTIME, watch.parse_hud, True), ("08_team_performance", watch.STRIP, watch.parse_strip, ("team", {"result": "loss"})),
            ("08_team_performance", watch.MYCARD, lambda w: {k: v for k, v in watch.parse_team(w, P).items() if k in me}, me),
            ("09_tournament_result_ko", watch.RANKBOX, watch.parse_rank, {"place": 7, "rs_delta": -544, "rs": 19624}),
            ("10_tournament_result_qualified", watch.STRIP, watch.parse_round, (2, 3)),
            ("12_after_personal_perf", watch.TABREG["perf"], watch.parse_perf, {"damage": 4057, "assists": 0, "support": 0, "kills": 19, "deaths": 13}),
            ("13_after_scoreboard", watch.MYROW, lambda w: {k: v for k, v in watch.parse_score(w, P).items() if k in me}, me),
            ("14_after_progression", watch.TABREG["prog"], watch.parse_prog, {"xp": 875, "fans": 365})):
        h.img = rapid.cv2.imread(os.path.join(d, f + ".png")); got = parse(h.words(h.grab(*r), *r[:2], [(y - r[1], hh) for y, hh in watch.BANDS.get(r, ())]))  # banded like the watcher
        assert got == want, (f, got)

if __name__ == "__main__": test_all(); test_podium(); print("ok")

def test_watch():
    import json, watch
    f = lambda n: json.load(open(f"fixtures/{n}.json", encoding="utf-8"))
    P = "LAMP_POST"
    assert watch.parse_strip([w for w in f("perf") if w["y"] < .06 and w["x"] < .6])[:1] == ("after",)
    k, d = watch.parse_strip([w for w in f("perf") if w["y"] < .06]); assert (k, d) == ("after", {"result": "loss", "place": None, "mode": "Team Deathmatch", "map": "SYS$HORIZON"}), (k, d)
    assert watch.parse_strip([w for w in f("ped") if w["y"] < .06])[0] == "team"
    assert watch.parse_strip([{"t": "HOME", "x": .08, "y": .03}])[0] is None
    k, d = watch.parse_strip(json.load(open("fixtures/win_strip.json")))
    assert (k, d) == ("after", {"result": "win", "place": None, "mode": "Team Deathmatch", "map": "Bernal"})
    assert watch.parse_strip([w for w in f("prog") if w["y"] < .06])[1]["map"] == "SYS$HORIZON"
    assert watch.parse_strip([w for w in f("ped") if w["y"] < .06]) == ("team", {"result": "loss"}), (k, d)
    
    p = watch.parse_perf(f("perf")); assert (p["kills"], p["damage"]) == (19, 4057) and "assists" not in p, p
    import shutil
    q = watch.parse_perf(json.load(open("fixtures/perf2.json"))); assert q == {"damage": 3100, "assists": 5, "support": 30}, q
    sc = watch.parse_score(f("score"), P); assert (sc["kills"], sc["deaths"], sc["combat"]) == (19, 13, 9420), sc
    assert watch.parse_prog(f("prog")) == {"xp": 875, "fans": 365}
    t = watch.parse_team(f("ped"), P)
    assert t == dict(combat=9420, objective=0, support=0, kills=19, assists=0, deaths=13, revives=0), t
    assert watch.num("1O5") == 105 and watch.num("S") is None and watch.num("4,057") == 4057
    s = watch.Session(); s.add({"kills": 9999, "damage": 100}); assert "kills" not in s.data and s.data["damage"] == 100; s.data.clear()
    s = watch.Session(); s.add({"result": "loss"}); s.add(t, "team"); s.add(sc, "score"); assert s.flush()["deaths"] == 13

def test_sources():
    import watch
    s = watch.Session()
    s.add(dict(kills=20, combat=12918, assists=8), "team"); s.add(dict(kills=19, combat=12557, deaths=10), "score"); s.add(dict(damage=2912), "perf")
    m = s.flush()
    assert (m["kills"], m["combat"], m["assists"], m["deaths"], m["damage"]) == (20, 12918, 8, 10, 2912), m
    assert "score kills 19 vs 20" in m["note"] and "score combat 12557 vs 12918" in m["note"], m["note"]
    assert s.flush() is None

def test_real_match():
    import json, watch
    f = lambda n: json.load(open(f"fixtures/{n}.json", encoding="utf-8"))
    s = watch.Session()
    s.add(watch.parse_team(f("team2"), "LAMP_POST"), "team"); s.add(watch.parse_score(f("score2"), "LAMP_POST"), "score"); s.add(watch.parse_perf(f("perf3")), "perf")
    m = s.flush(); assert (m["kills"], m["assists"], m["support"], m["deaths"], m["damage"], m["combat"]) == (20, 8, 49, 10, 2912, 12918), m

LABELS = {"standout": .11, "team": .21, "perf": .084, "summary": .1928, "score": .2897, "prog": .3614}

class FakeScreen:
    """what the helper would see: screen = team|after|None, tab = the lit tab key; reads come from saved fixtures"""
    import json as _j
    settled = True; last = []; s = 1; banner = False; save = None
    def keep(self, key): self.kept = key
    def __init__(self): self.screen = None; self.tab = None; self.reads = {}
    def fx(self, n): return self._j.load(open(f"fixtures/{n}.json", encoding="utf-8"))
    def lit(self, pt):
        import watch
        if self.screen is None or self.tab is None: return False
        if pt[1] == 138 and self.tab in LABELS and abs(pt[0] - LABELS[self.tab] * 1920) < 2: return True
        return (self.screen == "team" and pt in (watch.TEAMTAB, (497, 138)) and self.tab == "team") or (self.screen == "after" and pt == watch.TABS.get(self.tab))
    def probe(self, tabs): return tuple(self.lit(p) for p in tabs), self.screen is not None
    frames = {}
    def grab(self, key, r): self.frames = dict(self.frames); self.frames[key] = self.region(key, r)  # the picture is taken now, read later
    def read_frame(self, key, scale=2, name=None): self.last, self.settled = self.frames.get(key, []), True; return self.last
    def drop(self, key): self.frames = {k: v for k, v in self.frames.items() if k != key}
    def region(self, name, r, scale=2, settle=False):
        import watch
        if r == watch.STRIP:
            w = self.fx("win_strip") if self.screen == "after" else [w for w in self.fx("ped") if w["y"] < .06] if self.screen == "team" else [{"t": n, "x": .08 + i * .1, "y": .03} for i, n in enumerate(("HOME", "CONTESTANTS", "SPONSOR", "ACADEMY"))]
        elif r == watch.TABBAR:
            keys = ("perf", "summary", "score", "prog") if self.screen == "after" else ("standout", "team") if self.screen == "team" else ()
            names = {"perf": "PERSONAL", "summary": "MATCH", "score": "SCOREBOARD", "prog": "PROGRESSION", "standout": "STANDOUT", "team": "TEAM"}
            w = [{"t": names[k], "x": LABELS[k], "y": .11} for k in keys]
        else: w = self.reads.get(r) if r in self.reads else {watch.MYCARD: self.fx("team2"), watch.TABREG["perf"]: self.fx("perf3"), watch.MYROW: self.fx("score2"), watch.TABREG["prog"]: self.fx("prog")}.get(r, [])
        self.last = w; return w

def test_run():
    """replay the state machine over saved reads: podium -> team cards -> 3 tabs -> saved once, then the menu"""
    import watch
    o, msgs, out = FakeScreen(), [], []
    r = watch.Run(o, "LAMP_POST", lambda *a: None, lambda *a: msgs.append(a))
    def go(screen, tab, n=3):
        o.screen, o.tab = screen, tab
        for _ in range(n):
            m = r.step()
            if m: out.append(m)
    go("team", "standout"); assert "waiting" in msgs[-1][1]
    go("team", "team"); go("after", "perf"); go("after", "score"); assert not out
    go("after", "prog"); assert not out  # one complete read right after the tab lit: wait for a second that agrees (or 0.6 s of drawing)
    import time as _t; _t.sleep(.7); go("after", "prog")
    assert len(out) == 1, out
    m = out[0]; assert (m["result"], m["map"], m["kills"], m["assists"], m["deaths"], m["damage"], m["xp"]) == ("win", "Bernal", 20, 8, 10, 2912, 875), m
    n = len(msgs); go("after", "prog", 3); go(None, None, 4); assert len(out) == 1  # same screen again, then the menu: nothing more
    assert any(m[3] == "hide" and m[5] == 3 for m in msgs[n:]), msgs[n:]  # leaving after the save shortens the saved message to 3 s

def test_unattended_helpers():
    import os, tempfile, watch
    d = tempfile.mkdtemp()
    for n in ("20260101_000001", "20260101_000002", "20260101_000003"): os.mkdir(os.path.join(d, n))
    watch.prune_runs(d, 2); assert sorted(os.listdir(d)) == ["20260101_000002", "20260101_000003"]
    assert watch.game_running("NoSuchGame-xyz.exe") is False

def test_build_and_install():
    """build the .pyz, drop it in a folder and install: the folder fills up, nothing is written anywhere else"""
    import os, shutil, subprocess, sys, tempfile, json
    subprocess.run([sys.executable, "build.py"], check=True, capture_output=True)
    d = os.path.join(tempfile.mkdtemp(), "Bob's $Tracker"); os.mkdir(d); pyz = os.path.join(d, "FinalsTracker.pyz")  # a quote or $ in the folder must not break the shortcut
    shutil.copy("dist/FinalsTracker.pyz", pyz)
    env = {k: v for k, v in os.environ.items() if k != "FINALS_DATA"}
    run = lambda *a: subprocess.run([sys.executable, pyz, *a], env=env, capture_output=True, text=True)
    r = run("install", "--player", "LAMP_POST", "--screen", "0"); assert r.returncode == 0, r.stderr
    assert sorted(os.listdir(d)) == ["FinalsTracker.pyz", "Match history.lnk", "THE FINALS + Tracker.lnk", "config.json", "matches.db", "ocr.ps1", "web"], os.listdir(d)
    assert sorted(os.listdir(os.path.join(d, "web"))) == ["app.js", "data.js", "index.html", "style.css"]
    assert json.load(open(os.path.join(d, "config.json")))["player"] == "LAMP_POST"
    open(os.path.join(d, "mine.txt"), "w").write("not ours")
    run("uninstall"); assert "THE FINALS + Tracker.lnk" not in os.listdir(d) and "Match history.lnk" not in os.listdir(d) and "config.json" in os.listdir(d)  # kept without --purge
    os.mkdir(os.path.join(d, "ranked_samples")); run("uninstall", "--purge"); assert sorted(os.listdir(d)) == ["FinalsTracker.pyz", "mine.txt"], os.listdir(d)  # only our own files go

def test_export_js():
    import json, os, tempfile, tracker
    d = tempfile.mkdtemp(); c = tracker.connect(os.path.join(d, "e.db"))
    tracker.add_match(c, dict(result="win", mode="Cashout", map="Monaco", kills=9, deaths=3)); tracker.export_js(c, d)
    js = open(os.path.join(d, "data.js"), encoding="utf-8").read()
    assert js.startswith("window.FINALS=") and js.endswith(";")
    data = json.loads(js[len("window.FINALS="):-1]); m = data["matches"][0]
    assert (len(data["matches"]), m["result"], m["kills"], m["xp"]) == (1, "win", 9, None) and data["generated"] > 0, data

def test_ranked_and_gap():
    import json, os, tempfile, watch, tracker
    W = lambda t, x, y: {"t": t, "x": x, "y": y}
    # two real Tournament Result screens (OCR words of stream frames): loss -23, gain +85
    f = lambda n: json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", n)))
    g = watch.parse_rank(f("rank1.json")); assert (g["rs_delta"], g["place"]) == (-23, 3), g
    g = watch.parse_rank(f("rank2.json")); assert (g["rs_delta"], g["rs"]) == (85, 53550), g
    g = watch.parse_rank(f("rank3.json")); assert (g["rs_delta"], g["rs"]) == (-544, 19624), g  # 1080p capture, em dash minus, no signed total
    first = [W("FINISHING", .21, .88), W("1/8", .4, .88), W("+1,050", .5, .88), W("BONUS", .27, .96), W("+53", .5, .96)]
    g = watch.parse_rank(first + [W("+1,103B", .63, .92), W("*20,524B", .73, .92)]); assert (g["rs_delta"], g["rs"], g["place"]) == (1103, 20524, 1), g  # 1st place: thousands comma
    g = watch.parse_rank(first); assert g["rs_delta"] == 1103, g  # no signed total: the row sum keeps the comma row
    assert watch.parse_strip([W("SUMMARY", .09, .03), W("6THPUC/NWfTOURNAMfNT", .46, .03)]) == ("team", {"place": 6})
    assert watch.parse_rank([W("DAMAGE", .3, .3), W("3,100", .4, .3)]) == {}
    assert watch.parse_strip([W("SUMMARY", .09, .04), W("3RD", .35, .04), W("PLACEINTHETOURNAMENT", .45, .04)]) == ("team", {"place": 3})
    s = watch.Session(); s.add(dict(rs_delta=-23, mode="Ranked Cashout"), "rank"); s.add(dict(mode="Cashout", map="Monaco")); assert s.flush()["mode"] == "Ranked Cashout"
    # the status box names the ranked phase and keeps the RS change in view
    seen = []; r = watch.Run(FakeScreen(), "LAMP_POST", lambda *a: None, lambda *a: seen.append(a))
    r.m.ranked, r.m.rank_last = True, -544; r.say("team", "Scanning team performance…")
    assert seen[-1][0].startswith("Ranked · End of Match") and "RS -544" in seen[-1][2], seen[-1]
    # negative values and unread values are kept apart (unread is NULL, not 0)
    c = tracker.connect(os.path.join(tempfile.mkdtemp(), "r.db"))
    tracker.add_match(c, dict(result="loss", mode="Ranked Cashout", rs_delta=-27, rs=21430)); tracker.add_match(c, dict(result="win"))
    rows = c.execute("select rs_delta, rs, league from matches order by id").fetchall(); assert rows == [(-27, 21430, ""), (None, None, "")], rows
    # between the team page and the after-match page the match must stay open for a long time
    r = watch.Run(FakeScreen(), "LAMP_POST", lambda *a: None, lambda *a: None)
    assert r.gone_limit() == 45; r.m.st.add("team"); assert r.gone_limit() == 300; r.m.st.add("hdr"); assert r.gone_limit() == 15; r.m.st.discard("team")
    # ranked tournament: rounds are played between summaries, so the match stays open until the Rank Score Update was read
    assert watch.parse_round([W("ROUND", .7, .03), W("2/3", .74, .03)]) == (2, 3) and watch.parse_round([W("ROUND2/3", .7, .03)]) == (2, 3)
    r.m.st.discard("hdr"); r.m.tourney = True; assert r.open_tournament() and r.gone_limit() == 1500
    r.m.add({"rs_delta": -23}, "rank"); assert not r.open_tournament() and r.gone_limit() == 45; r.m.final = False; r.m.data.pop("rs_delta"); r.m.final = True; assert not r.open_tournament()

def test_menu():
    import json, os, watch
    w = json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", "menu.json")))  # real main menu (1080p)
    assert watch.is_menu([x for x in w if x["y"] < .07]) and not watch.is_menu([{"t": "HOME", "x": .1, "y": .03}])
    for n in ("rank1.json", "rank3.json"): assert not watch.is_menu(json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", n))))

def test_idle_gating():
    import watch, time
    assert watch.bar_pixel(31, 23, 31) and watch.bar_pixel(29, 21, 29) and watch.bar_pixel(42, 27, 32)  # summary bar, measured
    assert not watch.bar_pixel(36, 36, 48) and not watch.bar_pixel(12, 42, 65) and not watch.bar_pixel(0, 0, 0)  # night gameplay, menu, black screen
    o = FakeScreen(); r = watch.Run(o, "LAMP_POST", lambda *a: None, lambda *a: None); waits = []
    for _ in range(8): assert r.step() is None; waits.append(r.wait)
    assert waits[0] < waits[-1] == 2.0 or waits[-1] >= 2.0, waits  # nothing on screen: gaps grow to 2 s
    r.idle_n = 10**4; r.step(); assert r.wait <= 5  # hours idle: no overflow (the watcher stopped after 2 h on the menu)
    o.screen, o.tab = "team", "standout"; r.t_full = time.time(); r.step()
    assert r.wait == .12 and not r.idle  # a summary bar: back to close watching, faster while it is up
    r2 = watch.Run(FakeScreen(), "LAMP_POST", lambda *a: None, lambda *a: None); r2.gate = False; r2.step(); assert r2.wait == .25  # --poll-always

def test_header_second_pass_and_perf():
    import json, watch
    w = json.load(open("fixtures/strip_ranked_nomap.json"))  # real: map word dropped at the first read ("CASHOUT/" only)
    kind, d = watch.parse_strip(w); assert kind == "after" and not d["map"], d
    class O(FakeScreen):
        def region(self, name, r, scale=2, settle=False): return [{"t": "JT", "x": .05, "y": .5}, {"t": "/", "x": .09, "y": .5}, {"t": "SEOUL", "x": .18, "y": .5}] if name == "hdr2" else []
    run = watch.Run(O(), "LAMP_POST", lambda *a: None, lambda *a: None)
    assert run.header_retry(w, d) == {"map": "Seoul"}, run.header_retry(w, d)
    class O2(FakeScreen):  # real 22:38 header: result + map read, mode and slash both lost
        def region(self, name, r, scale=2, settle=False): return [{"t": "TEAMDEATHMATCH", "x": .1, "y": .5}, {"t": "/", "x": .2, "y": .5}, {"t": "MONACO", "x": .25, "y": .5}] if name == "hdr2" else []
    run2 = watch.Run(O2(), "LAMP_POST", lambda *a: None, lambda *a: None)
    assert run2.header_retry([{"t": "VICTORY", "x": .086, "y": .03}, {"t": "MONACO", "x": .2, "y": .03}], {"result": "win", "map": "Monaco", "mode": ""}) == {"mode": "Team Deathmatch"}
    # perf without damage is read again; with damage it is done
    part = json.load(open("fixtures/perf_partial.json")); assert "damage" not in watch.parse_perf(part)  # real: page still drawing, only the eliminations block
    o = FakeScreen(); o.screen, o.tab = "after", "perf"; o.reads[watch.TABREG["perf"]] = part
    r = watch.Run(o, "LAMP_POST", lambda *a: None, lambda *a: None); r.m.kind, r.m.bar_kind, r.m.bar = "after", "after", {"perf": (watch.TABS["perf"][0], 138)}
    r.gate = False
    for n in range(3): r.step(); assert "perf" not in r.m.st, n  # damage missing while the page is open: not done, kept looking
    o.tab = "score"; r.step(); assert "perf" in r.m.st  # left the page: what was read is taken (no damage), the match is not held up
    assert "damage" not in r.m.data and r.m.data.get("kills") == 5

def test_garbled_header():
    import watch
    assert watch.closest("Jin6Lfbu5T", watch.MODES) == "Jingle Blast" and watch.closest("TfAMDfATHMATCH", watch.MODES) == "Team Deathmatch"
    assert watch.closest("5Y5$HORZON", watch.MAPS) == "SYS$HORIZON" and watch.closest("Las Vegas", watch.MAPS) == "Las Vegas" and watch.closest("STAR116HTHOUOW", watch.MAPS) == "Starlight Hollow" and watch.closest("Zzzzz Qqq", watch.MAPS) == "Zzzzz Qqq"

def test_other_mode_and_skipped_team():
    """tabs are found by name, so a mode with other tab positions works; the team page skipped (lag) is marked gone, not pending"""
    import watch
    global LABELS
    old = dict(LABELS)
    try:
        LABELS.update(perf=.30, score=.45, prog=.60, summary=.15)  # same names, different places
        o, msgs = FakeScreen(), []
        r = watch.Run(o, "LAMP_POST", lambda *a: None, lambda *a: msgs.append(a)); out = []
        o.screen, o.tab = "after", "perf"
        for _ in range(3): r.step()
        import time as _t; _t.sleep(.7); r.step()  # a complete read counts once the page has drawn for 0.6 s (or a second read agrees)
        assert "perf" in r.m.st and "team" in r.m.gone_steps and r.steps()[0] == "skip", (r.m.st, r.m.gone_steps)
        assert all("team performance" not in (m[2] or "") for m in msgs[-2:]), msgs[-2:]  # not offered as "Next"
        # leaving with nothing to save hides the box
        r2 = watch.Run(FakeScreen(), "LAMP_POST", lambda *a: None, lambda *a: msgs.append(a)); r2.m.st.add("x"); r2.finish()
        assert msgs[-1][0] is None and not r2.m.st
    finally: LABELS.update(old)

def test_edge_rules():
    import json, os, tempfile, watch, tracker
    f = lambda n: json.load(open(f"fixtures/{n}.json", encoding="utf-8"))
    # placement header: result other + place, mode/map kept
    k, d = watch.parse_strip([{"t": "3RD", "x": .08, "y": .03}, {"t": "CASHOUT", "x": .15, "y": .03}, {"t": "/", "x": .2, "y": .03}, {"t": "MONACO", "x": .25, "y": .03}])
    assert (k, d["result"], d["place"], d["mode"], d["map"]) == ("after", "other", 3, "Cashout", "Monaco"), d
    # tracker accepts other and counts it apart from losses
    c = tracker.connect(os.path.join(tempfile.mkdtemp(), "e.db"))
    tracker.add_match(c, dict(result="other", place=3, kills=5)); tracker.add_match(c, dict(result="win")); tracker.add_match(c, dict(result="loss"))
    assert c.execute("select result, place from matches order by id").fetchall() == [("other", 3), ("win", None), ("loss", None)]
    # an unreadable page is retried for as long as the screen is open, never marked skipped for good
    o = FakeScreen(); o.screen, o.tab = "after", "perf"
    import watch as _w
    o.reads[_w.TABREG["perf"]] = []  # chat over the numbers: nothing readable
    r = watch.Run(o, "LAMP_POST", lambda *a: None, lambda *a: None)
    import time as _t
    for _ in range(5): r.step(); _t.sleep(.32)  # a new picture is kept every 0.3 s
    assert "perf" not in r.m.st and r.m.fail["perf"] >= 3 and o.kept == "perf"  # its picture is kept for a later fix, also in lean mode
    o.reads[_w.TABREG["perf"]] = f("perf3"); r.m.retry_at.clear(); r.step()
    assert "perf" in r.m.st  # chat closed: the read goes through
    # a new podium while the old summary is open ends that match and starts the next
    o.screen, o.tab = "team", "standout"
    m = None
    for _ in range(3): m = r.step() or m
    assert m and m["damage"] == 2912 and "damage" not in r.m.data and not r.m.saved and r.m.kind == "team", (m, r.m.kind)

def test_detection_pass():
    import json, subprocess, shutil, watch
    f = lambda n: json.load(open(f"fixtures/{n}.json", encoding="utf-8"))
    strip = lambda n: [w for w in f(n) if w["y"] < .06]
    # the header font turns E into f ("TfAMDfATHMATCH" in perf.json): the result word must survive the same slip
    k, d = watch.parse_strip([dict(w, t="DfFfATfD") if w["t"] == "DEFEATED" else w for w in strip("perf")]); assert (k, d["result"]) == ("after", "loss"), d
    # score.json: OCR dropped the mode and the slash; the map is the map, not the mode
    k, d = watch.parse_strip(strip("score")); assert (d["mode"], d["map"]) == ("", "SYS$HORIZON"), d
    # a 0 from the team page (unread rows are 0) yields to a real number; a real disagreement keeps the team page
    s = watch.Session(); s.add(dict(combat=0, kills=5), "team"); s.add(dict(combat=9420, kills=4), "score"); assert (s.data["combat"], s.data["kills"]) == (9420, 5), s.data
    # ranked: the signed total is sure; a row sum alone (sign may be lost) is kept but read again
    assert watch.parse_rank(f("rank1"))["rs_delta"] == -23
    g = watch.parse_rank([w for w in f("rank2") if w["t"] != "+85B"]); assert g["rs_delta"] == 85, g  # no signed total: the row sum
    o = FakeScreen(); r = watch.Run(o, "LAMP_POST", lambda *a: None, lambda *a: None); r.m.ranked = True
    o.reads[watch.RANKBOX] = f("rank1"); r.rank_read()
    assert r.m.data["rs_delta"] == -23 and "rank" not in r.m.st  # the block counts up: one read is not enough
    o.reads[watch.RANKBOX] = [w for w in f("rank2") if w["t"] != "+85B"]; r.m.retry_at.clear(); r.rank_read(); assert r.m.data["rs_delta"] == 85 and "rank" not in r.m.st
    r.m.retry_at.clear(); r.rank_read(); assert r.m.data["rs_delta"] == 85 and "rank" in r.m.st  # two equal reads: it has stopped
    W = lambda t, x, y: {"t": t, "x": x, "y": y}  # match #19: the final change, then a frame from the start of the count
    r = watch.Run(o, "LAMP_POST", lambda *a: None, lambda *a: None); r.m.ranked = True
    for blk in ([W("FINISHING", .21, .88), W("-242", .5, .88), W("-242RS", .63, .92), W("20,683B", .74, .92)], [W("FINISHING", .21, .88), W("ORS", .5, .88), W("20,924B", .74, .92)]):
        o.reads[watch.RANKBOX] = blk; r.m.retry_at.clear(); r.rank_read()
    assert (r.m.data["rs_delta"], r.m.data["rs"]) == (-242, 20683), r.m.data
    g = watch.parse_rank([W("60,519RS", .882, .525), W("FINISHING", .21, .88), W("+996", .5, .88), W("21,679B", .74, .92)])
    assert g["rs"] == 21679, g  # match #20: no UPDATE header read, a bracket team's score below mid-screen is not ours
    # a garbled first header while tabs are lit is read again; once read, a later garbled read does not overwrite it
    class Hdr(FakeScreen):
        strips = []
        def region(self, name, r, scale=2, settle=False):
            if r == watch.STRIP and self.strips: self.last = self.strips.pop(0); return self.last
            return FakeScreen.region(self, name, r, scale, settle)
    o = Hdr(); o.screen, o.tab = "after", "perf"; o.strips = [[{"t": "#@!", "x": .08, "y": .03}]]
    r = watch.Run(o, "LAMP_POST", lambda *a: None, lambda *a: None); r.step(); assert r.m.kind is None
    r.t_strip = 0; r.step(); assert r.m.data["map"] == "Bernal", r.m.data
    o.strips = [[{"t": "WINNERS", "x": .08, "y": .03}, {"t": "QQQ/ZZZ", "x": .2, "y": .03}]]; o.tab = "score"; r.step(); assert r.m.data["map"] == "Bernal", r.m.data
    # a tab label OCR dropped is looked for again (real runs: tabs {"standout": 163}, no TEAM)
    class Drop(FakeScreen):
        n = 0
        def region(self, name, r, scale=2, settle=False):
            w = FakeScreen.region(self, name, r, scale, settle)
            if r == watch.TABBAR: self.n += 1; w = [x for x in w if x["t"] != "TEAM"] if self.n == 1 else w
            self.last = w; return w
    o = Drop(); o.screen, o.tab = "team", "standout"; r = watch.Run(o, "LAMP_POST", lambda *a: None, lambda *a: None)
    r.step(); assert "team" not in r.m.bar; r.t_bar -= 2; r.step(); assert "team" in r.m.bar and "standout" in r.m.bar, r.m.bar
    # the history page escapes OCR text it puts into HTML
    if shutil.which("node"):
        js = """const els={};const el=()=>({value:"",innerHTML:"",hidden:false,options:[],addEventListener(){},tHead:{innerHTML:"",addEventListener(){}},tBodies:[{innerHTML:""}]});
        global.document={getElementById:id=>els[id]||(els[id]=el()),createElement:()=>({}),head:{appendChild(){}}};global.window={addEventListener(){},FINALS:{generated:1,matches:[{ts:1,mode:"<img src=x onerror=alert(1)>",map:"a&b",result:"win",note:'"><u>',kills:1,deaths:1}]}};
        global.setInterval=()=>{};require(process.argv[1]);const h=Object.values(els).map(e=>e.innerHTML+e.tBodies[0].innerHTML).join("");
        if(h.includes("<img")||h.includes("<u>")||!h.includes("&#60;img"))throw new Error(h);"""
        subprocess.run(["node", "-e", js, os.path.abspath("web/app.js")], check=True)

def test_review_fixes():
    import json, watch
    f = lambda n: json.load(open(f"fixtures/{n}.json", encoding="utf-8"))
    W = lambda t, x, y: {"t": t, "x": x, "y": y}
    # real ranked Personal Performance: OBJECTIVE 1,700 sits where other modes show assists; the label beside it rules it out
    p = watch.parse_perf(f("perf_ranked")); assert p == {"damage": 2632, "support": 449, "kills": 11, "deaths": 6}, p
    assert watch.parse_perf(json.load(open("fixtures/perf2.json")))["assists"] == 5  # other modes keep assists
    # scoreboard revives column (real ranked rows: 1 and 2, the same as the team cards)
    row = [W("LAMP", .2883, .2329), W("POST#0990", .3281, .2329), W("5", .468, .2331), W("3", .515, .2329), W("9", .562, .2326), W("1", .609, .2329), W("4,025", .6822, .234), W("200", .7823, .2326), W("1,700", .8823, .234)]
    assert watch.parse_score(row, "LAMP_POST") == dict(kills=5, assists=3, deaths=9, revives=1, combat=4025, support=200, objective=1700)
    # the status box ("Reading Rank Score update…") sits inside RANKBOX, bottom-left: it is not the block's header
    g = watch.parse_rank([W("update…", .15, .93)] + f("rank2")); assert g["rs_delta"] == 85, g
    # FINISHING POSITION 7/8 vs the header's 6TH PLACE IN THE TOURNAMENT (both real ranked runs): the header decides, in either order
    for order in ((("", 6), ("rank", 7)), (("rank", 7), ("", 6))):
        s = watch.Session()
        for src, pl in order: s.add({"place": pl, "rs_delta": -800} if src else {"place": pl}, src)
        assert s.data["place"] == 6, order
    # header second pass is wired into the loop: the real strip lost SEOUL; a known mode is not replaced by a garbled later read
    class H(FakeScreen):
        strips = []
        def region(self, name, r, scale=2, settle=False):
            if name == "hdr2": return [W("UT", .2, .03), W("/", .21, .03), W("SEOUL", .23, .03)]  # real OCR of the tight crop of that strip
            if r == watch.STRIP and self.strips: self.last = self.strips.pop(0); return self.last
            return FakeScreen.region(self, name, r, scale, settle)
    o = H(); o.screen, o.tab = "after", "perf"; o.strips = [f("strip_ranked_nomap")] * 2 + [[W("DEFEATED", .0859, .03), W("QQQZZ/", .18, .03)]]
    r = watch.Run(o, "LAMP_POST", lambda *a: None, lambda *a: None); r.step()
    assert (r.m.data["mode"], r.m.data["map"]) == ("Ranked Cashout", "Seoul") and "hdr" in r.m.st, r.m.data

def test_dot_and_helper_restart():
    import box, watch
    r = watch.Run(FakeScreen(), "LAMP_POST", lambda *a: None, lambda *a: None)
    assert r.dot_state() == "idle"; r.m.kind = "team"; assert r.dot_state() == "watch"
    r.failed("team"); r.failed("team"); assert r.dot_state() == "watch"; r.failed("team"); assert r.dot_state() == "warn"
    r.down = True; assert r.dot_state() == "dead"
    assert set(box.DOTC) == {"idle", "watch", "warn", "dead"}
    # the dot (1080p px) touches no capture region and no probe point, so the tracker never reads its own dot
    x, y, n = box.DOTPOS
    for rx, ry, rw, rh in [watch.STRIP, watch.CARDS, watch.MYCARD, watch.RANKBOX, watch.MYROW, watch.TABBAR, *watch.TABREG.values()]:
        assert not (rx < x + n and x < rx + rw and ry < y + n and y < ry + rh), (rx, ry, rw, rh)
    for px, py in watch.BARPTS + list(watch.TABPTS): assert not (x - 2 <= px <= x + n + 2 and y - 2 <= py <= y + n + 2), (px, py)
    assert 1840 <= x and x + n <= 1915 and y > 12  # under the FPS counter
    # the OCR helper dies: restarted once, with a log line; dies again: red, not restarted, slow loop, one log line
    class Dead(FakeScreen):
        up, starts = True, 0
        def alive(self): return self.up
        def start(self): self.starts += 1; self.up = True
        def probe(self, tabs):
            if not self.up: raise OSError("pipe")
            return FakeScreen.probe(self, tabs)
    o, logs = Dead(), []; r = watch.Run(o, "LAMP_POST", lambda m, d=None: logs.append(m), lambda *a: None)
    def loop(k):
        for _ in range(k):
            try: r.step()
            except OSError as e: r.on_error(e)
    o.up = False; loop(1)
    assert o.starts == 1 and not r.down and r.dot_state() != "dead" and "restarting" in logs[-2] and logs[-1] == "OCR helper restarted", logs
    o.up = False; loop(3)
    assert o.starts == 1 and r.down and r.dot_state() == "dead" and r.wait == 5 and sum("stopped" in m for m in logs) == 2, logs
    o.up = True; r.on_error(ValueError()); assert logs[-1] == "capture failed: ValueError"  # helper alive: only logged

class Clock: t = 0.0

class TimedScreen(FakeScreen):
    """compressed-time replay: plan = [(seconds, screen, tab)]; each helper call costs what it took on this PC (measured: probe 15 ms,
    pixel 8 ms, unsettled crop 100 ms, settled read = 150 ms settle + ~200 ms OCR); pages draw in stages like the real captures"""
    def __init__(self, clock, plan):
        FakeScreen.__init__(self); self.c, self.plan = clock, plan
    def now(self, dt=0):
        t, start, page = self.c.t + dt, 0.0, 0.0
        for i, (d, scr, tab) in enumerate(self.plan):
            if scr != (self.plan[i - 1][1] if i else None): page = start
            if t < start + d: return scr, tab, t - start, t - page
            start += d
        return None, None, 0, 0
    def at(self, dt=0): self.screen, self.tab, self.since, self.page = self.now(dt)
    def probe(self, tabs): self.at(); self.c.t += .015; return tuple(FakeScreen.lit(self, p) for p in tabs), self.screen in ("team", "after")
    def lit(self, pt): self.at(); self.c.t += .008; return FakeScreen.lit(self, pt)
    def grab(self, key, r): t0 = self.c.t; FakeScreen.grab(self, key, r); self.c.t = t0 + .012  # a grab costs ~10 ms, whatever the page shows
    def read_frame(self, key, scale=2, name=None): self.c.t += .2; return FakeScreen.read_frame(self, key, scale, name)  # the OCR of a kept picture
    def region(self, name, r, scale=2, settle=False):
        import watch
        self.at(.15 if settle else 0); self.c.t += (.35 if r != watch.MYROW else .23) if settle else .1
        W = lambda t, x, y: {"t": t, "x": x, "y": y}
        if self.screen == "load": w = []  # loading screen: no bar, no text
        elif name == "hdr2": w = [W("/", .21, .03), W("SEOUL", .23, .03)]
        elif r == watch.STRIP and self.screen == "after": w = self.fx("strip_ranked_nomap")  # real: SEOUL lost at every full-strip read
        elif r == watch.TABBAR and self.screen == "after" and self.page < .6: w = []  # real: tab labels drawn after the header
        elif r == watch.MYCARD and self.since < .3: w = []
        elif r == watch.TABREG["perf"] and self.since < .9: w = [] if self.since < .4 else self.fx("perf_partial")  # real: blank, then eliminations only
        elif r == watch.TABREG["prog"] and self.since < .5: w = [x for x in self.fx("prog") if x["t"] != "+365"]  # real: fans fade in last
        else: return FakeScreen.region(self, name, r, scale, settle)
        self.last = w; return w

def simulate(watch, d):
    """team page, loading, then each after-match tab shown for d seconds; returns the saved matches and the pages read at save time"""
    import time, types
    c = Clock(); plan = [(.5, "team", "standout"), (d, "team", "team"), (4, "load", None), (d, "after", "perf"), (d, "after", "score"), (d, "after", "prog"), (3, None, None)]
    o = TimedScreen(c, plan); out = []; real = watch.time
    watch.time = types.SimpleNamespace(time=lambda: c.t, strftime=time.strftime)
    try:
        r = watch.Run(o, "LAMP_POST", lambda *a: None, lambda *a: None)
        while c.t < sum(p[0] for p in plan):
            m = r.step()
            if m: out.append((m, sorted(r.m.st)))
            c.t += r.wait
    finally: watch.time = real
    return out

def test_fast_skips():
    """each page up for only 1.5 / 2 / 3 s: all four pages are read, the header map comes from the second pass, the match is saved once"""
    import watch
    for d in (.8, 1.0):  # skipped almost at once: still one match, never a second one from pictures read after the save
        assert len(simulate(watch, d)) == 1, d
    for d in (1.5, 2, 3):
        out = simulate(watch, d); assert len(out) == 1, (d, out)
        m, pages = out[0]
        assert {"team", "perf", "score", "prog"} <= set(pages), (d, pages)
        assert (m["map"], m["mode"], m["result"], m["damage"], m["revives"], m["fans"], m["combat"]) == ("Seoul", "Ranked Cashout", "loss", 2912, 0, 365, 12918), (d, m)

def test_loading_screen():
    """the loading screen before a match: recognised, its map and mode kept as a fallback, and the watcher sleeps"""
    import json, watch
    f = lambda n: json.load(open(f"fixtures/{n}.json", encoding="utf-8"))
    flat = [(0, 127, 47)] * 13 + [(21, 29, 19)]  # measured on both real loading screens (the logo at x 1850, y 56)
    assert watch.banner(flat) and not watch.banner([(31, 23, 31)] * 14) and not watch.banner([(0, 0, 0)] * 14)  # not the summary bar, not black
    assert watch.parse_loading(f("load_pointbreak")) == {"map": "Bernal", "mode": "Point Break"}
    assert watch.parse_loading(f("load_ranked")) == {"map": "Bernal", "mode": "Ranked Cashout"}
    assert watch.parse_loading([{"t": "BLUE", "x": .2, "y": .18}]) == {}  # a flat sky without a map name is not a loading screen
    class Load(FakeScreen):
        probes = 0
        def probe(self, tabs): self.probes += 1; return FakeScreen.probe(self, tabs)
    o = Load(); o.banner = True; o.reads[watch.LOADREG] = f("load_pointbreak")
    r = watch.Run(o, "LAMP_POST", lambda *a: None, lambda *a: None)
    r.m.add({"result": "loss", "kills": 4, "map": "Monaco"}); r.m.saved = False
    m = r.step(); assert m and m["map"] == "Monaco" and not r.m.saved, m  # the summary still open belongs to the previous match: saved now, not given Bernal
    assert r.pre == {"map": "Bernal", "mode": "Point Break"} and r.sleep_until > 0 and r.wait <= 5
    n = o.probes; r.step(); assert o.probes == n  # asleep: not even a pixel probe
    r.sleep_until = 0; r.reset(); r.m.add({"result": "win", "kills": 9}); r.m.ts = int(r.t_pre) + 300
    m = r.finish(); assert (m["map"], m["mode"]) == ("Bernal", "Point Break") and r.pre is None, m  # header lost both: the loading screen fills them
    r.reset(); r.pre, r.t_pre = {"map": "Bernal", "mode": ""}, 0; r.m.add({"result": "win", "kills": 9})
    assert "map" not in r.finish()  # a loading screen from long ago is not used
    r = watch.Run(o, "LAMP_POST", lambda *a: None, lambda *a: None); r.m.tourney = True; r.m.add({"kills": 3}); r.t_load = 0
    assert r.step() is None and r.m.data == {"kills": 3}  # between tournament rounds: the match stays open
    assert r.sleep_until - time.time() > watch.NAP["loading"]  # a round's loading screen (mode unread): the long ranked nap
    r.sleep_until = 0; o.banner = False; r.t_full = time.time(); r.step()
    assert r.idle and r.wait > .25  # after the nap: checked lightly, not 4x a second with an OCR every 2 s
    o.banner = True
    r = watch.Run(o, "LAMP_POST", lambda *a: None, lambda *a: None); o.reads[watch.LOADREG] = f("load_ranked"); r.step()
    assert r.sleep_until - time.time() > watch.NAP["loading"]  # round 1, known from the loading screen alone
    r = watch.Run(o, "LAMP_POST", lambda *a: None, lambda *a: None); r.gate = False; r.step(); assert r.sleep_until == 0 and r.pre  # --poll-always: read, no sleep

def test_steam_wrap():
    """Steam launch option '... --wrap %command%': the command is rebuilt if it arrives split at spaces, and the game starts whatever the tracker does"""
    import os, tempfile, watch
    d = tempfile.mkdtemp(); g = os.path.join(d, "The Finals", "Discovery.exe"); os.makedirs(os.path.dirname(g)); open(g, "w").close()
    assert watch.split_command(g.split(" ") + ["-x"]) == [g, "-x"] and watch.split_command([g]) == [g]
    assert watch.split_command(["nothing", "here"]) == ["nothing", "here"]  # not a file: passed on as it is
    assert watch.game_running("NoSuchGame-*") is False and watch.GAME == "Discovery-*"
    ran, real = [], (watch.launch, watch.load_config, watch.subprocess.call, watch.DATA)
    def boom(*a, **k): raise OSError("helper missing")
    watch.launch, watch.load_config, watch.subprocess.call, watch.DATA = boom, lambda: {"player": "LAMP_POST"}, lambda c: ran.append(c) or 0, d
    try:
        try: watch.wrap(g.split(" ")); assert False
        except SystemExit as e: assert e.code == 0
    finally: watch.launch, watch.load_config, watch.subprocess.call, watch.DATA = real
    assert ran == [[g]], ran  # the tracker failed, the game still started
    assert "watcher not started: OSError" in open(os.path.join(d, "wrap.log"), encoding="utf-8").read()
    # the game closes mid-summary: what was read is still saved, once (real: the stop crashed on a name the refactor had moved)
    r = watch.Run(FakeScreen(), "LAMP_POST", lambda *a: None, lambda *a: None)
    assert r.leftover() is None
    r.m.add({"result": "win", "kills": 7}); assert r.leftover()["kills"] == 7 and r.leftover() is None
    r.m.add({"kills": 3}); r.m.saved = True; assert r.leftover() is None  # already saved: not again

def test_places():
    """menu -> queue -> loading -> match from small crops (layouts from screenshots, 20 Dec); a header read only when the place is unknown"""
    import watch
    f = lambda n: json.load(open(f"fixtures/{n}.json", encoding="utf-8"))
    W = lambda t, x, y: {"t": t, "x": x, "y": y}
    assert watch.parse_menu(f("menu_queue")) == ("queue", "Quick Cash")  # real OCR of the screenshots
    assert watch.parse_menu(f("menu_idle")) == ("menu", "") and watch.parse_menu(f("menu_loading")) == (None, "") and watch.parse_menu([]) == (None, "")
    assert watch.parse_queue([W("RANKED", .63, .96), W("CASHOUT", .67, .96)]) == "Ranked Cashout"
    assert watch.parse_hud(f("hud")) and watch.parse_hud([W("28:20", .5, .05)]) and not watch.parse_hud([W("175/175", .04, .9)])
    o, logs = FakeScreen(), []; r = watch.Run(o, "LAMP_POST", lambda *a: logs.append(a), lambda *a: None)
    r.step(); assert r.place == "menu"  # the header read found the nav bar (FakeScreen's empty screen is the menu)
    o.reads[watch.MENUCORNER] = [w for w in f("menu_queue") if w["t"] != "QUICKCASH"] + [W("RANKED", .63, .96), W("CASHOUT", .67, .96)]
    r.t_full = 0; r.step(); assert (r.place, r.queued, r.wait) == ("queue", "Ranked Cashout", 1.0), (r.place, r.queued, r.wait)
    o.banner = True; o.reads[watch.LOADREG] = [W("SEOUL", .05, .18)]; r.step()  # the mode line lost: the queue fills it, and the ranked nap
    assert r.place == "match" and r.pre["mode"] == "Ranked Cashout" and r.sleep_until - time.time() > watch.NAP["loading"], r.pre
    o.banner = False; r.sleep_until = 0; o.reads[watch.HUDTIME] = f("hud"); r.t_full = 0; r.step()
    assert r.place == "match"  # the HUD held: no header read (it would have seen the menu)
    o.reads[watch.HUDTIME] = []; r.t_full = r.t_strip = 0; r.step(); assert r.place == "menu"  # HUD gone: the header read decides
    o.banner, o.reads[watch.LOADREG], r.t_load = True, [W("XQZV", .1, .18)], 0; r.step()
    assert o.kept == "loadfail" and any("map unread" in l[0] for l in logs)  # a banner with text but no map: logged, picture kept
    n = len(logs); r.t_load = 0; r.step(); assert len(logs) == n  # once a minute at most

def test_covered():
    """another window over the game's screen: nothing is captured. Before the game was ever seen, only for 10 minutes"""
    import watch
    o, seen = FakeScreen(), []; o.probe = lambda tabs: seen.append(1) or ((False,) * len(tabs), False)
    r = watch.Run(o, "LAMP_POST", lambda *a: None, lambda *a: None); w = ["other"]; r.front = lambda: w[0]
    r.step(); assert not seen
    r.t_start -= 601; r.step(); assert len(seen) == 1  # the game never showed: the title check is not trusted
    w[0] = "game"; r.step(); w[0] = "other"; r.step(); assert len(seen) == 2
    w[0] = "other"; r.m.add({"result": "win", "kills": 3}); assert r.step() is None
    r.gone_at -= 2000; assert r.step()["kills"] == 3 and len(seen) == 2  # saved while covered, without a capture

if __name__ == "__main__": test_watch(); test_sources(); test_real_match(); test_run(); test_ranked_and_gap(); test_menu(); test_idle_gating(); test_header_second_pass_and_perf(); test_export_js(); test_build_and_install(); test_unattended_helpers(); test_garbled_header(); test_other_mode_and_skipped_team(); test_edge_rules(); test_detection_pass(); test_review_fixes(); test_dot_and_helper_restart(); test_fast_skips(); test_loading_screen(); test_steam_wrap(); test_places(); test_covered(); test_rapid(); print("ok2")
