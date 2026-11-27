/* SandLAN – libreria delle battaglie */
"use strict";
(() => {
  const { $, $$, esc, api, toast } = SL;
  let meta, battles = [], admin = false;

  function forces(b) {
    const ov = b.overrides || {};
    const c = ov.coop || {}, v = ov.versus || {};
    if (c.FriendlyBotQuota || c.SoloEnemies) return `${c.FriendlyBotQuota ?? "?"} compagni contro ${c.SoloEnemies ?? "?"} nemici`;
    if (v.BotQuota) return `${v.BotQuota} per squadra (${2 * v.BotQuota} bot)`;
    return "";
  }

  function render() {
    const fm = $("#f-map").value, fk = $("#f-kind").value, tx = $("#f-text").value.toLowerCase();
    const list = battles.filter(b => {
      const s = meta.game.scenarios.find(x => x.id === b.scenario);
      return (!fm || s?.level === fm) && (!fk || (fk === "builtin") === b.builtin) &&
        (!tx || (b.name + " " + (b.description || "")).toLowerCase().includes(tx));
    });
    $("#list").innerHTML = list.map(b => {
      const s = meta.game.scenarios.find(x => x.id === b.scenario);
      const mode = s ? meta.game.modes[b.hardcore ? "INSCheckpointHardcoreGameMode" : s.mode] : null;
      const preset = meta.ai.presets.find(p => p.id === b.ai_preset);
      return `<article class="bcard"><div class="row"><h3 class="grow">${esc(b.name)}</h3>${b.builtin ? '<span class="badge">pronta</span>' : '<span class="badge ins">salvata</span>'}</div>
        <div class="tags">${SL.scenarioTags(s, { mode_label: mode?.label, coop: mode?.coop, lighting: b.lighting, hardcore: b.hardcore })}
          ${(b.mutators || []).map(m => `<span class="badge">${esc(m)}</span>`).join("")}</div>
        <div class="muted small">${esc(s?.title || b.scenario)}${forces(b) ? " · " + esc(forces(b)) : ""}${preset ? " · IA " + esc(preset.label.toLowerCase()) : ""}</div>
        <div class="desc">${esc(b.description || "")}</div>
        ${admin ? `<div class="row"><button class="small primary" data-play="${b.id}">Gioca ora</button><button class="small" data-load="${b.id}">Carica nelle impostazioni</button>
          ${b.builtin ? "" : `<button class="small ghost" data-del="${b.id}" title="Elimina">✕</button>`}</div>` : ""}
      </article>`;
    }).join("") || '<span class="muted">Nessuna battaglia.</span>';
    $$("[data-play]").forEach(btn => btn.onclick = () => act(btn, "play"));
    $$("[data-load]").forEach(btn => btn.onclick = () => act(btn, "load"));
    $$("[data-del]").forEach(btn => btn.onclick = async () => {
      if (!confirm("Eliminare questa battaglia salvata?")) return;
      try { await api("/api/admin/library/" + encodeURIComponent(btn.dataset.del), { method: "DELETE" }); await load(); toast("Eliminata"); }
      catch (e) { toast(e.message, "err"); }
    });
  }

  async function act(btn, action) {
    btn.disabled = true;
    try {
      const d = await api("/api/admin/library/apply", { body: { id: btn.dataset.play || btn.dataset.load, action } });
      toast(action === "play" ? "Battaglia " + d.result : "Battaglia caricata: rivedila in Admin › Partita");
    } catch (e) { toast(e.message, "err"); } finally { btn.disabled = false; }
  }

  function renderMaps() {
    $("#maps").innerHTML = meta.game.maps.map(m => {
      const sc = meta.game.scenarios.filter(s => s.level === m.level);
      const modes = [...new Set(sc.map(s => meta.game.modes[s.mode]?.label))].join(", ");
      return `<tr><td><b>${esc(m.title)}</b> <span class="muted small mono">${esc(m.level)}</span></td><td class="muted">${esc(m.info)}</td><td class="num">${sc.length}</td><td class="small">${esc(modes)}</td></tr>`;
    }).join("");
  }

  async function load() {
    battles = (await api("/api/library")).battles;
    render();
  }

  (async () => {
    meta = await SL.meta();
    admin = (await api("/api/whoami")).admin;
    $("#who").textContent = admin ? "accesso admin: puoi avviarle" : "accedi come admin per avviarle";
    $("#f-map").innerHTML += meta.game.maps.map(m => `<option value="${m.level}">${esc(m.title)}</option>`).join("");
    ["#f-map", "#f-kind", "#f-text"].forEach(s => $(s).addEventListener("input", render));
    renderMaps();
    await load();
    new SL.LiveSocket(() => {});
  })().catch(e => toast(e.message, "err"));
})();
