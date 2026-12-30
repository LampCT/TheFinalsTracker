"""Small always-on-top status box (tkinter, stdlib), bottom-left; and a tiny "tracker running" dot under the game's FPS counter, top right.
Never takes focus and ignores the mouse, so the game keeps input. Thread-safe: call post() / state() from any thread.
The box overlaps only the bottom-left of RANKBOX (parse_rank ignores that corner); the dot is outside every capture region and probe point."""
import ctypes, queue, tkinter as tk

BG, FG, DIM = "#10121d", "#edeef2", "#9298ab"
HEAD = "Bahnschrift SemiBold Condensed"  # ships with Windows 10+; Tk falls back by itself where missing
ACCENT = {"info": "#60a5fa", "ok": "#34d399", "err": "#f87171", "warn": "#fbbf24"}
DOT = {"todo": "#3a3f48", "active": "#60a5fa", "done": "#34d399", "skip": "#fbbf24"}
W, H, MARGIN = 360, 118, 24
DOTC = {"idle": "#166534", "watch": "#3b82f6", "warn": "#f59e0b", "dead": "#ef4444"}  # light checking, summary open, a page keeps failing, OCR helper down
DOTPOS = (1880, 16, 8)  # x, y, size in 1920x1080 px: under the FPS counter (x 1840..1915, y 0..12); STRIP ends at x 1830, the last bar probe is x 1850
KEY = "#010203"  # transparent colour around the round dot

class Box:
    def __init__(self, sx=0, sy=0, sw=1920, sh=1080, dot=True):
        ctypes.windll.user32.SetProcessDPIAware()  # real pixels, like the capture helper: on a scaled display the windows land where the numbers say
        self.q = queue.Queue(); self.hide_at = 0; self.dot = None
        r = self.root = tk.Tk(); r.overrideredirect(True); r.attributes("-topmost", True); r.attributes("-alpha", .94)
        k = r.winfo_fpixels("1i") / 96; w, h, m = (round(v * k) for v in (W, H, MARGIN))  # fonts follow the display scale, so the box does too
        r.geometry(f"{w}x{h}+{sx + m}+{sy + sh - h - m}"); r.configure(bg=BG)
        self.bar = tk.Frame(r, width=5, bg=ACCENT["info"]); self.bar.pack(side="left", fill="y")
        body = tk.Frame(r, bg=BG); body.pack(side="left", fill="both", expand=True, padx=14, pady=10)
        self.head = tk.Label(body, bg=BG, fg=FG, font=(HEAD, 13), anchor="w"); self.head.pack(fill="x")
        self.line = tk.Label(body, bg=BG, fg=FG, font=("Segoe UI", 10), anchor="w", justify="left", wraplength=w - round(50 * k)); self.line.pack(fill="x", pady=(2, 0))
        self.sub = tk.Label(body, bg=BG, fg=DIM, font=("Segoe UI", 9), anchor="w", justify="left", wraplength=w - round(50 * k)); self.sub.pack(fill="x")
        self.dots = tk.Canvas(body, bg=BG, height=10, highlightthickness=0); self.dots.pack(fill="x", side="bottom")
        r.withdraw(); r.update_idletasks(); self.style(r)
        if dot:
            f = sw / 1920; x, y, n = (round(v * f) for v in DOTPOS); n = max(n, 8)  # still visible at 720p
            d = tk.Toplevel(r); d.overrideredirect(True); d.attributes("-topmost", True); d.attributes("-transparentcolor", KEY)
            d.geometry(f"{n}x{n}+{sx + x}+{sy + y}"); d.configure(bg=KEY)
            self.dot = tk.Canvas(d, width=n, height=n, bg=KEY, highlightthickness=0); self.dot.pack()
            self.dot.create_oval(0, 0, n - 1, n - 1, fill=DOTC["idle"], outline="", tags="o"); d.update_idletasks(); self.style(d)
        r.after(80, self.tick)

    def style(self, w):
        # no-activate + tool window + click-through, so it never steals focus or clicks from the game
        u = ctypes.windll.user32; h = u.GetParent(w.winfo_id()) or w.winfo_id()
        u.SetWindowLongW(h, -20, u.GetWindowLongW(h, -20) | 0x08000000 | 0x80 | 0x20 | 0x80000)

    def post(self, header, line="", sub="", kind="info", steps=(), hide_after=0):
        self.q.put((header, line, sub, kind, steps, hide_after))

    def state(self, s):
        """dot colour: idle | watch | warn | dead (see DOTC); call only on a change"""
        if self.dot: self.q.put(("dot", s))

    def tick(self):
        import time
        try:
            while True:
                item = self.q.get_nowait()
                if item is None: self.root.destroy(); return  # close() from another thread
                if len(item) == 2: self.dot.itemconfigure("o", fill=DOTC[item[1]]); continue
                self.show(*item)
        except queue.Empty: pass
        if self.hide_at and time.time() > self.hide_at: self.root.withdraw(); self.hide_at = 0
        self.root.after(80, self.tick)

    def show(self, header, line, sub, kind, steps, hide_after):
        import time
        if header is None: self.root.withdraw(); return
        if kind == "hide":  # the player left the summary: shorten what is showing, do not cut it off
            if self.hide_at: self.hide_at = min(self.hide_at, time.time() + hide_after)
            return
        self.bar.configure(bg=ACCENT[kind]); self.head.configure(text=header.upper(), fg=ACCENT[kind] if kind != "info" else FG)
        self.line.configure(text=line); self.sub.configure(text=sub)
        self.dots.delete("all")
        for i, st in enumerate(steps): x = i * 22; self.dots.create_polygon(x + 4, 2, x + 22, 2, x + 18, 8, x, 8, fill=DOT[st], outline="")  # slanted segments
        self.hide_at = time.time() + (hide_after or 20)  # in-progress messages are refreshed while the page is open; a stale one expires
        self.root.deiconify(); self.root.attributes("-topmost", True)

    def run(self): self.root.mainloop()
    def close(self): self.q.put(None)

if __name__ == "__main__":  # preview: python box.py
    import threading, time
    b = Box()
    def demo():
        time.sleep(.5)
        for h, l, s, k, st, ha in (("End of Match (1 of 4)", "Scanning team performance…", "Next: personal performance", "info", ("active", "todo", "todo", "todo"), 0),
                                   ("End of Match (1 of 4)", "Scanned · 20 elims · 8 assists · 10 deaths", "Next: personal performance", "ok", ("done", "todo", "todo", "todo"), 0),
                                   ("After Match (3 of 4)", "Scanning scoreboard…", "Next: progression", "info", ("done", "done", "active", "todo"), 0),
                                   ("Match saved · WIN", "Team Deathmatch · Monaco", "20 elims · 8 assists · 10 deaths · 2,912 dmg", "ok", ("done",) * 4, 4),
                                   ("Match saved · LOSS", "Team Deathmatch · Bernal", "Screens disagreed: kills", "err", ("done", "done", "skip", "done"), 3)):
            b.post(h, l, s, k, st, ha); time.sleep(2.2)
        for st in DOTC: b.state(st); time.sleep(1)
        time.sleep(1.5); b.close()
    threading.Thread(target=demo, daemon=True).start(); b.run()
