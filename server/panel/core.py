"""Controller del pannello: server sotto Wine, configurazione, stato dal vivo, storico, metriche."""
from __future__ import annotations

import asyncio
import collections
import copy
import json
import logging
import os
import re
import secrets
import time

from . import ini as INI
from . import logtail as LT
from .ai import AiCatalog
from .botskill import BotSkill
from .config import Config
from .gamedata import SCOPES, GameData
from .history import History
from .rcon import Rcon, RconError, parse_listplayers, parse_property
from .supervisor import Supervisor, find_server_pid
from .sysmon import ProcSampler, SystemSampler

log = logging.getLogger("sandlan.core")

POLL_S = 3.0
MAPCYCLE = "MapCycleSandLAN"
TEAM_SECURITY, TEAM_INSURGENTS = 0, 1
TEAM_NAMES = {0: "Sicurezza", 1: "Insorgenti", 255: "nessuno"}
POST_STATES = ("GameOver", "WaitingPostMatch")      # stati osservati: …RoundActive, RoundWon, PostRound
URL_SAFE = re.compile(r"^[A-Za-z0-9_.\-]+$")


ACTOR_RE = re.compile(r"^(.*)\[([^,\]]*), team (\d+)\]$")


def parse_actor(txt: str) -> dict:
    """'Fuciliere[INVALID, team 1]' -> nome, netid, squadra, umano (i bot hanno NetID INVALID)."""
    txt = txt.strip()
    m = ACTOR_RE.match(txt)
    if not m:
        return {"name": txt, "netid": "", "team": "", "human": False}
    netid = m.group(2).strip()
    return {"name": m.group(1).strip(), "netid": netid, "team": m.group(3),
            "human": bool(netid) and netid.upper() != "INVALID"}


def weapon_name(bp: str) -> str:
    """'BP_Firearm_AKM_C_2147478528' -> 'AKM'; 'BP_Projectile_F1_C_…' -> 'F1'."""
    if bp.startswith("BP_Character") or bp.startswith("Character"):
        return "corpo a corpo"
    w = re.sub(r"_C(_\d+)?$", "", bp.strip())
    w = re.sub(r"^BP_(Firearm|Projectile|Explosive|Grenade|Melee|Weapon)_", "", w)
    return re.sub(r"^BP_", "", w) or bp


