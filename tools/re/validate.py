#!/usr/bin/env python3
"""Confronta l'estrazione statica con l'output runtime di 'listgamemodeproperties'.
Uso: python3 -I validate.py <all.json> <gamemodeproperties-*.txt> <ClassName>"""
import sys, json, re
c = json.load(open(sys.argv[1]))
by = {x['name']: x for x in c if x['name']}
gt = []
for line in open(sys.argv[2], encoding='utf-8', errors='replace'):
    m = re.match(r'^(\S+) = .*\(([^()]+), (Config|No Flags[^)]*|[A-Za-z ,]+)\)\s*$', line.rstrip())
    if m: gt.append((m.group(1), m.group(2), m.group(3)))
chain = []; n = sys.argv[3]
while n and n in by:
    chain.append(n); n = by[n]['super']
st = {}
for cn in chain:
    for p in by[cn]['properties']:
        if p.get('inner_of'): continue
        st.setdefault(p['name'], (cn, p))
print('catena:', ' -> '.join(chain))
ok = bad = 0; missing = []; tok = []
for name, typ, fl in gt:
    if name not in st: missing.append(name); continue
    cn, p = st[name]
    cfg_s = bool(p['flags'] & 0x4000); cfg_r = 'Config' in fl
    TM = {'float': 'Float', 'int32': 'Int', 'bool': 'Bool', 'FString': 'Str', 'FName': 'Name',
          'FText': 'Text', 'TArray': 'Array', 'TMap': 'Map', 'TSet': 'Set', 'int64': 'Int64',
          'uint32': 'UInt32', 'double': 'Double', 'int16': 'Int16', 'int8': 'Int8', 'uint16': 'UInt16'}
    exp = TM.get(typ)
    if typ == 'uint8': exp = ('Byte', 'Bool(bitfield)')
    elif typ.endswith('*'): exp = ('Object', 'Class')
    elif typ.startswith('TSubclassOf'): exp = 'Class'
    elif typ.startswith('TSoftObjectPtr'): exp = 'SoftObject'
    elif typ.startswith('TSoftClassPtr'): exp = 'SoftClass'
    elif typ.startswith('TWeakObjectPtr'): exp = 'WeakObject'
    elif typ.startswith('TEnumAsByte'): exp = 'Byte(Enum)'
    elif typ.startswith('F') and exp is None: exp = ('Struct', 'Delegate', 'InlineMulticastDelegate', 'SparseMulticastDelegate')
    elif typ.startswith('E') and exp is None: exp = ('Enum', 'Byte(Enum)')
    if exp is not None:
        if isinstance(exp, str): exp = (exp,)
        if p['type'] not in exp: print('TIPO?', name, typ, p['type'], p['subtype'])
        else: tok.append(name)
    if cfg_s == cfg_r: ok += 1
    else:
        bad += 1; print('MISMATCH', name, cn, hex(p['flags']), fl)
extra = [k for k in st if k not in {g[0] for g in gt}]
print('runtime props: %d, trovate: %d, flag Config concordi: %d, discordi: %d' % (len(gt), len(gt) - len(missing), ok, bad))
print('tipi concordi:', len(tok))
print('mancanti nello statico:', missing)
print('presenti solo nello statico:', extra)
print('Config runtime: %d, Config statico (stessa lista): %d' % (sum('Config' in g[2] for g in gt), sum(1 for g in gt if g[0] in st and st[g[0]][1]['flags'] & 0x4000)))
