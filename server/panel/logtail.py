"""Lettura continua di Insurgency.log e riconoscimento degli eventi di partita.

Il server riscrive il log a ogni avvio (il vecchio diventa Insurgency-backup-…): si segue il
file per inode e si riparte da capo quando cambia. UE scrive a blocchi, quindi le righe
arrivano con qualche secondo di ritardo; i tempi degli eventi vengono dal timestamp in testa
alla riga, non dall'ora di lettura.
"""
from __future__ import annotations

import asyncio
import calendar
import logging
import os
import re
import time

log = logging.getLogger("sandlan.logtail")

LINE_RE = re.compile(r"^\[(\d{4})\.(\d\d)\.(\d\d)-(\d\d)\.(\d\d)\.(\d\d):(\d{3})\]\[\s*(\d+)\](\w+): (.*)$")

EVENTS = [
    ("state", re.compile(r"^Match State Changed from (\w+) to (\w+)")),
    ("round_start", re.compile(r"Round (\d+) started")),
    ("round_over", re.compile(r"Round (\d+) Over: Team (\d+) won \(win reason: ([^)]*)\)")),
    ("objective", re.compile(r"^Ownership of objective '([^']+)' changed from (\d+) to (\d+)")),
    ("scenario", re.compile(r"^Display: Loading scenario '([^']+)'")),
    ("world", re.compile(r"^Bringing World (\S+) up for play \(max tick rate (\d+)\)")),
    ("kill", re.compile(r"^(?:Display: )?(.*?) killed (.*?) with (\S+)\s*$")),
    ("join", re.compile(r"^Join succeeded: (.+)$")),
    ("leave", re.compile(r"^(?:Display: )?Player (.+?) (?:disconnected|left)")),
    ("rcon", re.compile(r"^\S+ << (.*)$")),
    ("travel", re.compile(r"^ProcessServerTravel: (\S+)")),
]
CATEGORY_FOR = {"state": "LogGameState", "objective": "LogObjectives", "scenario": "LogScenario",
                "world": "LogWorld", "join": "LogNet", "rcon": "LogRcon", "travel": "LogGameMode",
                "kill": "LogGameplayEvents"}


def parse_line(line: str) -> dict | None:
    """Riga del log -> {t (epoch UTC), frame, cat, msg} o None se senza intestazione."""
    m = LINE_RE.match(line)
    if not m:
        return None
    y, mo, d, h, mi, s, ms, frame, cat, msg = m.groups()
    t = calendar.timegm((int(y), int(mo), int(d), int(h), int(mi), int(s))) + int(ms) / 1000
    return {"t": t, "frame": int(frame), "cat": cat, "msg": msg}


def classify(rec: dict) -> dict | None:
    """Evento di partita riconosciuto nella riga, oppure None."""
    for kind, rx in EVENTS:
        want = CATEGORY_FOR.get(kind)
        if want and rec["cat"] != want:
            continue
        m = rx.search(rec["msg"])
        if m:
            return {"kind": kind, "t": rec["t"], "args": list(m.groups())}
    return None


class LogTail:
    def __init__(self, path: str, on_line, poll: float = 0.5, on_caught_up=None):
        self.path, self.on_line, self.poll, self.on_caught_up = path, on_line, poll, on_caught_up
        self._backlog_until = 0          # byte già scritti all'avvio della lettura: righe "arretrate"
        self._caught_up = True
        self._task: asyncio.Task | None = None
        self._ino = None
        self._pos = 0
        self._buf = b""
        self.not_before = 0.0          # ignora file più vecchi (log di una sessione passata)

    def start(self, fresh: bool = True, since: float | None = None):
        self.stop()
        # server appena avviato: solo un log nato da ora (quello della sessione precedente va ignorato)
        self.not_before = (since or time.time()) if fresh else 0.0
        self._ino, self._pos, self._buf = None, 0, b""
        self._backlog_until, self._caught_up = 0, fresh
        self._resume = not fresh
        self._task = asyncio.create_task(self._run())

    def stop(self):
        if self._task:
            self._task.cancel()
            self._task = None

    async def _run(self):
        while True:
            try:
                self._step()
            except Exception:
                log.exception("lettura del log")
            await asyncio.sleep(self.poll)

    def _step(self):
        try:
            st = os.stat(self.path)
        except FileNotFoundError:
            return
        if st.st_ino != self._ino:
            if st.st_mtime < self.not_before:
                return
            self._ino, self._pos, self._buf = st.st_ino, 0, b""
            if getattr(self, "_resume", False):        # il log di una partita già in corso
                self._backlog_until, self._resume = st.st_size, False
        elif st.st_size < self._pos:
            self._pos, self._buf = 0, b""
        if st.st_size == self._pos:
            return
        with open(self.path, "rb") as f:
            f.seek(self._pos)
            chunk = f.read(min(st.st_size - self._pos, 4 << 20))
            self._pos += len(chunk)
        data = self._buf + chunk
        offset = self._pos - len(data)               # posizione nel file del primo byte di data
        lines = data.split(b"\n")
        self._buf = lines.pop()
        for raw in lines:
            offset += len(raw) + 1
            self.on_line(raw.decode("utf-8", "replace").rstrip("\r"), offset <= self._backlog_until)
        if not self._caught_up and self._pos >= self._backlog_until:
            self._caught_up = True
            if self.on_caught_up:
                self.on_caught_up()
