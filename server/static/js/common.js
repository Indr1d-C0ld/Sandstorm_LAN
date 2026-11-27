/* SandLAN – funzioni comuni a tutte le pagine */
"use strict";

const SL = (() => {
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  async function api(path, opts = {}) {
    const o = { method: opts.method || (opts.body !== undefined ? "POST" : "GET"), headers: {}, credentials: "same-origin" };
    if (opts.body !== undefined) { o.body = JSON.stringify(opts.body); o.headers["Content-Type"] = "application/json"; }
    let r;
    try { r = await fetch(path, o); } catch (e) { throw new Error("pannello non raggiungibile"); }
    const ct = r.headers.get("Content-Type") || "";
    const data = ct.includes("json") ? await r.json() : await r.text();
    if (!r.ok) { const err = new Error((data && data.error) || `errore ${r.status}`); err.status = r.status; throw err; }
    return data;
  }

  function toast(msg, kind = "ok", ms = 3800) {
    let box = $("#toasts");
    if (!box) { box = document.createElement("div"); box.id = "toasts"; document.body.appendChild(box); }
    const t = document.createElement("div");
    t.className = "toast" + (kind === "err" ? " err" : "");
    t.textContent = msg;
    box.appendChild(t);
    setTimeout(() => { t.style.transition = "opacity .3s"; t.style.opacity = "0"; setTimeout(() => t.remove(), 300); }, ms);
  }

  let metaP = null;
  const meta = () => metaP || (metaP = api("/api/meta").catch(e => { metaP = null; throw e; }));

  const STATE_TXT = { stopped: "spento", starting: "in avvio", running: "in esecuzione", stopping: "in arresto", crashed: "terminato con errore" };
  const STATE_CLS = { stopped: "", starting: "warn", running: "ok", stopping: "warn", crashed: "bad" };
  const MATCH_TXT = { WaitingToStart: "in attesa", GameStarting: "partita in avvio", PreRound: "preparazione",
    RoundActive: "combattimento", RoundWon: "round concluso", PostRound: "fine round", PostGame: "fine partita",
    WaitingPostMatch: "fine partita", LeavingMap: "cambio mappa", LoadingAssets: "caricamento", EnteringMap: "caricamento" };
  const TEAM = { 0: "Sicurezza", 1: "Insorgenti", 255: "neutrale" };

  const pad = n => String(n).padStart(2, "0");
  function fmtClock(sec) {
    if (sec == null || !isFinite(sec)) return "--:--";
    sec = Math.max(0, Math.floor(sec));
    const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    return (h ? h + ":" + pad(m) : m) + ":" + pad(s);
  }
  const fmtTime = ts => { const d = new Date(ts * 1000); return pad(d.getHours()) + ":" + pad(d.getMinutes()) + ":" + pad(d.getSeconds()); };
  function fmtDate(ts) {
    const d = new Date(ts * 1000);
    return d.toLocaleDateString("it-IT", { day: "2-digit", month: "2-digit", year: "numeric" }) + " " + pad(d.getHours()) + ":" + pad(d.getMinutes());
  }
  function fmtDur(sec) {
    if (!sec) return "–";
    const m = Math.round(sec / 60);
    return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${pad(m % 60)} min`;
  }

  class LiveSocket {
    constructor(onMsg) { this.onMsg = onMsg; this.delay = 500; this.connect(); }
    connect() {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      let ws;
      try { ws = new WebSocket(`${proto}://${location.host}/ws`); } catch (e) { this.retry(); return; }
      this.ws = ws; setConn("connecting");
      ws.onopen = () => { this.delay = 500; setConn("open"); };
      ws.onmessage = ev => { let m; try { m = JSON.parse(ev.data); } catch (e) { return; } this.onMsg(m); };
      ws.onclose = () => { setConn("closed"); this.retry(); };
      ws.onerror = () => { try { ws.close(); } catch (e) {} };
    }
    retry() { setTimeout(() => this.connect(), this.delay); this.delay = Math.min(5000, this.delay * 1.6); }
  }

  function setConn(state) {
    const el = $("#conn");
    if (!el) return;
    el.querySelector(".dot").className = "dot " + (state === "open" ? "ok" : state === "connecting" ? "warn" : "bad");
    el.querySelector(".txt").textContent = state === "open" ? "in diretta" : state === "connecting" ? "connessione…" : "disconnesso";
  }

  const NAV = [["/", "Live"], ["/battaglie", "Battaglie"], ["/statistiche", "Statistiche"], ["/guida", "Guida"], ["/admin", "Admin"]];
  function header() {
    const el = $("#topbar");
    if (!el) return;
    const p = location.pathname.replace(/\/$/, "") || "/";
    el.className = "topbar";
    el.innerHTML = `<a class="brand" href="/"><span class="logo">SAND</span>LAN</a><nav>` +
      NAV.map(([h, t]) => `<a href="${h}" class="${h === p ? "active" : ""}">${t}</a>`).join("") +
      `</nav><div class="conn" id="conn"><span class="dot"></span><span class="txt">connessione…</span></div>`;
  }
  document.addEventListener("DOMContentLoaded", header);

  function copyText(t) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(t).then(() => toast("Copiato negli appunti"));
    const ta = document.createElement("textarea"); ta.value = t; document.body.appendChild(ta); ta.select();
    try { document.execCommand("copy"); toast("Copiato negli appunti"); } catch (e) { toast("Copia non riuscita", "err"); }
    ta.remove();
  }

  /* Grafico a linee SVG: series = [{values:[[t,v]...], color, max?}] con asse temporale comune */
  function lineChart(svg, series, opts = {}) {
    const W = svg.clientWidth || 600, H = svg.clientHeight || 150, pl = 34, pr = 8, pt = 8, pb = 18;
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    const all = series.flatMap(s => s.values.filter(p => p[1] != null));
    if (!all.length) { svg.innerHTML = `<text x="${W / 2}" y="${H / 2}" text-anchor="middle">nessun dato</text>`; return; }
    const t0 = Math.min(...all.map(p => p[0])), t1 = Math.max(...all.map(p => p[0]), t0 + 1);
    const ymax = opts.max || Math.max(...all.map(p => p[1]), 1) * 1.1;
    const x = t => pl + (t - t0) / (t1 - t0) * (W - pl - pr), y = v => H - pb - Math.min(v, ymax) / ymax * (H - pt - pb);
    let g = '<g class="grid">';
    for (let i = 0; i <= 4; i++) {
      const v = ymax * i / 4, yy = y(v);
      g += `<line x1="${pl}" x2="${W - pr}" y1="${yy}" y2="${yy}"/><text x="${pl - 4}" y="${yy + 3}" text-anchor="end">${Math.round(v)}</text>`;
    }
    g += `</g><text x="${pl}" y="${H - 4}">${fmtTime(t0)}</text><text x="${W - pr}" y="${H - 4}" text-anchor="end">${fmtTime(t1)}</text>`;
    (opts.bands || []).forEach(b => { g += `<line x1="${pl}" x2="${W - pr}" y1="${y(b.v)}" y2="${y(b.v)}" stroke="${b.color}" stroke-dasharray="4 4"/>`; });
    for (const s of series) {
      let d = "", pen = false;
      for (const [t, v] of s.values) {
        if (v == null) { pen = false; continue; }
        d += (pen ? "L" : "M") + x(t).toFixed(1) + "," + y(v).toFixed(1); pen = true;
      }
      g += `<path d="${d}" fill="none" stroke="${s.color}" stroke-width="1.6" stroke-linejoin="round"/>`;
    }
    svg.innerHTML = g;
  }

  /* Grafico a barre SVG: items = [{label, value}] */
  function barChart(svg, items, opts = {}) {
    const W = svg.clientWidth || 600, H = svg.clientHeight || 120, pl = 34, pr = 8, pt = 8, pb = 18;
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    if (!items.length) { svg.innerHTML = `<text x="${W / 2}" y="${H / 2}" text-anchor="middle">nessun dato</text>`; return; }
    const max = Math.max(...items.map(i => i.value), 1) * 1.1, n = items.length;
    const bw = Math.max(2, Math.min(28, (W - pl - pr) / n - 3)), step = (W - pl - pr) / n;
    const y = v => H - pb - v / max * (H - pt - pb);
    let g = '<g class="grid">';
    for (let i = 0; i <= 4; i++) { const v = max * i / 4; g += `<line x1="${pl}" x2="${W - pr}" y1="${y(v)}" y2="${y(v)}"/><text x="${pl - 4}" y="${y(v) + 3}" text-anchor="end">${Math.round(v)}</text>`; }
    g += "</g>";
    const every = Math.ceil(n / 10);
    items.forEach((it, i) => {
      const x = pl + i * step + (step - bw) / 2;
      g += `<rect x="${x.toFixed(1)}" y="${y(it.value).toFixed(1)}" width="${bw.toFixed(1)}" height="${(H - pb - y(it.value)).toFixed(1)}" rx="2" fill="${opts.color || "var(--accent)"}"><title>${esc(it.label)}: ${it.value}</title></rect>`;
      if (i % every === 0) g += `<text x="${(x + bw / 2).toFixed(1)}" y="${H - 4}" text-anchor="middle">${esc(it.label)}</text>`;
    });
    svg.innerHTML = g;
  }

  function scenarioTags(s, extra = {}) {
    const t = [];
    if (extra.mode_label) t.push(`<span class="badge ${extra.coop ? "coop" : ""}">${esc(extra.mode_label)}</span>`);
    if (s && s.side === "insurgents") t.push('<span class="badge ins">insorgenti</span>');
    if (s && s.side === "security") t.push('<span class="badge sec">sicurezza</span>');
    if (extra.lighting === "Night") t.push('<span class="badge night">notte</span>');
    if (extra.hardcore) t.push('<span class="badge hc">hardcore</span>');
    return t.join(" ");
  }

  return { $, $$, esc, api, toast, meta, STATE_TXT, STATE_CLS, MATCH_TXT, TEAM, fmtClock, fmtTime, fmtDate, fmtDur,
    LiveSocket, setConn, copyText, lineChart, barChart, scenarioTags };
})();
