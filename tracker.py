"""THE FINALS match history: local sqlite store + tiny web page. stdlib only.
Run: python tracker.py  -> http://127.0.0.1:7100  (data next to the .pyz, or in %LOCALAPPDATA%/FinalsTracker for a source run)"""
import html, json, os, sqlite3, sys, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs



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

def add_match(c, d):
    # trust boundary: result must be win/loss/other (other = placement modes or unread), numbers must be ints >= 0
    result = str(d.get("result", "")).lower()
    if result not in ("win", "loss", "other"):
        raise ValueError("result must be win, loss or other")
    nums = [max(0, int(d.get(k) or 0)) for k in INTS]
    opt = [None if d.get(k) is None else int(d[k]) for k in OPT]
    cols = INTS + OPT + ("league",)
    c.execute(f"insert into matches(ts,mode,map,result,note,{','.join(cols)}) values(?,?,?,?,?,{','.join('?' * len(cols))})",
              (int(d.get("ts") or time.time()), str(d.get("mode", ""))[:40], str(d.get("map", ""))[:40], result, str(d.get("note", ""))[:200], *nums, *opt, str(d.get("league", ""))[:20]))
    c.commit()

def export_js(c, dest):
    """write data.js next to the history page: the page is plain html on disk, so it reads its data from a script file (no server)"""
    cols = ("id", "ts", "mode", "map", "result", "note") + INTS + OPT + ("league",)
    rows = [dict(zip(cols, r)) for r in c.execute(f"select {','.join(cols)} from matches order by ts")]
    os.makedirs(dest, exist_ok=True); tmp = os.path.join(dest, "data.js.tmp")
    open(tmp, "w", encoding="utf-8").write("window.FINALS=" + json.dumps({"generated": int(time.time()), "matches": rows}) + ";")
    os.replace(tmp, os.path.join(dest, "data.js"))  # atomic: the page never reads half a file

def totals(c):
    n, w, lo, k, de, a, dm = c.execute("select count(*), coalesce(sum(result='win'),0), coalesce(sum(result='loss'),0), coalesce(sum(kills),0), "
        "coalesce(sum(deaths),0), coalesce(sum(assists),0), coalesce(sum(damage),0) from matches").fetchone()
    return dict(matches=n, wins=w, losses=lo, other=n - w - lo, winrate=round(100 * w / (w + lo)) if w + lo else 0, kills=k, deaths=de,
                assists=a, damage=dm, kd=round(k / de, 2) if de else float(k))

def page(c):
    t = totals(c)
    rows = "".join("<tr>" + "".join(f"<td>{html.escape(str(v))}</td>" for v in (time.strftime("%Y-%m-%d %H:%M", time.localtime(r[0])), *r[1:])) + "</tr>"
        for r in c.execute("select ts,mode,map,result,note,"+",".join(INTS)+" from matches order by ts desc limit 200"))
    return f"""<!doctype html><meta charset=utf-8><title>Finals tracker</title>
<style>body{{font:14px sans-serif;margin:2em;background:#111;color:#eee}}td,th{{padding:3px 10px;text-align:left}}input,select{{margin:2px;background:#222;color:#eee;border:1px solid #555}}</style>
<h2>THE FINALS history</h2>
<p>{t['matches']} matches · {t['wins']}W/{t['losses']}L{' / ' + str(t['other']) + ' other' if t['other'] else ''} ({t['winrate']}%) · K/D {t['kd']} · {t['kills']} kills · {t['assists']} assists · {t['damage']} damage</p>
<form method=post action=/add>
<input name=mode placeholder="mode (Ranked...)"><input name=map placeholder=map>
<select name=result><option>win<option>loss<option>other</select>
<input name=kills type=number min=0 placeholder=kills style=width:70px><input name=deaths type=number min=0 placeholder=deaths style=width:70px>
<input name=assists type=number min=0 placeholder=assists style=width:70px><input name=damage type=number min=0 placeholder=damage style=width:80px>
<input name=note placeholder=note><button>Add</button></form>
<table><tr><th>when<th>mode<th>map<th>result<th>note<th>place<th>K<th>D<th>A<th>damage<th>combat<th>support<th>obj<th>revives<th>xp<th>fans</tr>{rows}</table>"""

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def reply(self, code, body, ctype="text/html; charset=utf-8", extra=None):
        b = body.encode()
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(b)))
        for k, v in (extra or {}).items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        c = connect(self.server.db)
        if self.path == "/totals": self.reply(200, json.dumps(totals(c)), "application/json")
        else: self.reply(200, page(c))
        c.close()
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        try:
            if self.path == "/add":  # form
                d = {k: v[0] for k, v in parse_qs(body).items()}
            elif self.path == "/api/match":  # json, e.g. from an overwolf app or script
                d = json.loads(body)
            else: return self.reply(404, "no")
            c = connect(self.server.db); add_match(c, d); c.close()
        except (ValueError, TypeError, OverflowError) as e:  # OverflowError: 1e999 or a number too big for sqlite
            return self.reply(400, f"bad input: {type(e).__name__}")
        if self.path == "/add": self.reply(303, "", extra={"Location": "/"})
        else: self.reply(200, "{}", "application/json")

def serve(port=7100, db=None):
    s = HTTPServer(("127.0.0.1", port), H); s.db = db  # localhost only
    return s

if __name__ == "__main__":
    print("http://127.0.0.1:7100"); serve().serve_forever()
