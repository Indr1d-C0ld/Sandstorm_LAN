"""Client RCON asincrono (protocollo Source) per il server di Sandstorm.

Il server ascolta solo su 127.0.0.1; una connessione persistente, comandi serializzati.
Sandstorm risponde ad alcuni comandi (es. `listgamemodeproperties`) nel frame successivo e
spezza le risposte lunghe in pacchetti da ~4 KB: il trucco della "sentinella" vuota del
protocollo Source qui non funziona (la sentinella torna prima della risposta). Si attende il
primo pacchetto con l'id del comando e si continua a leggere finché arrivano pacchetti pieni.
"""
from __future__ import annotations

import asyncio
import itertools
import logging
import struct

log = logging.getLogger("sandlan.rcon")

AUTH, AUTH_RESPONSE, EXECCOMMAND, RESPONSE_VALUE = 3, 2, 2, 0
FULL_PACKET = 3000     # una risposta di questa lunghezza o più può continuare nel pacchetto dopo


class RconError(Exception):
    pass


def encode(req_id: int, kind: int, body: str) -> bytes:
    payload = struct.pack("<ii", req_id, kind) + body.encode("utf-8") + b"\0\0"
    return struct.pack("<i", len(payload)) + payload


class Rcon:
    def __init__(self, host: str, port: int, password: str, timeout: float = 5.0):
        self.host, self.port, self.password, self.timeout = host, port, password, timeout
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._lock = asyncio.Lock()
        self._ids = itertools.count(10)

    @property
    def connected(self) -> bool:
        return self._writer is not None and not self._writer.is_closing()

    async def _read_packet(self) -> tuple[int, int, str]:
        head = await asyncio.wait_for(self._reader.readexactly(4), self.timeout)
        (n,) = struct.unpack("<i", head)
        if not 10 <= n <= 1 << 20:
            raise RconError(f"pacchetto RCON non valido ({n} byte)")
        data = await asyncio.wait_for(self._reader.readexactly(n), self.timeout)
        req_id, kind = struct.unpack_from("<ii", data)
        return req_id, kind, data[8:-2].decode("utf-8", "replace")

    async def connect(self):
        await self.close()
        try:
            self._reader, self._writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.port), self.timeout)
        except (OSError, asyncio.TimeoutError) as e:
            self._reader = self._writer = None
            raise RconError(f"RCON non raggiungibile: {e}") from None
        rid = next(self._ids)
        self._writer.write(encode(rid, AUTH, self.password))
        await self._writer.drain()
        while True:
            got, kind, _ = await self._read_packet()
            if kind == AUTH_RESPONSE:
                if got == -1 or got != rid:
                    await self.close()
                    raise RconError("password RCON rifiutata")
                return

    async def close(self):
        w, self._writer, self._reader = self._writer, None, None
        if w:
            w.close()
            try:
                await w.wait_closed()
            except Exception:
                pass

    async def command(self, cmd: str) -> str:
        async with self._lock:
            for attempt in (1, 2):
                try:
                    if not self.connected:
                        await self.connect()
                    return await self._exchange(cmd)
                except (OSError, asyncio.IncompleteReadError, asyncio.TimeoutError, RconError) as e:
                    await self.close()
                    if attempt == 2:
                        raise RconError(str(e) or e.__class__.__name__) from None
            raise RconError("RCON non disponibile")

    async def _exchange(self, cmd: str) -> str:
        rid = next(self._ids)
        self._writer.write(encode(rid, EXECCOMMAND, cmd))
        await self._writer.drain()
        parts: list[str] = []
        while True:  # primo pacchetto del comando (scarta eventuali risposte arretrate)
            got, _kind, body = await self._read_packet()
            if got == rid:
                parts.append(body)
                break
        while len(body.encode("utf-8")) >= FULL_PACKET:
            try:
                head = await asyncio.wait_for(self._reader.readexactly(4), 0.5)
            except asyncio.TimeoutError:
                break
            (n,) = struct.unpack("<i", head)
            data = await asyncio.wait_for(self._reader.readexactly(n), self.timeout)
            got = struct.unpack_from("<i", data)[0]
            body = data[8:-2].decode("utf-8", "replace")
            if got == rid:
                parts.append(body)
        return "".join(parts)


def parse_listplayers(text: str) -> list[dict]:
    """Uscita di `listplayers`: campi separati da '|', 5 per giocatore (ID, nome, NetID, IP, punti)."""
    body = text.split("=" * 10, 1)[-1]
    body = body.lstrip("=").strip()
    if not body:
        return []
    toks = [t.strip() for t in body.replace("\r", "").replace("\n", "|").split("|")]
    # rimuove i campi vuoti finali (righe che terminano con '|')
    while toks and toks[-1] == "":
        toks.pop()
    out = []
    for i in range(0, len(toks) - 4, 5):
        pid, name, netid, ip, score = toks[i:i + 5]
        if not name:
            continue
        bot = netid.upper() in ("INVALID", "") and not ip
        try:
            sc = int(float(score))
        except ValueError:
            sc = 0
        out.append({"id": pid, "name": name, "netid": "" if bot else netid, "ip": ip, "score": sc, "bot": bot})
    return out


def parse_property(text: str) -> str | None:
    """`gamemodeproperty X` -> 'X = "valore"'."""
    if " = " not in text:
        return None
    v = text.split(" = ", 1)[1].strip()
    return v[1:-1] if len(v) >= 2 and v[0] == v[-1] == '"' else v
