"""Il singolo soldato: modifica dell'asset BotSkillConfig tramite un pak caricato solo dal server.

Come funziona (docs/botskill.md):
- precisione, reazione, vista, udito, soppressione, morale e granate dei bot stanno nei DataAsset
  `DefaultBotSkillConfig` (bot normali) e `HardcoreBotSkillConfig` (Checkpoint Hardcore);
- il pannello legge gli originali dai pak del gioco, applica i valori scelti (aggiungendo le
  proprietà che l'asset non salva perché uguali al default C++) e scrive
  `Insurgency/Content/Paks/SandLAN-BotSkill_P.pak`, che il server monta con priorità più alta;
- i client non ne hanno bisogno: l'IA gira solo sul server. Vale dal riavvio successivo.
"""
from __future__ import annotations

import hashlib
import json
import os

from . import ue4pkg as U
from .config import PANEL_DATA

ASSETS = {
    "default": "Insurgency/Content/Game/Data/Bots/DefaultBotSkillConfig",
    "hardcore": "Insurgency/Content/Game/Data/Bots/HardcoreBotSkillConfig",
}
PAK_NAME = "SandLAN-BotSkill_P.pak"

# (nome, gruppo, etichetta, spiegazione, min, max, unità)
FIELDS = [
    # vista
    ("SightRangeIdle", "vista", "Vista a riposo", "Distanza entro cui un bot tranquillo può notare un nemico.", 500, 50000, "cm"),
    ("SightRangeAlert", "vista", "Vista in allerta", "Distanza di avvistamento quando è già in allerta o in combattimento.", 500, 80000, "cm"),
    ("SightRangeWithinSmokeGrenade", "vista", "Vista attraverso il fumo", "Quanto vede attraverso una cortina fumogena.", 0, 10000, "cm"),
    ("SightRangeWithinSmokeGrenadeEye", "vista", "Vista dentro il fumo", "Quanto vede stando dentro il fumo.", 0, 5000, "cm"),
    ("SightRangeSmokeEyeFrac", "vista", "Frazione di fumo che acceca", "Densità oltre cui il fumo blocca la vista.", 0, 1, ""),
    # individuazione
    ("DistanceRange", "individuazione", "Distanza «lontana»", "Riferimento per le probabilità a distanza e i ritardi di reazione.", 1000, 50000, "cm"),
    ("CloseRange", "individuazione", "Distanza «vicina»", "Riferimento per le probabilità e i ritardi a distanza ravvicinata.", 100, 5000, "cm"),
    ("ChanceAtDistanceStanding", "individuazione", "In piedi, lontano", "Probabilità di essere individuato in piedi alla distanza lontana.", 0, 100, "%"),
    ("ChanceAtCloseRangeStanding", "individuazione", "In piedi, vicino", "", 0, 100, "%"),
    ("ChanceAtDistanceCrouched", "individuazione", "Accovacciato, lontano", "", 0, 100, "%"),
    ("ChanceAtCloseRangeCrouched", "individuazione", "Accovacciato, vicino", "", 0, 100, "%"),
    ("ChanceAtDistanceProne", "individuazione", "Prono, lontano", "0 = chi è a terra e lontano non viene notato.", 0, 100, "%"),
    ("ChanceAtCloseRangeProne", "individuazione", "Prono, vicino", "", 0, 100, "%"),
    ("ChanceMovingMultiplier", "individuazione", "Moltiplicatore se ti muovi", "Muoversi attira l'attenzione.", 0, 10, "×"),
    ("ChanceSprintMultiplier", "individuazione", "Moltiplicatore se corri", "", 0, 10, "×"),
    # udito
    ("HearAwareDistanceGunshot", "udito", "Sente gli spari entro", "Gli spari attirano i bot entro questa distanza.", 0, 50000, "cm"),
    ("HearAwareDistanceRadial", "udito", "Udito generico", "", 0, 20000, "cm"),
    ("HearAwareDistanceFootsteps", "udito", "Passi", "", 0, 5000, "cm"),
    ("HearAwareDistanceSprintFootstep", "udito", "Passi di corsa", "", 0, 10000, "cm"),
    ("HearDistanceFootstepsRunning", "udito", "Portata dei passi normali", "", 0, 10000, "cm"),
    ("HearDistanceFootstepsSprinting", "udito", "Portata dei passi di corsa", "", 0, 10000, "cm"),
    ("HearAwareDistanceDoor", "udito", "Porte", "", 0, 5000, "cm"),
    ("HearAwareDistanceBreach", "udito", "Sfondamenti", "", 0, 10000, "cm"),
    ("HearAwareDistanceRigExplosive", "udito", "Cariche esplosive piazzate", "", 0, 10000, "cm"),
    # mira e reazione
    ("AccuracyMultiplier", "mira", "Precisione", "1 = normale; più alto = colpi più precisi.", 0.05, 5, "×"),
    ("SuppressionAccuracyMultiplier", "mira", "Precisione sotto soppressione", "Quanto resta della precisione quando il bot è sotto fuoco: più basso = la soppressione funziona di più.", 0, 1, "×"),
    ("AttackDelayClose", "mira", "Reazione a distanza ravvicinata", "Secondi prima di aprire il fuoco su un nemico vicino appena visto.", 0, 5, "s"),
    ("AttackDelayDistant", "mira", "Reazione a distanza", "Secondi prima di aprire il fuoco su un nemico lontano.", 0, 10, "s"),
    ("AttackDelayMelee", "mira", "Reazione corpo a corpo", "", 0, 5, "s"),
    ("TurnSpeedMinAngle", "mira", "Rotazione fine", "Velocità con cui corregge piccoli errori di mira.", 1, 720, "°/s"),
    ("TurnSpeedMaxAngle", "mira", "Rotazione ampia", "Velocità con cui si gira verso un bersaglio lontano dal centro.", 1, 720, "°/s"),
    ("TurnSpeedMinAngleThreshold", "mira", "Soglia rotazione fine", "", 0, 180, "°"),
    ("TurnSpeedMaxAngleThreshold", "mira", "Soglia rotazione ampia", "", 0, 180, "°"),
    ("ZeroTimeMultiplierEasy", "mira", "Tempo di mira a difficoltà 0", "Moltiplica il tempo per stringere la mira quando la difficoltà è bassa.", 0.1, 10, "×"),
    ("ZeroTimeMultiplierHard", "mira", "Tempo di mira a difficoltà 1", "", 0.1, 10, "×"),
    ("BloatBoxMultiplierEasy", "mira", "Errore di mira a difficoltà 0", "Ampiezza dell'area di errore attorno al bersaglio.", 0.1, 10, "×"),
    ("BloatBoxMultiplierHard", "mira", "Errore di mira a difficoltà 1", "", 0.1, 10, "×"),
    ("BloatBoxMultiplierDistance", "mira", "Errore di mira in più a distanza", "", 0.1, 10, "×"),
    ("BloatBoxMultiplierMinDistance", "mira", "Da quale distanza cresce l'errore", "", 0, 50000, "cm"),
    ("BloatBoxMultiplierMaxDistance", "mira", "A quale distanza l'errore è massimo", "", 0, 100000, "cm"),
    # copertura e soppressione
    ("CoverSuppressionToCowerCombat", "copertura", "Si ripara in combattimento oltre", "Livello di soppressione (0–1) che lo fa abbassare dietro un riparo mentre combatte.", 0, 1, ""),
    ("CoverSuppressionToCower", "copertura", "Si ripara oltre", "Soppressione che lo fa rannicchiare.", 0, 1, ""),
    ("CoverSuppressionToRecover", "copertura", "Riprende sotto", "Soppressione sotto cui torna a combattere.", 0, 1, ""),
    ("CoverCowerMinTime", "copertura", "Tempo minimo al riparo", "", 0, 30, "s"),
    # morale
    ("MoraleLostOnDeath", "morale", "Morale perso per un compagno ucciso", "", 0, 100, ""),
    ("MoraleLostOnHeadShot", "morale", "… ucciso con un colpo alla testa", "", 0, 100, ""),
    ("MoraleLostOnGruesomeDeath", "morale", "… morte cruenta (esplosioni, fuoco)", "", 0, 100, ""),
    ("MoraleToRetreat", "morale", "Ripiega sotto", "Morale (0–100) sotto cui il bot ripiega.", 0, 100, ""),
    ("MoraleToRecover", "morale", "Torna a combattere sopra", "", 0, 100, ""),
    ("MoraleRestoreTime", "morale", "Tempo di recupero del morale", "", 0, 120, "s"),
    # imboscata
    ("AmbushBonusDistance", "imboscata", "Distanza utile all'imboscata", "", 0, 20000, "cm"),
    ("AmbushReactionTimeMultiplier", "imboscata", "Reazione da imboscata", "Moltiplicatore dei tempi di reazione di chi è appostato.", 0.1, 5, "×"),
    ("AmbushAccuracyMultiplier", "imboscata", "Precisione da imboscata", "", 0.1, 5, "×"),
    ("AmbushTurnSpeedMultiplier", "imboscata", "Rotazione da imboscata", "", 0.1, 5, "×"),
    # granate e razzi
    ("SquadGrenadeCooldown", "granate", "Pausa tra granate della squadra", "", 0, 600, "s"),
    ("GrenadeMinimumDistance", "granate", "Distanza minima di lancio", "", 0, 10000, "cm"),
    ("GrenadeInaccuracyMaxDistance", "granate", "Distanza di massima imprecisione", "", 0, 10000, "cm"),
    ("FragGrenadeMinDetonateTime", "granate", "Ritardo minimo di detonazione", "", 0, 10, "s"),
    ("bCanGrenadeWithLOS", "granate", "Lancia granate anche se ti vede", "", None, None, "bool"),
    ("bOnlyGrenadeUnreachable", "granate", "Granate solo su bersagli irraggiungibili", "", None, None, "bool"),
    ("DoorBreachAwareDistance", "granate", "Sente gli sfondamenti entro", "", 0, 10000, "cm"),
    ("RocketSquadCooldown", "granate", "Pausa tra razzi della squadra", "", 0, 600, "s"),
    ("RocketMinimumDistance", "granate", "Distanza minima per i razzi", "", 0, 20000, "cm"),
    ("RocketMinimumClusterSize", "granate", "Nemici raggruppati per un razzo", "", 1, 10, ""),
    # memoria e altro
    ("MemoryMaxAge", "altro", "Memoria dei contatti", "Per quanto ricorda dove ha visto o sentito un nemico.", 0, 600, "s"),
    ("bBotUsesVehicles", "altro", "Usa i veicoli", "", None, None, "bool"),
    ("bBotIgnoresDamage", "altro", "Invulnerabile (solo test)", "", None, None, "bool"),
    ("bBotHasInfiniteAmmo", "altro", "Munizioni infinite (solo test)", "", None, None, "bool"),
]
GROUPS = [("vista", "Vista"), ("individuazione", "Individuazione e mimetismo"), ("udito", "Udito"),
          ("mira", "Mira e reazione"), ("copertura", "Copertura e soppressione"), ("morale", "Morale"),
          ("imboscata", "Imboscata"), ("granate", "Granate, razzi e sfondamenti"), ("altro", "Memoria e altro")]
