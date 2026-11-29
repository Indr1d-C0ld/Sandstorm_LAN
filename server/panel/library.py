"""Libreria delle battaglie: scenari pronti (sempre dalla parte degli insorgenti) e salvati dall'admin.

Una battaglia è uno scenario del gioco più tutto ciò che lo rende una situazione precisa: luce,
modalità hardcore, mutator, preset IA, forze in campo e regole (override delle modalità).
"""
from __future__ import annotations

import json
import os
import re
import secrets
import time

BUILTIN = [
    {"id": "notte-hideout", "name": "Notte a Hideout",
     "description": "Cellula insorgente nella cittadina, di notte, contro un reparto di sicurezza ben "
                    "addestrato che rastrella vicolo per vicolo e contrattacca dopo ogni perdita.",
     "scenario": "Scenario_Hideout_Checkpoint_Insurgents", "lighting": "Night", "hardcore": False,
     "mutators": [], "ai_preset": "realistico",
     "overrides": {"coop": {"FriendlyBotQuota": "10", "SoloEnemies": "30", "MinimumEnemies": "24", "MaximumEnemies": "36"}}},
    {"id": "campale-farmhouse", "name": "Battaglia campale a Farmhouse",
     "description": "Push in campo aperto: due compagnie da 40 uomini, insorgenti all'attacco tra fattorie e "
                    "campi, con veicoli e supporto di fuoco. La battaglia comincia anche prima che tu entri.",
     "scenario": "Scenario_Farmhouse_Push_Insurgents", "lighting": "Day", "hardcore": False,
     "mutators": [], "ai_preset": "realistico",
     "overrides": {"versus": {"bBots": "True", "BotQuota": "40", "MinimumPlayers": "0"}}},
    {"id": "fronte-crossing", "name": "Il fronte di Crossing",
     "description": "Frontline nella gola: la linea si sposta a ogni obiettivo. 35 per parte, guerriglieri "
                    "male equipaggiati contro un esercito regolare.",
     "scenario": "Scenario_Crossing_Frontline", "lighting": "Day", "hardcore": False,
     "mutators": ["Guerrillas"], "ai_preset": "realistico",
     "overrides": {"versus": {"bBots": "True", "BotQuota": "35", "MinimumPlayers": "0"}}},
    {"id": "raffineria-notte", "name": "Assalto notturno alla raffineria",
     "description": "Push di notte tra serbatoi e tubazioni: gli insorgenti attaccano un presidio di veterani.",
     "scenario": "Scenario_Refinery_Push_Insurgents", "lighting": "Night", "hardcore": False,
     "mutators": [], "ai_preset": "veterani",
     "overrides": {"versus": {"bBots": "True", "BotQuota": "30"}}},
    {"id": "hardcore-precinct", "name": "Precinct, senza rete",
     "description": "Checkpoint Hardcore nel quartiere urbano: niente aiuti a schermo, rinforzi contati, "
                    "nemici realistici. Ogni errore costa caro.",
     "scenario": "Scenario_Precinct_Checkpoint_Insurgents", "lighting": "Day", "hardcore": True,
     "mutators": [], "ai_preset": "realistico",
     "overrides": {"coop": {"FriendlyBotQuota": "8", "SoloEnemies": "28", "MinimumEnemies": "20", "MaximumEnemies": "32"}}},
    {"id": "summit-notte", "name": "Summit al buio",
     "description": "Villaggio di montagna di notte: molte posizioni difese, imboscate frequenti, veterani.",
     "scenario": "Scenario_Summit_Checkpoint_Insurgents", "lighting": "Night", "hardcore": False,
     "mutators": [], "ai_preset": "veterani",
     "overrides": {"coop": {"FriendlyBotQuota": "6", "SoloEnemies": "26", "MinimumEnemies": "20", "MaximumEnemies": "30"}}},
    {"id": "grande-offensiva-tell", "name": "Grande offensiva a Tell",
     "description": "Checkpoint su larga scala sul sito archeologico: oltre 40 nemici tra difese e "
                    "contrattacchi e altrettanti compagni. Pensata per il limite di Balthasar.",
     "scenario": "Scenario_Tell_Checkpoint_Insurgents", "lighting": "Day", "hardcore": False,
     "mutators": [], "ai_preset": "realistico",
     "overrides": {"coop": {"FriendlyBotQuota": "16", "SoloEnemies": "44", "MinimumEnemies": "44", "MaximumEnemies": "54"},
                   "INSCheckpointGameMode": {"FinalCacheBotQuotaMultiplier": "1.3"}}},
    {"id": "firefight-ministry", "name": "Scontro al Ministero",
     "description": "Firefight senza rientri nel complesso ministeriale: 20 per parte, chi cade aspetta che "
                    "la squadra conquisti un obiettivo.",
     "scenario": "Scenario_Ministry_Firefight_A", "lighting": "Day", "hardcore": False,
     "mutators": [], "ai_preset": "realistico",
     "overrides": {"versus": {"bBots": "True", "BotQuota": "20", "MinimumPlayers": "0"}}},
    {"id": "tideway-fiume", "name": "Lungo il fiume a Tideway",
     "description": "Checkpoint tra palmeti e canali, all'alba della ribellione: equipaggiamenti improvvisati.",
     "scenario": "Scenario_Tideway_Checkpoint_Insurgents", "lighting": "Day", "hardcore": False,
     "mutators": ["Guerrillas"], "ai_preset": "realistico",
     "overrides": {"coop": {"FriendlyBotQuota": "10", "SoloEnemies": "30", "MinimumEnemies": "24", "MaximumEnemies": "36"}}},
]

