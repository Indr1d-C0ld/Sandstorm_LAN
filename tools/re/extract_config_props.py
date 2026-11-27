#!/usr/bin/env python3
"""Estrae le UPROPERTY (e i flag CPF_Config / CPF_GlobalConfig) dalle strutture
di codegen UE 4.25 (UE4CodeGen_Private::FClassParams / F*PropertyParams)
di un eseguibile Win64 shipping linkato staticamente. Solo stdlib.

Uso: python3 -I extract_config_props.py <exe> <out_all.json> [<out_config.json>]
"""
import sys, struct, json

# ------------------------------------------------------------------ PE
class PE:
    def __init__(self, path):
        self.d = d = open(path, 'rb').read()
        e = struct.unpack_from('<I', d, 0x3c)[0]
        nsec = struct.unpack_from('<H', d, e + 6)[0]
        optsz = struct.unpack_from('<H', d, e + 20)[0]
        opt = e + 24
        self.base = struct.unpack_from('<Q', d, opt + 24)[0]
        self.secs = []
        so = opt + optsz
        for i in range(nsec):
            o = so + 40 * i
            name = d[o:o + 8].rstrip(b'\0').decode()
            vs, va, rs, ra = struct.unpack_from('<IIII', d, o + 8)
            self.secs.append((name, self.base + va, vs, ra, rs))
    def func_end(self, va):
        if not hasattr(self, '_pdata'):
            import bisect
            n, sva, vs, ra, rs = self.sec('.pdata')
            ents = []
            for o in range(ra, ra + vs - 11, 12):
                b, e, u = struct.unpack_from('<III', self.d, o)
                if b == 0: break
                ents.append((self.base + b, self.base + e))
            ents.sort()
            self._pdata = ents; self._pb = [x[0] for x in ents]
        import bisect
        i = bisect.bisect_right(self._pb, va) - 1
        if i >= 0 and self._pdata[i][0] <= va < self._pdata[i][1]:
            return self._pdata[i][1]
        return None
    def sec(self, name):
        for s in self.secs:
            if s[0] == name: return s
    def off(self, va):
        for n, sva, vs, ra, rs in self.secs:
            if sva <= va < sva + min(vs, rs): return ra + (va - sva)
        return None
    def va(self, off):
        for n, sva, vs, ra, rs in self.secs:
            if ra <= off < ra + rs: return sva + (off - ra)
    def secname(self, va):
        for n, sva, vs, ra, rs in self.secs:
            if sva <= va < sva + vs: return n
        return None
    def q(self, va):
        o = self.off(va); return None if o is None else struct.unpack_from('<Q', self.d, o)[0]
    def cstr(self, va, maxlen=512):
        o = self.off(va)
        if o is None: return None
        e = self.d.find(b'\0', o, o + maxlen)
        if e < 0: return None
        try:
            s = self.d[o:e].decode('ascii')
        except UnicodeDecodeError:
            return None
        return s if all(0x20 <= ord(c) < 0x7f for c in s) else None
    def wstr(self, va, maxlen=512):
        o = self.off(va)
        if o is None: return None
        s = []
        for i in range(maxlen):
            c = struct.unpack_from('<H', self.d, o + 2 * i)[0]
            if c == 0: break
            if c > 0x7e or c < 0x20: return None
            s.append(chr(c))
        return ''.join(s) if s else None

# ------------------------------------------------------------------ constanti UE 4.25
GENFLAGS = {0x00: 'Byte', 0x01: 'Int8', 0x02: 'Int16', 0x03: 'Int', 0x04: 'Int64',
            0x05: 'UInt16', 0x06: 'UInt32', 0x07: 'UInt64', 0x0A: 'Float', 0x0B: 'Double',
            0x0C: 'Bool', 0x0D: 'SoftClass', 0x0E: 'WeakObject', 0x0F: 'LazyObject',
            0x10: 'SoftObject', 0x11: 'Class', 0x12: 'Object', 0x13: 'Interface',
            0x14: 'Name', 0x15: 'Str', 0x16: 'Array', 0x17: 'Map', 0x18: 'Set',
            0x19: 'Struct', 0x1A: 'Delegate', 0x1B: 'InlineMulticastDelegate',
            0x1C: 'SparseMulticastDelegate', 0x1D: 'Text', 0x1E: 'Enum', 0x1F: 'FieldPath'}
