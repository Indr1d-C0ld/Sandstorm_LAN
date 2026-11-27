#!/bin/bash
# Prova di carico su Balthasar: avvia il server sotto Wine, misura, lo ferma.
# Server di prova lanciato a mano (RCON solo su 127.0.0.1, password di comodo: RCON_PW).
set -u
G=$HOME/sandstorm-server; export WINEPREFIX=$HOME/.local/share/sandstorm-wine WINEDEBUG=-all WINEDLLOVERRIDES="mscoree,mshtml="
T=$(dirname "$(readlink -f "$0")")
[[ -d $WINEPREFIX ]] || { wineboot -i >/dev/null 2>&1; echo "prefisso Wine creato"; }
cd $G
nice -n 5 wine Insurgency/Binaries/Win64/InsurgencyServer-Win64-Shipping.exe \
  "Town?Scenario=Scenario_Hideout_Push_Insurgents?bBots=1?BotQuota=8?MinimumPlayers=0?MaxPlayers=16" \
  -Port=27102 -QueryPort=27131 -log -hostname=Prova -NoEAC -Rcon -RconPassword=${RCON_PW:-provarcon} \
  -RconListenPort=27015 -RconListenAddress=127.0.0.1 >/dev/null 2>&1 &
for i in $(seq 1 60); do P=$(pgrep -f '^[^ ]*InsurgencyServer-Win64-Shipping[.]exe' | head -1); [[ -n $P ]] && ss -tln | grep -q 127.0.0.1:27015 && break; sleep 3; done
echo "server pid=$P"; sleep 45
$T/loadtest.sh $G/Insurgency/Saved/Logs/Insurgency.log $P $T/../rcon.py now "$@"
wineserver -k
