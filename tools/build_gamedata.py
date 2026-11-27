#!/usr/bin/env python3
"""Genera server/panel/data/gamedata.json dal catalogo raccolto via RCON (docs/catalogo/).

    python3 tools/build_gamedata.py

Il catalogo si rifà con lo script di Balthasar `catalogo.sh` (vedi docs/fase1-collaudo.md):
`maps-scenarios.txt` è l'uscita di `maps` + `scenarios`, `props-*.txt` quella di
`listgamemodeproperties` dopo un `travelscenario` per ogni modalità.
"""
from __future__ import annotations

import glob
import json
import os
import re

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CAT = os.path.join(ROOT, "docs", "catalogo")
OUT = os.path.join(ROOT, "server", "panel", "data", "gamedata.json")

# Nome del livello (URL) -> nome della mappa in gioco
MAP_TITLES = {
    "Bab": "Bab", "Buhriz": "Tideway", "Canyon": "Crossing", "Compound": "Outskirts",
    "Farmhouse": "Farmhouse", "Ministry": "Ministry", "Mountain": "Summit", "Oilfield": "Refinery",
    "PowerPlant": "Power Plant", "Precinct": "Precinct", "Sinjar": "Hillside", "Tell": "Tell",
    "Town": "Hideout",
}
MAP_INFO = {  # ambientazione, per la libreria degli scenari
    "Bab": "città vecchia, vicoli e cortili", "Buhriz": "villaggio fluviale tra palmeti e canali",
    "Canyon": "gola rocciosa con ponte e villaggio", "Compound": "periferia con compound murati",
    "Farmhouse": "campagna, fattorie e campi aperti", "Ministry": "complesso ministeriale urbano",
    "Mountain": "villaggio di montagna e osservatorio", "Oilfield": "raffineria e impianti industriali",
    "PowerPlant": "centrale elettrica e quartiere operaio", "Precinct": "quartiere urbano e commissariato",
    "Sinjar": "collina, cittadella e case in pendio", "Tell": "sito archeologico e villaggio sul tell",
    "Town": "cittadina, vicoli e mercato",
}

# Modalità: classe -> (etichetta, cooperativa, descrizione, valore di ?Game= se serve forzarla)
MODES = {
    "INSCheckpointGameMode": ("Checkpoint", True,
        "Cooperativa: la squadra avanza conquistando un obiettivo dopo l'altro contro i bot, "
        "che contrattaccano dopo ogni conquista.", None),
    "INSCheckpointHardcoreGameMode": ("Checkpoint Hardcore", True,
        "Checkpoint senza interfaccia di aiuto, rinforzi limitati e armi raccolte sul campo.",
        "CheckpointHardcore"),
    "INSOutpostGameMode": ("Outpost", True,
        "Cooperativa difensiva: tenere le posizioni contro ondate di attaccanti.", None),
    "INSPushGameMode": ("Push", False,
        "Versus: gli attaccanti spingono sugli obiettivi in sequenza, i difensori arretrano.", None),
    "INSFrontlineGameMode": ("Frontline", False,
        "Versus: una linea del fronte si sposta in base agli obiettivi conquistati.", None),
    "INSFirefightGameMode": ("Firefight", False,
        "Versus senza rientri: i compagni tornano solo conquistando obiettivi.", None),
    "INSSkirmishGameMode": ("Skirmish", False,
        "Versus: conquista degli obiettivi e distruzione del deposito nemico, rientri a ondate.", None),
    "DominationGameMode": ("Domination", False,
        "Versus: tenere più punti contemporaneamente per accumulare punteggio.", None),
    "INSTeamDeathmatchGameMode": ("Team Deathmatch", False, "Versus: vince chi elimina di più.", None),
}
CATALOG_FILES = {
    "INSCheckpointGameMode": "props-Scenario_Hideout_Checkpoint_Insurgents.txt",
    "INSCheckpointHardcoreGameMode": "props-CheckpointHardcore.txt",
    "INSOutpostGameMode": "props-Scenario_Hideout_Outpost.txt",
    "INSPushGameMode": "props-Scenario_Hideout_Push_Insurgents.txt",
    "INSFrontlineGameMode": "props-Scenario_Hideout_Frontline.txt",
    "INSFirefightGameMode": "props-Scenario_Hideout_Firefight_East.txt",
    "INSSkirmishGameMode": "props-Scenario_Hideout_Skirmish.txt",
    "DominationGameMode": "props-Scenario_Hideout_Domination.txt",
    "INSTeamDeathmatchGameMode": "props-Scenario_Hideout_Team_Deathmatch.txt",
}

