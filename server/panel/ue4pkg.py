#!/usr/bin/env python3
"""Pacchetti cotti di Unreal Engine 4.25 (.uasset + .uexp) e archivi .pak v9, solo stdlib.

Pensato per i DataAsset di Insurgency: Sandstorm (BotSkillConfig): proprietà "tagged" (non
unversioned), una sola esportazione con i dati. Si possono modificare valori esistenti e
AGGIUNGERE proprietà semplici (Float/Int/Bool) o membri di struct: i nomi nuovi entrano nella
name map e tutti gli offset dell'intestazione vengono ricalcolati.

I pak si leggono (solo voci non compresse o zlib) e si scrivono non compressi, con gli hash
SHA1 dei dati e dell'indice come quelli di UnrealPak.

    python3 tools/uasset.py dump  FILE.uasset          # elenco delle proprietà
    python3 tools/uasset.py check FILE.uasset          # rilettura e riscrittura identica (test)
"""
from __future__ import annotations

import hashlib
import io
import os
import struct
import zlib
import sys
import uuid

TAG = 0x9E2A83C1
PKG_FILTER_EDITOR_ONLY = 0x80000000

# ------------------------------------------------------------------ hash dei nomi (FNameEntrySerialized)


def _crc_table_msb():
    """Tabella CRC32 non riflessa (polinomio 0x04C11DB7): CRCTable_DEPRECATED di UE4."""
    t = []
    for i in range(256):
        c = i << 24
        for _ in range(8):
            c = ((c << 1) ^ 0x04C11DB7) if c & 0x80000000 else (c << 1)
        t.append(c & 0xFFFFFFFF)
    return t


def _crc_table_lsb():
    """Tabella CRC32 riflessa (polinomio 0xEDB88320): CRCTablesSB8[0]."""
    t = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = (c >> 1) ^ 0xEDB88320 if c & 1 else c >> 1
        t.append(c)
    return t


_MSB, _LSB = _crc_table_msb(), _crc_table_lsb()


def strihash_deprecated(s: str) -> int:
    """FCrc::Strihash_DEPRECATED: i nomi ANSI passano un byte per carattere, quelli wide due."""
    wide = not all(ord(c) < 128 for c in s)
    h = 0
    for ch in s:
        c = ord(ch.upper()) if ch.isascii() else ord(ch)
        for b in ((c & 0xFF, (c >> 8) & 0xFF) if wide else (c & 0xFF,)):
            h = ((h >> 8) & 0x00FFFFFF) ^ _MSB[(h ^ b) & 0xFF]
    return h


def strcrc32(s: str) -> int:
    crc = 0xFFFFFFFF
    for ch in s:
        c = ord(ch)
        for _ in range(4):
            crc = (crc >> 8) ^ _LSB[(crc ^ c) & 0xFF]
            c >>= 8
    return (~crc) & 0xFFFFFFFF


def name_hashes(s: str) -> tuple[int, int]:
    return strihash_deprecated(s) & 0xFFFF, strcrc32(s) & 0xFFFF


# ------------------------------------------------------------------ lettura/scrittura primitive


class R:
    def __init__(self, data: bytes, pos: int = 0):
        self.d, self.p = data, pos

    def take(self, n):
        v = self.d[self.p:self.p + n]
        if len(v) != n:
            raise EOFError("fine dati")
        self.p += n
        return v

    def i32(self):
        return struct.unpack("<i", self.take(4))[0]

    def u32(self):
        return struct.unpack("<I", self.take(4))[0]

    def i64(self):
        return struct.unpack("<q", self.take(8))[0]

    def u16(self):
        return struct.unpack("<H", self.take(2))[0]

    def u8(self):
        return self.take(1)[0]

    def f32(self):
        return struct.unpack("<f", self.take(4))[0]

    def fstring(self):
        n = self.i32()
        if n == 0:
            return ""
        if n < 0:
            return self.take(-2 * n).decode("utf-16le")[:-1]
        return self.take(n)[:-1].decode("latin-1")


