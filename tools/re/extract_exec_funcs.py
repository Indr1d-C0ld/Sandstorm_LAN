#!/usr/bin/env python3
"""Elenca le UFUNCTION con FUNC_Exec (comandi console) delle classi trovate.
FClassFunctionLinkInfo {CreateFuncPtr; NameUTF8} -> Z_Construct_UFunction -> FFunctionParams
(4.25: OuterFunc, SuperFunc, NameUTF8, OwningClassName, DelegateName, StructureSize,
PropertyArray, NumProperties, ObjectFlags, FunctionFlags, RPCId, RPCResponseId).
Uso: python3 -I extract_exec_funcs.py <exe> <out.json>"""
import sys, os, struct, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract_config_props import PE, find_class_params, class_identity, lea_targets

FUNC_Exec, FUNC_Net, FUNC_Static, FUNC_BlueprintCallable = 0x200, 0x40, 0x2000, 0x04000000

def main():
    pe = PE(sys.argv[1])
    cps = find_class_params(pe)
    out = []
    for va, cp in cps.items():
        if not cp['nfuncs']: continue
        pkg, name, _ = class_identity(pe, cp)
        for k in range(cp['nfuncs']):
            fptr = pe.q(cp['funcs'] + 16 * k)
            fname = pe.cstr(pe.q(cp['funcs'] + 16 * k + 8) or 0)
            params = None
            for reg, t in lea_targets(pe, fptr, 200):
                if reg == 2 and pe.secname(t) in ('.rdata', '.data'):
                    params = t; break
            flags = None; nparams = None
            if params:
                n = pe.cstr(pe.q(params + 16) or 0)
                if n == fname:
                    nparams, objf, flags = struct.unpack_from('<iII', pe.d, pe.off(params + 56))
            if flags is not None and flags & FUNC_Exec:
                pnames = []
                pa = pe.q(params + 48)
                for j in range(nparams or 0):
                    pp = pe.q(pa + 8 * j)
                    pn = pe.cstr(pe.q(pp))
                    if pn != 'UnderlyingType': pnames.append(pn)
                out.append(dict(package=pkg, **{'class': name}, function=fname,
                                flags='0x%08x' % flags, params=list(reversed(pnames))))
    out.sort(key=lambda x: (x['package'] or '', x['class'] or '', x['function']))
    json.dump(out, open(sys.argv[2], 'w'), indent=1)
    sys.stderr.write('funzioni Exec: %d\n' % len(out))

if __name__ == '__main__':
    main()
