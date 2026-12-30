// reads window.FINALS from data.js (written next to this page by the tracker); no server, works from file://
"use strict";
const $ = id => document.getElementById(id);
const COLS = [["ts", "When"], ["mode", "Mode"], ["map", "Map"], ["result", "Result"], ["place", "Place"], ["rs_delta", "RS ±"], ["kills", "K"], ["deaths", "D"], ["assists", "A"], ["kd", "K/D"],
  ["damage", "Damage"], ["combat", "Combat"], ["support", "Support"], ["objective", "Obj"], ["revives", "Rev"], ["xp", "XP"], ["fans", "Fans"], ["note", "Note"]];
const state = { sort: "ts", dir: -1, generated: 0 };
const esc = v => String(v == null ? "" : v).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);  // match text comes from OCR: never raw HTML
const fmt = v => (v == null ? "" : v.toLocaleString());
const signed = v => (v > 0 ? "+" : "") + v.toLocaleString();
const kd = m => (m.kills == null || m.deaths == null ? null : m.deaths ? m.kills / m.deaths : m.kills);  // unread stays empty, never 0
const matches = () => (window.FINALS && window.FINALS.matches || []).map(m => ({ ...m, kd: kd(m) }));
const when = (m, o) => new Date(m.ts * 1000).toLocaleString([], o || { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
const letter = r => (r === "win" ? "W" : r === "loss" ? "L" : "·");
const record = rows => [rows.filter(m => m.result === "win").length, rows.filter(m => m.result === "loss").length];
const read = (rows, k) => rows.map(m => m[k]).filter(v => v != null);  // averages use the read values only
const mean = v => v.reduce((a, b) => a + b, 0) / v.length;
const ratio = rows => { const b = rows.filter(m => m.kd != null), d = b.reduce((a, m) => a + m.deaths, 0), k = b.reduce((a, m) => a + m.kills, 0); return b.length ? (d ? k / d : k) : null; };

function fillSelect(sel, label, values) {
  const cur = sel.value; sel.innerHTML = `<option value="">${label}</option>` + [...new Set(values.filter(Boolean))].sort().map(v => `<option value="${esc(v)}">${esc(v)}</option>`).join("");
  sel.value = [...sel.options].some(o => o.value === cur) ? cur : "";
}

function filtered(all) {
  const days = +$("f-range").value, cut = days ? (days === 1 ? new Date().setHours(0, 0, 0, 0) / 1000 : Date.now() / 1000 - days * 86400) : 0;
  const [mode, map, res] = [$("f-mode").value, $("f-map").value, $("f-result").value];
  return all.filter(m => m.ts >= cut && (!mode || m.mode === mode) && (!map || m.map === map) && (!res || m.result === res));
}

// figures, banner and chart take rows oldest first
function figures(rows) {
  const n = rows.length, last = rows[n - 1];
  let streak = 0; while (streak < n && rows[n - 1 - streak].result === last.result) streak++;
  const [w, l] = record(rows), [w10, l10] = record(rows.slice(-10)), r = ratio(rows);
  const ranked = read(rows, "rs_delta"), places = read(rows, "place").filter(p => p > 0);
  const f = [["Streak", letter(last.result) + streak], ["Last 10", `${w10}–${l10}`], ["Win rate", w + l ? Math.round(100 * w / (w + l)) + "%" : "–", `of ${n} matches`], ["K/D", r == null ? "–" : r.toFixed(2)]];
  if (ranked.length) f.push(["Avg RS", signed(Math.round(mean(ranked)))]);
  if (places.length) f.push(["Avg placement", mean(places).toFixed(1)]);
  $("figs").innerHTML = f.map(([k, v, sub]) => `<div class="fig"><small>${k}</small><b>${v}</b> <span>${sub || ""}</span></div>`).join("");
}

// the latest match; a full bar is the best match shown, the white mark the average
function banner(rows) {
  const m = rows[rows.length - 1], r = m.result, ranked = m.mode === "Ranked Cashout" || m.rs_delta != null;
  const meter = (name, key) => {
    const all = read(rows, key), v = m[key], best = Math.max(1, ...all), avg = all.length ? mean(all) : null, d = v == null ? 0 : Math.round(v - avg);
    return `<div class="meter"><span>${name}</span><i>${v == null ? "" : `<u style="width:${100 * v / best}%"></u>`}${avg == null ? "" : `<s style="left:${100 * avg / best}%"></s>`}</i><b>${v == null ? "–" : fmt(v)}</b><em class="${d > 0 ? "up" : d < 0 ? "down" : ""}">${v == null ? "" : signed(d)}</em></div>`;
  };
  const rank = [m.place ? `Placed ${m.place}` : "", m.rs_delta == null ? "Rank score not read" : `RS ${signed(m.rs_delta)}` + (m.rs ? ` · now ${fmt(m.rs)}` : "")].filter(Boolean).join(" · ");
  $("banner").innerHTML = `<div class="flag ${esc(r)}"><b>${r === "win" || r === "loss" ? r : m.place ? "#" + esc(m.place) : "Played"}</b><strong>${esc(m.map || "Unknown map")}</strong><span>${esc(m.mode || "Unknown mode")} · ${when(m)}</span></div>
    <div class="stats"><div class="kda"><b>${[m.kills, m.deaths, m.assists].map(v => (v == null ? "–" : esc(v))).join(" / ")}</b><span>elims / deaths / assists</span>${ranked ? `<mark>${esc(rank)}</mark>` : ""}</div>
    ${meter("Elims", "kills")}${meter("Damage", "damage")}${meter("Combat", "combat")}<small>Full bar is your best match. White mark is your average.</small></div>`;
}

// K/D of the last 30, grouped by day; the dashed line is the K/D of everything shown
function chart(rows) {
  const r = rows.slice(-30), top = Math.max(2, Math.ceil(Math.max(...r.map(m => m.kd || 0)))), step = Math.ceil(top / 5), line = ratio(rows);
  const days = [];
  for (const m of r) { const d = when(m, { month: "short", day: "numeric" }); if (!days.length || days[days.length - 1][0] !== d) days.push([d, []]); days[days.length - 1][1].push(m); }
  let grid = ""; for (let v = 0; v <= top; v += step) grid += `<div class="grid" style="bottom:calc(var(--h) * ${v / top})"><span>${v}</span></div>`;
  const bar = m => {
    const t = esc(`${m.map || "Unknown map"}, ${m.result}, K/D ${m.kd == null ? "not read" : m.kd.toFixed(2)}, ${when(m)}`);
    return `<button class="${esc(m.result)}" style="height:${m.kd == null ? 0 : Math.max(2, 100 * m.kd / top)}%" title="${t}" data-tip="${t}" aria-label="${t}"></button>`;
  };
  const day = ([d, ms]) => { const [w, l] = record(ms); return `<div class="day" style="flex:${ms.length}"><div class="bars">${ms.map(bar).join("")}</div><div class="letters">${ms.map(m => `<span class="${esc(m.result)}">${letter(m.result)}</span>`).join("")}</div><div class="date">${d} · ${w}–${l}</div></div>`; };
  $("chart").innerHTML = `<div class="chart-head"><h3>K/D, last ${r.length} matches</h3><span id="tip">${line == null ? "" : `Dashed line: your K/D of ${line.toFixed(2)}. `}Point at a bar for its match.</span></div>
    <div class="scroll"><div class="plot">${grid}${line == null ? "" : `<div class="grid avg" style="bottom:calc(var(--h) * ${Math.min(1, line / top)})"></div>`}${days.map(day).join("")}</div></div>`;
}

function table(rows) {
  const k = state.sort, d = state.dir;
  rows = [...rows].sort((a, b) => (a[k] > b[k] ? 1 : a[k] < b[k] ? -1 : 0) * d);
  $("t").tHead.innerHTML = "<tr>" + COLS.map(([key, name]) => `<th data-k="${key}" tabindex="0">${name}${key === k ? (d > 0 ? " ▲" : " ▼") : ""}</th>`).join("") + "</tr>";
  $("t").tBodies[0].innerHTML = rows.map(m => "<tr>" + COLS.map(([key]) => {
    const v = m[key];
    if (key === "ts") return `<td class="dim">${when(m)}</td>`;
    if (key === "result") return `<td><span class="badge ${esc(v)}">${esc(v)}</span></td>`;
    if (key === "kd") return `<td>${v == null ? "" : v.toFixed(2)}</td>`;
    if (key === "rs_delta") return `<td class="${v > 0 ? "up" : v < 0 ? "down" : ""}">${v == null ? "" : signed(v)}</td>`;
    if (key === "note") return `<td class="note" title="${esc(v)}">${esc(v)}</td>`;
    return `<td>${typeof v === "number" ? (key === "place" && !v ? "" : fmt(v)) : esc(v)}</td>`;
  }).join("") + "</tr>").join("");
}

function render() {
  const all = matches(); fillSelect($("f-mode"), "Any mode", all.map(m => m.mode)); fillSelect($("f-map"), "Any map", all.map(m => m.map));
  const rows = filtered(all).sort((a, b) => a.ts - b.ts);
  $("figs").hidden = $("banner").hidden = $("chart").hidden = !rows.length;
  if (rows.length) { figures(rows); banner(rows); chart(rows); }
  table(rows);
  $("empty").hidden = rows.length > 0;
  $("empty").textContent = !window.FINALS ? "No data.js next to this page yet. It is written when the first match is saved." : all.length ? "No matches for these filters." : "No matches yet. Play one and it shows up here by itself.";
  $("updated").textContent = window.FINALS ? "Updated " + new Date(window.FINALS.generated * 1000).toLocaleTimeString() : "";
  state.generated = window.FINALS ? window.FINALS.generated : 0;
}

const sortBy = e => { const k = e.target.dataset.k; if (!k || (e.type === "keydown" && e.key !== "Enter")) return; state.dir = state.sort === k ? -state.dir : -1; state.sort = k; render(); };
$("t").tHead.addEventListener("click", sortBy);
$("t").tHead.addEventListener("keydown", sortBy);
const tip = e => { if (e.target.dataset.tip) $("tip").textContent = e.target.dataset.tip; };
$("chart").addEventListener("mouseover", tip);
$("chart").addEventListener("focusin", tip);
["f-range", "f-mode", "f-map", "f-result"].forEach(id => $(id).addEventListener("change", render));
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
