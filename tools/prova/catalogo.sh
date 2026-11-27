#!/bin/bash
# Raccoglie scenari, mappe e proprietà di ogni modalità via RCON (server avviato qui sotto).
# Server di prova lanciato a mano (RCON solo su 127.0.0.1, password di comodo: RCON_PW).
set -u
G=$HOME/sandstorm-server; export WINEPREFIX=$HOME/.local/share/sandstorm-wine WINEDEBUG=-all
T=$(dirname "$(readlink -f "$0")"); OUT=$T/catalogo; mkdir -p $OUT
R="python3 -I $T/../rcon.py 127.0.0.1 27015 ${RCON_PW:-provarcon}"
cd $G
nice -n 5 wine Insurgency/Binaries/Win64/InsurgencyServer-Win64-Shipping.exe \
  "Town?Scenario=Scenario_Hideout_Push_Insurgents?bBots=1?BotQuota=4?MinimumPlayers=0?Lighting=Night" \
  -Port=27102 -QueryPort=27131 -log -hostname=Prova -NoEAC -Rcon -RconPassword=${RCON_PW:-provarcon} \
  -RconListenPort=27015 -RconListenAddress=127.0.0.1 '-LogCmds=LogGameplayEvents Log, LogSoldier off' >/dev/null 2>&1 &
for i in $(seq 1 60); do ss -tln | grep -q 127.0.0.1:27015 && break; sleep 3; done; sleep 20
$R maps scenarios > $OUT/maps-scenarios.txt
for sc in Scenario_Hideout_Push_Insurgents Scenario_Hideout_Checkpoint_Insurgents Scenario_Hideout_Outpost Scenario_Hideout_Frontline Scenario_Hideout_Firefight_East Scenario_Hideout_Skirmish Scenario_Hideout_Domination Scenario_Hideout_Team_Deathmatch; do
  $R "travelscenario $sc" >/dev/null; sleep 25
  $R listgamemodeproperties > $OUT/props-$sc.txt
  echo "$sc: $(head -3 $OUT/props-$sc.txt | tail -1)"
done
$R "travel Town?Scenario=Scenario_Hideout_Checkpoint_Insurgents?Game=CheckpointHardcore?MinimumPlayers=0" >/dev/null; sleep 25
$R listgamemodeproperties > $OUT/props-CheckpointHardcore.txt; echo "hardcore: $(head -3 $OUT/props-CheckpointHardcore.txt | tail -1)"
$R "travel Town?Scenario=Scenario_Hideout_Push_Insurgents?bBots=1?BotQuota=12?MinimumPlayers=0?Lighting=Night?Mutators=Hardcore,Guerrillas" >/dev/null; sleep 90
$R listplayers 'gamemodeproperty MatchState' > $OUT/notte.txt
wineserver -k
cp $G/Insurgency/Saved/Logs/Insurgency.log $OUT/catalogo.log
