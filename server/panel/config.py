"""Configurazione del pannello (config.json)."""
from __future__ import annotations

import copy
import json
import logging
import os
import threading

log = logging.getLogger("sandlan.config")

SERVER_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PROJECT_DIR = os.path.abspath(os.path.join(SERVER_DIR, ".."))
PANEL_DATA = os.path.join(os.path.dirname(__file__), "data")

VERSION = "1.0.0"
HOME = os.path.expanduser("~")

DEFAULTS = {
    "server_name": "SandLAN @ Balthasar",
    "public_host": "",                  # IP LAN mostrato ai client ("" = automatico)
    "http_host": "0.0.0.0",
    "http_port": 8027,
    "admin_user": "admin",
    "admin_password": "",               # vuota = accesso admin disattivato (la imposta installa.sh)
    "game": {
        "root": os.path.join(HOME, "sandstorm-server"),
        "exe": "Insurgency/Binaries/Win64/InsurgencyServer-Win64-Shipping.exe",
        "wine": "wine",
        "wineprefix": os.path.join(HOME, ".local", "share", "sandstorm-wine"),
        "nice": 5,                      # priorità ridotta: Balthasar ospita altri servizi
        "port": 27102,                  # UDP gioco
        "query_port": 27131,            # UDP query Steam (A2S)
        "rcon_port": 27015,             # TCP, solo 127.0.0.1
        "log_filters": "LogGameplayEvents Log, LogSoldier off",
        "tick_rate": 0,                 # 0 = predefinito (60)
        "extra_args": [],
        "stop_timeout": 15,
    },
    "session": {
        "scenario": "Scenario_Hideout_Checkpoint_Insurgents",
        "lighting": "Day",
        "hardcore": False,              # solo Checkpoint: ?Game=CheckpointHardcore
        "maxplayers": 8,
        "game_password": "",
        "mutators": [],
        "rotation": [],                 # [{scenario, lighting, hardcore}]
        "rotation_enabled": False,
        "balance_team": True,           # cooperative: compagni bot = nemici - giocatori umani
        "extra_url": "",
        # proprietà delle modalità -> Game.ini, per ambito: "*" (tutte), "coop", "versus" o una
        # classe (es. "INSCheckpointGameMode"); il più specifico vince
        "overrides": {
            "*": {
                # senza esperienza (niente partite classificate) alcune classi resterebbero bloccate
                "bRestrictClassByPlayerLevel": "False",
            },
            "coop": {
                "FriendlyBotQuota": "8",
                "SoloEnemies": "24",
                "bBots": "True",                  # senza bBots il gioco non schiera compagni bot
                "SoloWaves": "100",               # rinforzi (logica "Solo", attiva con bBots): ~illimitati
                "SoloReinforcementTime": "8",     # secondi prima di rientrare dopo la morte
                "bLoseWhenAllPlayersDead": "False",   # la partita continua finché combattono i compagni
                "MinimumEnemies": "16",
                "MaximumEnemies": "32",
                "AIDifficulty": "0.6",
            },
            "INSCheckpointGameMode": {
                "RespawnDelay": "10",             # ondate di rientro più frequenti (gioco: 20 s)
                "bCounterAttackReinforce": "True",  # si rientra anche durante i contrattacchi
                "CounterAttackRespawnDelay": "10",
            },
            "versus": {
                "bBots": "True",
                "BotQuota": "16",
                "SwitchTeamsEveryRound": "0",   # si resta sempre insorgenti
            },
        },
        "ai_preset": "realistico",
        "ai": {},                       # {Sezione Game.ini: {Proprietà: valore}}
        # il singolo soldato (BotSkillConfig, pak lato server): valori, moltiplicatori di mira
        "botskill": {"values": {}, "spread": 1.0, "zerotime": 1.0, "hardcore": False},
    },
    "limits": {"bots_recommended": 90, "bots_max": 120},
    "autostart": False,                 # il server di gioco parte solo a richiesta
    "log_lines": 4000,
    "data_dir": "data",
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict) and k not in ("overrides", "ai", "values"):
            out[k] = _merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


class Config:
    def __init__(self, path: str):
        self.path = os.path.abspath(path)
        self._lock = threading.Lock()
        self.data = copy.deepcopy(DEFAULTS)
        self.load()

    def load(self):
        if os.path.isfile(self.path):
            try:
                with open(self.path, encoding="utf-8") as f:
                    self.data = _merge(DEFAULTS, json.load(f))
            except (OSError, json.JSONDecodeError) as e:
                log.error("config.json illeggibile (%s): uso i valori predefiniti", e)
        else:
            self.save()

    def save(self):
        with self._lock:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
                f.write("\n")
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)

    def __getitem__(self, k):
        return self.data[k]

    def get(self, k, default=None):
        return self.data.get(k, default)

    def update(self, patch: dict):
        self.data = _merge(self.data, patch)
        self.save()

    def replace(self, key: str, value):
        self.data[key] = copy.deepcopy(value)
        self.save()

    def path_of(self, rel: str) -> str:
        return rel if os.path.isabs(rel) else os.path.join(SERVER_DIR, rel)

    @property
    def game_root(self) -> str:
        return os.path.expanduser(self.data["game"]["root"])

    @property
    def data_dir(self) -> str:
        return self.path_of(self.data["data_dir"])