SPREAD_FIELDS = ("MinAttackDegrees", "MinAttackDegreesClose", "MaxAttackDegrees")
ZERO_FIELDS = ("ProjectileSpreadZeroTimeFar", "ProjectileSpreadZeroTimeClose")

# Preset del soldato (i valori assenti restano quelli del gioco). Vedi docs/botskill.md.
PRESETS = {
    "originale": {},
    "reclute": {
        "values": {"AccuracyMultiplier": 0.8, "SuppressionAccuracyMultiplier": 0.15, "AttackDelayClose": 0.75,
                   "AttackDelayDistant": 2.0, "SightRangeIdle": 4000, "MoraleToRetreat": 35, "MoraleLostOnDeath": 25,
                   "MoraleLostOnGruesomeDeath": 45, "CoverSuppressionToCowerCombat": 0.4, "CoverSuppressionToCower": 0.3,
                   "CoverCowerMinTime": 4, "MemoryMaxAge": 45},
        "zerotime": 1.3, "spread": 1.25,
    },
    "realistico": {
        "values": {"AccuracyMultiplier": 1.0, "SuppressionAccuracyMultiplier": 0.2, "AttackDelayClose": 0.45,
                   "AttackDelayDistant": 1.4, "SightRangeIdle": 6000, "SightRangeAlert": 20000,
                   "HearAwareDistanceGunshot": 9000, "ChanceMovingMultiplier": 1.6, "ChanceSprintMultiplier": 2.5,
                   "CoverSuppressionToCowerCombat": 0.5, "CoverSuppressionToCower": 0.35, "CoverSuppressionToRecover": 0.2,
                   "CoverCowerMinTime": 3.0, "MoraleLostOnDeath": 20, "MoraleLostOnHeadShot": 40,
                   "MoraleLostOnGruesomeDeath": 40, "MoraleToRetreat": 25, "MoraleToRecover": 80, "MoraleRestoreTime": 20,
                   "AmbushReactionTimeMultiplier": 1.4, "AmbushAccuracyMultiplier": 1.2, "SquadGrenadeCooldown": 35,
                   "MemoryMaxAge": 75},
        "zerotime": 1.15, "spread": 1.0,
    },
    "veterani": {
        "values": {"AccuracyMultiplier": 1.15, "SuppressionAccuracyMultiplier": 0.25, "AttackDelayClose": 0.4,
                   "AttackDelayDistant": 1.2, "SightRangeIdle": 7000, "SightRangeAlert": 22000,
                   "HearAwareDistanceGunshot": 11000, "ChanceMovingMultiplier": 1.8, "ChanceSprintMultiplier": 2.8,
                   "CoverSuppressionToCowerCombat": 0.6, "CoverSuppressionToCower": 0.45, "CoverSuppressionToRecover": 0.25,
                   "CoverCowerMinTime": 2.5, "MoraleLostOnDeath": 15, "MoraleToRetreat": 15, "MoraleToRecover": 75,
                   "MoraleRestoreTime": 15, "AmbushReactionTimeMultiplier": 1.3, "AmbushAccuracyMultiplier": 1.3,
                   "SquadGrenadeCooldown": 30, "MemoryMaxAge": 90},
        "zerotime": 1.0, "spread": 0.95,
    },
}


