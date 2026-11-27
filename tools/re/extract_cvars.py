#!/usr/bin/env python3
"""Cerca registrazioni di console variable/command UE4 (TAutoConsoleVariable,
FAutoConsoleVariableRef, FAutoConsoleCommand*) nei dynamic initializer:
 lea rdx,[Nome UTF-16] ... lea r8|r9,[Help UTF-16] ... call ctor
Uso: python3 -I extract_cvars.py <exe> <out.json>"""
import sys, re, struct, json, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract_config_props import PE

NAME_RE = re.compile(r'^[A-Za-z][A-Za-z0-9_.]{2,80}$')

def main():
    pe = PE(sys.argv[1])
    d = pe.d
    n, sva, vs, ra, rs = pe.sec('.text')
    rn, rsva, rvs, rra, rrs = pe.sec('.rdata')
    def rd_w(t, maxlen=4096):
        if not (rsva <= t < rsva + rvs): return None
        o = pe.off(t)
        if o is None or (t & 1): return None
        out = []
        for k in range(maxlen):
            c = struct.unpack_from('<H', d, o + 2 * k)[0]
            if c == 0: break
            if c in (9, 10, 13) or 0x20 <= c < 0x7f or 0xa0 <= c < 0x2100: out.append(chr(c))
            else: return None
        return ''.join(out) or None
    found = {}
    i = ra
    end = ra + rs - 16
    pat = b'\x48\x8d\x15'          # lea rdx,[rip+disp32]
    while True:
        i = d.find(pat, i, end)
        if i < 0: break
        va = sva + (i - ra)
        t = va + 7 + struct.unpack_from('<i', d, i + 3)[0]
        name = rd_w(t)
        if name and NAME_RE.match(name):
            help_ = None; kind = None
            best = None
            for j in range(i - 48, i + 48):
                if j == i: continue
                if d[j] == 0x4C and d[j + 1] == 0x8D and d[j + 2] in (0x05, 0x0D):
                    tt = sva + (j - ra) + 7 + struct.unpack_from('<i', d, j + 3)[0]
                    s_ = rd_w(tt)
                    if s_ and (' ' in s_ or len(s_) > 24):
                        dist = abs(j - i)
                        if best is None or dist < best[0]:
                            best = (dist, s_, 'r8' if d[j + 2] == 0x05 else 'r9')
            # deve esserci una call (diretta o virtuale) poco dopo
            win = d[i + 7:i + 40]
            hascall = (b'\xff\x50' in win or b'\xff\x90' in win or b'\xe8' in win)
            if best and hascall:
                found.setdefault(name, dict(name=name, help=best[1], help_reg=best[2], site=hex(va)))
        i += 3
    out = sorted(found.values(), key=lambda x: x['name'].lower())
    json.dump(out, open(sys.argv[2], 'w'), indent=1)
    sys.stderr.write('cvar/comandi trovati: %d\n' % len(out))

if __name__ == '__main__':
    main()
