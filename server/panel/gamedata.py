"""Dati di gioco: mappe, scenari, modalità con le loro proprietà, mutator (data/gamedata.json)."""
from __future__ import annotations

import json
import os
import re

from .config import PANEL_DATA

SCOPES = ("*", "coop", "versus")       # ambiti delle proprietà oltre alle singole classi
SCOPE_LABELS = {"*": "Tutte le modalità", "coop": "Cooperative", "versus": "Versus"}


class GameData:
    def __init__(self, path: str | None = None):
        path = path or os.path.join(PANEL_DATA, "gamedata.json")
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        self.build = d.get("build")
        self.maps = {m["level"]: m for m in d["maps"]}
        self.modes = d["modes"]
        self.mutators = {m["id"]: m["label"] for m in d["mutators"]}
        self.lighting = [x["id"] for x in d["lighting"]]
        self.scenarios = {}
        for s in d["scenarios"]:
            if s["mode"] not in self.modes:          # Range, Tutorial: non giocabili sul server
                continue
            s = dict(s)
            s["title"] = self.scenario_title(s)
            self.scenarios[s["id"]] = s
        self._props = {cls: {p["name"]: p for p in m["props"]} for cls, m in self.modes.items()}

    # ------------------------------------------------------------------ scenari
    def scenario_title(self, s: dict) -> str:
        m = self.maps.get(s["level"], {})
        mode = self.modes.get(s["mode"], {}).get("label", s["mode"])
        side = {"insurgents": "insorgenti", "security": "sicurezza"}.get(s.get("side"), "")
        bits = [m.get("title", s["level"]), mode]
        if side:
            bits.append(side)
        if s.get("variant"):
            bits.append({"East": "est", "West": "ovest"}.get(s["variant"], s["variant"]))
        return " · ".join(bits)

    def scenario(self, sid: str) -> dict | None:
        return self.scenarios.get(sid)

    def mode_class(self, sid: str, hardcore: bool = False) -> str | None:
        s = self.scenarios.get(sid)
        if not s:
            return None
        if hardcore and s["mode"] == "INSCheckpointGameMode":
            return "INSCheckpointHardcoreGameMode"
        return s["mode"]

    def is_coop(self, cls: str) -> bool:
        return bool(self.modes.get(cls, {}).get("coop"))

    # ------------------------------------------------------------------ proprietà
    def prop(self, cls: str, name: str) -> dict | None:
        return self._props.get(cls, {}).get(name)

    def classes_for_scope(self, scope: str) -> list[str]:
        if scope == "*":
            return list(self.modes)
        if scope == "coop":
            return [c for c in self.modes if self.is_coop(c)]
        if scope == "versus":
            return [c for c in self.modes if not self.is_coop(c)]
        return [scope] if scope in self.modes else []

    def scope_props(self, scope: str) -> list[dict]:
        """Proprietà modificabili in un ambito: quelle presenti in tutte le sue classi."""
        classes = self.classes_for_scope(scope)
        if not classes:
            return []
        names = set(self._props[classes[0]])
        for c in classes[1:]:
            names &= set(self._props[c])
        base = self._props[classes[0]]
        return [base[n] for n in base if n in names]

    def effective_overrides(self, overrides: dict, cls: str) -> dict:
        """Valori per una classe: tutte < cooperative/versus < classe (le più specifiche vincono)."""
        out = {}
        family = "coop" if self.is_coop(cls) else "versus"
        for scope in ("*", family, cls):
            for k, v in (overrides.get(scope) or {}).items():
                if k in self._props.get(cls, {}):
                    out[k] = v
        return out

    def check_value(self, cls_or_scope: str, name: str, value) -> str:
        """Normalizza un valore per l'ini; solleva ValueError se non valido."""
        classes = self.classes_for_scope(cls_or_scope)
        p = None
        for c in classes:
            p = self.prop(c, name)
            if p:
                break
        if not p:
            raise ValueError(f"proprietà sconosciuta in {cls_or_scope}: {name}")
        k, s = p["kind"], str(value).strip()
        if k == "bool":
            if s.lower() in ("1", "true", "on", "yes", "sì", "si"):
                return "True"
            if s.lower() in ("0", "false", "off", "no", ""):
                return "False"
            raise ValueError(f"{name}: atteso vero/falso")
        if k == "int":
            try:
                v = int(float(s))
            except ValueError:
                raise ValueError(f"{name}: atteso un intero") from None
            if p["type"] == "uint8" and not 0 <= v <= 255:
                raise ValueError(f"{name}: fuori intervallo 0-255")
            return str(v)
        if k == "float":
            try:
                return format(float(s), ".6g")
            except ValueError:
                raise ValueError(f"{name}: atteso un numero") from None
        if re.search(r"[\r\n]", s) or len(s) > 2000:
            raise ValueError(f"{name}: valore non valido")
        return s

    # ------------------------------------------------------------------ elenchi per le pagine
    def meta(self) -> dict:
        return {
            "build": self.build,
            "maps": list(self.maps.values()),
            "scenarios": list(self.scenarios.values()),
            "modes": {k: {"label": v["label"], "coop": v["coop"], "description": v["description"],
                          "props": v["props"]} for k, v in self.modes.items()},
            "scopes": [{"id": s, "label": SCOPE_LABELS[s], "props": self.scope_props(s)} for s in SCOPES],
            "mutators": [{"id": k, "label": v} for k, v in self.mutators.items()],
            "lighting": self.lighting,
        }