def _schema() -> dict:
    with open(os.path.join(PANEL_DATA, "botskill-schema.json"), encoding="utf-8") as f:
        return json.load(f)


class BotSkill:
    def __init__(self, game_root: str):
        self.game_root = game_root
        sch = _schema()
        self.cpp = {p["name"]: p for p in sch["classes"]["BotSkillConfig"]}
        self.struct_cpp = {p["name"]: p["default"] for p in sch["structs"]["FirearmAIConfig"]}
        self.fields = {f[0]: f for f in FIELDS if f[0] in self.cpp}
        self._orig: dict[str, tuple[bytes, bytes]] = {}

    @property
    def paks_dir(self) -> str:
        return os.path.join(self.game_root, "Insurgency", "Content", "Paks")

    @property
    def pak_path(self) -> str:
        return os.path.join(self.paks_dir, PAK_NAME)

    def original(self, key: str) -> tuple[bytes, bytes]:
        if key not in self._orig:
            base = ASSETS[key]
            self._orig[key] = (U.find_in_paks(self.paks_dir, base + ".uasset"), U.find_in_paks(self.paks_dir, base + ".uexp"))
        return self._orig[key]

    def game_values(self, key: str = "default") -> dict:
        """Valori in uso nel gioco: default C++ sovrascritti da quelli salvati nell'asset."""
        out = {n: self.cpp[n]["default"] for n in self.fields}
        try:
            pkg = U.Package(*self.original(key))
        except (OSError, ValueError, FileNotFoundError):
            return out
        for p in pkg.props:
            if p.name in out and not isinstance(p.value, (bytes, list)):
                out[p.name] = p.value
        return out

    # ------------------------------------------------------------------ validazione
    def validate(self, bs: dict | None) -> dict:
        bs = bs or {}
        vals = {}
        for k, v in (bs.get("values") or {}).items():
            f = self.fields.get(k)
            if not f or v in (None, ""):
                continue
            typ = self.cpp[k]["type"]
            if typ == "BoolProperty":
                vals[k] = v in (True, 1, "1", "true", "True", "on")
                continue
            try:
                num = float(v)
            except (TypeError, ValueError):
                raise ValueError(f"{f[2]}: atteso un numero") from None
            if not f[4] <= num <= f[5]:
                raise ValueError(f"{f[2]}: fuori intervallo {f[4]}–{f[5]}")
            vals[k] = int(num) if typ == "IntProperty" else round(num, 4)
        out = {"values": vals, "hardcore": bs.get("hardcore", False) in (True, 1, "1", "true", "True", "on")}
        for k in ("spread", "zerotime"):
            try:
                x = float(bs.get(k, 1.0) or 1.0)
            except (TypeError, ValueError):
                raise ValueError("moltiplicatore non valido") from None
            if not 0.25 <= x <= 4:
                raise ValueError("i moltiplicatori di mira vanno da 0,25 a 4")
            out[k] = round(x, 3)
        return out

    @staticmethod
    def is_empty(bs: dict) -> bool:
        return not bs.get("values") and bs.get("spread", 1) == 1 and bs.get("zerotime", 1) == 1

    # ------------------------------------------------------------------ costruzione del pak
    def _apply(self, pkg: U.Package, bs: dict):
        for name, val in bs["values"].items():
            typ = self.cpp[name]["type"]
            p = pkg.find(name)
            if p is None:
                pkg.props.append(U.Prop(name, typ, bool(val) if typ == "BoolProperty" else val))
            else:
                p.value = bool(val) if typ == "BoolProperty" else val
        scales = [(SPREAD_FIELDS, bs.get("spread", 1.0)), (ZERO_FIELDS, bs.get("zerotime", 1.0))]
        if all(s == 1 for _, s in scales):
            return
        structs = []
        dc = pkg.find("DefaultCategoryConfig")
        if dc is not None and isinstance(dc.value, list):
            structs.append(dc.value)
        wc = pkg.find("WeaponCategoryConfigs")
        if wc is not None and isinstance(wc.value, list):
            structs += [sub for _k, sub in wc.value]
        for props in structs:
            for names, scale in scales:
                if scale == 1:
                    continue
                for n in names:
                    p = next((x for x in props if x.name == n), None)
                    if p is None:
                        # membro non salvato: vale il default della struct; va inserito prima dei Vector2D
                        p = U.Prop(n, "FloatProperty", float(self.struct_cpp[n]))
                        props.insert(0, p)
                    p.value = float(p.value) * scale

    def build_files(self, bs: dict) -> dict[str, bytes]:
        files = {}
        for key in (["default", "hardcore"] if bs.get("hardcore") else ["default"]):
            pkg = U.Package(*self.original(key))
            self._apply(pkg, bs)
            a, e = pkg.build()
            files[ASSETS[key] + ".uasset"] = a
            files[ASSETS[key] + ".uexp"] = e
        return files

    def write_pak(self, bs: dict) -> str:
        """Scrive (o toglie) il pak; restituisce un'impronta per capire se serve riavviare."""
        if self.is_empty(bs):
            if os.path.exists(self.pak_path):
                os.remove(self.pak_path)
            return ""
        files = self.build_files(bs)
        U.pak_write(self.pak_path, files)
        return self.digest(bs)

    @staticmethod
    def digest(bs: dict) -> str:
        if BotSkill.is_empty(bs):
            return ""
        return hashlib.sha1(json.dumps(bs, sort_keys=True).encode()).hexdigest()

    def preset(self, name: str) -> dict:
        p = PRESETS.get(name) or {}
        return {"values": dict(p.get("values") or {}), "spread": p.get("spread", 1.0),
                "zerotime": p.get("zerotime", 1.0), "hardcore": False}

    def meta(self) -> dict:
        try:
            game = self.game_values("default")
            hard = self.game_values("hardcore")
        except Exception:
            game, hard = {}, {}
        return {
            "groups": [{"id": g, "label": l} for g, l in GROUPS],
            "fields": [{"name": n, "group": f[1], "label": f[2], "hint": f[3], "min": f[4], "max": f[5], "unit": f[6],
                        "type": self.cpp[n]["type"], "cpp": self.cpp[n]["default"], "game": game.get(n),
                        "hardcore": hard.get(n)} for n, f in self.fields.items()],
            "presets": {k: self.preset(k) for k in PRESETS},
        }
