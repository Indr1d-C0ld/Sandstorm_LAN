#!/usr/bin/env python3
"""Produce docs/re-config-properties.json e docs/re-cvars.json a partire da
all.json (extract_config_props.py), cvars.json (extract_cvars.py), le ini di
default estratte dai pak e i dump runtime 'listgamemodeproperties'.

Uso: python3 -I build_outputs.py <all.json> <cvars.json> <cfg_dir> <docs_dir> [gamemodeproperties-*.txt ...]
"""
import sys, os, re, json

CPF_Config, CPF_GlobalConfig = 0x4000, 0x40000
CFG_FILE = {'Game': 'Game.ini', 'game': 'Game.ini', 'Engine': 'Engine.ini', 'Input': 'Input.ini',
            'GameUserSettings': 'GameUserSettings.ini', 'DeviceProfiles': 'DeviceProfiles.ini',
            'GameplayTags': 'GameplayTags.ini', 'Editor': 'Editor.ini',
            'EditorPerProjectUserSettings': 'EditorPerProjectUserSettings.ini'}

def tstr(p):
    s = p['type'] + ('<%s>' % p['subtype'] if p.get('subtype') else '')
    if p.get('inner_types'): s += '[' + ', '.join(p['inner_types']) + ']'
    return s

def parse_inis(cfg_dir):
    """{section: [(file, key, value)]} (chiavi con prefissi +,-,!,. rimossi)."""
    secs = {}
    for root, _, files in os.walk(cfg_dir):
        for fn in sorted(files):
            if not fn.lower().endswith('.ini'): continue
            path = os.path.join(root, fn)
            rel = os.path.relpath(path, cfg_dir)
            cur = None
            for line in open(path, encoding='utf-8-sig', errors='replace'):
                line = line.strip()
                if not line or line.startswith(';'): continue
                m = re.match(r'^\[(.+)\]$', line)
                if m: cur = m.group(1); secs.setdefault(cur, []); continue
                if cur is None or '=' not in line: continue
                k, v = line.split('=', 1)
                k = k.strip().lstrip('+-!.')
                secs[cur].append((rel, k, v.strip()))
    return secs

def parse_runtime(path):
    mode = None; out = {}
    for line in open(path, encoding='utf-8', errors='replace'):
        m = re.match(r'^Listing properties for gamemode (\S+)', line)
        if m: mode = m.group(1); continue
        m = re.match(r'^(\S+) = (.*) \(([^()]+), ([A-Za-z ,]+)\)\s*$', line.rstrip())
        if m and mode:
            v = m.group(2)
            out[m.group(1)] = v if len(v) <= 200 else v[:200] + '...'
    return mode, out

def main():
    allj, cvj, cfg_dir, docs = sys.argv[1:5]
    rt_files = sys.argv[5:]
    classes = json.load(open(allj))
    by = {c['name']: c for c in classes if c['name']}
    children = {}
    for c in classes:
        if c['name'] and c['super']: children.setdefault(c['super'], []).append(c['name'])
    def descendants(n):
        out = [n]; st = [n]
        while st:
            x = st.pop()
            for ch in children.get(x, []):
                out.append(ch); st.append(ch)
        return out
    def chain(n):
        out = []
        while n and n in by and len(out) < 64:
            out.append(n); n = by[n]['super']
        return out
    inis = parse_inis(cfg_dir)
    runtime = {}
    for f in rt_files:
        mode, vals = parse_runtime(f)
        if mode and mode not in runtime: runtime[mode] = (chain(mode), vals)

    rows = []
    for c in classes:
        if not c['name']: continue
        pkg = (c['package'] or '').replace('/Script/', '')
        for p in reversed(c['properties']):        # ordine di dichiarazione
            if p.get('inner_of'): continue
            if not (p['flags'] & (CPF_Config | CPF_GlobalConfig)): continue
            cfg = c['config']
            row = dict(package=pkg, **{'class': c['name']}, super=c['super'], config=cfg,
                       ini_file=CFG_FILE.get(cfg, (cfg + '.ini') if cfg else None),
                       ini_section='[/Script/%s.%s]' % (pkg, c['name']),
                       property=p['name'], type=tstr(p), arraydim=p['arraydim'],
                       flags_hex='0x%016x' % p['flags'],
                       config_flag=bool(p['flags'] & CPF_Config),
                       global_config=bool(p['flags'] & CPF_GlobalConfig))
            # valori nelle ini di default (sezione della classe o di sottoclassi)
            found = []
            for sub in descendants(c['name']):
                sec = '/Script/%s.%s' % ((by[sub]['package'] or '').replace('/Script/', ''), sub)
                for fn, k, v in inis.get(sec, []):
                    if k.lower() == p['name'].lower():
                        found.append(dict(file=fn, section='[%s]' % sec, value=v))
            if found:
                row['default_ini'] = found[:6]
                if len(found) > 6: row['default_ini_count'] = len(found)
            rv = {}
            for mode, (ch, vals) in runtime.items():
                if c['name'] in ch and p['name'] in vals:
                    rv[mode] = vals[p['name']]
            if rv: row['runtime_value'] = rv
            rows.append(row)
    rows.sort(key=lambda r: (r['package'] != 'Insurgency', r['package'], r['class']))
    with open(os.path.join(docs, 're-config-properties.json'), 'w') as f:
        json.dump(rows, f, indent=1)
    ncls = len({(r['package'], r['class']) for r in rows})
    nins = [r for r in rows if r['package'] == 'Insurgency']
    sys.stderr.write('config props: %d in %d classi (Insurgency: %d props, %d classi)\n' % (
        len(rows), ncls, len(nins), len({r['class'] for r in nins})))

    # cvar: tutte quelle trovate, con evidenza di quelle del modulo di gioco/AI
    cv = json.load(open(cvj))
    with open(os.path.join(docs, 're-cvars.json'), 'w') as f:
        json.dump(cv, f, indent=1)
    sys.stderr.write('cvar: %d\n' % len(cv))

if __name__ == '__main__':
    main()
