"""Avvio/arresto del server dedicato sotto Wine.

`wine prog.exe` a volte resta il processo del server (stesso PID), a volte passa la mano a
`start.exe` ed esce: il PID vero si cerca in /proc (argv[0] = l'eseguibile, `-Port=<porta>`
tra gli argomenti) e si sorveglia quello. Arresto: SIGINT al server (UE chiude pulito),
poi `wineserver -k` sul prefisso dedicato se non esce entro il tempo massimo.
"""
from __future__ import annotations

import asyncio
import collections
import logging
import os
import signal
import time

log = logging.getLogger("sandlan.supervisor")

EXE_NAME = "InsurgencyServer-Win64-Shipping.exe"


def _cmdline(pid: int) -> list[str]:
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
    except OSError:
        return []


def find_server_pid(port: int) -> int | None:
    """PID del server di gioco che usa questa porta (anche se avviato da un'altra istanza)."""
    want = f"-Port={port}"
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        argv = _cmdline(int(d))
        if argv and argv[0].replace("\\", "/").endswith(EXE_NAME) and want in argv:
            return int(d)
    return None


def alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().split(") ", 1)[1][0] != "Z"
    except (OSError, IndexError):
        return False


class Supervisor:
    def __init__(self, port: int, env: dict, log_lines: int = 4000, on_line=None, on_exit=None):
        self.port = port
        self.env = env                      # WINEPREFIX ecc. (anche per wineserver -k)
        self.proc: asyncio.subprocess.Process | None = None
        self.pid: int | None = None
        self.lines: collections.deque = collections.deque(maxlen=log_lines)
        self.on_line, self.on_exit = on_line, on_exit
        self.started_at: float | None = None
        self.exit_code: int | None = None
        self.cmdline: list[str] = []
        self.adopted = False
        self._tasks: list[asyncio.Task] = []
        self._stopping = False
        self._searching = False             # wine lanciato, PID del server non ancora trovato

    @property
    def running(self) -> bool:
        return (self._searching or alive(self.pid)
                or (self.proc is not None and self.proc.returncode is None))

    def add_line(self, src: str, text: str):
        item = {"ts": time.time(), "src": src, "text": text.rstrip()}
        self.lines.append(item)
        if self.on_line:
            try:
                self.on_line(item)
            except Exception:
                log.exception("on_line")

    def _env(self) -> dict:
        e = dict(os.environ)
        e.update(self.env)
        for k in ("DISPLAY", "WAYLAND_DISPLAY"):
            e.pop(k, None)
        return e

    async def start(self, argv: list[str], cwd: str):
        if self.running:
            raise RuntimeError("il server è già in esecuzione")
        if find_server_pid(self.port):
            raise RuntimeError(f"un altro server usa già la porta {self.port}")
        self.cmdline, self.exit_code, self._stopping, self.adopted = argv, None, False, False
        self.pid = None
        self.add_line("panel", "avvio: " + " ".join(argv))
        self._searching = True
        try:
            self.proc = await asyncio.create_subprocess_exec(
                *argv, cwd=cwd, env=self._env(), stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, start_new_session=True)
        except OSError:
            self._searching = False
            raise
        self.started_at = time.time()
        self._tasks = [asyncio.create_task(self._read(self.proc)), asyncio.create_task(self._watch())]

    def adopt(self, pid: int):
        """Riprende il controllo di un server già acceso (pannello riavviato)."""
        self.pid, self.proc, self.adopted, self._stopping = pid, None, True, False
        try:
            self.started_at = os.stat(f"/proc/{pid}").st_mtime
        except OSError:
            self.started_at = time.time()
        self.cmdline = _cmdline(pid)
        self.add_line("panel", f"server già in esecuzione ripreso (PID {pid})")
        self._tasks = [asyncio.create_task(self._watch())]

    async def _read(self, proc):
        while True:
            raw = await proc.stdout.readline()
            if not raw:
                break
            self.add_line("wine", raw.decode("utf-8", "replace"))
        await proc.wait()

    async def _watch(self):
        """Trova il PID del server e aspetta che esca."""
        t0 = time.time()
        while not self.pid and time.time() - t0 < 60:
            self.pid = find_server_pid(self.port)
            if self.pid:
                self.add_line("panel", f"server in esecuzione (PID {self.pid})")
                break
            if self.proc and self.proc.returncode is not None and time.time() - t0 > 10:
                break                         # wine è uscito e il server non è mai comparso
            await asyncio.sleep(0.5)
        self._searching = False
        while self.running:
            await asyncio.sleep(1)
        if self.proc and self.proc.returncode is None:
            await self.proc.wait()
        code = self.proc.returncode if self.proc else None
        self.exit_code = code
        self.pid = None
        self.add_line("panel", "server terminato" + (f" (codice {code})" if code is not None else ""))
        if self.on_exit:
            try:
                self.on_exit(code, self._stopping)
            except Exception:
                log.exception("on_exit")

    async def stop(self, timeout: float = 15.0):
        if not self.running:
            return
        self._stopping = True
        pid = self.pid
        self.add_line("panel", "arresto del server…")
        for target in filter(None, (pid,)):
            try:
                os.kill(target, signal.SIGINT)
            except ProcessLookupError:
                pass
        t0 = time.time()
        while self.running and time.time() - t0 < timeout:
            await asyncio.sleep(0.5)
        if self.running:
            self.add_line("panel", "il server non si chiude: wineserver -k")
            await self.kill_wine()
            t0 = time.time()
            while self.running and time.time() - t0 < 10:
                await asyncio.sleep(0.5)
        if self.proc and self.proc.returncode is None:
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def kill_wine(self):
        wineserver = os.environ.get("SANDLAN_WINESERVER", "wineserver")
        try:
            p = await asyncio.create_subprocess_exec(wineserver, "-k", env=self._env(),
                                                     stdout=asyncio.subprocess.DEVNULL,
                                                     stderr=asyncio.subprocess.DEVNULL)
            await asyncio.wait_for(p.wait(), 15)
        except (OSError, asyncio.TimeoutError) as e:
            self.add_line("panel", f"wineserver -k non riuscito: {e}")
