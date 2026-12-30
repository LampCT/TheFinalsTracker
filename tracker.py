"""THE FINALS match history: the sqlite store and the data.js the history page reads. Data lives next to the .pyz
(or in %LOCALAPPDATA%/FinalsTracker for a source run)."""
import json, os, sqlite3, sys, time

def db_path():
    # portable: next to the .pyz it runs from; a source run keeps its data in %LOCALAPPDATA%; FINALS_DATA overrides (tests)
    exe = os.path.abspath(sys.argv[0]) if sys.argv and sys.argv[0] else ""
    base = os.environ.get("FINALS_DATA") or (os.path.dirname(exe) if exe.lower().endswith(".pyz") else os.path.join(os.environ.get("LOCALAPPDATA", "."), "FinalsTracker"))
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, "matches.db")

OPT = ("rs", "rs_delta")  # ranked: Rank Score after the match and its change (can be negative); empty when unread, never 0
INTS = ("place", "kills", "deaths", "assists", "damage", "combat", "support", "objective", "revives", "xp", "fans")

def connect(path=None):
    c = sqlite3.connect(path or db_path())
    c.execute("create table if not exists matches(id integer primary key, ts integer, mode text, map text, result text, note text)")
    have = {r[1] for r in c.execute("pragma table_info(matches)")}
    for col in INTS + OPT + ("league",):  # add missing columns, also migrates older files
        if col not in have: c.execute(f"alter table matches add column {col} {'text' if col == 'league' else 'int'}")
    return c

def podium(mode, place, result):
    """a ranked cashout podium finish (top 3) counts as a win, whatever the header said"""
    return "win" if mode == "Ranked Cashout" and place and 1 <= int(place) <= 3 else result

def add_match(c, d):
    # trust boundary: result must be win/loss/other (other = placement modes or unread), numbers ints >= 0; an unread number stays empty, not 0
    result = str(d.get("result", "")).lower()
    if result not in ("win", "loss", "other"):
        raise ValueError("result must be win, loss or other")
    result = d["result"] = podium(d.get("mode"), d.get("place"), result)  # written back: the status box shows the same result
    nums = [None if d.get(k) in (None, "") else max(0, int(d[k])) for k in INTS]
    opt = [None if d.get(k) is None else int(d[k]) for k in OPT]
    cols = INTS + OPT + ("league",)
    c.execute(f"insert into matches(ts,mode,map,result,note,{','.join(cols)}) values(?,?,?,?,?,{','.join('?' * len(cols))})",
              (int(d.get("ts") or time.time()), str(d.get("mode", ""))[:40], str(d.get("map", ""))[:40], result, str(d.get("note", ""))[:200], *nums, *opt, str(d.get("league", ""))[:20]))
    c.commit()

def export_js(c, dest):
    """write data.js next to the history page: the page is plain html on disk, so it reads its data from a script file (no server)"""
    cols = ("id", "ts", "mode", "map", "result", "note") + INTS + OPT + ("league",)
    rows = [dict(zip(cols, r)) for r in c.execute(f"select {','.join(cols)} from matches order by ts")]
    for r in rows: r["result"] = podium(r["mode"], r["place"], r["result"])  # matches saved before the rule
    os.makedirs(dest, exist_ok=True); tmp = os.path.join(dest, "data.js.tmp")
    open(tmp, "w", encoding="utf-8").write("window.FINALS=" + json.dumps({"generated": int(time.time()), "matches": rows}) + ";")
    os.replace(tmp, os.path.join(dest, "data.js"))  # atomic: the page never reads half a file
