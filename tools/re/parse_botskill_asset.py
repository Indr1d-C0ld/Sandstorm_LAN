#!/usr/bin/env python3
"""Parser minimale di un asset cotto UE 4.25 (.uasset + .uexp, proprieta' con tag,
un solo export) come DefaultBotSkillConfig. Solo stdlib, sola lettura.

Uso: python3 -I parse_botskill_asset.py <percorso/senza/estensione> [...]
Stampa un JSON {nome_asset: {proprieta': valore}} con le sole proprieta'
serializzate (cioe' quelle diverse dal CDO nativo).
"""
import sys, os, struct, json


class R:
    def __init__(self, d, o=0):
        self.d, self.o = d, o
    def i32(self):
        v = struct.unpack_from('<i', self.d, self.o)[0]; self.o += 4; return v
    def u32(self):
        v = struct.unpack_from('<I', self.d, self.o)[0]; self.o += 4; return v
    def i64(self):
        v = struct.unpack_from('<q', self.d, self.o)[0]; self.o += 8; return v
    def u8(self):
        v = self.d[self.o]; self.o += 1; return v
    def f32(self):
        v = struct.unpack_from('<f', self.d, self.o)[0]; self.o += 4; return v
    def raw(self, n):
        v = self.d[self.o:self.o + n]; self.o += n; return v
    def fstr(self):
        n = self.i32()
        if n == 0: return ''
        if n > 0:
            s = self.raw(n)[:-1].decode('latin-1')
        else:
            s = self.raw(-2 * n)[:-2].decode('utf-16-le')
        return s


def parse_summary(d):
    r = R(d)
    assert r.u32() == 0x9E2A83C1, 'tag'
    legacy = r.i32()
    if legacy != -4: r.i32()           # LegacyUE3Version
    ue4ver = r.i32(); r.i32()          # FileVersionUE4, Licensee
    ncv = r.i32()
    r.raw(ncv * 20)                    # custom versions (FGuid + int32)
    total_header = r.i32()
    r.fstr()                           # FolderName
    pkgflags = r.u32()
    name_count, name_off = r.i32(), r.i32()
    # cotto: PKG_FilterEditorOnly -> niente LocalizationId
    if not (pkgflags & 0x80000000):
        r.fstr()
    r.i32(); r.i32()                   # GatherableTextData
    exp_count, exp_off = r.i32(), r.i32()
    imp_count, imp_off = r.i32(), r.i32()
    names = []
    rn = R(d, name_off)
    for _ in range(name_count):
        names.append(rn.fstr()); rn.raw(4)   # hash non-case / case-preserving
    imports = []
    ri = R(d, imp_off)
    for _ in range(imp_count):
        cpkg = (ri.i32(), ri.i32()); cname = (ri.i32(), ri.i32())
        outer = ri.i32(); oname = (ri.i32(), ri.i32())
        imports.append(dict(class_package=names[cpkg[0]], class_name=names[cname[0]],
                            outer=outer, name=names[oname[0]]))
    return dict(ue4ver=ue4ver, total_header=total_header, names=names, imports=imports,
                exp_count=exp_count)


