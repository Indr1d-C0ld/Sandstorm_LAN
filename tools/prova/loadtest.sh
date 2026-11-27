#!/bin/bash
# loadtest.sh LOG PID RCONPY QUOTA... : per ogni quota travel, attesa, cpu e tick
L=$1; P=$2; RP=$3; shift 3; T=$(dirname "$0")
R="python3 -I $RP 127.0.0.1 27015 ${RCON_PW:-provarcon}"
fr(){ sleep 3; tr -d "\r" < $L | grep "LogRcon: .*<< say $1$" | tail -1 | sed -E 's/^\[([^]]*)\]\[ *([0-9]+)\].*/\1 \2/'; }
fps(){ m=$RANDOM; $R "say a$m" >/dev/null; sleep 10; $R "say b$m" >/dev/null; A=$(fr a$m); B=$(fr b$m); python3 -I -c "
import datetime as d,sys
a,fa=sys.argv[1],int(sys.argv[2]); b,fb=sys.argv[3],int(sys.argv[4])
p=lambda s:d.datetime.strptime(s,'%Y.%m.%d-%H.%M.%S:%f')
dt=(p(b)-p(a)).total_seconds(); print('tick=%.1f/s'%(((fb-fa)%1000)/dt))" $A $B; }
for q in "$@"; do
  [[ $q == now ]] || { $R "travel Town?Scenario=Scenario_Hideout_Push_Insurgents?bBots=1?BotQuota=$q?MinimumPlayers=0?MaxPlayers=$((q*2))" >/dev/null; sleep 60; }
  n=$($R listplayers | grep -o 'INVALID' | wc -l); echo "bots=$n $($T/cpu.sh $P 15) $(fps)"
done
