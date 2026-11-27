#!/usr/bin/env python3
"""Schema completo di UBotSkillConfig (Insurgency: Sandstorm, UE 4.25) e degli
struct che usa, con i valori di default assegnati dal costruttore nativo.

Riusa extract_config_props.py (PE, FClassParams, lea_targets) e work/all.json.
Disassembla con radare2 (`r2`, solo lettura) il costruttore della classe, il
Construct() dei TCppStructOps degli struct e i SetBitFunc dei bool, poi emula
in modo simbolico le scritture su [this+off] per ricostruire l'immagine del CDO.
Facoltativamente valida contro gli asset cotti (parse_botskill_asset.py).

Uso:
  python3 -I extract_botskill.py <exe> <all.json> <out.json> [asset_base ...]
dove asset_base e' il percorso senza estensione di un .uasset/.uexp.
"""
import sys, os, re, json, struct, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from extract_config_props import PE, GENFLAGS, lea_targets, zconstruct_target   # noqa: E402
import parse_botskill_asset as PA                                              # noqa: E402

CLASS_NAME = 'BotSkillConfig'

# --------------------------------------------------------------- utilita'
def f32(bits):
    """float32 -> numero piu' corto che si riconverte negli stessi bit."""
    v = struct.unpack('<f', struct.pack('<I', bits & 0xFFFFFFFF))[0]
    if v != v or v in (float('inf'), float('-inf')): return v
    for dg in range(1, 10):
        s = float('%.*g' % (dg, v))
        if struct.pack('<f', s) == struct.pack('<f', v):
            return s
    return v

def unthunk(pe, fva):
    for _ in range(4):
        o = pe.off(fva)
        if o is None or pe.d[o] != 0xE9: break
        fva = fva + 5 + struct.unpack_from('<i', pe.d, o + 1)[0]
    return fva

# --------------------------------------------------------------- r2
def r2_disasm(exe, funcs):
    """{addr: [insn dict]} disassemblando ogni funzione (limite da .pdata) in un'unica sessione r2."""
    cmds = []
    for a, n in funcs:
        cmds.append('pDj %d @ 0x%x' % (n, a))
    p = subprocess.run(['r2', '-q', '-e', 'scr.color=0', '-e', 'bin.relocs.apply=true',
                        '-e', 'asm.sub.names=false', '-e', 'asm.imm.str=false',
                        '-c', ';'.join(cmds), exe], capture_output=True, text=True, check=True)
    lines = [l for l in p.stdout.splitlines() if l.startswith('[')]
    assert len(lines) == len(funcs), (len(lines), len(funcs))
    out = {}
    for (a, n), l in zip(funcs, lines):
        out[a] = json.loads(l)
    return out

# --------------------------------------------------------------- emulatore simbolico
R64 = {}
for b in ('ax', 'bx', 'cx', 'dx', 'si', 'di', 'bp', 'sp'):
    for v in ('r' + b, 'e' + b, b): R64[v] = 'r' + b
for lo in ('al', 'bl', 'cl', 'dl'): R64[lo] = 'r' + lo[0] + 'x'
for i in range(8, 16):
    for suf in ('', 'd', 'w', 'b'): R64['r%d%s' % (i, suf)] = 'r%d' % i
SIZES = {'byte': 1, 'word': 2, 'dword': 4, 'qword': 8, 'xmmword': 16}
VOLATILE = ['rax', 'rcx', 'rdx', 'r8', 'r9', 'r10', 'r11']