class W:
    def __init__(self):
        self.b = io.BytesIO()

    def put(self, data: bytes):
        self.b.write(data)

    def i32(self, v):
        self.put(struct.pack("<i", v))

    def u32(self, v):
        self.put(struct.pack("<I", v))

    def i64(self, v):
        self.put(struct.pack("<q", v))

    def u16(self, v):
        self.put(struct.pack("<H", v))

    def u8(self, v):
        self.put(bytes([v]))

    def f32(self, v):
        self.put(struct.pack("<f", v))

    def fstring(self, s: str):
        if s == "":
            self.i32(0)
        elif all(ord(c) < 128 for c in s):
            self.i32(len(s) + 1)
            self.put(s.encode("latin-1") + b"\0")
        else:
            enc = s.encode("utf-16le") + b"\0\0"
            self.i32(-(len(enc) // 2))
            self.put(enc)

    def tell(self):
        return self.b.tell()

    def bytes(self):
        return self.b.getvalue()


# ------------------------------------------------------------------ proprietà


class Prop:
    """Una proprietà con tag. `value` dipende dal tipo:
    Float/Int/Bool/Byte(numerico) -> numero/bool; Name/Enum/Byte(enum) -> str;
    Struct -> list[Prop] (struct "tagged") oppure bytes (struct nativa, es. Vector2D);
    Map/Set/Array/Object/altro -> bytes grezzi (non modificati)."""

    def __init__(self, name, ptype, value=None, array_index=0, struct_name=None, struct_guid=b"\0" * 16,
                 enum_name=None, inner=None, value_type=None, guid=None):
        self.name, self.type, self.value, self.array_index = name, ptype, value, array_index
        self.struct_name, self.struct_guid, self.enum_name = struct_name, struct_guid, enum_name
        self.inner, self.value_type, self.guid = inner, value_type, guid

    def __repr__(self):
        return f"<{self.type} {self.name}={self.value!r}>"


NATIVE_STRUCTS = {"Vector", "Vector2D", "Vector4", "Rotator", "Quat", "LinearColor", "Color", "IntPoint",
                  "IntVector", "Guid", "Box", "Box2D", "DateTime", "Timespan", "SoftObjectPath", "SoftClassPath",
                  "GameplayTagContainer", "FrameNumber", "PerPlatformFloat", "PerPlatformInt"}


class Package:
    def __init__(self, uasset: bytes, uexp: bytes):
        self._parse_header(uasset)
        self.uexp_tail = b""
        self._parse_exports(uexp)

    # -------------------------------------------------------------- intestazione
    def _parse_header(self, data: bytes):
        r = R(data)
        if r.u32() != TAG:
            raise ValueError("non è un pacchetto Unreal")
        s = self.summary = {}
        s["legacy"] = r.i32()
        if s["legacy"] != -7:
            raise ValueError(f"versione del pacchetto non gestita ({s['legacy']}): serve UE 4.25 (-7)")
        s["legacy_ue3"] = r.i32()
        s["ue4"] = r.i32()
        s["licensee"] = r.i32()
        s["custom"] = [(r.take(16), r.i32()) for _ in range(r.i32())]
        s["total_header"] = r.i32()
        s["folder"] = r.fstring()
        s["flags"] = r.u32()
        self.name_count, self.name_offset = r.i32(), r.i32()
        if not s["flags"] & PKG_FILTER_EDITOR_ONLY:
            raise ValueError("pacchetto non cotto (manca PKG_FilterEditorOnly)")
        s["gtd_count"], s["gtd_offset"] = r.i32(), r.i32()
        self.export_count, s["export_offset"] = r.i32(), r.i32()
        self.import_count, s["import_offset"] = r.i32(), r.i32()
        s["depends_offset"] = r.i32()
        s["softref_count"], s["softref_offset"] = r.i32(), r.i32()
        s["searchable_offset"] = r.i32()
        s["thumb_offset"] = r.i32()
        s["guid"] = r.take(16)
        s["generations"] = [(r.i32(), r.i32()) for _ in range(r.i32())]
        s["saved_ver"] = self._read_engine_ver(r)
        s["compat_ver"] = self._read_engine_ver(r)
        s["compression"] = r.u32()
        n = r.i32()
        if n:
            raise ValueError("pacchetto compresso: non gestito")
        s["package_source"] = r.u32()
        s["additional"] = [r.fstring() for _ in range(r.i32())]
        s["asset_registry_offset"] = r.i32()
        s["bulk_start"] = r.i64()
        s["world_tile_offset"] = r.i32()
        s["chunk_ids"] = [r.i32() for _ in range(r.i32())]
        s["preload_count"], s["preload_offset"] = r.i32(), r.i32()
        self.summary_end = r.p
        if r.p > self.name_offset:
            raise ValueError("intestazione inattesa")
        self.pre_names = data[r.p:self.name_offset]          # di solito vuoto
        r.p = self.name_offset
        self.names = []
        for _ in range(self.name_count):
            nm = r.fstring()
            h = (r.u16(), r.u16())
            self.names.append(nm)
            if h != name_hashes(nm):
                self.hash_mismatch = getattr(self, "hash_mismatch", 0) + 1
        self.after_names = r.p
        # il resto dell'intestazione (import, export, depends…) resta in blocco: gli offset si spostano
        self.rest = data[self.after_names:]
        self.header_len = len(data)
        er = R(data, s["export_offset"])
        self.exports = [self._read_export(er) for _ in range(self.export_count)]
        ir = R(data, s["import_offset"])
        self.imports = [(ir.take(8), ir.take(8), ir.i32(), ir.take(8)) for _ in range(self.import_count)]

    @staticmethod
    def _read_engine_ver(r):
        return (r.u16(), r.u16(), r.u16(), r.u32(), r.fstring())

    @staticmethod
    def _write_engine_ver(w, v):
        w.u16(v[0]); w.u16(v[1]); w.u16(v[2]); w.u32(v[3]); w.fstring(v[4])

    def _read_export(self, r):
        e = {"pos": r.p, "class": r.i32(), "super": r.i32(), "template": r.i32(), "outer": r.i32(),
             "name": (r.i32(), r.i32()), "flags": r.u32(), "size": r.i64(), "offset": r.i64()}
        r.take(104 - 40)
        return e

    def name(self, idx_num) -> str:
        idx, num = idx_num
        n = self.names[idx]
        return n if num == 0 else f"{n}_{num - 1}"

    def name_index(self, s: str) -> int:
        try:
            return self.names.index(s)
        except ValueError:
            self.names.append(s)
            return len(self.names) - 1

    # -------------------------------------------------------------- export
    def _parse_exports(self, uexp: bytes):
        self.export_data = []
        base = self.header_len
        for e in self.exports:
            start = e["offset"] - base
            chunk = uexp[start:start + e["size"]]
            r = R(chunk)
            props = self._read_props(r)
            self.export_data.append({"props": props, "trailer": chunk[r.p:]})
        last = self.exports[-1]
        self.uexp_tail = uexp[last["offset"] - base + last["size"]:]

    def _fname(self, r) -> str:
        return self.name((r.i32(), r.i32()))

    def _read_props(self, r) -> list[Prop]:
        props = []
        while True:
            name = self._fname(r)
            if name == "None":
                return props
            ptype = self._fname(r)
            size = r.i32()
            aidx = r.i32()
            p = Prop(name, ptype, array_index=aidx)
            if ptype == "StructProperty":
                p.struct_name = self._fname(r)
                p.struct_guid = r.take(16)
            elif ptype == "BoolProperty":
                p.value = bool(r.u8())
            elif ptype in ("ByteProperty", "EnumProperty"):
                p.enum_name = self._fname(r)
            elif ptype in ("ArrayProperty", "SetProperty"):
                p.inner = self._fname(r)
            elif ptype == "MapProperty":
                p.inner = self._fname(r)
                p.value_type = self._fname(r)
            if r.u8():
                p.guid = r.take(16)
            raw = r.take(size)
            if ptype == "FloatProperty":
                p.value = struct.unpack("<f", raw)[0]
            elif ptype == "IntProperty":
                p.value = struct.unpack("<i", raw)[0]
            elif ptype in ("NameProperty", "EnumProperty") or (ptype == "ByteProperty" and size == 8):
                p.value = self.name(struct.unpack("<ii", raw))
            elif ptype == "ByteProperty":
                p.value = raw[0]
            elif ptype == "StructProperty" and p.struct_name not in NATIVE_STRUCTS:
                sub = R(raw)
                p.value = self._read_props(sub)
                if sub.p != len(raw):
                    p.value, p.raw_struct = raw, True
            elif ptype == "MapProperty" and p.value_type == "StructProperty":
                p.value = self._read_map(raw, p)
            elif ptype != "BoolProperty":
                p.value = raw
            props.append(p)

    def _read_map(self, raw: bytes, p: Prop):
        """Map con valori struct "tagged": [(chiave grezza, list[Prop])]. Le chiavi restano bytes."""
        r = R(raw)
        removed = r.i32()
        if removed:
            return raw
        n = r.i32()
        key_len = {"EnumProperty": 8, "NameProperty": 8, "ByteProperty": 1, "IntProperty": 4}.get(p.inner)
        if key_len is None:
            return raw
        entries = []
        for _ in range(n):
            k = r.take(key_len)
            entries.append([k, self._read_props(r)])
        if r.p != len(raw):
            return raw
        return entries

    # -------------------------------------------------------------- scrittura
    def _wname(self, w, s: str):
        base, num = s, 0
        if s not in self.names and "_" in s and s.rsplit("_", 1)[1].isdigit():
            b, n = s.rsplit("_", 1)
            if b in self.names:
                base, num = b, int(n) + 1
        w.i32(self.name_index(base))
        w.i32(num)

    def _write_props(self, w, props: list[Prop]):
        for p in props:
            val = W()
            t = p.type
            if t == "FloatProperty":
                val.f32(float(p.value))
            elif t == "IntProperty":
                val.i32(int(p.value))
            elif t == "BoolProperty":
                pass
            elif t in ("NameProperty", "EnumProperty") or (t == "ByteProperty" and isinstance(p.value, str)):
                self._wname(val, p.value)
            elif t == "ByteProperty":
                val.u8(int(p.value))
            elif t == "StructProperty" and isinstance(p.value, list):
                self._write_props(val, p.value)
            elif t == "MapProperty" and isinstance(p.value, list):
                val.i32(0)
                val.i32(len(p.value))
                for k, sub in p.value:
                    val.put(k)
                    self._write_props(val, sub)
            else:
                val.put(p.value)
            data = val.bytes()
            self._wname(w, p.name)
            self._wname(w, t)
            w.i32(len(data))
            w.i32(p.array_index)
            if t == "StructProperty":
                self._wname(w, p.struct_name)
                w.put(p.struct_guid)
            elif t == "BoolProperty":
                w.u8(1 if p.value else 0)
            elif t in ("ByteProperty", "EnumProperty"):
                self._wname(w, p.enum_name or "None")
            elif t in ("ArrayProperty", "SetProperty"):
                self._wname(w, p.inner)
            elif t == "MapProperty":
                self._wname(w, p.inner)
                self._wname(w, p.value_type)
            if p.guid:
                w.u8(1)
                w.put(p.guid)
            else:
                w.u8(0)
            w.put(data)
        self._wname(w, "None")

    def build(self) -> tuple[bytes, bytes]:
        # 1) dati degli export (aggiungono nomi alla name map se serve)
        blobs = []
        for ed in self.export_data:
            w = W()
            self._write_props(w, ed["props"])
            w.put(ed["trailer"])
            blobs.append(w.bytes())
        # 2) name map
        nw = W()
        for nm in self.names:
            nw.fstring(nm)
            a, b = name_hashes(nm)
            nw.u16(a)
            nw.u16(b)
        names_bytes = nw.bytes()
        old_names_len = self.after_names - self.name_offset
        delta = len(names_bytes) - old_names_len
        s = dict(self.summary)

        def sh(off):
            return off + delta if off and off >= self.after_names else off
        for k in ("gtd_offset", "export_offset", "import_offset", "depends_offset", "softref_offset",
                  "searchable_offset", "thumb_offset", "asset_registry_offset", "world_tile_offset", "preload_offset"):
            s[k] = sh(s[k])
        new_header_len = self.header_len + delta
        s["total_header"] = s["total_header"] + delta
        gens = list(s["generations"])
        if gens:
            gens[-1] = (self.export_count, len(self.names))
        # 3) export map con offset/dimensioni nuove
        rest = bytearray(self.rest)
        off = new_header_len
        for e, blob in zip(self.exports, blobs):
            pos = e["pos"] - self.after_names + 0          # posizione nel blocco "rest"
            struct.pack_into("<qq", rest, pos + 28, len(blob), off)
            off += len(blob)
        s["bulk_start"] = off
        # 4) riassemblaggio
        w = W()
        w.u32(TAG)
        w.i32(s["legacy"]); w.i32(s["legacy_ue3"]); w.i32(s["ue4"]); w.i32(s["licensee"])
        w.i32(len(s["custom"]))
        for g, v in s["custom"]:
            w.put(g); w.i32(v)
        w.i32(s["total_header"])
        w.fstring(s["folder"])
        w.u32(s["flags"])
        w.i32(len(self.names)); w.i32(self.name_offset)
        w.i32(s["gtd_count"]); w.i32(s["gtd_offset"])
        w.i32(self.export_count); w.i32(s["export_offset"])
        w.i32(self.import_count); w.i32(s["import_offset"])
        w.i32(s["depends_offset"])
        w.i32(s["softref_count"]); w.i32(s["softref_offset"])
        w.i32(s["searchable_offset"])
        w.i32(s["thumb_offset"])
        w.put(s["guid"])
        w.i32(len(gens))
        for a, b in gens:
            w.i32(a); w.i32(b)
        self._write_engine_ver(w, s["saved_ver"])
        self._write_engine_ver(w, s["compat_ver"])
        w.u32(s["compression"])
        w.i32(0)
        w.u32(s["package_source"])
        w.i32(len(s["additional"]))
        for a in s["additional"]:
            w.fstring(a)
        w.i32(s["asset_registry_offset"])
        w.i64(s["bulk_start"])
        w.i32(s["world_tile_offset"])
        w.i32(len(s["chunk_ids"]))
        for c in s["chunk_ids"]:
            w.i32(c)
        w.i32(s["preload_count"]); w.i32(s["preload_offset"])
        if w.tell() != self.summary_end:
            raise AssertionError("lunghezza del sommario cambiata")
        w.put(self.pre_names)
        w.put(names_bytes)
        w.put(bytes(rest))
        uasset = w.bytes()
        if len(uasset) != new_header_len:
            raise AssertionError("lunghezza dell'intestazione incoerente")
        return uasset, b"".join(blobs) + self.uexp_tail

    # -------------------------------------------------------------- comodità
    @property
    def props(self) -> list[Prop]:
        return self.export_data[-1]["props"]

    def find(self, path: str, props=None) -> Prop | None:
        """'Nome' o 'Struct.Membro'."""
        props = self.props if props is None else props
        head, _, tail = path.partition(".")
        for p in props:
            if p.name == head:
                if not tail:
                    return p
                if isinstance(p.value, list) and all(isinstance(x, Prop) for x in p.value):
                    return self.find(tail, p.value)
        return None


def load(uasset_path: str) -> Package:
    with open(uasset_path, "rb") as f:
        a = f.read()
    with open(uasset_path[:-len(".uasset")] + ".uexp", "rb") as f:
        e = f.read()
    return Package(a, e)


def dump(pkg: Package, props=None, indent=0):
    for p in pkg.props if props is None else props:
        pad = "  " * indent
        if isinstance(p.value, list) and p.value and isinstance(p.value[0], Prop):
            print(f"{pad}{p.name} ({p.type} {p.struct_name or ''})")
            dump(pkg, p.value, indent + 1)
        elif p.type == "MapProperty" and isinstance(p.value, list):
            print(f"{pad}{p.name} (Map<{p.inner}, {p.value_type}>) {len(p.value)} voci")
            for k, sub in p.value:
                key = pkg.name(struct.unpack("<ii", k)) if len(k) == 8 else k.hex()
                print(f"{pad}  [{key}]")
                dump(pkg, sub, indent + 2)
        elif isinstance(p.value, bytes):
            print(f"{pad}{p.name} ({p.type}{' ' + p.struct_name if p.struct_name else ''}) {len(p.value)} byte grezzi")
        else:
            print(f"{pad}{p.name} = {p.value!r} ({p.type})")


# ------------------------------------------------------------------ pak v9

PAK_MAGIC = 0x5A6F12E1
PAK_FOOTER = 16 + 1 + 4 + 4 + 8 + 8 + 20 + 1 + 5 * 32       # 222 byte


def _pak_fstring(r: R) -> str:
    return r.fstring()


def pak_index(path: str) -> tuple[str, dict]:
    """Indice di un pak v9: (mount point, {nome: (offset, size, usize, metodo, blocchi)})."""
    with open(path, "rb") as f:
        f.seek(0, 2)
        n = f.tell()
        f.seek(n - PAK_FOOTER)
        t = f.read(PAK_FOOTER)
        if struct.unpack_from("<I", t, 17)[0] != PAK_MAGIC:
            raise ValueError(f"{path}: non è un pak")
        ver, off, size = struct.unpack_from("<iqq", t, 21)
        if ver != 9:
            raise ValueError(f"{path}: pak versione {ver} non gestita")
        methods = [t[62 + 32 * k:94 + 32 * k].split(b"\0")[0].decode() for k in range(5)]
        f.seek(off)
        r = R(f.read(size))
    mount = r.fstring()
    out = {}
    for _ in range(r.i32()):
        nm = r.fstring()
        eo, cs, us = struct.unpack("<qqq", r.take(24))
        cm = r.i32()
        r.take(20)
        blocks = []
        if cm:
            blocks = [struct.unpack("<qq", r.take(16)) for _ in range(r.i32())]
        r.take(1 + 4)
        out[nm] = (eo, cs, us, methods[cm - 1] if cm else "", blocks)
    return mount, out


def pak_read(path: str, name: str) -> bytes:
    _mount, idx = pak_index(path)
    eo, cs, us, method, blocks = idx[name]
    with open(path, "rb") as f:
        if not method:
            f.seek(eo + 53)
            return f.read(us)
        if method.lower() != "zlib":
            raise ValueError(f"compressione {method} non gestita")
        out = b""
        for s, e in blocks:
            f.seek(eo + s)
            out += zlib.decompress(f.read(e - s))
        return out


def find_in_paks(paks_dir: str, name: str) -> bytes:
    """Cerca un file (percorso relativo al mount '../../../') nei pak del gioco, il più recente vince."""
    found = None
    for fn in sorted(os.listdir(paks_dir)):
        if not fn.endswith(".pak") or fn.startswith("SandLAN"):
            continue
        p = os.path.join(paks_dir, fn)
        mount, idx = pak_index(p)
        rel = name
        prefix = mount.replace("../../../", "")
        if prefix and name.startswith(prefix):
            rel = name[len(prefix):]
        if rel in idx:
            found = pak_read(p, rel)
    if found is None:
        raise FileNotFoundError(name)
    return found


def _entry(offset: int, data: bytes) -> bytes:
    return (struct.pack("<qqqi", offset, len(data), len(data), 0) + hashlib.sha1(data).digest()
            + b"\0" + struct.pack("<i", 0))


def pak_write(path: str, files: dict[str, bytes], mount: str = "../../../"):
    """Pak v9 non compresso. `files`: {percorso relativo al mount: contenuto}."""
    body = W()
    index = W()
    index.fstring(mount)
    index.i32(len(files))
    for name, data in files.items():
        off = body.tell()
        body.put(_entry(0, data))
        body.put(data)
        index.fstring(name)
        index.put(_entry(off, data))
    idx = index.bytes()
    raw = body.bytes()
    footer = (b"\0" * 16 + b"\0" + struct.pack("<Iiqq", PAK_MAGIC, 9, len(raw), len(idx))
              + hashlib.sha1(idx).digest() + b"\0" + b"\0" * 160)
    assert len(footer) == PAK_FOOTER
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(raw + idx + footer)
    os.replace(tmp, path)


def main(argv):
    cmd, path = argv[0], argv[1]
    pkg = load(path)
    if cmd == "dump":
        print(f"# {pkg.summary['folder']}  nomi={len(pkg.names)}  export={pkg.export_count}  "
              f"hash diversi={getattr(pkg, 'hash_mismatch', 0)}")
        dump(pkg)
    elif cmd == "check":
        a, e = pkg.build()
        with open(path, "rb") as f:
            oa = f.read()
        with open(path[:-7] + ".uexp", "rb") as f:
            oe = f.read()
        print("uasset identico:", a == oa, " uexp identico:", e == oe)


if __name__ == "__main__":
    main(sys.argv[1:])
