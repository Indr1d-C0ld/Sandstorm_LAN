#!/usr/bin/env bash
# =============================================================================
# SandLAN — installazione/aggiornamento del pannello su Balthasar (come randolph).
#
#   bash ~/Claude/balthasar-insandstorm/app/deploy/installa.sh
#
# Richiede (una volta, da root): sudo apt install -y python3-aiohttp wine
# Il server di gioco va copiato in ~/sandstorm-server (vedi README). Il pannello
# parte come servizio utente (linger attivo) e il server di gioco resta SPENTO
# finché non lo si avvia dalla pagina admin.
# =============================================================================
set -euo pipefail
APP="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
UNIT="$HOME/.config/systemd/user/sandlan-panel.service"

echo "== controlli =="
python3 -c 'import aiohttp' 2>/dev/null || { echo "!! manca python3-aiohttp: sudo apt install -y python3-aiohttp" >&2; exit 1; }
command -v wine >/dev/null || { echo "!! manca wine: sudo apt install -y wine" >&2; exit 1; }
[[ -f $HOME/sandstorm-server/Insurgency/Binaries/Win64/InsurgencyServer-Win64-Shipping.exe ]] \
  || echo "   attenzione: server di gioco non trovato in ~/sandstorm-server"
echo "   python3-aiohttp e wine presenti"

echo "== prefisso Wine =="
export WINEPREFIX="$HOME/.local/share/sandstorm-wine" WINEDEBUG=-all WINEDLLOVERRIDES="mscoree,mshtml="
[[ -d $WINEPREFIX/drive_c ]] || { wineboot -i >/dev/null 2>&1 || true; echo "   creato $WINEPREFIX"; }

echo "== configurazione =="
CONF="$APP/server/config.json"
if [[ ! -f $CONF ]]; then
  # password: da SANDLAN_ADMIN_PASSWORD, altrimenti casuale (stampata una volta)
  PW="${SANDLAN_ADMIN_PASSWORD:-}"
  GEN=0; [[ -n $PW ]] || { PW=$(python3 -c 'import secrets; print(secrets.token_urlsafe(9))'); GEN=1; }
  SANDLAN_PW="$PW" python3 - "$CONF" <<'PY'
import json, os, sys
json.dump({"server_name": "SandLAN @ Balthasar", "admin_user": "admin", "admin_password": os.environ["SANDLAN_PW"],
           "http_port": 8027, "autostart": False}, open(sys.argv[1], "w"), indent=2)
PY
  chmod 600 "$CONF"
  echo "   creato $CONF (utente admin)"
  (( GEN )) && echo "   password admin generata: $PW  (cambiala da Admin › Server)"
else
  echo "   $CONF esistente: lasciato com'è"
fi

echo "== test =="
(cd "$APP" && python3 -B -m unittest discover -s tests >/dev/null 2>&1) && echo "   test superati" || { echo "!! test falliti" >&2; exit 1; }

echo "== servizio utente =="
mkdir -p "$(dirname "$UNIT")"
sed "s|@ROOT@|$APP|g" "$APP/systemd/sandlan-panel.service" > "$UNIT"
chmod +x "$APP/server/start_panel.sh"
systemctl --user daemon-reload
systemctl --user enable sandlan-panel.service >/dev/null
systemctl --user restart sandlan-panel.service
sleep 3
systemctl --user is-active sandlan-panel.service
IP=$(hostname -I | awk '{print $1}')
code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:8027/api/info" || true)
echo "   pannello: http://$IP:8027/ (HTTP $code) — admin: http://$IP:8027/admin"
