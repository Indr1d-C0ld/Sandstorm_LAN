#!/bin/bash
# Avvia il pannello SandLAN (HTTP 8027). Opzioni: --config FILE  --port N  --host IP  --debug
cd "$(dirname "$(readlink -f "$0")")" || exit 1
exec python3 -m panel "$@"
