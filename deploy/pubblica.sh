#!/usr/bin/env bash
# =============================================================================
# SandLAN — copia il pannello da Melchior a Balthasar e lo (re)installa.
#
#   bash deploy/pubblica.sh            # rsync + installa.sh remoto
#   bash deploy/pubblica.sh --prova    # rsync a secco
#
# Non copia config.json né data/ (password, storico, sessioni restano su Balthasar).
# Riavviare il servizio con il server di gioco acceso lo ferma e lo riaccende (ripresa).
# =============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
HOST=${SANDLAN_HOST:-balthasar}
DEST=${SANDLAN_DEST:-Claude/balthasar-insandstorm/app}
DRY=""; [[ ${1:-} == --prova ]] && DRY="--dry-run"

ssh "$HOST" "mkdir -p $DEST"
rsync -rltz --delete $DRY --itemize-changes \
  --exclude '__pycache__' --exclude '*.pyc' --exclude 'server/config.json' --exclude 'server/data/' \
  --include 'server/***' --include 'systemd/***' --include 'deploy/***' --include 'tests/***' \
  --include 'tools/' --include 'tools/rcon.py' --include 'tools/pakx.py' --include 'tools/build_gamedata.py' \
  --include 'docs/' --include 'docs/*.md' --exclude '*' \
  ./ "$HOST:$DEST/"
[[ -n $DRY ]] && exit 0
ssh "$HOST" "SANDLAN_ADMIN_PASSWORD='${SANDLAN_ADMIN_PASSWORD:-}' bash $DEST/deploy/installa.sh"
