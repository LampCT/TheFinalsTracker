// reads window.FINALS from data.js (written next to this page by the tracker); no server, works from file://
"use strict";
const $ = id => document.getElementById(id);
const COLS = [["ts", "When"], ["mode", "Mode"], ["map", "Map"], ["result", "Result"], ["place", "Place"], ["rs_delta", "RS ±"], ["kills", "K"], ["deaths", "D"], ["assists", "A"], ["kd", "K/D"],
  ["damage", "Damage"], ["combat", "Combat"], ["support", "Support"], ["objective", "Obj"], ["revives", "Rev"], ["xp", "XP"], ["fans", "Fans"], ["note", "Note"]];
const state = { sort: "ts", dir: -1, generated: 0 };
const esc = v => String(v == null ? "" : v).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);  // match text comes from OCR: never raw HTML
const fmt = v => (v == null ? "" : v.toLocaleString());
const kd = m => (m.deaths ? m.kills / m.deaths : m.kills || 0);
const matches = () => (window.FINALS && window.FINALS.matches || []).map(m => ({ ...m, kd: kd(m) }));

function fillSelect(sel, label, values) {
  const cur = sel.value; sel.innerHTML = `<option value="">${label}</option>` + [...new Set(values.filter(Boolean))].sort().map(v => `<option value="${esc(v)}">${esc(v)}</option>`).join("");
  sel.value = [...sel.options].some(o => o.value === cur) ? cur : "";
}

function filtered(all) {
  const days = +$("f-range").value, cut = days ? (days === 1 ? new Date().setHours(0, 0, 0, 0) / 1000 : Date.now() / 1000 - days * 86400) : 0;
  const [mode, map, res] = [$("f-mode").value, $("f-map").value, $("f-result").value];
  return all.filter(m => m.ts >= cut && (!mode || m.mode === mode) && (!map || m.map === map) && (!res || m.result === res));
}

function tiles(rows) {
  const n = rows.length, w = rows.filter(m => m.result === "win").length, l = rows.filter(m => m.result === "loss").length, o = n - w - l;
  const read = k => rows.map(m => m[k]).filter(v => v != null);  // an unread number is empty, not 0: averages use the read ones only
  const avg = k => { const v = read(k); return v.length ? Math.round(v.reduce((a, b) => a + b, 0) / v.length) : "–"; };
  const both = rows.filter(m => m.kills != null && m.deaths != null), kills = both.reduce((a, m) => a + m.kills, 0), deaths = both.reduce((a, m) => a + m.deaths, 0);
  const ranked = rows.filter(m => m.rs_delta != null), rsSum = ranked.reduce((a, m) => a + m.rs_delta, 0);
  const t = [["Matches", n, ""], ["Record", `${w}–${l}${o ? ` (+${o})` : ""}`, w >= l ? "win" : "loss"], ["Win rate", w + l ? Math.round(100 * w / (w + l)) + "%" : "–", ""],
    ["K/D", deaths ? (kills / deaths).toFixed(2) : kills, ""], ["Avg elims", avg("kills"), ""], ["Avg damage", fmt(avg("damage")), ""], ["Avg combat", fmt(avg("combat")), ""]].concat(ranked.length ? [["Avg RS / match", (rsSum / ranked.length > 0 ? "+" : "") + (rsSum / ranked.length).toFixed(0), ""],
    ["Avg placement", (ranked.filter(m => m.place).reduce((a, m) => a + m.place, 0) / (ranked.filter(m => m.place).length || 1)).toFixed(1), ""]] : []);
  $("tiles").innerHTML = t.map(([k, v, c]) => `<div class="tile ${c}"><b>${v}</b><small>${k}</small></div>`).join("");
}