CPF = [(0x1, 'Edit'), (0x2, 'ConstParm'), (0x4, 'BlueprintVisible'), (0x8, 'ExportObject'),
       (0x10, 'BlueprintReadOnly'), (0x20, 'Net'), (0x40, 'EditFixedSize'), (0x80, 'Parm'),
       (0x100, 'OutParm'), (0x200, 'ZeroConstructor'), (0x400, 'ReturnParm'),
       (0x800, 'DisableEditOnTemplate'), (0x2000, 'Transient'), (0x4000, 'Config'),
       (0x10000, 'DisableEditOnInstance'), (0x20000, 'EditConst'), (0x40000, 'GlobalConfig'),
       (0x80000, 'InstancedReference'), (0x200000, 'DuplicateTransient'),
       (0x1000000, 'SaveGame'), (0x2000000, 'NoClear'), (0x8000000, 'ReferenceParm'),
       (0x10000000, 'BlueprintAssignable'), (0x20000000, 'Deprecated'),
       (0x40000000, 'IsPlainOldData'), (0x80000000, 'RepSkip'), (0x100000000, 'RepNotify'),
       (0x200000000, 'Interp'), (0x400000000, 'NonTransactional'), (0x800000000, 'EditorOnly'),
       (0x1000000000, 'NoDestructor'), (0x4000000000, 'AutoWeak'),
       (0x8000000000, 'ContainsInstancedReference'), (0x10000000000, 'AssetRegistrySearchable'),
       (0x20000000000, 'SimpleDisplay'), (0x40000000000, 'AdvancedDisplay'),
       (0x80000000000, 'Protected'), (0x100000000000, 'BlueprintCallable'),
       (0x200000000000, 'BlueprintAuthorityOnly'), (0x400000000000, 'TextExportTransient'),
       (0x800000000000, 'NonPIEDuplicateTransient'), (0x1000000000000, 'ExposeOnSpawn'),
       (0x2000000000000, 'PersistentInstance'), (0x4000000000000, 'UObjectWrapper'),
       (0x8000000000000, 'HasGetValueTypeHash'), (0x10000000000000, 'NativeAccessSpecifierPublic'),
       (0x20000000000000, 'NativeAccessSpecifierProtected'),
       (0x40000000000000, 'NativeAccessSpecifierPrivate'), (0x80000000000000, 'SkipSerialization')]
CPF_Config, CPF_GlobalConfig = 0x4000, 0x40000

def flagnames(f):
    return [n for b, n in CPF if f & b]

# ------------------------------------------------------------------ mini decoder x64
def lea_targets(pe, fva, maxbytes=600, follow=1):
    """Restituisce [(reg, target)] per ogni 'lea r64,[rip+disp32]' dall'inizio
    della funzione fino a ret/int3; segue un jmp/call iniziale se non trova lea."""
    o = pe.off(fva)
    if o is None: return []
    d = pe.d
    out = []
    i = 0
    if d[o] == 0xE9 and follow >= 0:   # thunk
        t = fva + 5 + struct.unpack_from('<i', d, o + 1)[0]
        return lea_targets(pe, t, maxbytes, follow)
    fe = pe.func_end(fva)
    if fe is not None:
        maxbytes = min(maxbytes, fe - fva)
    while i < maxbytes:
        b = d[o + i]
        if b in (0x48, 0x4C) and d[o + i + 1] == 0x8D and (d[o + i + 2] & 0xC7) == 0x05:
            reg = ((d[o + i + 2] >> 3) & 7) + (8 if b == 0x4C else 0)
            disp = struct.unpack_from('<i', d, o + i + 3)[0]
            out.append((reg, fva + i + 7 + disp))
            i += 7; continue
        if fe is None and b in (0xC3, 0xE9) and d[o + i + (1 if b == 0xC3 else 5)] == 0xCC:
            break
        i += 1
    if not out and follow:
        for k in range(0, 16):
            if d[o + k] in (0xE8, 0xE9):
                t = fva + k + 5 + struct.unpack_from('<i', d, o + k + 1)[0]
                if pe.secname(t) == '.text':
                    return lea_targets(pe, t, maxbytes, follow - 1)
                break
    return out