class Emu:
    """Emula mov/lea/xor/or/movss/movups su un'immagine di byte dell'oggetto.
    regs[r] = ('this', off) | ('k', valore) | ('cls', nome) | ('stk', base, off)"""
    def __init__(self, pe, this_reg, sc2name):
        self.pe, self.sc2name = pe, sc2name
        self.regs = {this_reg: ('this', 0)}
        self.xmm = {}
        self.mem = {}            # off -> (byte, addr_insn, kind)
        self.stack = {}
        self.calls = []          # (addr, target, rcx, r8)
        self.adds = []           # (container_off, nome_classe)
        self.unhandled = []

    def addr(self, s):
        """'[rdi + 0x108]' -> ('this', off) | ('stk', reg, off) | ('abs', va) | None"""
        m = re.fullmatch(r'\[(\w+)(?:\s*([+-])\s*(0x[0-9a-f]+|\d+))?\]', s.strip())
        if not m:
            m2 = re.fullmatch(r'\[(0x[0-9a-f]+)\]', s.strip())
            return ('abs', int(m2.group(1), 16)) if m2 else None
        reg, sign, disp = m.group(1), m.group(2), m.group(3)
        d = int(disp, 0) if disp else 0
        if sign == '-': d = -d
        if reg in ('rsp', 'rbp'): return ('stk', reg, d)
        r = self.regs.get(R64.get(reg, reg))
        if r and r[0] == 'this': return ('this', r[1] + d)
        return None

    def store(self, off, data, ia, kind):
        for i, b in enumerate(data):
            self.mem[off + i] = (b, ia, kind)

    def step(self, ins):
        op = ins['opcode']; ia = ins['addr']
        mn, _, rest = op.partition(' ')
        ops = [x.strip() for x in re.split(r',(?![^\[]*\])', rest)] if rest else []
        if mn == 'call':
            tgt = ins.get('jump')
            rcx, r8 = self.regs.get('rcx'), self.regs.get('r8')
            self.calls.append((ia, tgt, rcx, r8))
            # TSet/TMap::Add(this+off, ..., &elem) con elem = UClass* noto
            if rcx and rcx[0] == 'this' and r8 and r8[0] == 'stk':
                v = self.stack.get((r8[1], r8[2]))
                if v and v[0] == 'cls': self.adds.append((rcx[1], v[1]))
            for r in VOLATILE: self.regs.pop(r, None)
            for i in range(6): self.xmm.pop('xmm%d' % i, None)
            if tgt is not None:
                t = unthunk(self.pe, tgt)
                if t in self.sc2name: self.regs['rax'] = ('cls', self.sc2name[t])
            return
        if mn in ('xor', 'sub') and len(ops) == 2 and ops[0] == ops[1] and ops[0] in R64:
            self.regs[R64[ops[0]]] = ('k', 0); return
        if mn in ('xorps', 'pxor', 'xorpd') and ops[0] == ops[1]:
            self.xmm[ops[0]] = bytes(16); return
        if mn == 'lea' and ops[0] in R64:
            a = self.addr(ops[1][ops[1].index('['):] if '[' in ops[1] else ops[1])
            if a and a[0] == 'this': self.regs[R64[ops[0]]] = a
            elif a and a[0] == 'stk': self.regs[R64[ops[0]]] = a
            else: self.regs.pop(R64[ops[0]], None)
            return
        if mn in ('movss', 'movsd', 'movups', 'movaps', 'movdqu', 'movdqa', 'movq', 'movd') and len(ops) == 2:
            dst, src = ops
            if dst.startswith('xmm'):
                m = re.search(r'\[(.*)\]', src)
                if m:
                    a = self.addr('[' + m.group(1) + ']')
                    if a and a[0] == 'abs':
                        n = 4 if mn == 'movss' or mn == 'movd' else (8 if mn in ('movsd', 'movq') else 16)
                        o = self.pe.off(a[1])
                        self.xmm[dst] = (self.pe.d[o:o + n] + bytes(16))[:16]
                        self.xmm[dst + '_src'] = 'rdata'
                        return
                    self.xmm.pop(dst, None); return
                if src.startswith('xmm') and src in self.xmm:
                    self.xmm[dst] = self.xmm[src]; return
                self.xmm.pop(dst, None); return
            m = re.match(r'(\w+) (\[.*\])', dst)
            if m and src.startswith('xmm'):
                a = self.addr(m.group(2))
                n = SIZES[m.group(1)]
                if a and a[0] == 'this':
                    if src in self.xmm:
                        kind = self.xmm.get(src + '_src', 'ctor')
                        self.store(a[1], self.xmm[src][:n], ia, kind if kind == 'rdata' else 'ctor')
                    else:
                        self.unhandled.append(op)
                return
        if mn == 'mov' and len(ops) == 2:
            dst, src = ops
            m = re.match(r'(byte|word|dword|qword) (\[.*\])', dst)
            if m:
                n = SIZES[m.group(1)]
                a = self.addr(m.group(2))
                val = None
                if re.fullmatch(r'-?0x[0-9a-f]+|-?\d+', src):
                    val = ('k', int(src, 0))
                elif src in R64:
                    val = self.regs.get(R64[src])
                if a and a[0] == 'stk':
                    self.stack[(a[1], a[2])] = val; return
                if a and a[0] == 'this':
                    if val and val[0] == 'k':
                        self.store(a[1], (val[1] & ((1 << (8 * n)) - 1)).to_bytes(n, 'little'), ia, 'ctor')
                    elif a[1] >= 8:     # vtable a +0 ignorata
                        self.unhandled.append(op)
                return
            if dst in R64:
                if src in R64 and R64[src] in self.regs:
                    self.regs[R64[dst]] = self.regs[R64[src]]
                elif re.fullmatch(r'-?0x[0-9a-f]+|-?\d+', src):
                    self.regs[R64[dst]] = ('k', int(src, 0))
                else:
                    self.regs.pop(R64[dst], None)
                return
        if mn == 'or' and len(ops) == 2:
            m = re.match(r'(byte|word|dword|qword) (\[.*\])', ops[0])
            if m and re.fullmatch(r'0x[0-9a-f]+|\d+', ops[1]):
                a = self.addr(m.group(2))
                if a and a[0] == 'this':
                    n = SIZES[m.group(1)]
                    v = int(ops[1], 0)
                    for i in range(n):
                        bv = (v >> (8 * i)) & 0xFF
                        if bv:
                            old = self.mem.get(a[1] + i, (0, None, None))[0]
                            self.mem[a[1] + i] = (old | bv, ia, 'or')
                    self.ors = getattr(self, 'ors', []) + [(a[1], v, n)]
                    return
        if mn == 'and' and len(ops) == 2:
            m = re.match(r'(byte|word|dword|qword) (\[.*\])', ops[0])
            if m:
                a = self.addr(m.group(2))
                if a and a[0] == 'this':
                    self.ands = getattr(self, 'ands', []) + [(a[1], int(ops[1], 0), SIZES[m.group(1)])]
                    return
        # registri di destinazione sovrascritti da istruzioni non modellate
        if ops and ops[0] in R64 and mn not in ('test', 'cmp', 'push'):
            self.regs.pop(R64[ops[0]], None)
        if ops and ops[0].startswith('xmm'):
            self.xmm.pop(ops[0], None)

    def run(self, insns, stop_at_ret=True):
        for ins in insns:
            if ins.get('type') == 'invalid': break
            if ins['opcode'].startswith('ret') and stop_at_ret: break
            self.step(ins)
        return self