function trend(rows) {
  const r = [...rows].sort((a, b) => a.ts - b.ts).slice(-30);
  if (!r.length) { $("trend").hidden = true; return; } $("trend").hidden = false;
  // drawn at the card's real width in pixels: a fixed viewBox stretched to fit squashed the dots and the labels
  const W = Math.max(200, ($("trend").clientWidth || 0) - 32), H = 120, L = 28, top = 10, bot = 16;
  const max = Math.max(1, ...r.map(m => m.kd)), y = v => top + (1 - v / max) * (H - top - bot);
  const x = i => (r.length > 1 ? L + i * (W - L - 8) / (r.length - 1) : (W + L) / 2);
  const pts = r.map((m, i) => [x(i).toFixed(1), y(m.kd).toFixed(1)]);
  $("trend").innerHTML = `<h3>Recent form (last ${r.length})</h3><div class="form">${r.map(m => `<i class="${esc(m.result)}" title="${new Date(m.ts * 1000).toLocaleString()} · ${esc(m.result)}"></i>`).join("")}</div>
    <h3>K/D per match</h3><svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}"><line x1="${L}" x2="${W}" y1="${y(1)}" y2="${y(1)}"/>
    <text x="0" y="${top + 4}">${max.toFixed(1)}</text><text x="0" y="${y(1) + 4}">1.0</text><text x="0" y="${H - bot + 4}">0</text>
    <polyline points="${pts.map(p => p.join(",")).join(" ")}"/>${pts.map((p, i) => `<circle cx="${p[0]}" cy="${p[1]}" r="3.5"><title>${new Date(r[i].ts * 1000).toLocaleDateString()} · K/D ${r[i].kd.toFixed(2)}</title></circle>`).join("")}</svg>`;
}

function table(rows) {
  const k = state.sort, d = state.dir;
  rows = [...rows].sort((a, b) => (a[k] > b[k] ? 1 : a[k] < b[k] ? -1 : 0) * d);
  $("t").tHead.innerHTML = "<tr>" + COLS.map(([key, name]) => `<th data-k="${key}">${name}${key === k ? (d > 0 ? " ▲" : " ▼") : ""}</th>`).join("") + "</tr>";
  $("t").tBodies[0].innerHTML = rows.map(m => "<tr>" + COLS.map(([key]) => {
    const v = m[key];
    if (key === "ts") return `<td class="dim">${new Date(v * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}</td>`;
    if (key === "result") return `<td><span class="badge ${esc(v)}">${esc(v)}</span></td>`;
    if (key === "kd") return `<td>${v.toFixed(2)}</td>`;
    if (key === "rs_delta") return `<td class="${v > 0 ? "up" : v < 0 ? "down" : ""}">${v == null ? "" : (v > 0 ? "+" : "") + v}</td>`;
    if (key === "note") return `<td class="note" title="${esc(v)}">${esc(v)}</td>`;
    return `<td>${typeof v === "number" ? (key === "place" && !v ? "" : fmt(v)) : esc(v)}</td>`;
  }).join("") + "</tr>").join("");
  $("empty").hidden = rows.length > 0;
  $("empty").textContent = window.FINALS ? "No matches yet. Play one and it appears here." : "No data.js next to this page yet. It is written when the first match is saved.";
}

function render() {
  const all = matches(); fillSelect($("f-mode"), "Any mode", all.map(m => m.mode)); fillSelect($("f-map"), "Any map", all.map(m => m.map));
  const rows = filtered(all); tiles(rows); trend(rows); table(rows);
  $("updated").textContent = window.FINALS ? "Updated " + new Date(window.FINALS.generated * 1000).toLocaleTimeString() : "";
  state.generated = window.FINALS ? window.FINALS.generated : 0;
}

$("t").tHead.addEventListener("click", e => { const k = e.target.dataset.k; if (!k) return; state.dir = state.sort === k ? -state.dir : -1; state.sort = k; render(); });
["f-range", "f-mode", "f-map", "f-result"].forEach(id => $(id).addEventListener("change", render));
let resizing; window.addEventListener("resize", () => { clearTimeout(resizing); resizing = setTimeout(render, 100); });  // the graph follows the window width
$("csv").addEventListener("click", () => {
  const rows = filtered(matches()), keys = ["ts", "mode", "map", "result", "place", "rs_delta", "kills", "deaths", "assists", "damage", "combat", "support", "objective", "revives", "xp", "fans", "note"];
  const q = v => `"${String(v == null ? "" : v).replace(/"/g, '""')}"`;
  const a = Object.assign(document.createElement("a"), { download: "finals-matches.csv", href: URL.createObjectURL(new Blob([[keys.join(",")].concat(rows.map(m => keys.map(k => q(k === "ts" ? new Date(m.ts * 1000).toISOString() : m[k])).join(","))).join("\n")], { type: "text/csv" })) });
  a.click(); URL.revokeObjectURL(a.href);
});

// live: re-read data.js every few seconds (a script tag works on file://, fetch does not)
setInterval(() => {
  const s = document.createElement("script"); s.src = "data.js?t=" + Date.now();
  s.onload = () => { s.remove(); if ((window.FINALS ? window.FINALS.generated : 0) !== state.generated) render(); };
  s.onerror = () => s.remove(); document.head.appendChild(s);
}, 4000);
render();