class Asset:
    def __init__(self, base):
        self.s = parse_summary(open(base + '.uasset', 'rb').read())
        self.names = self.s['names']
        self.exp = open(base + '.uexp', 'rb').read()
    def fname(self, r):
        i, n = r.i32(), r.i32()
        s = self.names[i]
        return s if n == 0 else '%s_%d' % (s, n - 1)
    def objref(self, idx):
        if idx == 0: return None
        if idx < 0:
            imp = self.s['imports'][-idx - 1]
            path = [imp['name']]
            o = imp['outer']
            while o < 0:
                path.append(self.s['imports'][-o - 1]['name']); o = self.s['imports'][-o - 1]['outer']
            return '%s\'%s\'' % (imp['class_name'], '.'.join(reversed(path[:1])) if len(path) == 1 else
                                 path[-1] + '.' + '.'.join(reversed(path[:-1])))
        return 'Export#%d' % idx

    def read_tag(self, r):
        name = self.fname(r)
        if name == 'None': return None
        t = dict(name=name, type=self.fname(r))
        t['size'] = r.i32(); t['index'] = r.i32()
        ty = t['type']
        if ty == 'StructProperty':
            t['struct'] = self.fname(r); r.raw(16)
        elif ty == 'BoolProperty':
            t['bool'] = r.u8()
        elif ty in ('ByteProperty', 'EnumProperty'):
            t['enum'] = self.fname(r)
        elif ty in ('ArrayProperty', 'SetProperty'):
            t['inner'] = self.fname(r)
        elif ty == 'MapProperty':
            t['inner'] = self.fname(r); t['value'] = self.fname(r)
        if r.u8(): r.raw(16)   # property guid
        return t

    def read_value(self, r, ty, tag=None, struct_name=None, size=None):
        if ty == 'FloatProperty': return r.f32()
        if ty == 'IntProperty': return r.i32()
        if ty == 'BoolProperty': return bool(tag['bool']) if tag else bool(r.u8())
        if ty in ('NameProperty',): return self.fname(r)
        if ty == 'EnumProperty': return self.fname(r)
        if ty == 'ByteProperty':
            if tag and tag.get('enum') and tag['enum'] != 'None': return self.fname(r)
            if size == 8: return self.fname(r)
            return r.u8()
        if ty in ('ObjectProperty', 'ClassProperty', 'SoftObjectProperty'):
            if ty == 'SoftObjectProperty':
                return self.fname(r) + ':' + r.fstr()
            return self.objref(r.i32())
        if ty == 'StrProperty': return r.fstr()
        if ty == 'StructProperty':
            sn = struct_name or (tag and tag.get('struct'))
            if sn == 'Vector2D': return dict(X=r.f32(), Y=r.f32())
            if sn == 'Vector': return dict(X=r.f32(), Y=r.f32(), Z=r.f32())
            return self.read_props(r)
        if ty in ('SetProperty', 'ArrayProperty'):
            # TSet: serializzazione delta rispetto al CDO -> elementi rimossi + aggiunti
            removed = []
            if ty == 'SetProperty':
                nrem = r.i32()
                for _ in range(nrem): removed.append(self.read_value(r, tag['inner']))
            n = r.i32()
            out = [self.read_value(r, tag['inner']) for _ in range(n)]
            return dict(removed=removed, added=out) if ty == 'SetProperty' else out
        if ty == 'MapProperty':
            nrem = r.i32()
            if nrem:   # chiavi del CDO rimosse (non gestite oltre: segnalate)
                out = {'__removed__': [str(self.read_value(r, tag['inner'])) for _ in range(nrem)]}
            else:
                out = {}
            n = r.i32()
            for _ in range(n):
                k = self.read_value(r, tag['inner'])
                v = self.read_value(r, tag['value'])
                out[str(k)] = v
            return out
        raise ValueError('tipo non gestito: %s' % ty)

    def read_props(self, r):
        out = {}
        while True:
            t = self.read_tag(r)
            if t is None: return out
            start = r.o
            v = self.read_value(r, t['type'], t, size=t['size'])
            if t['type'] != 'BoolProperty' and r.o != start + t['size']:
                raise ValueError('size mismatch per %s: letti %d, attesi %d' % (t['name'], r.o - start, t['size']))
            key = t['name'] if t['index'] == 0 else '%s[%d]' % (t['name'], t['index'])
            out[key] = v

    def props(self):
        return self.read_props(R(self.exp, 0))


def main():
    res = {}
    for base in sys.argv[1:]:
        base = base[:-7] if base.endswith('.uasset') else base
        a = Asset(base)
        res[os.path.basename(base)] = dict(names=a.names, props=a.props())
    json.dump(res, sys.stdout, indent=1)


if __name__ == '__main__':
    main()
