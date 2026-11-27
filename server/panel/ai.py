"""IA dei bot: leve impostabili da ini e preset.

Dal reverse engineering (docs/re-ia.md): le classi IA di Sandstorm non hanno proprietà Config;
da ini si regolano solo le leve delle modalità (difficoltà, imboscate, territori, rinforzi…,
gestite come override delle modalità) e alcune leve del modulo AI di Unreal (percezione,
budget dei raycast e delle query di copertura), qui sotto. Precisione, reazione, vista,
soppressione e morale del singolo soldato stanno nell'asset BotSkillConfig (vedi botskill.py).
"""
from __future__ import annotations

from .botskill import PRESETS as BOTSKILL_PRESETS

# Sezione Game.ini -> proprietà: (tipo, etichetta, spiegazione, min, max)
ENGINE_KNOBS: dict[str, dict[str, tuple]] = {
    "/Script/AIModule.AISenseConfig_Sight": {
        "PeripheralVisionAngleDegrees": ("float", "Angolo di visione periferica (°)",
            "Metà del cono visivo. 90° = vede tutto ciò che ha davanti; valori più bassi rendono "
            "possibili aggiramenti e sorprese sui fianchi.", 30, 180),
        "AutoSuccessRangeFromLastSeenLocation": ("float", "Aggancio automatico vicino all'ultima posizione vista (cm)",
            "Entro questa distanza dall'ultimo avvistamento il bersaglio resta 'visto' senza nuovi controlli. "
            "-1 = disattivato.", -1, 5000),
    },
    "/Script/AIModule.AISense_Sight": {
        "MaxTracesPerTick": ("int", "Controlli di visibilità per tick",
            "Budget dei raycast di vista: con molti bot, valori più alti li rendono più pronti a notare "
            "i bersagli (costa CPU).", 1, 64),
        "MaxTimeSlicePerTick": ("float", "Tempo massimo per la vista per tick (s)",
            "Limite di tempo per i controlli di vista in ogni tick.", 0.0005, 0.02),
        "DefaultExpirationAge": ("float", "Memoria visiva (s)",
            "Per quanto tempo un bot ricorda un nemico non più visibile.", 0, 120),
    },
    "/Script/AIModule.AISense_Hearing": {
        "DefaultExpirationAge": ("float", "Memoria uditiva (s)",
            "Per quanto tempo un bot ricorda un rumore (spari, passi, porte).", 0, 120),
    },
    "/Script/AIModule.AIPerceptionSystem": {
        "PerceptionAgingRate": ("float", "Invecchiamento degli stimoli (s)",
            "Ogni quanto gli stimoli percepiti invecchiano.", 0.05, 5),
    },
    "/Script/AIModule.EnvQueryManager": {
        "MaxAllowedTestingTime": ("float", "Tempo per le query di copertura (s)",
            "Budget per tick delle query EQS (trovare copertura, aggiramenti, linee di tiro). Più alto = "
            "decisioni tattiche più rapide con molti bot, più CPU.", 0.002, 0.05),
    },
}

# Proprietà delle modalità che i preset IA gestiscono (gli altri override restano intatti)
AI_MODE_KEYS = ["AIDifficulty", "BotAmbushRatio", "BotAmbushRadius", "BotWanderRadius", "BotTerritoryRadius",
                "bBotsUseHumanLoadouts", "BotAmbushRatioCheckpointMinDeaths", "BotAmbushRatioCheckpointMaxDeaths",
                "bCounterAttackReinforce", "bFireSupportAllowed"]

