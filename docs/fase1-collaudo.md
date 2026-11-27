# Fase 1 – collaudo del server con Wine

Build: Insurgency: Sandstorm dedicated server Win64, changelist **148558** (29/04/2021, ~v1.10),
Unreal Engine 4.25, pak v9 non cifrati (`tools/pakx.py` li elenca ed estrae).

## Avvio

```
wine Insurgency/Binaries/Win64/InsurgencyServer-Win64-Shipping.exe \
  "Town?Scenario=Scenario_Hideout_Checkpoint_Insurgents?MaxPlayers=8" \
  -Port=27102 -QueryPort=27131 -log -hostname=Nome \
  -Rcon -RconPassword=… -RconListenPort=27015
```

- Wine 10.0 (Debian) basta: il server parte senza DLL aggiuntive; EAC lato server si carica,
  il client EAC no (server dedicato).
- `wine` lancia `start.exe` ed esce subito: il PID da sorvegliare è quello di
  `InsurgencyServer-Win64-Shipping.exe` (o `wineserver -k` sul prefisso per fermare tutto).
- La mappa nell'URL è il **nome interno del livello**, non quello dello scenario. Se il nome
  non esiste il server ripiega su Farmhouse senza errori.

| Livello | Nome in gioco |
|---|---|
| Town | Hideout |
| Oilfield | Refinery |
| Sinjar | Hillside |
| Mountain | Summit |
| Canyon | Crossing |
| Compound | Outskirts |
| Buhriz | Tideway |
| Bab, Farmhouse, Ministry, PowerPlant, Precinct, Tell | uguale |

- Log in `Insurgency/Saved/Logs/Insurgency.log`, scritto con ritardo (buffer).

## RCON (protocollo Source)

Comandi: `help`, `listplayers`, `kick`, `ban`, `banid`, `permban`, `listbans`, `unban`, `say`,
`travel <url>`, `travelscenario`, `restartround [0|1]`, `maps`, `scenarios`,
`gamemodeproperty <nome> [valore]`, `listgamemodeproperties [filtro]`.

`listgamemodeproperties` elenca **tutte** le proprietà della modalità corrente con tipo e
flag: 121 sono `Config` (impostabili da `Game.ini` o dall'URL `?Nome=valore`). Elenchi completi
in `gamemodeproperties-checkpoint.txt` e `gamemodeproperties-push.txt`.

## Partite di soli bot

Con `?MinimumPlayers=0` la partita parte anche senza umani: in Push con `?bBots=1?BotQuota=N`
si hanno N bot per squadra che combattono da soli. Serve sia per i test di carico sia per
"riscaldare" una battaglia prima di entrare.

## Carico (Melchior, Xeon E5-2696 v2 – per core simile all'i7-4770TE di Balthasar)

Hideout Push, bot per entrambe le squadre, misura su 15 s con il contatore di frame del log.

| Bot totali | CPU (1 core = 100%) | RAM | Tick |
|---:|---:|---:|---:|
| 16 | 42% | 1,0 GB | 60 |
| 32 | 68% | 1,0 GB | 60 |
| 48 | 107% | 1,1 GB | 60 |
| 64 | 119% | 1,1 GB | 52 |
| 96 | 114% | 1,1 GB | 23 |

Il collo di bottiglia è il thread di gioco (un core). Con `NetServerMaxTickRate=30` 96 bot
restano a ~22 tick: il costo è l'IA, non il tick, quindi abbassarlo non serve.

## Carico su Balthasar (i7-4770TE, Wine 10.0, `nice 5`)

Stessa prova, server in `~/sandstorm-server`, prefisso Wine `~/.local/share/sandstorm-wine`,
script `~/Claude/balthasar-insandstorm/prova/prova-balthasar.sh`. Balthasar va molto meglio
di Melchior (Haswell e un core libero, contro uno Xeon Ivy Bridge occupato da altro).

| Bot totali | CPU (1 core = 100%) | RAM | Tick |
|---:|---:|---:|---:|
| 16 | 32% | 0,95 GB | 60 |
| 32 | 39% | 0,98 GB | 60 |
| 48 | 51% | 1,0 GB | 60 |
| 64 | 67% | 1,0 GB | 60 |
| 96 | 84% | 1,0 GB | 60 |
| 104 | 98% | 1,05 GB | 56 |
| 112 | 104% | 1,07 GB | 49 |
| 120 | 106% | 1,07 GB | 44 |
| 128 | 96% | 1,08 GB | 36 |
| 160 | 106% | 1,1 GB | 25 |

Conclusioni: **fino a ~90 bot a 60 tick pieni** con margine per il giocatore umano (replica di
rete, colpi, veicoli) e per gli altri servizi di Balthasar; **100-110 come tetto** (≥ 48 tick);
oltre i 120 la partita rallenta visibilmente. Il pannello userà 90 come limite consigliato e
110 come massimo, mostrando il tick misurato dal vivo.