# --------------------------------------------------------------- reflection
class Refl:
    def __init__(self, pe, allj):
        self.pe = pe
        self.classes = {c['name']: c for c in allj if c['name']}
        self.cp_by_va = {int(c['va'], 16): c for c in allj}
        self.sc2name = {}
        for c in allj:
            sc = pe.q(int(c['va'], 16))
            if sc and c['name']: self.sc2name[unthunk(pe, sc)] = c['name']
        self.zcache = {}

    def type_name(self, fva):
        pe = self.pe
        if not fva or pe.secname(fva) != '.text': return None
        fva = unthunk(pe, fva)
        if fva in self.zcache: return self.zcache[fva]
        r = self.sc2name.get(fva)
        if r is None:
            cands = [zconstruct_target(pe, fva)] + [t for _, t in lea_targets(pe, fva, 300)]
            for t in cands:
                if t is None: continue
                if t in self.cp_by_va: r = self.cp_by_va[t]['name']; break
                if pe.secname(t) not in ('.rdata', '.data'): continue
                for off in (24, 16):
                    p = pe.q(t + off)
                    s = pe.cstr(p) if p and pe.secname(p) == '.rdata' else None
                    if s and s.replace('_', '').isalnum() and len(s) > 1:
                        r = s; break
                if r: break
        self.zcache[fva] = r
        return r

    def find_params_by_name(self, name, name_off):
        """Struttura params (FStructParams: nome @24, FEnumParams: nome @16) dal nome."""
        pe, d = self.pe, self.pe.d
        out = []
        for m in re.finditer(re.escape(b'\0' + name.encode() + b'\0'), d):
            sva = pe.va(m.start() + 1)
            if sva is None or pe.secname(sva) != '.rdata': continue
            pat = struct.pack('<Q', sva)
            for m2 in re.finditer(re.escape(pat), d):
                if m2.start() % 8: continue
                v = pe.va(m2.start())
                if v and pe.secname(v) in ('.rdata', '.data'): out.append(v - name_off)
        return out

    def struct_params(self, name):
        pe = self.pe
        for b in self.find_params_by_name(name, 24):
            outer, sup, ops = pe.q(b), pe.q(b + 8), pe.q(b + 16)
            size, align, arr = pe.q(b + 32), pe.q(b + 40), pe.q(b + 48)
            nprops, objf, sflags = struct.unpack_from('<iII', pe.d, pe.off(b + 56))
            if pe.secname(outer) == '.text' and 0 < size < 0x100000 and 0 <= nprops < 1000:
                return dict(va=b, structops=ops, super=sup, size=size, align=align,
                            props=arr, nprops=nprops, structflags=sflags)
        return None

    def enum_values(self, name):
        pe = self.pe
        for b in self.find_params_by_name(name, 16):
            arr = pe.q(b + 32)
            n = struct.unpack_from('<i', pe.d, pe.off(b + 40))[0]
            if not arr or not (0 < n < 1000): continue
            vals = []
            for k in range(n):
                np_, v = struct.unpack_from('<Qq', pe.d, pe.off(arr + 16 * k))
                vals.append((pe.cstr(np_), v))
            if all(s for s, _ in vals): return vals
        return None

    def props(self, arr, n):
        """Lista proprieta' (contenitori con inner annidati)."""
        pe, d = self.pe, self.pe.d
        raw = []
        for k in range(n):
            pp = pe.q(arr + 8 * k); o = pe.off(pp)
            namep, repn, pflags = struct.unpack_from('<QQQ', d, o)
            gf, objf, adim, poff = struct.unpack_from('<BxxxIii', d, o + 24)
            base = gf & 0x1F
            p = dict(name=pe.cstr(namep), type=GENFLAGS.get(base, '?') + 'Property',
                     flags=pflags, arraydim=adim, offset=poff, _gf=gf, _pp=pp)
            if base == 0x11:
                a, b = self.type_name(pe.q(pp + 40)), self.type_name(pe.q(pp + 48))
                p['class'] = a if (a and a != 'Class') else b
            elif base in (0x12, 0x13, 0x0E, 0x0F, 0x10, 0x0D):
                p['class'] = self.type_name(pe.q(pp + 40))
            elif base == 0x19:
                p['struct'] = self.type_name(pe.q(pp + 40))
            elif base == 0x1E:
                p['enum'] = self.type_name(pe.q(pp + 40))
            elif base == 0x00:
                ef = pe.q(pp + 40)
                if ef and pe.secname(ef) == '.text': p['enum'] = self.type_name(ef)
            elif base == 0x0C:
                esz, souter, setbit = struct.unpack_from('<IQQ', d, o + 36)
                p['offset'] = None
                p['size'] = esz
                p['native_bool'] = bool(gf & 0x20)
                p['_setbit'] = setbit
            sz = {0x0A: 4, 0x03: 4, 0x00: 1, 0x01: 1, 0x02: 2, 0x04: 8, 0x05: 2, 0x06: 4,
                  0x07: 8, 0x0B: 8, 0x11: 8, 0x12: 8, 0x14: 8, 0x15: 16, 0x16: 16,
                  0x17: 80, 0x18: 80, 0x10: 40, 0x0D: 40, 0x0E: 8, 0x0F: 16, 0x1D: 24}.get(base)
            if sz and 'size' not in p: p['size'] = sz * max(adim, 1)
            raw.append(p)
        # annida gli inner: Array/Set 1, Map 2 (chiave, valore), Enum 1 (underlying)
        out, i = [], 0
        while i < len(raw):
            p = raw[i]; i += 1
            base = p['_gf'] & 0x1F
            nin = {0x16: 1, 0x18: 1, 0x17: 2, 0x1E: 1}.get(base, 0)
            inners = []
            for _ in range(nin):
                q = raw[i]; i += 1
                if (q['_gf'] & 0x1F) == 0x1E:      # inner enum con il suo underlying
                    u = raw[i]; i += 1
                    q['underlying'] = u['type']
                inners.append(q)
            if base == 0x1E:
                p['underlying'] = inners[0]['type']
            elif base in (0x16, 0x18):
                p['inner'] = self.tdesc(inners[0])
            elif base == 0x17:
                p['key'] = self.tdesc(inners[0]); p['value'] = self.tdesc(inners[1])
            out.append(p)
        return out

    @staticmethod
    def tdesc(q):
        s = q['type']
        for k in ('enum', 'struct', 'class'):
            if q.get(k): s += '<%s>' % q[k]
        return s