PRESETS = {
    "originale": {
        "label": "Originale",
        "description": "Valori del gioco, nessuna modifica all'IA e nessun pak del soldato.",
        "overrides": {}, "ai": {}, "botskill": "originale",
    },
    "reclute": {
        "label": "Reclute",
        "description": "Nemici poco addestrati: reagiscono tardi, mirano lentamente, sotto fuoco si bloccano, "
                       "dopo poche perdite ripiegano. Per imparare una mappa o per battaglie grandi e caotiche.",
        "overrides": {"*": {"BotAmbushRatio": "0.15"}, "coop": {"AIDifficulty": "0.3"}},
        "ai": {"/Script/AIModule.AISenseConfig_Sight": {"PeripheralVisionAngleDegrees": "65"},
               "/Script/AIModule.AISense_Sight": {"DefaultExpirationAge": "6"}},
        "botskill": "reclute",
    },
    "realistico": {
        "label": "Realistico",
        "description": "Soldati addestrati ma umani: reazione di 0,45–1,4 s, mira che si stringe con il tempo, "
                       "la soppressione li costringe al riparo, dopo perdite pesanti ripiegano. Notano chi si muove, "
                       "sentono gli spari da lontano, si fanno sorprendere sui fianchi. Più imboscate e contrattacchi.",
        "overrides": {"*": {"BotAmbushRatio": "0.35", "BotAmbushRadius": "6000", "BotWanderRadius": "7000",
                            "BotTerritoryRadius": "9000"},
                      "coop": {"AIDifficulty": "0.55", "bBotsUseHumanLoadouts": "True"},
                      "INSCheckpointGameMode": {"bCounterAttackReinforce": "True",
                                                "BotAmbushRatioCheckpointMinDeaths": "0.25",
                                                "BotAmbushRatioCheckpointMaxDeaths": "0.55"}},
        "ai": {"/Script/AIModule.AISenseConfig_Sight": {"PeripheralVisionAngleDegrees": "75",
                                                        "AutoSuccessRangeFromLastSeenLocation": "300"},
               "/Script/AIModule.AISense_Sight": {"MaxTracesPerTick": "12", "DefaultExpirationAge": "15"},
               "/Script/AIModule.AISense_Hearing": {"DefaultExpirationAge": "10"},
               "/Script/AIModule.EnvQueryManager": {"MaxAllowedTestingTime": "0.012"}},
        "botskill": "realistico",
    },
    "veterani": {
        "label": "Veterani",
        "description": "Truppe esperte e disciplinate: individuano prima, reagiscono più in fretta, tengono la "
                       "posizione più a lungo, tendono più imboscate. Impegnativo ma sempre credibile.",
        "overrides": {"*": {"BotAmbushRatio": "0.45", "BotAmbushRadius": "7000", "BotWanderRadius": "6000",
                            "BotTerritoryRadius": "8000"},
                      "coop": {"AIDifficulty": "0.75", "bBotsUseHumanLoadouts": "True"},
                      "INSCheckpointGameMode": {"bCounterAttackReinforce": "True",
                                                "BotAmbushRatioCheckpointMinDeaths": "0.3",
                                                "BotAmbushRatioCheckpointMaxDeaths": "0.6"}},
        "ai": {"/Script/AIModule.AISenseConfig_Sight": {"PeripheralVisionAngleDegrees": "85",
                                                        "AutoSuccessRangeFromLastSeenLocation": "500"},
               "/Script/AIModule.AISense_Sight": {"MaxTracesPerTick": "16", "DefaultExpirationAge": "25"},
               "/Script/AIModule.AISense_Hearing": {"DefaultExpirationAge": "15"},
               "/Script/AIModule.EnvQueryManager": {"MaxAllowedTestingTime": "0.015"}},
        "botskill": "veterani",
    },
}


class AiCatalog:
    def __init__(self):
        self.knobs = ENGINE_KNOBS
        self.presets = PRESETS

    def validate(self, ai: dict) -> dict:
        out = {}
        for section, props in (ai or {}).items():
            spec = self.knobs.get(section)
            if not spec:
                continue
            for k, v in (props or {}).items():
                if k not in spec or v in (None, ""):
                    continue
                kind, label, _hint, lo, hi = spec[k]
                try:
                    num = float(v)
                except (TypeError, ValueError):
                    raise ValueError(f"{label}: atteso un numero") from None
                if not lo <= num <= hi:
                    raise ValueError(f"{label}: fuori intervallo {lo}–{hi}")
                out.setdefault(section, {})[k] = str(int(num)) if kind == "int" else format(num, ".6g")
        return out

    def apply_preset(self, session: dict, name: str) -> dict:
        """Sessione con il preset applicato: sostituisce le sole leve IA, lascia il resto."""
        p = self.presets[name]
        s = dict(session)
        ov = {scope: {k: v for k, v in props.items() if k not in AI_MODE_KEYS}
              for scope, props in (session.get("overrides") or {}).items()}
        for scope, props in p["overrides"].items():
            ov.setdefault(scope, {}).update(props)
        s["overrides"] = {k: v for k, v in ov.items() if v}
        s["ai"] = {sec: dict(v) for sec, v in p["ai"].items()}
        bp = BOTSKILL_PRESETS.get(p.get("botskill") or "originale") or {}
        s["botskill"] = {"values": dict(bp.get("values") or {}), "spread": bp.get("spread", 1.0),
                         "zerotime": bp.get("zerotime", 1.0),
                         "hardcore": (session.get("botskill") or {}).get("hardcore", False)}
        s["ai_preset"] = name
        return s

    def meta(self) -> dict:
        return {
            "knobs": [{"section": sec, "name": k, "kind": v[0], "label": v[1], "hint": v[2], "min": v[3], "max": v[4]}
                      for sec, props in self.knobs.items() for k, v in props.items()],
            "presets": [{"id": k, "label": v["label"], "description": v["description"],
                         "overrides": v["overrides"], "ai": v["ai"]} for k, v in self.presets.items()],
            "mode_keys": AI_MODE_KEYS,
        }