FIELDS = ("name", "description", "scenario", "lighting", "hardcore", "mutators", "ai_preset", "overrides", "ai",
          "maxplayers")


class Library:
    def __init__(self, data_dir: str):
        self.path = os.path.join(data_dir, "battaglie.json")
        self.user: list[dict] = []
        if os.path.isfile(self.path):
            try:
                with open(self.path, encoding="utf-8") as f:
                    self.user = json.load(f)
            except (OSError, ValueError):
                self.user = []

    def _save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.user, f, indent=1, ensure_ascii=False)
        os.replace(tmp, self.path)

    def all(self) -> list[dict]:
        return [dict(b, builtin=True) for b in BUILTIN] + [dict(b, builtin=False) for b in self.user]

    def get(self, bid: str) -> dict | None:
        return next((b for b in self.all() if b["id"] == bid), None)

    def save(self, battle: dict) -> dict:
        name = str(battle.get("name") or "").strip()[:80]
        if not name:
            raise ValueError("serve un nome")
        b = {k: battle.get(k) for k in FIELDS if k in battle}
        b["name"] = name
        b["description"] = str(b.get("description") or "")[:600]
        bid = battle.get("id")
        if bid and any(x["id"] == bid for x in BUILTIN):
            bid = None                       # una battaglia pronta modificata diventa una copia
        if bid and any(x["id"] == bid for x in self.user):
            b["id"] = bid
            b["updated"] = time.time()
            self.user = [b if x["id"] == bid else x for x in self.user]
        else:
            slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "battaglia"
            b["id"] = f"{slug}-{secrets.token_hex(2)}"
            b["created"] = time.time()
            self.user.append(b)
        self._save()
        return b

    def delete(self, bid: str):
        if any(x["id"] == bid for x in BUILTIN):
            raise ValueError("le battaglie pronte non si cancellano")
        self.user = [x for x in self.user if x["id"] != bid]
        self._save()

    @staticmethod
    def to_session(session: dict, b: dict, ai_catalog) -> dict:
        """Sessione con la battaglia caricata (gli override della battaglia vincono sugli attuali)."""
        s = dict(session)
        for k in ("scenario", "lighting", "hardcore", "mutators", "maxplayers"):
            if b.get(k) is not None:
                s[k] = b[k]
        if b.get("ai_preset") in ai_catalog.presets:
            s = ai_catalog.apply_preset(s, b["ai_preset"])
        if b.get("ai"):
            s["ai"] = b["ai"]
        ov = {scope: dict(v) for scope, v in (s.get("overrides") or {}).items()}
        for scope, props in (b.get("overrides") or {}).items():
            ov.setdefault(scope, {}).update(props)
        # MinimumPlayers=0 vale solo per le battaglie che lo chiedono
        if "MinimumPlayers" not in (b.get("overrides") or {}).get("versus", {}):
            ov.get("versus", {}).pop("MinimumPlayers", None)
        ov.get("*", {}).pop("MinimumPlayers", None)
        s["overrides"] = {k: v for k, v in ov.items() if v}
        return s
