/* SandLAN – pagina Admin */
"use strict";
(() => {
  const { $, $$, esc, api, toast } = SL;
  let meta = null, S = null, server = null, status = null, live = null, metrics = [], sys = null, proc = null;
  let selScenario = null;
  const NOISE = /LogRcon: \S+ << (listplayers|listgamemodeproperties MatchState|gamemodeproperty (MatchState|LastWinningTeam))$|LogRcon: Accepted connection|Unable to equip|LogAI: Warning|LogStreaming|LogCosmetics|Cosmetic with id|GetComplexGroundTrace|LogSpawning|LogTemp|LogAudioCues|LogSoundscape/;

  // ------------------------------------------------------------------ utilità
  const clone = o => JSON.parse(JSON.stringify(o));
  const scen = id => meta.game.scenarios.find(s => s.id === id);
  const modeOf = (id, hc) => { const s = scen(id); if (!s) return null; return hc && s.mode === "INSCheckpointGameMode" ? "INSCheckpointHardcoreGameMode" : s.mode; };
  const isCoop = cls => !!meta.game.modes[cls]?.coop;
  const propDef = (cls, name) => (meta.game.modes[cls]?.props || []).find(p => p.name === name);
  function scopeProps(scope) {
    const sc = meta.game.scopes.find(x => x.id === scope);
    return sc ? sc.props : (meta.game.modes[scope]?.props || []);
  }
  function scopeDefault(scope, name) {
    const p = scopeProps(scope).find(x => x.name === name);
    return p ? p.default : "";
  }
  const getOv = (scope, name) => S.overrides?.[scope]?.[name];
  function setOv(scope, name, value) {
    S.overrides = S.overrides || {};
    if (value === null || value === undefined || value === "") {
      if (S.overrides[scope]) { delete S.overrides[scope][name]; if (!Object.keys(S.overrides[scope]).length) delete S.overrides[scope]; }
    } else (S.overrides[scope] = S.overrides[scope] || {})[name] = String(value);
  }
  function effective(cls, name) {
    const fam = isCoop(cls) ? "coop" : "versus";
    for (const sc of [cls, fam, "*"]) { const v = getOv(sc, name); if (v !== undefined) return v; }
    return propDef(cls, name)?.default;
  }
  async function busy(btn, fn) {
    const b = typeof btn === "string" ? $(btn) : btn;
    if (b) b.disabled = true;
    try { return await fn(); } catch (e) { toast(e.message, "err"); } finally { if (b) b.disabled = false; }
  }

  // ------------------------------------------------------------------ login
  async function checkLogin() {
    const w = await api("/api/whoami");
    $("#login").classList.toggle("hidden", w.admin);
    $("#app").classList.toggle("hidden", !w.admin);
    if (w.admin) await boot();
    else $("#login-pw").focus();
  }
  $("#login-form").addEventListener("submit", async e => {
    e.preventDefault();
    try { await api("/api/login", { body: { user: $("#login-user").value, password: $("#login-pw").value } }); location.reload(); }
    catch (err) { toast(err.message, "err"); $("#login-pw").select(); }
  });

  // ------------------------------------------------------------------ avvio
  async function loadSettings() {
    const d = await api("/api/admin/settings");
    S = clone(d.session); server = d.server;
    selScenario = S.scenario;
    renderAll(); renderPreview(d.preview);
  }
  async function boot() {
    meta = await SL.meta();
    const st = await api("/api/state");
    status = st.status; live = st.live; metrics = st.metrics || []; sys = st.sys;
    initFilters(); initTabs();
    await loadSettings();
    renderStatus(); renderLive(); renderDiag();
    const lg = await api("/api/admin/log?n=1500");
    lg.lines.forEach(addLog);
    new SL.LiveSocket(onMsg);
    setInterval(renderStatus, 1000);
  }
  function onMsg(m) {
    if (m.t === "snapshot") { status = m.status; live = m.live; renderStatus(); renderLive(); }
    else if (m.t === "status") { status = m.status; renderStatus(); }
    else if (m.t === "live") { live = m.live; renderLive(); }
    else if (m.t === "log") addLog(m.line);
    else if (m.t === "metric") { metrics.push(m.m); if (metrics.length > 2400) metrics.shift(); if (curTab === "diag") renderDiag(); }
    else if (m.t === "sys") { sys = m.sys; proc = m.proc || proc; if (curTab === "diag") renderSysKpis(); }
    else if (m.t === "settings") { /* un'altra scheda ha salvato: non sovrascrive le modifiche in corso */ }
  }

  let curTab = "partita";
  function initTabs() {
    $$("#tabs button").forEach(b => b.onclick = () => {
      curTab = b.dataset.tab;
      $$("#tabs button").forEach(x => x.classList.toggle("active", x === b));
      $$("[data-pane]").forEach(p => p.classList.toggle("hidden", p.dataset.pane !== curTab));
      if (curTab === "diag") { renderDiag(); refreshPreview(); }
      if (curTab === "log") scrollLog();
      if (curTab === "regole") renderRules();
    });
  }

  // ------------------------------------------------------------------ stato e pulsanti
  function renderStatus() {
    if (!status) return;
    const st = status.state;
    $("#st-proc").className = "pill " + (st === "running" ? "live" : SL.STATE_CLS[st] || "");
    $("#st-proc").textContent = SL.STATE_TXT[st] || st;
    const bits = [];
    if (status.running) bits.push(`PID ${status.pid ?? "…"}`, "acceso da " + SL.fmtDur(Date.now() / 1000 - status.started_at));
    if (live?.scenario_title) bits.push(live.scenario_title + (live.lighting === "Night" ? " (notte)" : ""));
    if (live?.tick) bits.push(`${live.tick} tick/s`);
    if (!status.installed) bits.push("server non trovato!");
    $("#st-info").textContent = bits.join(" · ");
    $("#btn-start").disabled = status.running || !status.installed;
    $("#btn-stop").disabled = !status.running;
    $("#btn-restart").disabled = !status.running;
    $("#restart-banner").classList.toggle("hidden", !status.restart_needed);
  }
  $("#btn-start").onclick = e => busy(e.target, async () => { await api("/api/admin/start", { body: {} }); toast("Server in avvio: pronto in circa 30 secondi"); });
  $("#btn-stop").onclick = e => { if (confirm("Fermare il server di gioco?")) busy(e.target, async () => { await api("/api/admin/stop", { body: {} }); toast("Server fermato"); }); };
  const doRestart = e => busy(e.target, async () => { await api("/api/admin/restart", { body: {} }); toast("Server riavviato"); });
  $("#btn-restart").onclick = doRestart; $("#btn-restart-2").onclick = doRestart;
  $("#btn-logout").onclick = async () => { await api("/api/logout", { body: {} }); location.reload(); };

  // ------------------------------------------------------------------ PARTITA
  function initFilters() {
    const modes = Object.entries(meta.game.modes).filter(([k]) => k !== "INSCheckpointHardcoreGameMode");
    $("#f-mode").innerHTML += modes.map(([k, v]) => `<option value="${k}">${esc(v.label)}</option>`).join("");
    $("#f-map").innerHTML += meta.game.maps.map(m => `<option value="${m.level}">${esc(m.title)}</option>`).join("");
    ["#f-mode", "#f-map", "#f-ins", "#f-text"].forEach(s => $(s).addEventListener("input", renderScenarios));
    $("#r-scope").innerHTML = meta.game.scopes.map(s => `<option value="${s.id}">${esc(s.label)}</option>`).join("") +
      Object.entries(meta.game.modes).map(([k, v]) => `<option value="${k}">${esc(v.label)}</option>`).join("");
    ["#r-scope", "#r-filter", "#r-only"].forEach(s => $(s).addEventListener("input", renderRules));
  }

  function renderAll() {
    renderScenarios(); renderMatchFields(); renderForces(); renderMutators(); renderRotation(); renderAI(); renderServer();
    if (curTab === "regole") renderRules();
  }

  function renderScenarios() {
    const fm = $("#f-mode").value, fl = $("#f-map").value, ins = $("#f-ins").checked, tx = $("#f-text").value.toLowerCase();
    const list = meta.game.scenarios.filter(s => (!fm || s.mode === fm) && (!fl || s.level === fl) &&
      (!ins || s.side !== "security") && (!tx || s.title.toLowerCase().includes(tx) || s.id.toLowerCase().includes(tx)));
    $("#scen-list").innerHTML = list.map(s => `<label class="${s.id === selScenario ? "on" : ""}"><input type="radio" name="scen" value="${s.id}" ${s.id === selScenario ? "checked" : ""}>
      <span class="grow">${esc(s.title)}</span></label>`).join("") || '<span class="muted small">nessuno scenario</span>';
    $$("#scen-list input").forEach(i => i.onchange = () => { selScenario = i.value; S.scenario = i.value; renderScenarios(); renderMatchFields(); renderForces(); });
    const cur = scen(S.scenario);
    $("#scen-current").textContent = cur ? "selezionato: " + cur.title : "";
  }

  function renderMatchFields() {
    $$('input[name="light"]').forEach(r => { r.checked = r.value === (S.lighting || "Day"); r.onchange = () => { S.lighting = r.value; }; });
    const cp = scen(S.scenario)?.mode === "INSCheckpointGameMode";
    $("#s-hardcore").disabled = !cp;
    $("#s-hardcore").checked = !!S.hardcore && cp;
    $("#s-hardcore").onchange = e => { S.hardcore = e.target.checked; renderForces(); };
    $("#s-maxp").value = S.maxplayers; $("#s-maxp").oninput = e => { S.maxplayers = +e.target.value || 1; updateEstimate(); };
    $("#s-pass").value = S.game_password || ""; $("#s-pass").oninput = e => { S.game_password = e.target.value; };
    $("#s-nohumans").checked = getOv("versus", "MinimumPlayers") === "0";
    $("#s-nohumans").onchange = e => setOv("versus", "MinimumPlayers", e.target.checked ? "0" : null);
  }

  const COOP_FORCES = [
    ["FriendlyBotQuota", "Compagni (bot alleati)", 0, 40, 1, "Bot della tua squadra."],
    ["SoloEnemies", "Nemici giocando da solo", 0, 100, 1, "Nemici in campo contemporaneamente quando sei l'unico giocatore."],
    ["MinimumEnemies", "Nemici minimi (più giocatori)", 0, 100, 1, ""],
    ["MaximumEnemies", "Nemici massimi (più giocatori)", 0, 100, 1, "Con più umani il numero cresce fino a qui."],
    ["AIDifficulty", "Difficoltà dei nemici", 0, 1, 0.05, "0 = reclute, 1 = élite. Si somma al preset IA."],
  ];
  const VS_FORCES = [["BotQuota", "Bot per squadra", 0, 60, 1, "Totale in campo: il doppio."]];
  function slider(id, label, val, min, max, step, hint, def) {
    return `<div class="field">${esc(label)}<div class="slider"><input type="range" id="${id}" min="${min}" max="${max}" step="${step}" value="${val}"><output id="${id}-o">${val}</output></div>
      <span class="hint">${esc(hint)}${def !== undefined ? ` Predefinito: ${esc(def)}.` : ""}</span></div>`;
  }
  // rientri: [proprietà, ambito ("fam" = coop/versus, "cls" = la modalità), etichetta, min, max, passo, spiegazione]
  const RESPAWN = {
    coop: [["SoloReinforcementTime", "fam", "Rientro dopo la morte (s)", 0, 60, 1, "Attesa prima di tornare in battaglia, finché ci sono rinforzi."],
           ["SoloWaves", "fam", "Rinforzi disponibili", 0, 255, 1, "Quante volte puoi rientrare: 100 o più = praticamente illimitati."],
           ["SoloWaveIncrementOnObjectiveCapture", "fam", "Rinforzi in più a ogni obiettivo", 0, 20, 1, ""],
           ["RespawnDelay", "cls", "Ondata di rientro dei compagni (s)", 0, 120, 1, "Ogni quanto rientrano i caduti della tua squadra (Checkpoint)."],
           ["RespawnDPR", "cls", "Quota di caduti per l'ondata", 0, 1, 0.05, "Frazione della squadra che deve essere caduta perché parta l'ondata: 0 = subito."],
           ["CounterAttackRespawnDelay", "cls", "Ondata durante i contrattacchi (s)", 0, 120, 1, ""]],
    INSPushGameMode: [["AttackerWaveTimer", "cls", "Ondata degli attaccanti (s)", 5, 120, 1, "Ogni quanto rientrano i caduti della squadra che attacca."],
                      ["DefenderWaveTimer", "cls", "Ondata dei difensori (s)", 5, 120, 1, ""],
                      ["AttackerWavesPerObjective", "cls", "Ondate per obiettivo (attaccanti)", 1, 50, 1, ""]],
  };
  function enemiesFor(cls, humans) {
    const num = n => Number(effective(cls, n) || 0);
    const lo = num("MinimumEnemies"), hi = num("MaximumEnemies"), sc = Math.max(2, num("MaxPlayersToScaleEnemyCount") || 8);
    if (humans <= 1) return balanced() || num("FriendlyBotQuota") > 0 ? num("SoloEnemies") : lo;
    return Math.round(lo + (hi - lo) * (Math.min(humans, sc) - 1) / (sc - 1));
  }
  const balanced = () => S.balance_team !== false;
  function renderForces() {
    const cls = modeOf(S.scenario, S.hardcore);
    if (!cls) return;
    const coop = isCoop(cls);
    $("#forces-mode").textContent = (meta.game.modes[cls]?.label || cls) + (coop ? " · cooperativa: tu e i compagni contro l'IA" : " · versus: bot in entrambe le squadre");
    let h = "";
    const fam = coop ? "coop" : "versus";
    if (coop) {
      h += `<div class="field wide">Bilanciamento<label class="check"><input type="checkbox" id="fo-balance" ${balanced() ? "checked" : ""}>
        la mia squadra ha tanti uomini quanti i nemici (compagni bot = nemici − giocatori, ricalcolato se entra qualcuno)</label></div>`;
      for (const [n, l, mi, ma, st, hi] of COOP_FORCES) {
        if (n === "FriendlyBotQuota" && balanced()) {
          const f = Math.max(0, enemiesFor(cls, 1) - 1);
          h += `<div class="field">${esc(l)}<div class="slider"><input type="range" disabled min="0" max="100" value="${f}"><output id="fo-friends-o">${f}</output></div>
            <span class="hint">Calcolati in automatico: nemici − 1 giocando da solo.</span></div>`;
          continue;
        }
        h += slider("fo-" + n, l, Number(effective(cls, n) ?? 0), mi, ma, st, hi, propDef(cls, n)?.default);
      }
    } else {
      h += `<div class="field">Bot<label class="check"><input type="checkbox" id="fo-bBots" ${String(effective(cls, "bBots")).toLowerCase() === "true" ? "checked" : ""}> riempi le squadre con i bot</label></div>`;
      for (const [n, l, mi, ma, st, hi] of VS_FORCES) h += slider("fo-" + n, l, Number(effective(cls, n) ?? 0), mi, ma, st, hi, propDef(cls, n)?.default);
      h += `<div class="field">Bilanciamento<label class="check"><input type="checkbox" id="fo-bAutoBalanceTeams" ${String(effective(cls, "bAutoBalanceTeams")).toLowerCase() === "true" ? "checked" : ""}> squadre bilanciate in automatico</label>
        <span class="hint">Chi entra prende il posto di un bot della sua squadra.</span></div>`;
    }
    h += `<div class="field">Fuoco amico<label class="check"><input type="checkbox" id="fo-bAllowFriendlyFire" ${String(effective(cls, "bAllowFriendlyFire")).toLowerCase() === "true" ? "checked" : ""}> attivo</label></div>`;
    h += slider("fo-FriendlyFireModifier", "Danno da fuoco amico", Number(effective(cls, "FriendlyFireModifier") ?? 0.2), 0, 1, 0.05, "Frazione del danno normale.", propDef(cls, "FriendlyFireModifier")?.default);
    const rs = coop ? RESPAWN.coop : (RESPAWN[cls] || []);
    const boolRs = coop ? [["bCounterAttackReinforce", "cls", "si rientra anche durante i contrattacchi"],
                           ["bLoseWhenAllPlayersDead", "fam", "la partita è persa appena cadono tutti i giocatori umani (togli per continuare finché combattono i compagni)"]] : [];
    const note = cls === "INSFirefightGameMode"
      ? "In Firefight non si rientra: i caduti tornano solo quando la squadra conquista un obiettivo. È la regola della modalità."
      : "Questa modalità fa rientrare a ondate con i suoi tempi (vedi Regole avanzate).";
    h += `<div class="field wide" style="margin-top:6px"><b style="color:var(--text)">Rientri in battaglia</b>` +
      (rs.length ? "" : `<span class="hint">${note}</span>`) + `</div>`;
    for (const [n, sc, l, mi, ma, st, hi] of rs) {
      if (!propDef(cls, n)) continue;
      h += slider("rs-" + n, l, Number(effective(cls, n) ?? 0), mi, ma, st, hi, propDef(cls, n)?.default);
    }
    for (const [n, sc, l] of boolRs) {
      if (!propDef(cls, n)) continue;
      h += `<div class="field">${esc(n)}<label class="check"><input type="checkbox" id="rb-${n}" data-scope="${sc}" ${String(effective(cls, n)).toLowerCase() === "true" ? "checked" : ""}> ${esc(l)}</label></div>`;
    }
    // equipaggiamento: classi e punti equipaggiamento
    h += `<div class="field wide" style="margin-top:6px"><b style="color:var(--text)">Equipaggiamento</b></div>`;
    if (propDef(cls, "bRestrictClassByPlayerLevel")) {
      h += `<div class="field">Classi<label class="check"><input type="checkbox" id="eq-classes" ${String(effective(cls, "bRestrictClassByPlayerLevel")).toLowerCase() === "true" ? "" : "checked"}>
        tutte disponibili subito</label><span class="hint">Senza esperienza alcune classi resterebbero bloccate dal livello del giocatore.</span></div>`;
    }
    for (const [n, l, hi] of [["InitialSupply", "Punti equipaggiamento iniziali", "Il budget per armi e accessori a inizio partita."],
                              ["MaximumSupply", "Punti equipaggiamento massimi", "Fin dove possono crescere (Outpost li dà a ogni ondata)."]]) {
      if (propDef(cls, n)) h += slider("eq-" + n, l, Number(effective(cls, n) ?? 0), 0, 100, 1, hi, propDef(cls, n)?.default);
    }
    $("#forces").innerHTML = h;
    $$("#forces input[type=range]:not([disabled])").forEach(r => r.oninput = () => {
      if (r.id.startsWith("eq-")) {
        const n = r.id.slice(3); $("#" + r.id + "-o").textContent = r.value; setOv(cls, n, r.value);
        if (n === "InitialSupply" && +r.value > Number(effective(cls, "MaximumSupply") || 0)) {
          setOv(cls, "MaximumSupply", r.value); const m = $("#eq-MaximumSupply"); if (m) { m.value = r.value; $("#eq-MaximumSupply-o").textContent = r.value; }
        }
        return;
      }
      const isRs = r.id.startsWith("rs-"), n = r.id.slice(3);
      $("#" + r.id + "-o").textContent = r.value;
      if (isRs) { const d = rs.find(x => x[0] === n); setOv(d[1] === "cls" ? cls : fam, n, r.value); }
      else setOv(n === "FriendlyFireModifier" ? "*" : fam, n, r.value);
      if (balanced() && coop && $("#fo-friends-o")) $("#fo-friends-o").textContent = Math.max(0, enemiesFor(cls, 1) - 1);
      updateEstimate();
    });
    $$("#forces input[type=checkbox]").forEach(c => c.onchange = () => {
      if (c.id === "fo-balance") { S.balance_team = c.checked; renderForces(); return; }
      if (c.id === "eq-classes") { setOv("*", "bRestrictClassByPlayerLevel", c.checked ? "False" : "True"); return; }
      if (c.id.startsWith("rb-")) { setOv(c.dataset.scope === "cls" ? cls : fam, c.id.slice(3), c.checked ? "True" : "False"); return; }
      const n = c.id.slice(3);
      setOv(n === "bAllowFriendlyFire" ? "*" : n === "bAutoBalanceTeams" ? "versus" : fam, n, c.checked ? "True" : "False");
      updateEstimate();
    });
    updateEstimate();
  }
  function estimate() {
    const cls = modeOf(S.scenario, S.hardcore);
    const num = n => Number(effective(cls, n) || 0);
    if (isCoop(cls)) return (balanced() ? Math.max(0, enemiesFor(cls, 1) - 1) : num("FriendlyBotQuota")) + enemiesFor(cls, 1);
    return String(effective(cls, "bBots")).toLowerCase() === "true" ? 2 * num("BotQuota") : 0;
  }
  function updateEstimate() {
    const n = estimate(), rec = meta.limits.bots_recommended, max = meta.limits.bots_max;
    $("#bots-est").textContent = `Bot in campo: fino a circa ${n}`;
    $("#bots-lim").textContent = `consigliati ≤ ${rec}, massimo ${max}`;
    const m = $("#bots-meter");
    m.className = "meter " + (n > max ? "bad" : n > rec ? "warn" : "");
    m.firstElementChild.style.width = Math.min(100, n / max * 100) + "%";
  }

  function renderMutators() {
    $("#mut-list").innerHTML = meta.game.mutators.map(m => `<label class="check"><input type="checkbox" value="${m.id}" ${S.mutators.includes(m.id) ? "checked" : ""}>
      <span><b>${esc(m.id)}</b> <span class="muted small">${esc(m.label)}</span></span></label>`).join("");
    $$("#mut-list input").forEach(i => i.onchange = () => { S.mutators = $$("#mut-list input:checked").map(x => x.value); });
  }

  function renderRotation() {
    $("#s-rot-on").checked = !!S.rotation_enabled;
    $("#s-rot-on").onchange = e => { S.rotation_enabled = e.target.checked; };
    $("#rot-list").innerHTML = (S.rotation || []).map((r, i) => `<div class="rot-item"><span class="muted small">${i + 1}.</span>
      <span class="grow">${esc(scen(r.scenario)?.title || r.scenario)}</span>
      <select data-i="${i}" class="rot-light"><option value="Day" ${r.lighting !== "Night" ? "selected" : ""}>giorno</option><option value="Night" ${r.lighting === "Night" ? "selected" : ""}>notte</option></select>
      <button class="small ghost" data-up="${i}" title="Su">▲</button><button class="small ghost" data-del="${i}" title="Togli">✕</button></div>`).join("")
      || '<span class="muted small">Nessuno scenario in rotazione.</span>';
    $$("#rot-list .rot-light").forEach(s => s.onchange = () => { S.rotation[+s.dataset.i].lighting = s.value; });
    $$("#rot-list [data-del]").forEach(b => b.onclick = () => { S.rotation.splice(+b.dataset.del, 1); renderRotation(); });
    $$("#rot-list [data-up]").forEach(b => b.onclick = () => { const i = +b.dataset.up; if (i > 0) { [S.rotation[i - 1], S.rotation[i]] = [S.rotation[i], S.rotation[i - 1]]; renderRotation(); } });
  }
  $("#rot-add").onclick = () => {
    S.rotation = S.rotation || [];
    S.rotation.push({ scenario: selScenario || S.scenario, lighting: S.lighting || "Day", hardcore: !!S.hardcore });
    renderRotation();
  };

  async function save(apply) {
    const d = await api("/api/admin/settings", { body: { session: S, apply } });
    S = clone(d.session); renderAll(); renderPreview(d.preview);
    toast(d.result === "salvato" ? "Impostazioni salvate" : "Impostazioni salvate: " + d.result);
  }
  $("#btn-apply").onclick = e => busy(e.target, () => save(status?.running ? "travel" : "none"));
  $("#btn-save").onclick = e => busy(e.target, () => save("none"));
  $("#ai-apply").onclick = e => busy(e.target, () => save(status?.running ? "travel" : "none"));
  $("#ai-save").onclick = e => busy(e.target, () => save("none"));
  $("#r-apply").onclick = e => busy(e.target, () => save(status?.running ? "travel" : "none"));
  $("#r-save").onclick = e => busy(e.target, () => save("none"));
  $("#btn-save-battle").onclick = e => busy(e.target, async () => {
    const name = prompt("Nome della battaglia (es. \"Imboscata notturna a Tell\"):");
    if (!name) return;
    const description = prompt("Descrizione (facoltativa):") || "";
    await save("none");
    await api("/api/admin/library/save", { body: { name, description, from_session: true } });
    toast("Battaglia salvata nella libreria");
  });

  // ------------------------------------------------------------------ IA
  const AI_MODE = [
    ["AIDifficulty", "coop", "Difficoltà globale dei nemici", 0, 1, 0.05, "Mira e prontezza di base (solo cooperative)."],
    ["BotAmbushRatio", "*", "Quota di bot in imboscata", 0, 1, 0.05, "Frazione di bot che resta appostata invece di avanzare."],
    ["BotAmbushRadius", "*", "Raggio delle imboscate (cm)", 0, 20000, 250, "Distanza dall'obiettivo entro cui si appostano."],
    ["BotWanderRadius", "*", "Raggio di pattuglia (cm)", 0, 30000, 250, "Quanto si allontanano pattugliando."],
    ["BotTerritoryRadius", "*", "Raggio del territorio (cm)", 0, 30000, 250, "Area che difendono attorno agli obiettivi."],
    ["BotAmbushRatioCheckpointMinDeaths", "INSCheckpointGameMode", "Imboscate a inizio obiettivo (Checkpoint)", 0, 1, 0.05, "Quota di imboscate quando ci sono poche perdite."],
    ["BotAmbushRatioCheckpointMaxDeaths", "INSCheckpointGameMode", "Imboscate a fine obiettivo (Checkpoint)", 0, 1, 0.05, "Quota di imboscate quando la difesa è logorata."],
  ];
  const AI_BOOL = [
    ["bBotsUseHumanLoadouts", "coop", "I bot usano gli equipaggiamenti dei giocatori (armi e accessori da soldato)"],
    ["bCounterAttackReinforce", "INSCheckpointGameMode", "Rinforzi durante i contrattacchi (Checkpoint)"],
    ["bFireSupportAllowed", "*", "Supporto di fuoco (artiglieria, elicotteri) consentito"],
  ];
  function renderAI() {
    const pr = meta.ai.presets;
    $("#ai-current").textContent = "attuale: " + (pr.find(p => p.id === S.ai_preset)?.label || "personalizzato");
    $("#ai-presets").innerHTML = pr.map(p => `<div class="bcard ${p.id === S.ai_preset ? "sel" : ""}"><h3>${esc(p.label)}</h3>
      <div class="desc">${esc(p.description)}</div><div class="row"><button class="small ${p.id === S.ai_preset ? "" : "primary"}" data-preset="${p.id}">${p.id === S.ai_preset ? "In uso" : "Usa questo preset"}</button></div></div>`).join("");
    $$("#ai-presets [data-preset]").forEach(b => b.onclick = () => busy(b, async () => {
      const d = await api("/api/admin/preset", { body: { preset: b.dataset.preset, apply: "none" } });
      S = clone(d.session); renderAll(); renderPreview(d.preview);
      toast("Preset applicato alle impostazioni: premi \"Salva e applica\" per portarlo in partita");
    }));
    let h = "";
    for (const [n, sc, l, mi, ma, st, hi] of AI_MODE) {
      const v = getOv(sc, n) ?? scopeDefault(sc, n);
      h += slider("ai-" + n, l, Number(v || 0), mi, ma, st, hi, scopeDefault(sc, n));
    }
    for (const [n, sc, l] of AI_BOOL) {
      const v = getOv(sc, n) ?? scopeDefault(sc, n);
      h += `<div class="field">${esc(n)}<label class="check"><input type="checkbox" id="ai-${n}" ${String(v).toLowerCase() === "true" ? "checked" : ""}> ${esc(l)}</label></div>`;
    }
    $("#ai-mode").innerHTML = h;
    AI_MODE.forEach(([n, sc]) => { const r = $("#ai-" + n); r.oninput = () => { $("#ai-" + n + "-o").textContent = r.value; setOv(sc, n, r.value); S.ai_preset = "personalizzato"; }; });
    AI_BOOL.forEach(([n, sc]) => { $("#ai-" + n).onchange = e => { setOv(sc, n, e.target.checked ? "True" : "False"); S.ai_preset = "personalizzato"; }; });
    $("#ai-engine").innerHTML = meta.ai.knobs.map((k, i) => {
      const v = S.ai?.[k.section]?.[k.name] ?? "";
      return `<label class="field">${esc(k.label)}<input type="number" step="any" min="${k.min}" max="${k.max}" data-k="${i}" value="${esc(v)}" placeholder="predefinito">
        <span class="hint">${esc(k.hint)} <code>${esc(k.section.split(".").pop())}.${esc(k.name)}</code></span></label>`;
    }).join("");
    $$("#ai-engine input").forEach(inp => inp.oninput = () => {
      const k = meta.ai.knobs[+inp.dataset.k]; S.ai = S.ai || {};
      if (inp.value === "") { if (S.ai[k.section]) { delete S.ai[k.section][k.name]; if (!Object.keys(S.ai[k.section]).length) delete S.ai[k.section]; } }
      else (S.ai[k.section] = S.ai[k.section] || {})[k.name] = inp.value;
      S.ai_preset = "personalizzato";
    });
    renderBotSkill();
  }

  // ------------------------------------------------------------------ IL SINGOLO SOLDATO
  const fmtNum = v => v == null ? "–" : typeof v === "boolean" ? (v ? "sì" : "no") : (Math.round(v * 1000) / 1000).toString();
  function renderBotSkill() {
    const bm = meta.botskill;
    if (!bm) return;
    S.botskill = S.botskill || { values: {}, spread: 1, zerotime: 1, hardcore: false };
    const B = S.botskill; B.values = B.values || {};
    const n = Object.keys(B.values).length;
    $("#bs-state").textContent = (n || B.spread != 1 || B.zerotime != 1)
      ? `${n} valori modificati · pak attivo` : "valori del gioco (nessun pak)";
    for (const k of ["zerotime", "spread"]) {
      const r = $("#bs-" + k); r.value = B[k] ?? 1; $("#bs-" + k + "-o").textContent = "×" + Number(r.value).toFixed(2);
      r.oninput = () => { B[k] = +r.value; $("#bs-" + k + "-o").textContent = "×" + Number(r.value).toFixed(2); S.ai_preset = "personalizzato"; renderBotSkillState(); };
    }
    $("#bs-hardcore").checked = !!B.hardcore;
    $("#bs-hardcore").onchange = e => { B.hardcore = e.target.checked; };
    $("#bs-groups").innerHTML = bm.groups.map(g => {
      const fs = bm.fields.filter(f => f.group === g.id);
      return `<fieldset><legend>${esc(g.label)}</legend><div class="form-grid">` + fs.map(f => {
        const v = B.values[f.name], unit = f.unit && f.unit !== "bool" ? ` <span class="muted">(${esc(f.unit)})</span>` : "";
        const game = `gioco: ${fmtNum(f.game)}${f.hardcore != null && f.hardcore !== f.game ? ` · hardcore: ${fmtNum(f.hardcore)}` : ""}`;
        const input = f.type === "BoolProperty"
          ? `<select data-bs="${f.name}"><option value="">(gioco: ${fmtNum(f.game)})</option><option value="true" ${v === true ? "selected" : ""}>sì</option><option value="false" ${v === false ? "selected" : ""}>no</option></select>`
          : `<input type="number" step="any" min="${f.min}" max="${f.max}" data-bs="${f.name}" value="${v ?? ""}" placeholder="${fmtNum(f.game)}">`;
        return `<label class="field${v !== undefined ? " changed" : ""}">${esc(f.label)}${unit}${input}<span class="hint">${esc(f.hint)} ${f.hint ? "· " : ""}${game}</span></label>`;
      }).join("") + "</div></fieldset>";
    }).join("");
    $$("#bs-groups [data-bs]").forEach(el => el.oninput = el.onchange = () => {
      const name = el.dataset.bs;
      if (el.value === "") delete B.values[name];
      else B.values[name] = el.tagName === "SELECT" ? el.value === "true" : +el.value;
      el.closest(".field").classList.toggle("changed", el.value !== "");
      S.ai_preset = "personalizzato"; renderBotSkillState();
    });
  }
  function renderBotSkillState() {
    const B = S.botskill, n = Object.keys(B.values || {}).length;
    $("#bs-state").textContent = (n || B.spread != 1 || B.zerotime != 1) ? `${n} valori modificati · pak attivo` : "valori del gioco (nessun pak)";
  }

  // ------------------------------------------------------------------ REGOLE AVANZATE
  function renderRules() {
    if (!S) return;
    const scope = $("#r-scope").value || "*", flt = $("#r-filter").value.toLowerCase(), only = $("#r-only").checked;
    const props = scopeProps(scope).filter(p => (!flt || p.name.toLowerCase().includes(flt)) && (!only || getOv(scope, p.name) !== undefined));
    const nChanged = Object.keys(S.overrides?.[scope] || {}).length;
    $("#r-count").textContent = `${props.length} proprietà mostrate · ${nChanged} modificate in questo ambito`;
    $("#r-body").innerHTML = props.map(p => {
      const v = getOv(scope, p.name), changed = v !== undefined;
      let input;
      if (p.kind === "bool") input = `<select data-n="${p.name}"><option value="">(predefinito)</option><option ${v === "True" ? "selected" : ""}>True</option><option ${v === "False" ? "selected" : ""}>False</option></select>`;
      else input = `<input type="text" data-n="${p.name}" value="${esc(v ?? "")}" placeholder="(predefinito)" class="mono">`;
      return `<tr class="${changed ? "changed" : ""}"><td>${esc(p.name)}</td><td class="muted small">${esc(p.type)}</td><td class="def" title="${esc(p.default)}">${esc(p.default)}</td>
        <td>${input}</td><td class="actions">${changed ? `<button class="small ghost" data-reset="${p.name}">↺</button>` : ""}</td></tr>`;
    }).join("");
    $$("#r-body [data-n]").forEach(el => el.onchange = () => { setOv(scope, el.dataset.n, el.value); el.closest("tr").classList.toggle("changed", el.value !== ""); renderForces(); });
    $$("#r-body [data-reset]").forEach(b => b.onclick = () => { setOv(scope, b.dataset.reset, null); renderRules(); renderForces(); });
  }

  // ------------------------------------------------------------------ DAL VIVO
  function renderLive() {
    if (!live) return;
    $("#lv-sub").textContent = status?.running ? [live.scenario_title, SL.MATCH_TXT[live.match_state] || live.match_state, live.round ? `round ${live.round}` : ""].filter(Boolean).join(" · ") : "server spento";
    $("#lv-bots").textContent = status?.running ? `${live.bots ?? 0} bot in campo` : "";
    const pl = live.players || [];
    $("#lv-players").innerHTML = pl.length ? pl.map(p => `<tr><td>${esc(p.name)}</td><td class="mono small">${esc(p.netid || p.id)}</td><td class="num">${p.score}</td>
      <td class="actions"><button class="small" data-kick="${esc(p.netid || p.name)}">Espelli</button> <button class="small danger" data-ban="${esc(p.netid || p.name)}">Banna 1 h</button></td></tr>`).join("")
      : `<tr><td colspan="4" class="muted small">nessun giocatore umano collegato</td></tr>`;
    $$("#lv-players [data-kick]").forEach(b => b.onclick = () => busy(b, async () => { await api("/api/admin/cmd", { body: { cmd: "kick", arg: b.dataset.kick } }); toast("Espulso"); }));
    $$("#lv-players [data-ban]").forEach(b => b.onclick = () => { if (confirm("Bannare per un'ora?")) busy(b, async () => { await api("/api/admin/cmd", { body: { cmd: "ban", arg: b.dataset.ban, minutes: 60 } }); toast("Bannato"); }); });
  }
  const cmd = (c, arg = "") => api("/api/admin/cmd", { body: { cmd: c, arg } });
  $("#btn-say").onclick = e => busy(e.target, async () => { await cmd("say", $("#say-text").value); $("#say-text").value = ""; toast("Messaggio inviato"); });
  $("#say-text").addEventListener("keydown", e => { if (e.key === "Enter") $("#btn-say").click(); });
  $("#btn-next").onclick = e => busy(e.target, async () => { await api("/api/admin/next", { body: {} }); toast("Cambio scenario in corso"); });
  $("#btn-rr").onclick = e => busy(e.target, async () => { await cmd("restartround", "0"); toast("Round ricominciato"); });
  $("#btn-rr-swap").onclick = e => busy(e.target, async () => { await cmd("restartround", "1"); toast("Round ricominciato con squadre invertite"); });
  $("#btn-travel-sel").onclick = e => busy(e.target, async () => {
    await api("/api/admin/travel", { body: { scenario: S.scenario, lighting: S.lighting, hardcore: S.hardcore, save: true } });
    toast("Cambio scenario in corso");
  });
  async function loadLiveProps() {
    const d = await api("/api/admin/liveprops?filter=" + encodeURIComponent($("#lp-filter").value.trim()));
    $("#lp-body").innerHTML = d.props.filter(p => p.config).map(p => `<tr><td>${esc(p.name)}</td><td class="muted small">${esc(p.type)}</td><td class="def">${esc(p.value)}</td>
      <td><input type="text" class="mono" data-lp="${p.name}" placeholder="nuovo valore"></td><td class="actions"><button class="small" data-set="${p.name}">Imposta</button></td></tr>`).join("")
      || '<tr><td colspan="5" class="muted small">nessuna proprietà</td></tr>';
    $$("#lp-body [data-set]").forEach(b => b.onclick = () => busy(b, async () => {
      const v = $(`#lp-body [data-lp="${b.dataset.set}"]`).value;
      await api("/api/admin/liveprop", { body: { name: b.dataset.set, value: v } }); toast(`${b.dataset.set} = ${v}`); loadLiveProps();
    }));
  }
  $("#lp-load").onclick = e => busy(e.target, loadLiveProps);
  $("#lp-filter").addEventListener("keydown", e => { if (e.key === "Enter") $("#lp-load").click(); });
  $("#rc-send").onclick = e => busy(e.target, async () => {
    const c = $("#rc-cmd").value.trim(); if (!c) return;
    const d = await cmd("raw", c);
    $("#rc-out").textContent = `> ${c}\n${d.output}\n\n` + $("#rc-out").textContent;
  });
  $("#rc-cmd").addEventListener("keydown", e => { if (e.key === "Enter") $("#rc-send").click(); });

  // ------------------------------------------------------------------ SERVER
  function renderServer() {
    $("#sv-name").value = server.server_name; $("#sv-host").value = server.public_host || "";
    $("#sv-nice").value = server.nice; $("#sv-tick").value = server.tick_rate; $("#sv-logf").value = server.log_filters;
    $("#sv-rec").value = server.limits.bots_recommended; $("#sv-max").value = server.limits.bots_max;
    $("#sv-info").innerHTML = [["Cartella del server", server.root], ["Prefisso Wine", server.wineprefix],
      ["Porta di gioco (UDP)", server.port], ["Porta query (UDP)", server.query_port], ["RCON (TCP, solo 127.0.0.1)", server.rcon_port],
      ["Pannello (TCP)", server.http_port], ["Utente admin", server.admin_user]]
      .map(([k, v]) => `<tr><td class="muted">${esc(k)}</td><td class="mono">${esc(v)}</td></tr>`).join("");
  }
  $("#sv-save").onclick = e => busy(e.target, async () => {
    await api("/api/admin/server-settings", { body: { server_name: $("#sv-name").value, public_host: $("#sv-host").value,
      nice: +$("#sv-nice").value, tick_rate: +$("#sv-tick").value || 0, log_filters: $("#sv-logf").value,
      bots_recommended: +$("#sv-rec").value, bots_max: +$("#sv-max").value } });
    toast("Impostazioni del server salvate"); await loadSettings();
  });
  $("#pw-save").onclick = e => busy(e.target, async () => {
    await api("/api/admin/password", { body: { old: $("#pw-old").value, new: $("#pw-new").value } });
    $("#pw-old").value = $("#pw-new").value = ""; toast("Password cambiata");
  });

  // ------------------------------------------------------------------ DIAGNOSTICA
  function renderSysKpis() {
    if (!sys) return;
    const k = (v, l, cls = "") => `<div class="kpi ${cls}"><div class="v">${v}</div><div class="l">${l}</div></div>`;
    const t = live?.tick;
    $("#sys-kpis").innerHTML = [
      k(t ?? "–", "tick/s", t == null ? "" : t >= 50 ? "good" : t >= 30 ? "warn" : "bad"),
      k(proc?.cpu != null ? Math.round(proc.cpu) + "%" : "–", "CPU server"),
      k(proc?.rss_mb != null ? (proc.rss_mb / 1024).toFixed(2) + " GB" : "–", "RAM server"),
      k(proc?.threads ?? "–", "thread"),
      k(sys.cpu != null ? Math.round(sys.cpu) + "%" : "–", `CPU Balthasar (${sys.ncpu} core)`),
      k(sys.load ? sys.load.map(x => x.toFixed(1)).join(" ") : "–", "carico 1/5/15"),
      k(sys.mem_avail_mb != null ? (sys.mem_avail_mb / 1024).toFixed(1) + " GB" : "–", "RAM libera"),
      k(sys.temp_c != null ? Math.round(sys.temp_c) + " °C" : "–", "temperatura CPU", sys.temp_c > 85 ? "bad" : sys.temp_c > 75 ? "warn" : ""),
    ].join("");
  }
  function renderDiag() {
    renderSysKpis();
    const ms = metrics.slice(-1200);
    SL.lineChart($("#ch-tick"), [{ values: ms.map(m => [m.t, m.tick]), color: "var(--accent)" },
      { values: ms.map(m => [m.t, m.bots]), color: "#c06a5a" }, { values: ms.map(m => [m.t, m.humans]), color: "#9fc2ff" }],
      { bands: [{ v: 60, color: "#3d4a2a" }, { v: 30, color: "#5a3a1a" }] });
    SL.lineChart($("#ch-cpu"), [{ values: ms.map(m => [m.t, m.cpu]), color: "var(--olive)" },
      { values: ms.map(m => [m.t, m.sys_cpu]), color: "#9fc2ff" }, { values: ms.map(m => [m.t, m.temp]), color: "#ff8a6a" }]);
  }
  function renderPreview(p) {
    if (!p) return;
    $("#pv-argv").textContent = p.argv.map(a => /\s/.test(a) ? `"${a}"` : a).join(" ");
    $("#pv-travel").textContent = "travel " + p.travel_url;
    $("#pv-game").textContent = p.game_ini; $("#pv-engine").textContent = p.engine_ini || "(vuoto)";
    $("#pv-cycle").textContent = p.mapcycle.join("\n");
  }
  async function refreshPreview() { renderPreview(await api("/api/admin/preview")); }
  $("#pv-reload").onclick = e => busy(e.target, refreshPreview);

  // ------------------------------------------------------------------ LOG
  const logItems = [];
  function logClass(t) { return /Error|Fatal|crash/i.test(t) ? "err" : /Warning/.test(t) ? "warn" : ""; }
  function addLog(item) {
    logItems.push(item); if (logItems.length > 5000) logItems.shift();
    if (!passes(item)) return;
    const box = $("#logbox");
    const d = document.createElement("div");
    d.className = "l " + (item.src === "panel" ? "panel" : logClass(item.text));
    d.textContent = item.text;
    box.appendChild(d);
    while (box.children.length > 3000) box.firstElementChild.remove();
    if ($("#log-follow").checked && curTab === "log") box.scrollTop = box.scrollHeight;
  }
  function passes(item) {
    const f = $("#log-filter").value.toLowerCase();
    if ($("#log-noise").checked && NOISE.test(item.text)) return false;
    return !f || item.text.toLowerCase().includes(f);
  }
  function rerenderLog() {
    const box = $("#logbox"); box.innerHTML = "";
    const frag = document.createDocumentFragment();
    logItems.filter(passes).slice(-3000).forEach(item => {
      const d = document.createElement("div"); d.className = "l " + (item.src === "panel" ? "panel" : logClass(item.text)); d.textContent = item.text; frag.appendChild(d);
    });
    box.appendChild(frag); scrollLog();
  }
  function scrollLog() { const b = $("#logbox"); b.scrollTop = b.scrollHeight; }
  ["#log-filter", "#log-noise"].forEach(s => $(s).addEventListener("input", rerenderLog));

  window.addEventListener("resize", () => curTab === "diag" && renderDiag());
  checkLogin().catch(e => toast(e.message, "err"));
})();