# --------------------------------------------------------------- decodifica default
def decode_default(p, mem, adds, emu_bool=None):
    t = p['type']
    if t == 'BoolProperty':
        boff, mask = emu_bool
        b = mem.get(boff)
        if b is None: return False, 'zero-init'
        src = 'ctor' if b[2] != 'rdata' else 'rdata'
        return bool(b[0] & mask), src
    off, size = p['offset'], p.get('size')
    if t in ('SetProperty', 'ArrayProperty'):
        els = [c for o, c in adds if o == off]
        return (sorted(els) if t == 'SetProperty' else els), ('ctor' if els else 'zero-init')
    if t == 'MapProperty':
        els = [c for o, c in adds if o == off]
        return ({} if not els else els), ('ctor' if els else 'zero-init')
    if t == 'StructProperty':
        return None, None   # gestito a parte
    bs = [mem.get(off + i) for i in range(size)]
    if all(b is None for b in bs): raw, src = bytes(size), 'zero-init'
    elif all(b is not None for b in bs):
        raw = bytes(b[0] for b in bs)
        src = 'rdata' if any(b[2] == 'rdata' for b in bs) else 'ctor'
    else:
        raw = bytes((b[0] if b else 0) for b in bs); src = 'ctor'
    if t == 'FloatProperty': return f32(struct.unpack('<I', raw)[0]), src
    if t == 'DoubleProperty': return struct.unpack('<d', raw)[0], src
    if t == 'IntProperty': return struct.unpack('<i', raw)[0], src
    if t in ('ByteProperty', 'EnumProperty'): return raw[0], src
    if t in ('ObjectProperty', 'ClassProperty'):
        return (None if raw == bytes(8) else '0x' + raw[::-1].hex()), src
    return None, 'unknown'

