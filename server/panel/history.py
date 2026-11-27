"""Storico delle partite e campioni di prestazioni (SQLite)."""
from __future__ import annotations

import json
import sqlite3
import time


class History:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS matches (
            id INTEGER PRIMARY KEY, started REAL, ended REAL, scenario TEXT, level TEXT, mode TEXT,
            lighting TEXT, mutators TEXT, result TEXT, rounds TEXT, objectives TEXT, players TEXT,
            kills TEXT, bots_peak INTEGER, humans_peak INTEGER, tick_avg REAL, tick_min REAL,
            cpu_avg REAL, cpu_peak REAL, rss_peak INTEGER, settings TEXT, events TEXT);
        CREATE INDEX IF NOT EXISTS matches_started ON matches(started);
        CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY, started REAL, ended REAL, exit TEXT, cmdline TEXT);
        """)
        self.db.commit()

    # ------------------------------------------------------------------ sessioni del server
    def session_start(self, cmdline: str) -> int:
        cur = self.db.execute("INSERT INTO sessions (started, cmdline) VALUES (?, ?)", (time.time(), cmdline))
        self.db.commit()
        return cur.lastrowid

    def session_end(self, sid: int | None, exit_txt: str):
        if sid:
            self.db.execute("UPDATE sessions SET ended=?, exit=? WHERE id=?", (time.time(), exit_txt, sid))
            self.db.commit()

    # ------------------------------------------------------------------ partite
    def add_match(self, m: dict) -> int:
        cols = ["started", "ended", "scenario", "level", "mode", "lighting", "mutators", "result", "rounds",
                "objectives", "players", "kills", "bots_peak", "humans_peak", "tick_avg", "tick_min", "cpu_avg",
                "cpu_peak", "rss_peak", "settings", "events"]
        vals = [json.dumps(m.get(c)) if isinstance(m.get(c), (list, dict)) else m.get(c) for c in cols]
        cur = self.db.execute(f"INSERT INTO matches ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals)
        self.db.commit()
        return cur.lastrowid

    def _row(self, r, cols) -> dict:
        d = dict(zip(cols, r))
        for k in ("mutators", "rounds", "objectives", "players", "kills", "settings", "events"):
            if k in d and isinstance(d[k], str):
                try:
                    d[k] = json.loads(d[k])
                except ValueError:
                    pass
        return d

    def matches(self, limit=50, offset=0, with_events=False) -> list[dict]:
        cols = ["id", "started", "ended", "scenario", "level", "mode", "lighting", "mutators", "result", "rounds",
                "objectives", "players", "kills", "bots_peak", "humans_peak", "tick_avg", "tick_min", "cpu_avg",
                "cpu_peak", "rss_peak", "settings"] + (["events"] if with_events else [])
        rows = self.db.execute(f"SELECT {','.join(cols)} FROM matches ORDER BY id DESC LIMIT ? OFFSET ?",
                               (limit, offset)).fetchall()
        return [self._row(r, cols) for r in rows]

    def match(self, mid: int) -> dict | None:
        cols = ["id", "started", "ended", "scenario", "level", "mode", "lighting", "mutators", "result", "rounds",
                "objectives", "players", "kills", "bots_peak", "humans_peak", "tick_avg", "tick_min", "cpu_avg",
                "cpu_peak", "rss_peak", "settings", "events"]
        r = self.db.execute(f"SELECT {','.join(cols)} FROM matches WHERE id=?", (mid,)).fetchone()
        return self._row(r, cols) if r else None

    def delete(self, mid: int):
        self.db.execute("DELETE FROM matches WHERE id=?", (mid,))
        self.db.commit()

    def stats(self) -> dict:
        """Aggregati per la pagina Statistiche."""
        rows = self.db.execute("SELECT scenario, level, mode, lighting, result, started, ended, kills, players, "
                               "objectives, tick_avg FROM matches").fetchall()
        tot = {"matches": 0, "seconds": 0, "wins": 0, "losses": 0, "kills": 0, "deaths": 0}
        by_scen: dict[str, dict] = {}
        by_mode: dict[str, dict] = {}
        by_light: dict[str, dict] = {}
        weapons: dict[str, int] = {}
        weapons_all: dict[str, int] = {}
        losses = {"0": 0, "1": 0}
        days: dict[str, int] = {}
        for scen, level, mode, light, result, st, en, kills, players, objectives, tick in rows:
            dur = max(0, (en or st) - st)
            tot["matches"] += 1
            tot["seconds"] += dur
            win = result == "win"
            loss = result == "loss"
            tot["wins"] += win
            tot["losses"] += loss
            for key, bucket in ((scen, by_scen), (mode, by_mode), (light or "Day", by_light)):
                b = bucket.setdefault(key, {"key": key, "matches": 0, "wins": 0, "losses": 0, "seconds": 0,
                                            "level": level})
                b["matches"] += 1
                b["wins"] += win
                b["losses"] += loss
                b["seconds"] += dur
            try:
                kl = json.loads(kills or "{}")
            except ValueError:
                kl = {}
            tot["kills"] += kl.get("human_kills", 0)
            tot["deaths"] += kl.get("human_deaths", 0)
            for w, n in (kl.get("weapons") or {}).items():
                weapons[w] = weapons.get(w, 0) + n
            for w, n in (kl.get("weapons_all") or {}).items():
                weapons_all[w] = weapons_all.get(w, 0) + n
            for tm, n in (kl.get("losses") or {}).items():
                losses[tm] = losses.get(tm, 0) + n
            day = time.strftime("%Y-%m-%d", time.localtime(st))
            days[day] = days.get(day, 0) + round(dur / 60)
        return {"totals": tot,
                "by_scenario": sorted(by_scen.values(), key=lambda b: -b["matches"]),
                "by_mode": sorted(by_mode.values(), key=lambda b: -b["matches"]),
                "by_lighting": sorted(by_light.values(), key=lambda b: -b["matches"]),
                "weapons": sorted(({"weapon": k, "kills": v} for k, v in weapons.items()), key=lambda x: -x["kills"])[:30],
                "weapons_all": sorted(({"weapon": k, "kills": v} for k, v in weapons_all.items()),
                                      key=lambda x: -x["kills"])[:30],
                "losses": losses,
                "days": [{"day": k, "minutes": v} for k, v in sorted(days.items())][-90:]}
