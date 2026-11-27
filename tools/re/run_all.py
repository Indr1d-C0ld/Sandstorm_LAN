#!/usr/bin/env python3
"""Pipeline completa (solo stdlib, nessuna modifica all'eseguibile).

  python3 -I tools/re/run_all.py [--exe EXE] [--cfg CFG_DIR] [--docs DOCS] [--work WORK]

Default relativi alla radice del progetto (due livelli sopra questo file).
Produce in DOCS: re-config-properties.json, re-cvars.json, re-exec-functions.json
e stampa l'esito della validazione contro i dump runtime 'listgamemodeproperties'
(docs/gamemodeproperties-*.txt e docs/catalogo/props-*.txt)."""
import sys, os, subprocess, argparse, glob

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))

def run(*args):
    print('$', ' '.join(os.path.basename(a) if a.endswith('.py') else a for a in args), flush=True)
    subprocess.run([sys.executable, '-I', '-B'] + list(args), check=True)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--exe', default=os.path.join(ROOT, 'sandstorm_server/Insurgency/Binaries/Win64/InsurgencyServer-Win64-Shipping.exe'))
    ap.add_argument('--cfg', required=True, help='cartella con le ini di default estratte dai pak')
    ap.add_argument('--docs', default=os.path.join(ROOT, 'docs'))
    ap.add_argument('--work', default=os.path.join(HERE, 'work'))
    a = ap.parse_args()
    os.makedirs(a.work, exist_ok=True)
    allj = os.path.join(a.work, 'all.json')
    cvj = os.path.join(a.work, 'cvars.json')
    run(os.path.join(HERE, 'extract_config_props.py'), a.exe, allj)
    run(os.path.join(HERE, 'extract_cvars.py'), a.exe, cvj)
    run(os.path.join(HERE, 'extract_exec_funcs.py'), a.exe, os.path.join(a.docs, 're-exec-functions.json'))
    gts = sorted(glob.glob(os.path.join(a.docs, 'gamemodeproperties-*.txt'))) + \
          sorted(glob.glob(os.path.join(a.docs, 'catalogo', 'props-*.txt')))
    for gt in gts:
        mode = None
        for line in open(gt, encoding='utf-8', errors='replace'):
            if line.startswith('Listing properties for gamemode '):
                mode = line.split()[-1]; break
        if mode:
            run(os.path.join(HERE, 'validate.py'), allj, gt, mode)
    run(os.path.join(HERE, 'build_outputs.py'), allj, cvj, a.cfg, a.docs, *gts)

if __name__ == '__main__':
    main()