class PanelError(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.status = status


def _bool(v) -> bool:
    return v in (True, 1, "1", "true", "True", "on")


class Controller:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.gd = GameData()
        self.ai = AiCatalog()
        self.bs = BotSkill(cfg.game_root)
        self.booted_bs = ""                # impronta del pak del soldato con cui è partito il server
        self._bs_meta = None
        os.makedirs(cfg.data_dir, exist_ok=True)
        self.rcon_pw = self._secret("rcon_password")
        g = cfg["game"]
        self.sup = Supervisor(int(g["port"]), self.wine_env(), cfg["log_lines"],
                              on_line=self._on_sup_line, on_exit=self._on_exit)
        self.rcon = Rcon("127.0.0.1", int(g["rcon_port"]), self.rcon_pw)
        self.tail = LT.LogTail(self.log_path(), self._on_log_line, on_caught_up=self._on_log_caught_up)
        self.hist = History(os.path.join(cfg.data_dir, "sandlan.db"))
        self.proc_s, self.sys_s = ProcSampler(), SystemSampler()
        self.clients: set = set()
        self.state = "stopped"             # stopped | starting | running | stopping | crashed
        self.state_since = time.time()
        self.session_id = None
        self.live: dict = self._empty_live()
        self.match: dict | None = None
        self.metrics: collections.deque = collections.deque(maxlen=2400)   # ~2 h a 3 s
        self.events: collections.deque = collections.deque(maxlen=300)
        self.loglines: collections.deque = collections.deque(maxlen=cfg["log_lines"])
        self.booted_ini = ""               # Game.ini con cui è partito il server
        self.pending: dict | None = None   # scenario richiesto (per sapere luce/mutator)
        self._last_rcon_mark = None
        self._poll_task = None
        self._lock = asyncio.Lock()
        self._mode_checked = 0.0
        self._last_sys = None
        self._rounds_done: dict[int, float | None] = {}   # round -> scenario (inizio) già registrati

    # ------------------------------------------------------------------ utilità
    def _secret(self, name: str) -> str:
        path = os.path.join(self.cfg.data_dir, name)
        if os.path.isfile(path):
            with open(path) as f:
                return f.read().strip()
        val = secrets.token_hex(12)
        with open(path, "w") as f:
            f.write(val)
        os.chmod(path, 0o600)
        return val

    @property
    def gcfg(self) -> dict:
        return self.cfg["game"]

    @property
    def session(self) -> dict:
        return self.cfg["session"]

    def wine_env(self) -> dict:
        g = self.cfg["game"]
        return {"WINEPREFIX": os.path.expanduser(g["wineprefix"]), "WINEDEBUG": "-all",
                "WINEDLLOVERRIDES": "mscoree,mshtml="}

    def exe_path(self) -> str:
        return os.path.join(self.cfg.game_root, self.gcfg["exe"])

    def installed(self) -> bool:
        return os.path.isfile(self.exe_path())

    def log_path(self) -> str:
        return os.path.join(self.cfg.game_root, "Insurgency", "Saved", "Logs", "Insurgency.log")

    def config_dir(self) -> str:
        return os.path.join(self.cfg.game_root, "Insurgency", "Saved", "Config", "WindowsServer")

    def _empty_live(self) -> dict:
        return {"scenario": None, "mode": None, "lighting": None, "match_state": None, "round": None,
                "players": [], "humans": 0, "bots": 0, "tick": None, "cpu": None, "rss_mb": None,
                "objectives": {}, "since": None}

    def set_state(self, st: str):
        if st != self.state:
            self.state, self.state_since = st, time.time()
            self.broadcast_status()

    # ------------------------------------------------------------------ ciclo di vita
    @property
    def _resume_flag(self) -> str:
        return os.path.join(self.cfg.data_dir, "resume_server")

    async def startup(self):
        self._poll_task = asyncio.create_task(self._poll_loop())
        pid = find_server_pid(int(self.gcfg["port"]))
        if pid:                                    # pannello riavviato con il server acceso
            self.sup.adopt(pid)
            self.tail.start(fresh=False)
            self.set_state("starting")
            log.info("server di gioco già acceso (PID %s): ripreso", pid)
            return
        resume = os.path.exists(self._resume_flag)
        if resume:
            os.remove(self._resume_flag)
        if (resume or self.cfg.get("autostart")) and self.installed():
            try:
                await self.start()
                log.info("server di gioco riavviato (%s)", "ripresa" if resume else "avvio automatico")
            except PanelError as e:
                log.error("avvio automatico non riuscito: %s", e)

    async def shutdown(self):
        if self._poll_task:
            self._poll_task.cancel()
        if self.sup.running:
            with open(self._resume_flag, "w") as f:
                f.write(str(time.time()))
        await self.stop()
        await self.rcon.close()

    # ------------------------------------------------------------------ validazione
    def validate_session(self, patch: dict) -> dict:
        gd = self.gd
        out = copy.deepcopy(self.session)
        for k, v in (patch or {}).items():
            out[k] = copy.deepcopy(v)
        if out["scenario"] not in gd.scenarios:
            raise PanelError(f"scenario sconosciuto: {out['scenario']}")
        if out.get("lighting") not in gd.lighting:
            out["lighting"] = "Day"
        out["hardcore"] = _bool(out.get("hardcore")) and gd.scenarios[out["scenario"]]["mode"] == "INSCheckpointGameMode"
        try:
            out["maxplayers"] = max(1, min(32, int(out.get("maxplayers", 8))))
        except (TypeError, ValueError):
            raise PanelError("giocatori massimi non validi")
        out["mutators"] = [m for m in (out.get("mutators") or []) if m in gd.mutators]
        rot = []
        for r in out.get("rotation") or []:
            if isinstance(r, str):
                r = {"scenario": r}
            if r.get("scenario") in gd.scenarios:
                rot.append({"scenario": r["scenario"], "lighting": r.get("lighting") if r.get("lighting") in gd.lighting else "Day",
                            "hardcore": _bool(r.get("hardcore")) and gd.scenarios[r["scenario"]]["mode"] == "INSCheckpointGameMode"})
        out["rotation"] = rot[:64]
        out["rotation_enabled"] = _bool(out.get("rotation_enabled"))
        out["balance_team"] = _bool(out.get("balance_team", True))
        # "comincia senza giocatori" nelle cooperative farebbe partire il round con la squadra vuota
        # (eliminata subito): vale solo per le versus
        ov_all = (out.get("overrides") or {}).get("*") or {}
        if "MinimumPlayers" in ov_all:
            out.setdefault("overrides", {}).setdefault("versus", {})["MinimumPlayers"] = ov_all.pop("MinimumPlayers")
        out["game_password"] = str(out.get("game_password") or "")[:40]
        if out["game_password"] and not URL_SAFE.match(out["game_password"]):
            raise PanelError("password di gioco: solo lettere, cifre, punto, trattino e trattino basso")
        out["extra_url"] = str(out.get("extra_url") or "").strip()[:400]
        if out["extra_url"] and not out["extra_url"].startswith("?"):
            out["extra_url"] = "?" + out["extra_url"]
        if re.search(r"[\s\"']", out["extra_url"]):
            raise PanelError("opzioni URL extra: niente spazi o virgolette")
        ov = {}
        for scope, props in (out.get("overrides") or {}).items():
            if scope not in SCOPES and scope not in gd.modes:
                continue
            clean = {}
            for k, v in (props or {}).items():
                if v is None or v == "":
                    continue
                try:
                    clean[k] = gd.check_value(scope, k, v)
                except ValueError as e:
                    raise PanelError(str(e))
            if clean:
                ov[scope] = clean
        out["overrides"] = ov
        try:
            out["ai"] = self.ai.validate(out.get("ai") or {})
        except ValueError as e:
            raise PanelError(str(e))
        try:
            out["botskill"] = self.bs.validate(out.get("botskill"))
        except ValueError as e:
            raise PanelError(str(e))
        if out.get("ai_preset") not in self.ai.presets and out.get("ai_preset") != "personalizzato":
            out["ai_preset"] = "personalizzato"
        self._check_bots(out)
        return out

    def _num(self, vals: dict, cls: str, name: str) -> int:
        v = vals.get(name)
        if v is None:
            p = self.gd.prop(cls, name)
            v = p["default"] if p else 0
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return 0

    def coop_enemies(self, vals: dict, cls: str, humans: int) -> int:
        """Nemici attesi in cooperativa. Verificato su Balthasar (build 148558): con bBots=True il gioco
        usa la logica "Solo" (nemici = SoloEnemies, compagni = FriendlyBotQuota, rinforzi Solo*);
        senza bBots niente compagni e nemici da MinimumEnemies, fino a MaximumEnemies con più giocatori."""
        lo, hi = self._num(vals, cls, "MinimumEnemies"), self._num(vals, cls, "MaximumEnemies")
        if str(vals.get("bBots", "")).lower() == "true" and humans <= 1:
            return self._num(vals, cls, "SoloEnemies")
        if humans <= 1:
            return lo
        scale = max(2, self._num(vals, cls, "MaxPlayersToScaleEnemyCount"))
        return round(lo + (hi - lo) * (min(humans, scale) - 1) / (scale - 1))

    def class_values(self, s: dict, cls: str, humans: int = 1) -> dict:
        """Proprietà effettive di una modalità, con la squadra bilanciata se richiesto: nelle
        cooperative i compagni bot sono i nemici attesi meno i giocatori umani."""
        vals = self.gd.effective_overrides(s.get("overrides") or {}, cls)
        if self.gd.is_coop(cls) and self.gd.prop(cls, "FriendlyBotQuota"):
            if s.get("balance_team", True):
                vals["bBots"] = "True"
                vals["FriendlyBotQuota"] = str(max(0, self.coop_enemies(vals, cls, humans) - max(1, humans)))
            elif self._num(vals, cls, "FriendlyBotQuota") > 0:
                vals["bBots"] = "True"          # senza bBots il gioco non schiera compagni
        return vals

    def estimate_bots(self, s: dict, sid: str | None = None, hardcore=None) -> int:
        """Bot in campo giocando da soli (con più giocatori i nemici crescono fino a MaximumEnemies)."""
        sid = sid or s["scenario"]
        cls = self.gd.mode_class(sid, s.get("hardcore") if hardcore is None else hardcore)
        eff = self.class_values(s, cls)

        def num(name):
            v = eff.get(name)
            if v is None:
                p = self.gd.prop(cls, name)
                v = p["default"] if p else 0
            try:
                return int(float(v))
            except ValueError:
                return 0
        if self.gd.is_coop(cls):
            return num("FriendlyBotQuota") + self.coop_enemies(eff, cls, 1)
        bots = eff.get("bBots", (self.gd.prop(cls, "bBots") or {}).get("default", "False"))
        return 2 * num("BotQuota") if str(bots).lower() == "true" else 0

    def _check_bots(self, s: dict):
        lim = self.cfg["limits"]
        n = self.estimate_bots(s)
        if n > int(lim["bots_max"]):
            raise PanelError(f"troppi bot: circa {n}, il massimo impostato è {lim['bots_max']} "
                             f"(consigliati fino a {lim['bots_recommended']})")

    def save_session(self, patch: dict) -> dict:
        s = self.validate_session(patch)
        self.cfg.replace("session", s)
        self.broadcast({"t": "settings", "session": self.public_session()})
        return s

    def public_session(self) -> dict:
        s = copy.deepcopy(self.session)
        s["has_password"] = bool(s.pop("game_password", ""))
        s["bots_estimate"] = self.estimate_bots(self.session)
        return s

    # ------------------------------------------------------------------ file e riga di comando
    def game_ini_sections(self, s: dict | None = None) -> dict:
        s = s or self.session
        sec = {}
        for cls in self.gd.modes:
            vals = self.class_values(s, cls)
            if vals:
                sec[f"/Script/Insurgency.{cls}"] = vals
        for name, vals in (s.get("ai") or {}).items():
            sec.setdefault(name, {}).update(vals)
        return sec

    def engine_ini_sections(self) -> dict:
        sec = {}
        tr = int(self.gcfg.get("tick_rate") or 0)
        if tr:
            sec["/Script/OnlineSubsystemUtils.IpNetDriver"] = {"NetServerMaxTickRate": tr}
        # -LogCmds da solo non basta (il gioco reimposta le categorie): la stessa regola in [Core.Log]
        levels = {}
        for part in str(self.gcfg.get("log_filters") or "").split(","):
            bits = part.split()
            if len(bits) == 2 and re.match(r"^\w+$", bits[0]) and re.match(r"^\w+$", bits[1]):
                levels[bits[0]] = bits[1]
        if levels:
            sec["Core.Log"] = levels
        return sec

    def mapcycle_lines(self, s: dict | None = None) -> list[str]:
        s = s or self.session
        entries = [{"scenario": s["scenario"], "lighting": s["lighting"], "hardcore": s["hardcore"]}]
        if s["rotation_enabled"]:
            entries += [r for r in s["rotation"] if r != entries[0]]
        out = []
        for e in entries:
            bits = [f'Scenario="{e["scenario"]}"', f'Lighting="{e["lighting"]}"']
            if e.get("hardcore"):
                bits.append('Mode="CheckpointHardcore"')
            out.append("(" + ",".join(bits) + ")")
        return out

    def write_files(self, s: dict | None = None) -> str:
        s = s or self.session
        cdir = self.config_dir()
        game = INI.render(self.game_ini_sections(s))
        INI.write(os.path.join(cdir, "Game.ini"), self.game_ini_sections(s))
        INI.write(os.path.join(cdir, "Engine.ini"), self.engine_ini_sections())
        try:
            self.booted_bs = self.bs.write_pak(s.get("botskill") or {})
        except (OSError, ValueError) as e:
            raise PanelError(f"pak del soldato non creato: {e}", 500)
        mc = os.path.join(self.cfg.game_root, "Insurgency", "Config", "Server", MAPCYCLE + ".txt")
        os.makedirs(os.path.dirname(mc), exist_ok=True)
        with open(mc, "w", encoding="utf-8", newline="\r\n") as f:
            f.write("\n".join(self.mapcycle_lines(s)) + "\n")
        return game

    def build_url(self, s: dict | None = None, entry: dict | None = None, with_overrides=False) -> str:
        s = s or self.session
        e = entry or {"scenario": s["scenario"], "lighting": s["lighting"], "hardcore": s["hardcore"]}
        sc = self.gd.scenario(e["scenario"])
        opts = [f"Scenario={e['scenario']}", f"MaxPlayers={s['maxplayers']}"]
        if e.get("lighting") and e["lighting"] != "Day":
            opts.append(f"Lighting={e['lighting']}")
        if e.get("hardcore"):
            opts.append("Game=CheckpointHardcore")
        if s.get("game_password"):
            opts.append(f"Password={s['game_password']}")
        if s.get("mutators"):
            opts.append("Mutators=" + ",".join(s["mutators"]))
        if with_overrides:
            cls = self.gd.mode_class(e["scenario"], e.get("hardcore"))
            for k, v in self.class_values(s, cls).items():
                if URL_SAFE.match(str(v)):
                    opts.append(f"{k}={v}")
        return sc["level"] + "?" + "?".join(opts) + (s.get("extra_url") or "")

    def argv(self, url: str) -> list[str]:
        g = self.gcfg
        a = []
        if int(g.get("nice") or 0):
            a += ["nice", "-n", str(int(g["nice"]))]
        a += [g["wine"], g["exe"], url, f"-Port={g['port']}", f"-QueryPort={g['query_port']}", "-log",
              f"-hostname={self.cfg['server_name']}", "-NoEAC", "-Rcon", f"-RconPassword={self.rcon_pw}",
              f"-RconListenPort={g['rcon_port']}", "-RconListenAddress=127.0.0.1", f"-MapCycle={MAPCYCLE}"]
        if g.get("log_filters"):
            a.append(f"-LogCmds={g['log_filters']}")
        return a + list(g.get("extra_args") or [])

    def preview(self) -> dict:
        s = self.session
        url = self.build_url(s)
        argv = [a.replace(self.rcon_pw, "••••") for a in self.argv(url)]   # la password RCON non si mostra
        return {"url": url, "argv": argv, "game_ini": INI.render(self.game_ini_sections(s)),
                "engine_ini": INI.render(self.engine_ini_sections()), "mapcycle": self.mapcycle_lines(s),
                "travel_url": self.build_url(s, with_overrides=True),
                "botskill": s.get("botskill") or {}, "botskill_pak": not BotSkill.is_empty(s.get("botskill") or {}),
                "restart_needed": self.restart_needed()}

    def restart_needed(self) -> bool:
        """Impostazioni che un travel non applica (sezioni IA fuori dalle modalità, tick)."""
        if not self.sup.running:
            return False
        return (INI.render(self.game_ini_sections()) != self.booted_ini
                or BotSkill.digest(self.session.get("botskill") or {}) != self.booted_bs)

    def botskill_meta(self) -> dict:
        if self._bs_meta is None:
            self._bs_meta = self.bs.meta()
        return self._bs_meta

    # ------------------------------------------------------------------ server
    async def start(self):
        async with self._lock:
            if not self.installed():
                raise PanelError(f"server non trovato in {self.cfg.game_root}")
            if self.sup.running:
                raise PanelError("il server è già avviato", 409)
            s = self.validate_session({})
            self.booted_ini = self.write_files(s)
            url = self.build_url(s)
            self.pending = {"scenario": s["scenario"], "lighting": s["lighting"], "hardcore": s["hardcore"],
                            "mutators": list(s["mutators"])}
            self.live = self._empty_live()
            self.match = None
            self._last_rcon_mark = None
            self.set_state("starting")
            await self.rcon.close()
            launched = time.time()
            try:
                await self.sup.start(self.argv(url), cwd=self.cfg.game_root)
            except (OSError, RuntimeError) as e:
                self.set_state("stopped")
                raise PanelError(f"avvio non riuscito: {e}", 500)
            self.session_id = self.hist.session_start(" ".join(self.sup.cmdline))
            self.tail.start(fresh=True, since=launched)
            self.event("panel", f"avvio del server: {self.gd.scenarios[s['scenario']]['title']}")

    async def stop(self):
        if not self.sup.running:
            return
        self.set_state("stopping")
        self._close_match("server fermato")
        await self.rcon.close()
        await self.sup.stop(float(self.gcfg.get("stop_timeout", 15)))

    async def restart(self):
        await self.stop()
        await asyncio.sleep(1)
        await self.start()

    def _on_exit(self, code, requested):
        self.tail.stop()
        self._close_match("server terminato")
        self.hist.session_end(self.session_id, "fermato" if requested else f"uscito ({code})")
        self.session_id = None
        self.live = self._empty_live()
        self.set_state("stopped" if requested else "crashed")
        if not requested:
            self.event("panel", "il server è terminato da solo: controlla il log")
        asyncio.ensure_future(self.rcon.close())

    def _mask(self, text: str) -> str:
        return text.replace(self.rcon_pw, "••••") if self.rcon_pw in text else text

    def _on_sup_line(self, item):
        item["text"] = self._mask(item["text"])
        self.loglines.append(item)
        self.broadcast({"t": "log", "line": item}, admin_only=True)

    # ------------------------------------------------------------------ comandi
    async def command(self, cmd: str) -> str:
        if not self.sup.running:
            raise PanelError("il server non è avviato", 409)
        try:
            return await self.rcon.command(cmd)
        except RconError as e:
            raise PanelError(f"RCON: {e}", 502)

    async def travel(self, entry: dict, apply_overrides=True):
        """Cambia scenario subito (le proprietà delle modalità passano nell'URL)."""
        sc = self.gd.scenario(entry.get("scenario", ""))
        if not sc:
            raise PanelError("scenario sconosciuto")
        e = {"scenario": sc["id"], "lighting": entry.get("lighting") or "Day",
             "hardcore": _bool(entry.get("hardcore")) and sc["mode"] == "INSCheckpointGameMode"}
        url = self.build_url(self.session, e, with_overrides=apply_overrides)
        self.pending = dict(e, mutators=list(self.session["mutators"]))
        out = await self.command("travel " + url)
        self.event("panel", f"cambio scenario: {sc['title']}" + (" (notte)" if e["lighting"] == "Night" else ""))
        return out

    async def next_scenario(self):
        s = self.session
        rot = [{"scenario": s["scenario"], "lighting": s["lighting"], "hardcore": s["hardcore"]}] + \
            [r for r in s["rotation"] if r.get("scenario") != s["scenario"]]
        cur = self.live.get("scenario")
        idx = next((i for i, r in enumerate(rot) if r["scenario"] == cur), -1)
        return await self.travel(rot[(idx + 1) % len(rot)])

    async def set_live_property(self, name: str, value: str) -> str:
        cls = self.live.get("mode")
        if cls and cls in self.gd.modes:
            try:
                value = self.gd.check_value(cls, name, value)
            except ValueError as e:
                raise PanelError(str(e))
        elif not re.match(r"^\w+$", name):
            raise PanelError("nome di proprietà non valido")
        out = await self.command(f"gamemodeproperty {name} {value}")
        self.event("panel", f"{name} = {value} (fino al cambio di scenario)")
        return out

    async def live_properties(self, flt: str = "") -> list[dict]:
        if flt and not re.match(r"^\w+$", flt):
            raise PanelError("filtro non valido")
        text = await self.command("listgamemodeproperties" + (f" {flt}" if flt else ""))
        out = []
        for line in text.splitlines():
            m = re.match(r"^(\w+) = (.*) \(([^,()]+), ([^()]+)\)\s*$", line)
            if m:
                out.append({"name": m.group(1), "value": m.group(2), "type": m.group(3), "config": "Config" in m.group(4)})
        return out

    # ------------------------------------------------------------------ eventi e log
    def event(self, kind: str, text: str, t: float | None = None, **extra):
        ev = {"t": t or time.time(), "kind": kind, "text": text}
        ev.update(extra)
        self.events.append(ev)
        if self.match is not None and kind != "rcon":
            self.match["events"].append(ev)
            if len(self.match["events"]) > 600:
                del self.match["events"][:100]
        self.broadcast({"t": "event", "event": ev})

    def _on_log_line(self, line: str, backlog: bool = False):
        rec = LT.parse_line(line)
        item = {"ts": rec["t"] if rec else time.time(), "src": "log", "text": self._mask(line)}
        self.loglines.append(item)
        if not backlog:
            self.broadcast({"t": "log", "line": item}, admin_only=True)
        if not rec:
            return
        ev = LT.classify(rec)
        if not ev:
            return
        if backlog:
            self._replay(ev)
            return
        k, a, t = ev["kind"], ev["args"], ev["t"]
        if k == "rcon":
            self._tick_from(rec)
        elif k == "state":
            self.live["match_state"] = a[1]
            cur = self.live.get("round")
            fresh = cur is None or self._rounds_done.get(cur) == self.live.get("since")
            if a[1] == "RoundActive" and a[0] == "PreRound" and fresh:
                n = (cur or 0) + 1
                self.live["round"] = n
                if self.match is not None:
                    self.match["rounds"].append({"round": n, "start": t})
                self.event("round", f"round {n}: combattimento", t)
            elif a[1] == "RoundWon":
                asyncio.ensure_future(self._round_result(t))
            elif a[1] in POST_STATES:
                self.event("state", "fine partita", t)
                asyncio.ensure_future(self._after_match())
        elif k == "round_start":
            # stesso round già aperto dal cambio di stato PreRound -> RoundActive: niente doppione
            if self.live.get("round") != int(a[0]):
                self.live["round"] = int(a[0])
                if self.match is not None:
                    self.match["rounds"].append({"round": int(a[0]), "start": t})
                self.event("round", f"round {a[0]}: combattimento", t)
        elif k == "round_over":
            self._record_round(int(a[0]), int(a[1]), t, a[2])
        elif k == "objective":
            name, old, new = a[0], int(a[1]), int(a[2])
            self.live["objectives"][name] = new
            if old != new and old != 255:
                if self.match:
                    self.match["objectives"].append({"t": t, "name": name, "from": old, "to": new})
                self.event("objective", f"obiettivo {name}: {TEAM_NAMES.get(old, old)} → {TEAM_NAMES.get(new, new)}",
                           t, team=new)
        elif k == "scenario":
            self._open_match(a[0], t)
        elif k == "world":
            if "/Transition" not in a[0]:
                self.event("world", "mappa caricata: " + a[0].rsplit("/", 1)[-1].split(".")[0], t)
        elif k == "travel":
            self._close_match("cambio scenario")
        elif k == "kill":
            self._on_kill(a, t)
        elif k == "join":
            self.event("join", f"entrato: {a[0]}", t)
        elif k == "leave":
            self.event("join", f"uscito: {a[0]}", t)

    def _replay(self, ev: dict):
        """Riga scritta prima che il pannello si (ri)avviasse: ricostruisce solo lo stato attuale."""
        k, a, t = ev["kind"], ev["args"], ev["t"]
        lv = self.live
        if k == "scenario":
            sc = self.gd.scenario(a[0]) or {}
            lv.update({"scenario": a[0], "mode": sc.get("mode"), "lighting": lv.get("lighting") or "Day",
                       "round": None, "objectives": {}, "since": t, "losses": {"0": 0, "1": 0},
                       "kills_total": 0, "match_state": None})
        elif k == "state":
            lv["match_state"] = a[1]
            if a[1] == "RoundActive" and a[0] == "PreRound":
                lv["round"] = (lv.get("round") or 0) + 1
        elif k == "round_start":
            lv["round"] = int(a[0])
        elif k == "objective":
            lv["objectives"][a[0]] = int(a[2])
        elif k == "kill":
            victim = parse_actor(a[1])
            if victim["team"] in ("0", "1"):
                lv.setdefault("losses", {"0": 0, "1": 0})
                lv["losses"][victim["team"]] = lv["losses"].get(victim["team"], 0) + 1
            lv["kills_total"] = lv.get("kills_total", 0) + 1

    def _on_log_caught_up(self):
        """Fine della rilettura: la partita in corso diventa quella da registrare, da qui in avanti."""
        sc = self.live.get("scenario")
        if not sc or self.match is not None:
            return
        since = self.live.get("since") or time.time()
        self._open_match(sc, since, quiet=True)
        self.event("panel", "ripresa la partita in corso: " + (self.gd.scenarios.get(sc, {}).get("title") or sc))

    def _tick_from(self, rec: dict):
        """Tick reale dai contatori di frame delle righe LogRcon (una ogni POLL_S)."""
        prev, self._last_rcon_mark = self._last_rcon_mark, (rec["t"], rec["frame"])
        if not prev:
            return
        dt = rec["t"] - prev[0]
        if 1.0 <= dt <= 12.0:
            tick = ((rec["frame"] - prev[1]) % 1000) / dt
            if 0 < tick < 200:
                self.live["tick"] = round(tick, 1)
                if self.match is not None:
                    self.match["ticks"].append(tick)

    def _on_kill(self, a, t):
        """`A[netid, team 1] + B[…] killed C[netid, team 0] with BP_Firearm_AKM_C_123` (LogGameplayEvents)."""
        killers = [parse_actor(x) for x in a[0].split(" + ")]
        victim = parse_actor(a[1])
        weapon = weapon_name(a[2])
        killer = killers[0]
        kl = self.live.setdefault("losses", {"0": 0, "1": 0})
        if victim["team"] in ("0", "1"):
            kl[victim["team"]] = kl.get(victim["team"], 0) + 1
        self.live["kills_total"] = self.live.get("kills_total", 0) + 1
        if self.match is not None:
            k = self.match["kills"]
            k["total"] += 1
            k.setdefault("losses", {"0": 0, "1": 0})
            if victim["team"] in ("0", "1"):
                k["losses"][victim["team"]] += 1
            k.setdefault("weapons_all", {})
            k["weapons_all"][weapon] = k["weapons_all"].get(weapon, 0) + 1
            if killer["human"] and killer["team"] != victim["team"]:
                k["human_kills"] += 1
                k["weapons"][weapon] = k["weapons"].get(weapon, 0) + 1
            if victim["human"]:
                k["human_deaths"] += 1
        if killer["human"] or victim["human"]:
            friendly = " (fuoco amico)" if killer["team"] == victim["team"] else ""
            self.event("kill", f"{killer['name']} ha ucciso {victim['name']} con {weapon}{friendly}", t,
                       team=int(killer["team"]) if killer["team"].isdigit() else None)

    # ------------------------------------------------------------------ partite (storico)
    def _open_match(self, scenario: str, t: float, quiet: bool = False):
        self._close_match("nuovo scenario")
        p = self.pending if self.pending and self.pending.get("scenario") == scenario else {}
        sc = self.gd.scenario(scenario) or {"level": "?", "mode": None}
        mode = "INSCheckpointHardcoreGameMode" if p.get("hardcore") else sc.get("mode")
        if not quiet:                      # ripresa: lo stato ricostruito dal log resta com'è
            self.live.update({"scenario": scenario, "mode": mode, "lighting": p.get("lighting") or "Day",
                              "round": None, "objectives": {}, "since": t, "losses": {"0": 0, "1": 0},
                              "kills_total": 0})
        self.match = {"started": t, "scenario": scenario, "level": sc.get("level"), "mode": mode,
                      "lighting": p.get("lighting") or "Day", "mutators": p.get("mutators") or [],
                      "rounds": [], "objectives": [], "events": [], "players": {}, "ticks": [], "cpus": [],
                      "rss_peak": 0, "bots_peak": 0, "humans_peak": 0,
                      "kills": {"total": 0, "human_kills": 0, "human_deaths": 0, "weapons": {}, "weapons_all": {},
                                "losses": {"0": 0, "1": 0}},
                      "settings": {"overrides": self.class_values(self.session, mode)
                                   if mode else {}, "ai_preset": self.session.get("ai_preset")}}
        self.pending = None
        self._mode_checked = 0
        if quiet:
            self.broadcast_live()
            return
        self.event("scenario", "scenario: " + (self.gd.scenarios.get(scenario, {}).get("title") or scenario), t)
        self.broadcast_live()

    def human_team(self, scenario: str | None) -> int:
        sc = self.gd.scenario(scenario or "") or {}
        if sc.get("side") == "security" and self.gd.is_coop(sc.get("mode")):
            return TEAM_SECURITY
        return TEAM_INSURGENTS          # si gioca sempre da insorgenti

    def _close_match(self, why: str):
        m, self.match = self.match, None
        if not m:
            return
        ended = time.time()
        # come UTLAN: nello storico solo le partite giocate (almeno un umano, almeno un minuto)
        if ended - m["started"] < 60 or not m["humans_peak"]:
            return
        team = self.human_team(m["scenario"])
        wins = sum(1 for r in m["rounds"] if r.get("winner") == team)
        losses = sum(1 for r in m["rounds"] if r.get("winner") not in (None, team, 255))
        result = "win" if wins > losses else "loss" if losses > wins else ("draw" if wins else "unfinished")
        ticks, cpus = m["ticks"], m["cpus"]
        players = sorted(m["players"].values(), key=lambda p: -p.get("score", 0))
        rec = {"started": m["started"], "ended": ended, "scenario": m["scenario"], "level": m["level"],
               "mode": m["mode"], "lighting": m["lighting"], "mutators": m["mutators"], "result": result,
               "rounds": m["rounds"], "objectives": m["objectives"], "players": players, "kills": m["kills"],
               "bots_peak": m["bots_peak"], "humans_peak": m["humans_peak"],
               "tick_avg": round(sum(ticks) / len(ticks), 1) if ticks else None,
               "tick_min": round(min(ticks), 1) if ticks else None,
               "cpu_avg": round(sum(cpus) / len(cpus), 1) if cpus else None,
               "cpu_peak": round(max(cpus), 1) if cpus else None, "rss_peak": m["rss_peak"],
               "settings": dict(m["settings"], why=why, human_team=team), "events": m["events"][-400:]}
        try:
            self.hist.add_match(rec)
            self.broadcast({"t": "history_changed"})
        except Exception:
            log.exception("salvataggio della partita")

    async def _round_result(self, t: float):
        """Fine round (RoundWon): il vincitore si legge da LastWinningTeam via RCON."""
        try:
            team = int(parse_property(await self.rcon.command("gamemodeproperty LastWinningTeam")) or 255)
        except (RconError, ValueError, TypeError):
            team = 255
        self._record_round(self.live.get("round") or 1, team, t, None)

    def _record_round(self, n: int, team: int, t: float, reason: str | None):
        """Esito di un round, dal log ("Round N Over") o da LastWinningTeam: registrato una volta sola."""
        if self._rounds_done.get(n) is not None and self._rounds_done.get(n) == self.live.get("since"):
            return
        self._rounds_done[n] = self.live.get("since")
        if self.match is not None:
            r = next((x for x in reversed(self.match["rounds"]) if x["round"] == n), None)
            if not r:
                r = {"round": n, "start": None}
                self.match["rounds"].append(r)
            r.update({"end": t, "winner": team, "reason": reason})
        mine = team == self.human_team(self.live.get("scenario"))
        self.event("round", f"round {n} vinto da {TEAM_NAMES.get(team, team)}" +
                   (f" ({reason})" if reason else "") +
                   (" — vittoria!" if mine else " — sconfitta" if team in (0, 1) else ""), t, team=team)

    async def _after_match(self):
        """Fine partita: se le impostazioni sono cambiate dall'avvio, il pannello sceglie il prossimo
        scenario con l'URL completo (il ciclo interno del server userebbe i valori vecchi)."""
        if not self.restart_needed() and not self._url_overrides_changed():
            return
        await asyncio.sleep(8)
        if self.state == "running" and self.live.get("match_state") in POST_STATES:
            # le regole si leggono da Game.ini all'avvio: con regole cambiate si riparte da capo
            self.event("panel", "fine partita: riavvio per applicare le regole nuove")
            try:
                await self.restart()
            except PanelError as e:
                log.warning("riavvio a fine partita: %s", e)

    def _url_overrides_changed(self) -> bool:
        return INI.render(self.game_ini_sections()) != self.booted_ini

    # ------------------------------------------------------------------ stato dal vivo
    async def _poll_loop(self):
        while True:
            try:
                await self._poll_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("poll")
            await asyncio.sleep(POLL_S)

    async def _poll_once(self):
        sysm = self.sys_s.sample()
        self._last_sys = sysm
        if not self.sup.running:
            if self.state in ("running", "starting"):
                self.set_state("stopped")
            self.proc_s.sample(None)
            self.broadcast({"t": "sys", "sys": sysm}, admin_only=True)
            return
        if self.state in ("stopped", "crashed"):      # acceso fuori dal pannello o stato incoerente
            self.set_state("starting")
        procm = self.proc_s.sample(self.sup.pid) or {}
        try:
            text = await self.rcon.command("listplayers")
        except RconError:
            if self.state == "running" and time.time() - self.state_since > 20:
                self.event("panel", "RCON non risponde")
            text = None
        if text is not None:
            if self.state == "starting":
                self.set_state("running")
                self.event("panel", "server pronto")
            players = parse_listplayers(text)
            self.live["players"] = [p for p in players if not p["bot"]]
            self.live["humans"] = len(self.live["players"])
            self.live["bots"] = sum(1 for p in players if p["bot"])
            self.live["bot_scores"] = sum(p["score"] for p in players if p["bot"])
            if time.time() - self._mode_checked > 30:
                self._mode_checked = time.time()
                await self._refresh_mode()
        self.live["cpu"], self.live["rss_mb"] = procm.get("cpu"), procm.get("rss_mb")
        if self.match is not None:
            m = self.match
            m["bots_peak"] = max(m["bots_peak"], self.live["bots"])
            m["humans_peak"] = max(m["humans_peak"], self.live["humans"])
            if procm.get("cpu") is not None:
                m["cpus"].append(procm["cpu"])
            m["rss_peak"] = max(m["rss_peak"], procm.get("rss_mb") or 0)
            for p in self.live["players"]:
                q = m["players"].setdefault(p["name"], {"name": p["name"], "first": time.time()})
                q.update({"score": p["score"], "last": time.time()})
        sample = {"t": round(time.time(), 1), "tick": self.live.get("tick"), "cpu": procm.get("cpu"),
                  "rss": procm.get("rss_mb"), "bots": self.live["bots"], "humans": self.live["humans"],
                  "sys_cpu": sysm.get("cpu"), "temp": sysm.get("temp_c"), "load": sysm["load"][0]}
        self.metrics.append(sample)
        self.broadcast({"t": "metric", "m": sample})
        self.broadcast({"t": "sys", "sys": sysm, "proc": procm}, admin_only=True)
        self.broadcast_live()

    async def _refresh_mode(self):
        try:
            head = await self.rcon.command("listgamemodeproperties MatchState")
        except RconError:
            return
        m = re.search(r"gamemode (\w+)", head)
        if m and m.group(1) in self.gd.modes:
            self.live["mode"] = m.group(1)
        st = re.search(r"^MatchState = (\w+)", head, re.M)      # non SubMatchState
        if st:
            self.live["match_state"] = st.group(1)

    def live_view(self) -> dict:
        lv = dict(self.live)
        sc = self.gd.scenario(lv.get("scenario") or "")
        if sc:
            lv["scenario_title"] = sc["title"]
            lv["map_title"] = self.gd.maps.get(sc["level"], {}).get("title")
            lv["level"] = sc["level"]
        if lv.get("mode") in self.gd.modes:
            lv["mode_label"] = self.gd.modes[lv["mode"]]["label"]
            lv["coop"] = self.gd.modes[lv["mode"]]["coop"]
        lv["human_team"] = self.human_team(lv.get("scenario"))
        lv["objectives"] = [{"name": k, "owner": v} for k, v in sorted(lv["objectives"].items())]
        return lv

    def status(self) -> dict:
        return {"state": self.state, "since": self.state_since, "running": self.sup.running, "pid": self.sup.pid,
                "started_at": self.sup.started_at if self.sup.running else None, "exit_code": self.sup.exit_code,
                "installed": self.installed(), "game_port": int(self.gcfg["port"]),
                "restart_needed": self.restart_needed()}

    # ------------------------------------------------------------------ broadcast
    def broadcast_status(self):
        self.broadcast({"t": "status", "status": self.status()})

    def broadcast_live(self):
        self.broadcast({"t": "live", "live": self.live_view()})

    def broadcast(self, msg: dict, admin_only: bool = False):
        if not self.clients:
            return
        data = json.dumps(msg, default=str)
        for ws in list(self.clients):
            if admin_only and not getattr(ws, "sandlan_admin", False):
                continue
            if ws.closed:
                self.clients.discard(ws)
                continue
            asyncio.ensure_future(self._send(ws, data))

    async def _send(self, ws, data):
        try:
            await ws.send_str(data)
        except Exception:
            self.clients.discard(ws)