# Mutator: nome per ?Mutators= -> descrizione (classi BP_Mutator_* e native nel binario)
MUTATORS = {
    "AllYouCanEat": "Punti equipaggiamento illimitati",
    "AntiMaterielRiflesOnly": "Solo fucili anti-materiale",
    "BoltActionsOnly": "Solo fucili a otturatore",
    "Broke": "Pochi punti equipaggiamento",
    "BulletSponge": "Salute molto più alta",
    "Competitive": "Regole competitive",
    "CompetitiveLoadouts": "Equipaggiamenti competitivi",
    "FastMovement": "Movimento più rapido",
    "Frenzy": "Frenesia: nemici solo corpo a corpo (evento)",
    "Guerrillas": "Guerriglia: equipaggiamenti economici e improvvisati",
    "Hardcore": "Hardcore: niente HUD d'aiuto, danni realistici",
    "HeadshotOnly": "Solo colpi alla testa",
    "HotPotato": "Granata alla morte",
    "LockedAim": "Mira bloccata al centro",
    "NoAim": "Niente mira con i congegni",
    "OfficialRules": "Regole ufficiali",
    "PistolsOnly": "Solo pistole",
    "ShotgunsOnly": "Solo fucili a pompa",
    "SlowCaptureTimes": "Conquista degli obiettivi più lenta",
    "SlowMovement": "Movimento più lento",
    "SoldierOfFortune": "I punti equipaggiamento si guadagnano uccidendo",
    "SpecialOperations": "Operazioni speciali: pochi giocatori, molto equipaggiamento",
    "Strapped": "Munizioni scarse",
    "Ultralethal": "Ultraletale: un colpo, un morto",
    "Vampirism": "Le uccisioni restituiscono salute",
    "Warlords": "Signori della guerra",
    "Welrods": "Welrod per tutti",
    "WelrodsOnly": "Solo Welrod",
}

PROP_RE = re.compile(r"^(\w+) = (.*) \(([^,()]+), ([^()]+)\)\s*$")


def parse_props(path: str) -> list[dict]:
    out = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = PROP_RE.match(line.rstrip("\n"))
            if not m:
                continue
            name, value, typ, flags = m.groups()
            if "Config" not in flags:
                continue
            out.append({"name": name, "default": value.strip(), "type": typ.strip()})
    return out


def kind_of(typ: str) -> str:
    t = typ.lower()
    if t == "bool":
        return "bool"
    if t in ("int32", "uint8", "int64", "uint32", "int16"):
        return "int"
    if t == "float":
        return "float"
    if t in ("fstring", "fname", "ftext"):
        return "string"
    return "raw"


def main():
    scen_re = re.compile(r"^(Scenario_\w+) \(level: (\w+), gamemode: Class'/Script/Insurgency\.(\w+)'\)")
    maps, scenarios = [], []
    with open(os.path.join(CAT, "maps-scenarios.txt"), encoding="utf-8") as f:
        sect = None
        for line in f:
            line = line.strip()
            if line.startswith("### "):
                sect = line[4:]
                continue
            if sect == "maps" and line:
                maps.append(line)
            elif sect == "scenarios":
                m = scen_re.match(line)
                if m:
                    sid, level, mode = m.groups()
                    side = "insurgents" if sid.endswith("_Insurgents") else \
                        "security" if sid.lower().endswith("_security") else None
                    variant = None
                    vm = re.search(r"_(East|West|A|B)$", sid)
                    if vm:
                        variant = vm.group(1)
                    scenarios.append({"id": sid, "level": level, "mode": mode, "side": side,
                                      "variant": variant})
    modes = {}
    for cls, (label, coop, desc, game) in MODES.items():
        path = os.path.join(CAT, CATALOG_FILES[cls])
        props = parse_props(path) if os.path.isfile(path) else []
        for p in props:
            p["kind"] = kind_of(p["type"])
        modes[cls] = {"label": label, "coop": coop, "description": desc, "game": game, "props": props}
    data = {
        "build": 148558,
        "maps": [{"level": m, "title": MAP_TITLES.get(m, m), "info": MAP_INFO.get(m, "")} for m in maps],
        "scenarios": scenarios,
        "modes": modes,
        "mutators": [{"id": k, "label": v} for k, v in MUTATORS.items()],
        "lighting": [{"id": "Day", "label": "Giorno"}, {"id": "Night", "label": "Notte"}],
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(f"{OUT}: {len(maps)} mappe, {len(scenarios)} scenari, "
          + ", ".join(f"{v['label']} {len(v['props'])}" for v in modes.values()))


if __name__ == "__main__":
    main()