# ------------------------------------------------------------------ scansione FClassParams
def insec(pe, v, names):
    return v is not None and pe.secname(v) in names

def find_class_params(pe):
    d = pe.d
    out = {}
    for sname in ('.rdata', '.data'):
        n, sva, vs, ra, rs = pe.sec(sname)
        for o in range(ra, ra + rs - 80, 8):
            q = struct.unpack_from('<7Q', d, o)
            if pe.secname(q[0]) != '.text': continue
            if q[1] and pe.secname(q[1]) != '.rdata': continue
            if not insec(pe, q[2], ('.rdata', '.data')): continue
            if not insec(pe, q[3], ('.rdata', '.data')): continue
            if any(q[k] and not insec(pe, q[k], ('.rdata', '.data')) for k in (4, 5, 6)): continue
            nd, nf, np_, ni, cf = struct.unpack_from('<iiiiI', d, o + 56)
            if not (1 <= nd <= 16 and 0 <= nf < 5000 and 0 <= np_ < 5000 and 0 <= ni < 50): continue
            if (q[4] != 0) != (nf > 0) or (q[5] != 0) != (np_ > 0) or (q[6] != 0) != (ni > 0): continue
            cfgname = pe.cstr(q[1]) if q[1] else None
            if q[1] and not cfgname: continue
            va = sva + (o - ra)
            out[va] = dict(va=va, staticclass=q[0], cfg_params=cfgname, cppinfo=q[2], deps=q[3],
                           funcs=q[4], props=q[5], ifaces=q[6], ndeps=nd, nfuncs=nf,
                           nprops=np_, nifaces=ni, classflags=cf)
    return out

def class_identity(pe, cp):
    """Dal corpo di StaticClass(): rcx=package, rdx=nome, altra wstring=config name."""
    pkg = name = cfg = None
    others = []
    for reg, t in lea_targets(pe, cp['staticclass']):
        if pe.secname(t) != '.rdata': continue
        s = pe.wstr(t)
        if not s: continue
        if reg == 1 and pkg is None and s.startswith('/'): pkg = s
        elif reg == 2 and name is None: name = s
        else: others.append(s)
    for s in others:
        if not s.startswith('/') and s != name:
            cfg = s; break
    return pkg, name, cfg

def zconstruct_target(pe, fva):
    """Z_Construct_* -> indirizzo della struttura params passata in rdx."""
    for reg, t in lea_targets(pe, fva, 120):
        if reg == 2: return t
    return None