def struct_default(name, base_off, mem, refl, sdefs, schema_structs):
    """Valore di uno struct annidato letto dall'immagine mem a base_off."""
    out, srcs = {}, set()
    for q in schema_structs[name]:
        if q['type'] == 'StructProperty':
            v, s = struct_default(q['struct'], base_off + q['offset'], mem, refl, sdefs, schema_structs)
        else:
            qq = dict(q); qq['offset'] = base_off + q['offset']
            v, s = decode_default(qq, mem, [])
        out[q['name']] = v; srcs.add(s)
    src = 'ctor' if 'ctor' in srcs else ('rdata' if 'rdata' in srcs else 'zero-init')
    return out, src

# --------------------------------------------------------------- main
def main():
    exe, allp, outp = sys.argv[1:4]
    assets = sys.argv[4:]
    pe = PE(exe)
    allj = json.load(open(allp))
    refl = Refl(pe, allj)
    cls = refl.classes[CLASS_NAME]
    cpva = int(cls['va'], 16)
    cp = struct.unpack_from('<7Q', pe.d, pe.off(cpva))
    nprops = struct.unpack_from('<i', pe.d, pe.off(cpva) + 64)[0]
    staticclass = unthunk(pe, cp[0])

    # InternalConstructor<T>: 'mov rcx,[rcx]; test rcx,rcx; jne T::T'
    ctor = icon = None
    for reg, t in lea_targets(pe, staticclass, 400):
        o = pe.off(t)
        if o and pe.d[o:o + 8] == bytes.fromhex('488b094885c90f85'):
            icon = t
            ctor = t + 12 + struct.unpack_from('<i', pe.d, o + 8)[0]
            break
    assert ctor, 'InternalConstructor non trovato'
    # dimensione classe (InSize passato a GetPrivateStaticClassBody: mov dword [rsp+0x20], imm32)
    so = pe.off(staticclass)
    m = re.search(rb'\xc7\x44\x24\x20(....)', pe.d[so:so + 0x100], re.S)
    class_size = struct.unpack('<I', m.group(1))[0] if m else None

    props = refl.props(cp[5], nprops)
    props.sort(key=lambda p: (p['offset'] if p['offset'] is not None else 1 << 30))

    # struct referenziati (ricorsivo)
    structs, todo = {}, [p['struct'] for p in props if p.get('struct')]
    for p in props:
        for k in ('key', 'value', 'inner'):
            mm = re.match(r'StructProperty<(\w+)>', p.get(k) or '')
            if mm: todo.append(mm.group(1))
    sparams = {}
    while todo:
        s = todo.pop()
        if s in sparams: continue
        sp = refl.struct_params(s)
        sparams[s] = sp
        if not sp: continue
        sp['plist'] = refl.props(sp['props'], sp['nprops'])
        sp['plist'].sort(key=lambda q: q['offset'] if q['offset'] is not None else 1 << 30)
        for q in sp['plist']:
            if q.get('struct'): todo.append(q['struct'])
    # Construct() degli struct: vtable[3] di TCppStructOps (factory: lea rcx,[vtable]; mov [rax],rcx)
    sctor = {}
    for s, sp in sparams.items():
        if not sp or not sp['structops']: continue
        f = unthunk(pe, sp['structops'])
        for reg, t in lea_targets(pe, f, 120):
            if pe.secname(t) == '.rdata' and pe.secname(pe.q(t + 24) or 0) == '.text':
                sp['vtable'] = t
                sctor[s] = pe.q(t + 24)
                sp['has_zero_ctor_fn'] = pe.q(t + 16)
                break

    # disassemblaggio
    funcs = [(ctor, (pe.func_end(ctor) or ctor + 0x2000) - ctor)]
    for s, a in sctor.items(): funcs.append((a, (pe.func_end(a) or a + 0x400) - a))
    bool_setters = {}
    for p in props:
        if p['type'] == 'BoolProperty':
            a = unthunk(pe, p['_setbit']); bool_setters[p['name']] = a
            funcs.append((a, (pe.func_end(a) or a + 0x40) - a))
    funcs = list(dict.fromkeys(funcs))
    dis = r2_disasm(exe, funcs)

    emu = Emu(pe, 'rcx', refl.sc2name).run(dis[ctor])
    semu = {s: Emu(pe, 'rdx', refl.sc2name).run(dis[a]) for s, a in sctor.items()}
    bools = {}
    for n, a in bool_setters.items():
        e = Emu(pe, 'rcx', refl.sc2name).run(dis[a])
        if getattr(e, 'ors', None):
            o, v, sz = e.ors[0]; bools[n] = (o, v & 0xFF)
        else:
            stores = sorted(e.mem.items())
            bools[n] = (stores[0][0], 0xFF) if stores else (None, None)

    # schema struct
    schema_structs = {}
    for s, sp in sparams.items():
        if not sp: schema_structs[s] = []; continue
        schema_structs[s] = sp['plist']
    out_structs = {}
    struct_info = {}
    for s, sp in sparams.items():
        if not sp: continue
        mem = semu[s].mem if s in semu else {}
        lst = []
        for q in sp['plist']:
            e = fmt_prop(q)
            if q['type'] == 'StructProperty':
                v, src = struct_default(q['struct'], q['offset'], mem, refl, None, schema_structs)
                if s not in semu: v, src = None, 'unknown'
            elif s in semu:
                v, src = decode_default(q, mem, [])
            else:
                v, src = None, 'unknown'
            e['default'], e['default_source'] = v, src
            lst.append(e)
        out_structs[s] = lst
        struct_info[s] = dict(size=sp['size'], align=sp['align'], structflags=hex(sp['structflags']),
                              params_va=hex(sp['va']),
                              native_constructor=hex(sctor[s]) if s in sctor else None,
                              note=None if s in sctor else
                              'nessun TCppStructOps con Construct trovato: default non determinati '
                              '(struct di engine senza inizializzazione nel costruttore di default)')

    # schema classe
    out_cls = []
    for p in props:
        e = fmt_prop(p)
        if p['type'] == 'BoolProperty':
            o, mask = bools[p['name']]
            e['offset'] = o; e['bool_mask'] = mask
            e['bool_kind'] = 'native bool' if p['native_bool'] else 'bitfield'
            v, src = decode_default(p, emu.mem, emu.adds, (o, mask))
        elif p['type'] == 'StructProperty':
            v, src = struct_default(p['struct'], p['offset'], emu.mem, refl, None, schema_structs)
        else:
            v, src = decode_default(p, emu.mem, emu.adds)
        e['default'], e['default_source'] = v, src
        out_cls.append(e)

    out_cls.sort(key=lambda e: e['offset'] if e['offset'] is not None else 1 << 30)
    enums = {}
    for p in props + [q for sp in sparams.values() if sp for q in sp['plist']]:
        for k in ('enum', 'key', 'value', 'inner'):
            mm = re.search(r'<(E\w+)>', p.get(k) or '') if k != 'enum' else re.match(r'(\w+)', p.get('enum') or '')
            if mm and mm.group(1).startswith('E') and mm.group(1) not in enums:
                ev = refl.enum_values(mm.group(1))
                if ev: enums[mm.group(1)] = [dict(name=n, value=v) for n, v in ev]

    # validazione asset
    validation = {}
    for base in assets:
        a = PA.Asset(base)
        ap = a.props()
        rep = dict(overrides={}, unknown_names=[], checks=[])
        known = {p['name'] for p in props}
        for k, v in ap.items():
            rep['overrides'][k] = v
            if k not in known: rep['unknown_names'].append(k)
        # coerenza: le proprieta' struct del CDO serializzate per delta -> i campi
        # assenti dall'asset devono valere quanto il default nativo (nessun controllo possibile)
        # Check 1: DefaultCategoryConfig: campi omessi = default dello struct dal Construct()
        for p in out_cls:
            if p['type'] == 'StructProperty' and p['name'] in ap and isinstance(ap[p['name']], dict):
                for f, dv in p['default'].items():
                    if f not in ap[p['name']]:
                        rep['checks'].append('%s.%s omesso nell\'asset -> uguale al default del CDO (%s)' % (p['name'], f, dv))
                    elif ap[p['name']][f] == dv or (isinstance(dv, float) and abs(ap[p['name']][f] - dv) < 1e-6):
                        rep['checks'].append('ATTENZIONE: %s.%s serializzato ma uguale al default (%s)' % (p['name'], f, dv))
            elif p['type'] not in ('StructProperty', 'SetProperty', 'MapProperty') and p['name'] in ap:
                av = ap[p['name']]
                if isinstance(av, float) and isinstance(p['default'], (int, float)) and abs(av - p['default']) < 1e-6:
                    rep['checks'].append('ATTENZIONE: %s serializzato ma uguale al default (%s)' % (p['name'], av))
        rep['overrides'] = rnd(rep['overrides'])
        rep['effective'] = effective(out_cls, rep['overrides'])
        validation[os.path.basename(base)] = rep

    res = dict(
        engine='UE 4.25 (Insurgency: Sandstorm server CL 148558)',
        classes={CLASS_NAME: out_cls},
        structs=out_structs,
        enums=enums,
        meta=dict(
            class_info=dict(name='U' + CLASS_NAME, super=cls['super'], package=cls['package'],
                            size=class_size, class_params_va=hex(cpva), static_class=hex(staticclass),
                            internal_constructor=hex(icon), native_constructor=hex(ctor)),
            struct_info=struct_info,
            unhandled_ctor_insns=emu.unhandled,
            ctor_stores_outside_properties=unmapped_stores(emu.mem, out_cls, out_structs),
            ctor_container_adds=[(hex(o), c) for o, c in emu.adds]),
        asset_validation=validation)
    with open(outp, 'w') as f:
        json.dump(res, f, indent=1)
    sys.stderr.write('ctor 0x%x, %d proprieta\', %d struct, istruzioni non modellate: %d\n' %
                     (ctor, len(out_cls), len(out_structs), len(emu.unhandled)))

