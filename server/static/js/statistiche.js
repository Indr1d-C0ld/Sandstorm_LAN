/* SandLAN – statistiche e storico */
"use strict";
(() => {
  const { $, $$, esc, api, toast } = SL;
  let meta, offset = 0, admin = false;
  const RES = { win: '<span class="pill ok">vittoria</span>', loss: '<span class="pill bad">sconfitta</span>',
    draw: '<span class="pill">pareggio</span>', unfinished: '<span class="pill warn">interrotta</span>' };
  const title = id => meta.game.scenarios.find(s => s.id === id)?.title || id || "–";
  const pct = b => b.wins + b.losses ? Math.round(100 * b.wins / (b.wins + b.losses)) + "%" : "–";

  async function loadStats() {
    const s = await api("/api/stats");
    const t = s.totals;
    const k = (v, l, cls = "") => `<div class="kpi ${cls}"><div class="v">${v}</div><div class="l">${l}</div></div>`;
    $("#totals").innerHTML = [k(t.matches, "partite"), k(SL.fmtDur(t.seconds), "tempo di gioco"), k(t.wins, "vittorie", "good"),
      k(t.losses, "sconfitte", "bad"), k(t.wins + t.losses ? Math.round(100 * t.wins / (t.wins + t.losses)) + "%" : "–", "% vittorie"),
      k(t.kills || "–", "tue uccisioni"), k(t.deaths || "–", "tue morti"), k(t.deaths ? (t.kills / t.deaths).toFixed(2) : "–", "rapporto U/M"),
      k(s.losses?.["1"] ?? 0, "caduti insorgenti", "ins"), k(s.losses?.["0"] ?? 0, "caduti sicurezza", "sec")].join("");
    $("#by-scen").innerHTML = s.by_scenario.map(b => `<tr><td>${esc(title(b.key))}</td><td class="num">${b.matches}</td><td class="num">${b.wins}</td><td class="num">${b.losses}</td><td class="num">${SL.fmtDur(b.seconds)}</td></tr>`).join("")
      || '<tr><td colspan="5" class="muted small">ancora nessuna partita</td></tr>';
    $("#by-mode").innerHTML = s.by_mode.map(b => `<tr><td>${esc(meta.game.modes[b.key]?.label || b.key)}</td><td class="num">${b.matches}</td><td class="num">${pct(b)}</td><td class="num">${SL.fmtDur(b.seconds)}</td></tr>`).join("")
      || '<tr><td colspan="4" class="muted small">–</td></tr>';
    $("#by-light").innerHTML = s.by_lighting.map(b => `<tr><td>${b.key === "Night" ? "notte" : "giorno"}</td><td class="num">${b.matches}</td><td class="num">${pct(b)}</td><td class="num">${SL.fmtDur(b.seconds)}</td></tr>`).join("")
      || '<tr><td colspan="4" class="muted small">–</td></tr>';
    const mine = s.weapons.length > 0, wl = (mine ? s.weapons : s.weapons_all || []).slice(0, 12);
    $("#weapons-note").textContent = mine ? "le tue uccisioni" : "tutte le uccisioni in battaglia, bot compresi";
    $("#weapons").innerHTML = wl.map(w => `<tr><td class="mono">${esc(w.weapon)}</td><td class="num">${w.kills}</td></tr>`).join("")
      || '<tr><td class="muted small">nessun dato</td></tr>';
    SL.barChart($("#days"), s.days.map(d => ({ label: d.day.slice(8, 10) + "/" + d.day.slice(5, 7), value: d.minutes })));
  }

  async function loadMatches(reset) {
    if (reset) { offset = 0; $("#matches").innerHTML = ""; }
    const d = await api(`/api/history?limit=30&offset=${offset}`);
    offset += d.matches.length;
    $("#more").classList.toggle("hidden", d.matches.length < 30);
    const rows = d.matches.map(m => {
      const caps = (m.objectives || []).filter(o => o.to === (m.settings?.human_team ?? 1)).length;
      return `<tr><td class="nowrap">${SL.fmtDate(m.started)}</td><td>${esc(title(m.scenario))}${m.lighting === "Night" ? ' <span class="badge night">notte</span>' : ""}</td>
        <td>${RES[m.result] || esc(m.result)}</td><td class="num">${SL.fmtDur(m.ended - m.started)}</td><td class="num">${m.bots_peak ?? "–"}</td>
        <td class="num">${caps}</td><td class="num">${m.tick_avg ?? "–"} / ${m.tick_min ?? "–"}</td>
        <td class="actions"><button class="small" data-open="${m.id}">Dettagli</button>${admin ? ` <button class="small ghost" data-del="${m.id}">✕</button>` : ""}</td></tr>`;
    }).join("");
    $("#matches").insertAdjacentHTML("beforeend", rows || (reset ? '<tr><td colspan="8" class="muted small">ancora nessuna partita registrata</td></tr>' : ""));
    $$("[data-open]").forEach(b => b.onclick = () => openMatch(b.dataset.open));
    $$("[data-del]").forEach(b => b.onclick = async () => {
      if (!confirm("Eliminare questa partita dallo storico?")) return;
      await api("/api/admin/history/" + b.dataset.del, { method: "DELETE" }); loadMatches(true); loadStats();
    });
  }

  async function openMatch(id) {
    const m = await api("/api/history/" + id);
    $("#detail").classList.remove("hidden");
    $("#d-title").textContent = `${title(m.scenario)} · ${SL.fmtDate(m.started)}`;
    const k = (v, l) => `<div class="kpi"><div class="v">${v}</div><div class="l">${l}</div></div>`;
    $("#d-kpis").innerHTML = [k(RES[m.result] ? m.result === "win" ? "vittoria" : m.result === "loss" ? "sconfitta" : m.result : "–", "esito"),
      k(SL.fmtDur(m.ended - m.started), "durata"), k(m.bots_peak ?? "–", "bot max"), k(m.humans_peak ?? "–", "umani max"),
      k(m.tick_avg ?? "–", "tick medio"), k(m.tick_min ?? "–", "tick minimo"), k(m.cpu_avg != null ? Math.round(m.cpu_avg) + "%" : "–", "CPU media"),
      k(m.kills?.human_kills ?? "–", "tue uccisioni"), k(m.kills?.losses?.["1"] ?? "–", "caduti insorgenti"),
      k(m.kills?.losses?.["0"] ?? "–", "caduti sicurezza")].join("");
    $("#d-rounds").innerHTML = (m.rounds || []).map(r => `<tr><td>round ${r.round}</td><td>${r.winner != null ? "vinto da " + esc(SL.TEAM[r.winner] || r.winner) : "–"}</td><td class="muted small">${esc(r.reason || "")}</td></tr>`).join("")
      || '<tr><td class="muted small">nessun round registrato</td></tr>';
    $("#d-settings").textContent = JSON.stringify(m.settings, null, 1);
    $("#d-events").innerHTML = (m.events || []).filter(e => e.kind !== "rcon").map(e => `<div class="ev ${e.kind}"><time>${SL.fmtTime(e.t)}</time><span>${esc(e.text)}</span></div>`).join("")
      || '<span class="muted small">nessun evento</span>';
    $("#detail").scrollIntoView({ behavior: "smooth" });
  }
  $("#d-close").onclick = () => $("#detail").classList.add("hidden");
  $("#more").onclick = () => loadMatches(false);

  (async () => {
    meta = await SL.meta();
    admin = (await api("/api/whoami")).admin;
    await Promise.all([loadStats(), loadMatches(true)]);
    new SL.LiveSocket(m => { if (m.t === "history_changed") { loadStats(); loadMatches(true); } });
  })().catch(e => toast(e.message, "err"));
})();
