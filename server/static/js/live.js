/* SandLAN – pagina Live */
"use strict";
(() => {
  const { $, esc } = SL;
  let status = null, live = null, metrics = [], meta = null, connect = "";

  function tickClass(t) { return t == null ? "" : t >= 50 ? "good" : t >= 30 ? "warn" : "bad"; }

  function render() {
    const st = status?.state || "stopped";
    $("#st").className = "pill " + (st === "running" ? "live" : SL.STATE_CLS[st] || "");
    $("#st").textContent = st === "running" ? "in diretta" : SL.STATE_TXT[st] || st;
    $("#st-sub").textContent = status?.started_at && status.running ? "acceso da " + SL.fmtDur(Date.now() / 1000 - status.started_at) : "";
    $("#connect").textContent = status?.running ? `open ${connect}` : "–";
    const lv = live || {};
    const sc = meta && lv.scenario ? meta.game.scenarios.find(s => s.id === lv.scenario) : null;
    if (status?.running && lv.scenario) {
      $("#title").textContent = lv.map_title || lv.scenario;
      $("#tags").innerHTML = SL.scenarioTags(sc, { mode_label: lv.mode_label, coop: lv.coop, lighting: lv.lighting,
        hardcore: lv.mode === "INSCheckpointHardcoreGameMode" });
      $("#sub").textContent = [SL.MATCH_TXT[lv.match_state] || lv.match_state, lv.round ? `round ${lv.round}` : "",
        lv.coop ? "cooperativa contro i bot" : "versus con bot"].filter(Boolean).join(" · ");
    } else {
      $("#title").textContent = status?.running ? "Caricamento…" : "Server spento";
      $("#tags").innerHTML = "";
      $("#sub").textContent = status?.running ? "" : "L'amministratore lo avvia dal pannello quando serve.";
    }
    $("#k-humans").textContent = status?.running ? lv.humans ?? "–" : "–";
    $("#k-bots").textContent = status?.running ? lv.bots ?? "–" : "–";
    $("#k-tick").textContent = lv.tick ?? "–";
    $("#kc-tick").className = "kpi " + tickClass(lv.tick);
    $("#k-cpu").textContent = lv.cpu != null ? Math.round(lv.cpu) + "%" : "–";
    $("#k-ram").textContent = lv.rss_mb != null ? (lv.rss_mb / 1024).toFixed(1) + " GB" : "–";
    $("#k-time").textContent = lv.since && status?.running ? SL.fmtClock(Date.now() / 1000 - lv.since) : "–";
    const loss = lv.losses || {};
    $("#k-loss-ins").textContent = status?.running && lv.scenario ? loss["1"] ?? 0 : "–";
    $("#k-loss-sec").textContent = status?.running && lv.scenario ? loss["0"] ?? 0 : "–";
    const objs = lv.objectives || [];
    $("#objs").innerHTML = objs.length ? objs.map(o => `<span class="obj t${o.owner}" title="${esc(SL.TEAM[o.owner] || o.owner)}">${esc(o.name.replace(/^O[CD]/, "").replace(/^Checkpoint_|^Push/, ""))}</span>`).join("")
      : '<span class="muted small">nessuno scenario in corso</span>';
    const pl = lv.players || [];
    $("#players").innerHTML = pl.length ? pl.map(p => `<tr><td>${esc(p.name)}</td><td class="num">${p.score}</td></tr>`).join("")
      : `<tr><td colspan="2" class="muted small">nessun giocatore collegato</td></tr>`;
    $("#bots-line").textContent = status?.running ? `${lv.bots ?? 0} bot` : "";
  }

  function addEvent(ev, prepend = true) {
    const box = $("#feed");
    if (box.firstElementChild && box.firstElementChild.tagName === "SPAN") box.innerHTML = "";
    const d = document.createElement("div");
    d.className = "ev " + ev.kind;
    d.innerHTML = `<time>${SL.fmtTime(ev.t)}</time><span>${esc(ev.text)}</span>`;
    if (prepend) box.prepend(d); else box.append(d);
    while (box.children.length > 200) box.lastElementChild.remove();
  }

  function chart() {
    const ms = metrics.slice(-400);
    SL.lineChart($("#chart"), [
      { values: ms.map(m => [m.t, m.tick]), color: "var(--accent)" },
      { values: ms.map(m => [m.t, m.cpu]), color: "var(--olive)" },
      { values: ms.map(m => [m.t, m.bots]), color: "#c06a5a" },
    ], { bands: [{ v: 60, color: "#3d4a2a" }] });
  }

  async function init() {
    meta = await SL.meta().catch(() => null);
    const s = await SL.api("/api/state");
    status = s.status; live = s.live; connect = s.connect; metrics = s.metrics || [];
    $("#feed").innerHTML = "";
    (s.events || []).filter(e => e.kind !== "rcon").sort((a, b) => b.t - a.t).forEach(e => addEvent(e, false));
    if (!s.events?.length) $("#feed").innerHTML = '<span class="muted small">Gli eventi della partita compaiono qui.</span>';
    render(); chart();
    $("#connect").onclick = () => status?.running && SL.copyText(`open ${connect}`);
    new SL.LiveSocket(m => {
      if (m.t === "snapshot") { status = m.status; live = m.live; }
      else if (m.t === "status") status = m.status;
      else if (m.t === "live") live = m.live;
      else if (m.t === "event") { if (m.event.kind !== "rcon") addEvent(m.event); return; }
      else if (m.t === "metric") { metrics.push(m.m); if (metrics.length > 1200) metrics.shift(); chart(); return; }
      else return;
      render();
    });
    setInterval(render, 1000);
    window.addEventListener("resize", chart);
  }
  init().catch(e => SL.toast(e.message, "err"));
})();