def rnd(v):
    """float32 letti dall'asset -> rappresentazione decimale piu' corta."""
    if isinstance(v, float): return f32(struct.unpack('<I', struct.pack('<f', v))[0])
    if isinstance(v, dict): return {k: rnd(x) for k, x in v.items()}
    if isinstance(v, list): return [rnd(x) for x in v]
    return v

def effective(plist, ov):
    """Valore effettivo nell'asset = default nativo (CDO) + delta serializzato."""
    out = {}
    for p in plist:
        n, d = p['name'], p['default']
        if n not in ov:
            out[n] = d; continue
        v = ov[n]
        if p['type'] == 'StructProperty' and isinstance(d, dict):
            m = dict(d); m.update(v); out[n] = m
        elif p['type'] == 'SetProperty':
            short = lambda c: re.sub(r"^Class'/Script/\w+\.(\w+)'$", r'\1', c)
            cur = [x for x in (d or []) if x not in {short(c) for c in v['removed']}]
            out[n] = sorted(set(cur) | {short(c) for c in v['added']})
        elif p['type'] == 'MapProperty':
            out[n] = {k.split('::')[-1]: x for k, x in v.items()}
        else:
            out[n] = v
    return out

def unmapped_stores(mem, plist, structs):
    """Byte scritti dal costruttore che non cadono in alcuna proprieta' scalare/struct
    (attesi: solo l'header interno di TMap/TSet)."""
    cover = set()
    for p in plist:
        if p['offset'] is None: continue
        n = p.get('size') or 0
        if p['type'] == 'StructProperty':
            n = 8 if p['struct'] == 'Vector2D' else 40
        if p['type'] in ('MapProperty', 'SetProperty'): continue
        cover.update(range(p['offset'], p['offset'] + n))
    offs = sorted(o for o in mem if o not in cover and o >= 8)
    runs = []
    for o in offs:
        if runs and runs[-1][1] == o: runs[-1][1] = o + 1
        else: runs.append([o, o + 1])
    return [('0x%x' % a, '0x%x' % b) for a, b in runs]

def fmt_prop(p):
    e = dict(name=p['name'], type=p['type'], offset=p['offset'])
    if p.get('size') is not None: e['size'] = p['size']
    e['array_dim'] = p['arraydim']
    for k in ('enum', 'struct', 'class', 'key', 'value', 'inner', 'underlying'):
        if p.get(k): e[k] = p[k]
    e['flags'] = hex(p['flags'])
    return e

if __name__ == '__main__':
    main()
