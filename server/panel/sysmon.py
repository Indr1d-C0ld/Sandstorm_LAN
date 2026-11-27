"""Misure di sistema: CPU e memoria del processo del server, carico e temperatura della macchina."""
from __future__ import annotations

import glob
import os
import time

CLK = os.sysconf("SC_CLK_TCK")
NCPU = os.cpu_count() or 1


def _read(path: str) -> str | None:
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return None


class ProcSampler:
    """CPU del processo in % di un core, calcolata tra due campioni successivi."""

    def __init__(self):
        self._last: tuple[int, float, float] | None = None

    def sample(self, pid: int | None) -> dict | None:
        if not pid:
            self._last = None
            return None
        stat = _read(f"/proc/{pid}/stat")
        status = _read(f"/proc/{pid}/status")
        if not stat or not status:
            self._last = None
            return None
        f = stat.rsplit(") ", 1)[1].split()
        ticks = int(f[11]) + int(f[12])
        now = time.monotonic()
        cpu = None
        if self._last and self._last[0] == pid and now > self._last[2]:
            cpu = (ticks - self._last[1]) / CLK / (now - self._last[2]) * 100
        self._last = (pid, ticks, now)
        info = {}
        for line in status.splitlines():
            k, _, v = line.partition(":")
            if k in ("VmRSS", "VmHWM", "Threads"):
                info[k] = int(v.split()[0])
        return {"cpu": None if cpu is None else round(cpu, 1), "rss_mb": round(info.get("VmRSS", 0) / 1024),
                "peak_mb": round(info.get("VmHWM", 0) / 1024), "threads": info.get("Threads")}


class SystemSampler:
    def __init__(self):
        self._last = None

    def _cpu_total(self):
        line = (_read("/proc/stat") or "").splitlines()[0].split()[1:]
        vals = [int(x) for x in line]
        idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
        return sum(vals), idle

    def sample(self) -> dict:
        total, idle = self._cpu_total()
        cpu = None
        if self._last:
            dt, di = total - self._last[0], idle - self._last[1]
            cpu = round(100 * (1 - di / dt), 1) if dt > 0 else None
        self._last = (total, idle)
        mem = {}
        for line in (_read("/proc/meminfo") or "").splitlines():
            k, _, v = line.partition(":")
            if k in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree"):
                mem[k] = int(v.split()[0]) // 1024
        load = (_read("/proc/loadavg") or "0 0 0").split()[:3]
        return {"cpu": cpu, "ncpu": NCPU, "load": [float(x) for x in load],
                "mem_total_mb": mem.get("MemTotal"), "mem_avail_mb": mem.get("MemAvailable"),
                "swap_used_mb": (mem.get("SwapTotal", 0) - mem.get("SwapFree", 0)),
                "temp_c": cpu_temp()}


def cpu_temp() -> float | None:
    """Temperatura del pacchetto CPU (coretemp/k10temp), altrimenti la zona termica più calda."""
    best = None
    for hw in glob.glob("/sys/class/hwmon/hwmon*"):
        name = (_read(os.path.join(hw, "name")) or "").strip()
        if name not in ("coretemp", "k10temp", "zenpower"):
            continue
        for t in glob.glob(os.path.join(hw, "temp*_input")):
            v = _read(t)
            if v and v.strip().isdigit():
                best = max(best or 0, int(v) / 1000)
    if best is None:
        for z in glob.glob("/sys/class/thermal/thermal_zone*/temp"):
            v = _read(z)
            if v and v.strip().lstrip("-").isdigit():
                best = max(best or 0, int(v) / 1000)
    return round(best, 1) if best is not None else None