def main():
    exe = sys.argv[1]
    pe = PE(exe)
    cps = find_class_params(pe)
    sys.stderr.write('FClassParams candidati: %d\n' % len(cps))
    # identita'
    for va, cp in cps.items():
        cp['package'], cp['name'], cp['cfg_static'] = class_identity(pe, cp)
    # Z_Construct -> nome (classi); strutture/enum risolti euristicamente
    zmap = {}
    def unthunk(fva):
        for _ in range(3):
            o = pe.off(fva)
            if o is None or pe.d[o] != 0xE9: break
            fva = fva + 5 + struct.unpack_from('<i', pe.d, o + 1)[0]
        return fva
    sc2name = {unthunk(cp['staticclass']): cp['name'] for cp in cps.values() if cp['name']}
    def resolve_type_func(fva):
        if not fva or pe.secname(fva) != '.text': return None
        if fva in zmap: return zmap[fva]
        for _ in range(3):   # segue i thunk 'jmp rel32'
            o = pe.off(fva)
            if pe.d[o] != 0xE9: break
            fva = fva + 5 + struct.unpack_from('<i', pe.d, o + 1)[0]
        r = None
        if fva in sc2name:
            zmap[fva] = sc2name[fva]; return sc2name[fva]
        t = zconstruct_target(pe, fva)
        if t in cps:
            c = cps[t]; r = (c['name'] or '?')
        elif t is not None and pe.secname(t) in ('.rdata', '.data'):
            # FStructParams: NameUTF8 @+24 ; FEnumParams: NameUTF8 @+16
            for off in (24, 16):
                p = pe.q(t + off)
                s = pe.cstr(p) if p and pe.secname(p) == '.rdata' else None
                if s and s.replace('_', '').isalnum():
                    r = s; break
        if r is None:
            # Z_Construct di struct/enum con init thread-safe: cerca una lea a FStructParams/FEnumParams
            for reg, t in lea_targets(pe, fva, 300):
                if pe.secname(t) not in ('.rdata', '.data'): continue
                for off in (24, 16):
                    p = pe.q(t + off)
                    s = pe.cstr(p) if p and pe.secname(p) == '.rdata' else None
                    if s and s.replace('_', '').isalnum() and len(s) > 1:
                        r = s; break
                if r: break
        zmap[fva] = r
        return r
    # super class
    for va, cp in cps.items():
        dep0 = pe.q(cp['deps'])
        t = zconstruct_target(pe, dep0) if dep0 else None
        cp['super_va'] = t if t in cps else None
    # config effettivo (nome statico, se mancante risali la catena)
    def eff_cfg(cp, depth=0):
        if cp['cfg_static']: return cp['cfg_static']
        if cp['cfg_params']: return cp['cfg_params']
        if cp['super_va'] and depth < 64: return eff_cfg(cps[cp['super_va']], depth + 1)
        return None
    classes = []
    for va, cp in sorted(cps.items()):
        props = []
        for k in range(cp['nprops']):
            pp = pe.q(cp['props'] + 8 * k)
            if pp is None: break
            o = pe.off(pp)
            if o is None: break
            namep, repn, pflags = struct.unpack_from('<QQQ', pe.d, o)
            gf, objf, adim, poff = struct.unpack_from('<BxxxIii', pe.d, o + 24)
            base = gf & 0x1F
            tname = GENFLAGS.get(base, 'Unknown%02x' % gf)
            extra = None
            if base == 0x11:   # FClassPropertyParams: MetaClassFunc / ClassFunc @40/@48
                a, b = resolve_type_func(pe.q(pp + 40)), resolve_type_func(pe.q(pp + 48))
                extra = a if (a and a != 'Class') else (b if (b and b != 'Class') else (a or b))
            elif base in (0x12, 0x13, 0x0E, 0x0F, 0x10, 0x19, 0x1E, 0x0D):
                extra = resolve_type_func(pe.q(pp + 40))
            elif base == 0x00:
                ef = pe.q(pp + 40)
                if ef and pe.secname(ef) == '.text':
                    extra = resolve_type_func(ef); tname = 'Byte(Enum)'
            if base == 0x0C:
                esz = struct.unpack_from('<I', pe.d, o + 36)[0]
                tname = 'Bool' if (gf & 0x20) else 'Bool(bitfield)'
                poff = None
            props.append(dict(name=pe.cstr(namep) if namep else None,
                              repnotify=pe.cstr(repn) if repn else None,
                              flags=pflags, genflags=gf, type=tname, subtype=extra,
                              objflags=objf, arraydim=adim, offset=poff))
        # marca gli inner (in 4.25 seguono il contenitore: Array/Set 1, Map 2 [Key, Value])
        idx = 0
        while idx < len(props):
            p = props[idx]
            n_in = {0x16: 1, 0x18: 1, 0x17: 2, 0x1E: 1}.get(p['genflags'] & 0x1F, 0)
            for j in range(1, n_in + 1):
                if idx + j < len(props) and props[idx + j]['name'] in (p['name'], p['name'] + '_Key', 'UnderlyingType'):
                    q = props[idx + j]
                    q['inner_of'] = p['name']
                    p.setdefault('inner_types', []).append(q['type'] + ('<%s>' % q['subtype'] if q['subtype'] else ''))
            idx += 1 + n_in
        sup = cps[cp['super_va']]['name'] if cp['super_va'] else None
        classes.append(dict(va=hex(va), package=cp['package'], name=cp['name'], super=sup,
                            config_static=cp['cfg_static'], config_params=cp['cfg_params'],
                            config=eff_cfg(cp), classflags=hex(cp['classflags']),
                            nfuncs=cp['nfuncs'], properties=props))
    with open(sys.argv[2], 'w') as f:
        json.dump(classes, f, indent=1)
    sys.stderr.write('classi: %d, senza nome: %d\n' % (len(classes), sum(1 for c in classes if not c['name'])))

if __name__ == '__main__':
    main()
