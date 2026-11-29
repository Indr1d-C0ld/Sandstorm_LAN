# Sandstorm_LAN

**SandLAN**: pannello web avanzato per servire *Insurgency: Sandstorm* in rete locale sotto Wine,
con IA dei bot regolabile a fondo, fino al singolo soldato.

![Licenza GPL-3.0](https://img.shields.io/badge/licenza-GPL--3.0-blue)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776ab)
![Server sotto Wine](https://img.shields.io/badge/server-Wine%2010-8fa35a)
![Unreal Engine 4.25](https://img.shields.io/badge/Unreal%20Engine-4.25-333)
![Versione 1.1.0](https://img.shields.io/github/v/release/Indr1d-C0ld/Sandstorm_LAN?label=versione)
![Test](https://img.shields.io/badge/test-30%20superati-5cc46a)
![Dipendenze frontend](https://img.shields.io/badge/frontend-zero%20dipendenze-d9a441)

> **In English, briefly.** SandLAN runs the Windows dedicated server of *Insurgency: Sandstorm*
> (build 148558, 2021) on Linux through Wine and wraps it in a self-hosted web panel. The game
> server stays off until you start it from the page. Players always fight on the insurgent side
> against large numbers of bots, up to about 90 at a full 60 Hz tick on an old i7. The bots are
> tuned for realistic behaviour rather than inhuman aim. Reverse engineering the server binary
> showed what can be changed: the panel edits every game-mode property via `Game.ini` or live RCON,
> balances your squad with as many bot teammates as there are enemies and lets you respawn quickly. It also patches the per-soldier AI data asset (`BotSkillConfig`: aim, reaction
> time, sight, hearing, suppression, morale, grenades) by rewriting the cooked UE 4.25 package
> into a server-only `.pak`. Clients need nothing. Stdlib-only Python plus aiohttp, no frontend
> dependencies, GPL-3.0. The UI and docs are in Italian.

![La pagina Live durante una battaglia da 80 bot](docs/immagini/live.png)

## Indice

- [Che cos'è](#che-cosè)
- [Perché](#perché)
- [Le pagine](#le-pagine)
- [Galleria](#galleria)
- [L'intelligenza artificiale](#lintelligenza-artificiale)
- [Prestazioni misurate](#prestazioni-misurate)
- [Requisiti](#requisiti)
- [Installazione](#installazione)
- [Uso](#uso)
- [Come funziona](#come-funziona)
- [Reverse engineering](#reverse-engineering)
- [Configurazione e API](#configurazione-e-api)
- [Struttura del repository](#struttura-del-repository)
- [Limiti noti](#limiti-noti)
- [Domande frequenti](#domande-frequenti)
- [Sviluppi futuri](#sviluppi-futuri)
- [Storico delle versioni](#storico-delle-versioni)
- [Crediti e licenze](#crediti-e-licenze)

## Che cos'è

Il progetto nasce per un'esigenza precisa: giocare a *Insurgency: Sandstorm* sempre dalla parte
degli **insorgenti**, anche da soli, contro e accanto a **molti bot**, in battaglie che sembrino
vere. Si vogliono nemici che si nascondono, aspettano, contrattaccano, si riparano sotto il fuoco
e ripiegano dopo perdite pesanti, ma che non abbiano una mira sovrumana.

SandLAN è un pannello web (Python, aiohttp; HTML/CSS/JS senza dipendenze) che:

- **avvia il server dedicato a richiesta**: il server Windows gira sotto Wine, il pannello è un
  servizio sempre acceso che consuma pochissimo e il gioco si accende dalla pagina;
- **configura tutto**: scenario, giorno o notte, Hardcore, mutator, rotazione, forze in campo e
  ognuna delle 92–137 proprietà delle 9 modalità;
- **bilancia la tua squadra**: in cooperativa i compagni bot sono tanti quanti i nemici, e dopo la
  morte si rientra in pochi secondi invece di aspettare la fine dell'obiettivo;
- **applica le modifiche** con un riavvio rapido quando cambiano le regole, al volo quando cambia solo lo
  scenario, oppure dal vivo via RCON per la partita in corso;
- **regola l'IA su tre livelli**: tattica, percezione e singolo soldato. Il singolo soldato si
  modifica con un pak generato al volo e caricato solo dal server;
- **segue la battaglia dal vivo**: obiettivi, round, cronaca, giocatori, bot, tick reale, CPU,
  RAM e temperatura;
- **tiene lo storico e le statistiche** delle partite.

In breve, cosa sa fare:

| | |
|---|---|
| **Sempre insorgenti** | scenari dal lato degli insorgenti e niente scambio di squadra tra i round |
| **Battaglie campali** | fino a ~90 bot a 60 tick su un i7 del 2013, con stima del carico prima di partire |
| **IA realistica** | tattica, percezione e singolo soldato (mira, reazione, soppressione, morale…) |
| **Tutto disponibile** | tutte le classi da subito, anche senza esperienza; punti equipaggiamento regolabili |
| **Squadra bilanciata** | da solo contro 30 nemici hai 29 compagni; si rientra dopo 8 secondi, con 100 rinforzi |
| **Regole al volo** | scenario cambiato subito, regole con un riavvio di 30 s, proprietà dal vivo via RCON |
| **Dal vivo** | obiettivi, round, caduti per fazione, cronaca, tick reale, CPU e temperatura |
| **Statistiche** | storico con cronaca di ogni partita, esiti, armi più letali, perdite |
| **Ovunque in casa** | pagine leggibili anche dal telefono, nessuna dipendenza esterna |

Ha la stessa impostazione di [UT2004_LAN](https://github.com/Indr1d-C0ld/UT2004_LAN) (pannello
UTLAN) e gira su **Balthasar**, un server di casa con Debian 13 e un i7-4770TE.

## Perché

*Insurgency: Sandstorm* dà il meglio in cooperativa, ma i bot del gioco tendono a due estremi:
bersagli immobili o tiratori che colpiscono al primo fotogramma. In più i server ufficiali non si
regolano oltre qualche manopola. Qui l'obiettivo è opposto: **una battaglia credibile**, con tanti
uomini in campo e un avversario che si comporta da soldato. Deve sapersi nascondere, tendere
imboscate, contrattaccare, ripararsi sotto il fuoco e ripiegare quando la squadra è a pezzi.

Per arrivarci non bastavano gli ini: bisognava capire **dove il gioco tiene davvero quei valori**.
Ne è nato uno studio del binario del server (reflection di Unreal Engine 4.25 e costruttori
nativi) e una piccola libreria per riscrivere i suoi pacchetti cotti. Il tutto sta in un pannello
che si usa come UTLAN: si accende, si sceglie la battaglia, si gioca.

## Le pagine

| Pagina | Per chi | Cosa c'è |
|---|---|---|
| **Live** `/` | tutti, in LAN | scenario, stato della partita, round, obiettivi colorati per fazione, caduti insorgenti/sicurezza, giocatori, bot, cronaca della battaglia, tick/CPU/bot nel tempo, comando `open IP:porta` da copiare |
| **Battaglie** `/battaglie` | tutti, avvio solo admin | 9 battaglie pronte e quelle salvate dall'admin, catalogo delle 13 mappe |
| **Statistiche** `/statistiche` | tutti | vittorie per scenario, modalità, giorno/notte, caduti per fazione, armi più letali, minuti al giorno, storico con cronaca e impostazioni di ogni partita |
| **Guida** `/guida` | tutti | come entrare, modalità, limiti, come funziona l'IA |
| **Admin** `/admin` | utente `admin` | le 7 schede qui sotto |

Le schede dell'admin:

- **Partita**: 119 scenari con filtri, illuminazione, Checkpoint Hardcore, giocatori, password,
  28 mutator e rotazione. In *Forze in campo* si scelgono nemici, bot per squadra, difficoltà e
  fuoco amico, con il **bilanciamento** della tua squadra (compagni = nemici − giocatori), i
  **rientri in battaglia** (attesa, rinforzi, ondate) e la stima dei bot rispetto al limite della
  macchina. Nella sezione **Equipaggiamento** si sbloccano tutte le classi e si regolano i punti
  equipaggiamento. Per le versus c'è anche l'opzione per far iniziare la battaglia senza giocatori.
  Da qui si salva una battaglia nella libreria.
- **Intelligenza artificiale**: preset, comportamento tattico, percezione e decisioni, il singolo
  soldato (circa 70 parametri in 9 gruppi, più due moltiplicatori globali di mira).
- **Regole avanzate**: tutte le proprietà delle modalità per ambito (tutte, cooperative, versus o
  una singola modalità), con valore predefinito, filtro ed evidenza di quelle modificate.
- **Dal vivo**: messaggi, scenario successivo, riavvio del round, espulsioni e ban, proprietà
  della modalità lette e scritte via RCON, console RCON.
- **Server**: nome, priorità `nice`, tick, filtri del log, limiti dei bot, password dell'admin.
- **Diagnostica**: tick, bot, CPU del server e della macchina, temperatura, riga di comando
  (con la password RCON mascherata) e anteprima di `Game.ini`, `Engine.ini` e ciclo degli scenari.
- **Log**: `Insurgency.log` dal vivo con filtro, nasconde i messaggi ripetitivi, scaricabile.

## Galleria

Schermate vere di Balthasar durante una battaglia campale a Farmhouse (Push, 40 contro 40, preset
*Realistico*).

| | |
|:---:|:---:|
| ![Libreria delle battaglie](docs/immagini/battaglie.png) | ![Scheda Partita](docs/immagini/partita.png) |
| **Battaglie**: situazioni pronte e salvate, sempre da insorgenti | **Partita**: scenario, luce, forze in campo, mutator, rotazione |
| ![Preset dell'IA](docs/immagini/ia-preset.png) | ![Il singolo soldato](docs/immagini/soldato.png) |
| **IA**: preset e comportamento tattico | **Il singolo soldato**: circa 70 parametri, con i valori del gioco accanto |
| ![Regole avanzate](docs/immagini/regole.png) | ![Dal vivo](docs/immagini/dalvivo.png) |
| **Regole avanzate**: ogni proprietà di ogni modalità | **Dal vivo**: comandi, giocatori, proprietà lette e scritte via RCON |
| ![Statistiche](docs/immagini/statistiche.png) | ![Diagnostica](docs/immagini/diagnostica.png) |
| **Statistiche**: esiti, perdite, armi più letali, storico | **Diagnostica**: tick, bot, CPU, temperatura nel tempo |
| ![Log](docs/immagini/log.png) | <img src="docs/immagini/mobile-live.png" alt="Live dal telefono" width="300"> |
| **Log**: le uccisioni con squadra e arma, senza il rumore | **Dal telefono**: la pagina Live su uno schermo da 390 px |

## L'intelligenza artificiale

Lo studio del binario ([Reverse engineering](#reverse-engineering)) ha mostrato dove stanno le
leve e come raggiungerle. Le classi IA del gioco (`INSAISoldierController`, `INSAIDirector`,
`INSAISquad`…) **non hanno nessuna proprietà configurabile da ini**.

| Livello | Che cosa | Come si cambia | Quando vale |
|---|---|---|---|
| **Tattica** | difficoltà globale, quota e raggio delle imboscate, pattuglie, territori difesi, rinforzi e contrattacchi, supporto di fuoco, equipaggiamenti | proprietà delle modalità: `Game.ini`, URL del `travel`, RCON `gamemodeproperty` | subito, al cambio scenario |
| **Percezione** | visione periferica, memoria visiva e uditiva, budget dei raycast di vista e delle query EQS (copertura, aggiramento, linea di tiro) | sezioni `AIModule` di `Game.ini` | dal riavvio |
| **Singolo soldato** | precisione, precisione sotto soppressione, tempi di reazione, rotazione, tempo per stringere la mira, area d'errore, vista, mimetismo per postura e movimento, udito, copertura, morale, imboscata, granate e razzi, memoria | asset `BotSkillConfig` riscritto in `SandLAN-BotSkill_P.pak`, caricato solo dal server | dal riavvio |

![Il singolo soldato](docs/immagini/soldato.png)

### I preset

- **Originale**: i valori del gioco, nessun pak.
- **Reclute**: reagiscono tardi, mirano lentamente, sotto il fuoco si bloccano, ripiegano presto.
- **Realistico**: soldati addestrati ma umani.
  - reazione di 0,45 s da vicino e 1,4 s a distanza;
  - la mira si stringe con il tempo (+15% sul tempo di convergenza di ogni arma);
  - sotto soppressione resta il 20% della precisione e il bot si ripara davvero;
  - ogni compagno ucciso costa morale, e sotto 25 la squadra ripiega;
  - chi si muove o corre viene notato di più;
  - gli spari si sentono fino a 90 m e un contatto si ricorda per 75 s;
  - più imboscate, più contrattacchi, equipaggiamenti da soldato;
  - visione periferica di 75°, così ci si può fare sorprendere sui fianchi.
- **Veterani**: individuano prima, reagiscono più in fretta, tengono la posizione più a lungo.

Ogni valore resta modificabile a mano, e il preset diventa *personalizzato*. Il preset non tocca
l'asset di **Checkpoint Hardcore**, che conserva la taratura ufficiale, già più severa, a meno di
chiederlo esplicitamente.

### La prova che il pak agisce

Stessa battaglia (Push a Farmhouse, 80 bot, 150 s di combattimento, punteggio totale dei bot):

| `AccuracyMultiplier` | Punti dei bot |
|---:|---:|
| 0,02 | 490 |
| 1,0 (originale) | 760 |
| 50 | 965 |

## Prestazioni misurate

L'IA gira sul thread di gioco, quindi su un solo core. Misure su Balthasar (i7-4770TE, 2,3/3,3 GHz,
Wine 10.0, `nice 5`); il tick è ricavato dai contatori di frame del log.

| Bot totali | CPU (1 core = 100%) | RAM | Tick |
|---:|---:|---:|---:|
| 32 | 39% | 1,0 GB | 60 |
| 64 | 67% | 1,0 GB | 60 |
| 96 | 84% | 1,0 GB | 60 |
| 104 | 98% | 1,05 GB | 56 |
| 112 | 104% | 1,07 GB | 49 |
| 128 | 96% | 1,08 GB | 36 |
| 160 | 106% | 1,1 GB | 25 |

Il pannello consiglia fino a 90 bot e rifiuta stime oltre 120; entrambi i limiti si cambiano.
Abbassare il tick massimo non aiuta: il costo è dell'IA, non della rete. Dettagli in
[`docs/fase1-collaudo.md`](docs/fase1-collaudo.md).

## Requisiti

- Linux (provato su **Debian 13**), `wine` 10 e `python3` con `python3-aiohttp`:

  ```bash
  sudo apt install -y wine python3-aiohttp
  ```

- Il **server dedicato Windows** di *Insurgency: Sandstorm* nella **stessa versione del client**
  con cui si gioca. Il progetto è sviluppato e verificato sulla build **148558** (aprile 2021): il
  catalogo delle proprietà, il reverse engineering e i formati dei pak valgono per quella. Il
  repository **non contiene file del gioco**.
- Per giocare, una propria copia del gioco nella stessa versione.

## Installazione

```bash
git clone https://github.com/Indr1d-C0ld/Sandstorm_LAN.git
cd Sandstorm_LAN
```

Copiare il server dedicato in `~/sandstorm-server`, cioè la cartella che contiene `Engine/` e
`Insurgency/`. Poi installare il pannello come servizio utente:

```bash
SANDLAN_ADMIN_PASSWORD='una-password' bash deploy/installa.sh
```

Lo script:
1. controlla Wine e aiohttp;
2. crea il prefisso Wine dedicato `~/.local/share/sandstorm-wine`;
3. crea `server/config.json`, con la password data o una casuale stampata a video;
4. lancia i test;
5. installa e avvia il servizio utente `sandlan-panel`.

Perché il pannello parta anche senza login serve `loginctl enable-linger $USER`.

Per sviluppare su un'altra macchina e pubblicare su quella del server:
`bash deploy/pubblica.sh`, con `SANDLAN_HOST` e `SANDLAN_DEST` per host e cartella di destinazione.
Lo script non copia mai `config.json` né `data/`.

```bash
systemctl --user status sandlan-panel       # stato del pannello
journalctl --user -u sandlan-panel -f       # log del pannello
python3 -m unittest discover -s tests       # test (30)
```

## Uso

1. Apri `http://IP-del-server:8027/admin` ed entra come `admin`.
2. Scegli una battaglia (*Battaglie › Gioca ora*) oppure componi la partita e premi *Avvia server*.
   È pronto in circa 30 secondi.
3. Nel gioco apri la console (`~`) e scrivi `open IP-del-server:27102`. Il comando esatto è
   nella pagina Live.

Il server non compare nell'elenco dei server del gioco: si entra con `open`.

## Come funziona

```
browser ──HTTP/WebSocket──► pannello (aiohttp, porta 8027, servizio systemd utente)
                              │  config.json ─► Game.ini · Engine.ini · MapCycleSandLAN.txt
                              │  BotSkillConfig ─► SandLAN-BotSkill_P.pak (Content/Paks)
                              ├─ nice + wine InsurgencyServer-Win64-Shipping.exe URL -Rcon …
                              ├─ RCON Source (127.0.0.1:27015): listplayers, gamemodeproperty, travel…
                              ├─ lettura continua di Insurgency.log: stati, obiettivi, round, tick
                              └─ /proc: CPU e RAM del server; carico e temperatura della macchina
```

- **Wine**: `wine prog.exe` a volte resta il processo del server, a volte passa la mano a
  `start.exe`. Il supervisore cerca il PID vero in `/proc` (eseguibile più `-Port=`) e sorveglia
  quello. L'arresto manda SIGINT e, se il server non esce, `wineserver -k` sul prefisso dedicato.
  Se il pannello si riavvia con il gioco acceso, lo riprende; se viene fermato dal servizio, al
  ritorno lo riaccende.
- **RCON** risponde ad alcuni comandi nel frame successivo e spezza le risposte da circa 4 KB.
  Il client attende il pacchetto con il proprio id e legge finché arrivano pacchetti pieni.
- **Il tick reale** si ricava dai contatori di frame che il log scrive accanto a ogni comando RCON.
- **Il log** si filtra con `-LogCmds` e, perché il gioco reimposta le categorie, anche con la
  sezione `[Core.Log]` dell'`Engine.ini` generato. `LogSoldier=off` toglie decine di migliaia di
  avvisi l'ora; `LogGameplayEvents=Log` fa scrivere round e uccisioni
  (`A[netid, team 1] + B[…] killed C[netid, team 0] with BP_Firearm_AKM_C_…`). Da queste righe il
  pannello ricava caduti per fazione, armi e le uccisioni dei giocatori umani, riconosciuti dal
  NetID. La password RCON non compare mai nelle pagine.
- **Le proprietà delle modalità** vengono scritte nella sezione di ogni modalità concreta, per
  ambito: tutte, cooperative, versus o una singola modalità, nel `Game.ini` letto all'avvio.
  L'URL del `travel` ne applica solo poche (`bBots`, `MinimumEnemies`, `MinimumPlayers`…), e
  `FriendlyBotQuota` impostato via RCON torna al valore iniziale a ogni round. Per questo, quando
  cambiano le regole, "Salva e applica" riavvia il server (circa 30 s), e lo stesso avviene a fine
  partita se le regole sono cambiate. Il solo cambio di scenario resta immediato.
- **Squadra e rientri in cooperativa** (verificato su Balthasar): i compagni bot compaiono solo con
  `bBots=True`, che in Checkpoint il gioco tiene spento. Con `bBots` attivo il gioco usa la logica
  "Solo": nemici = `SoloEnemies`, compagni = `FriendlyBotQuota`, rientri secondo `SoloWaves` e
  `SoloReinforcementTime`. Il pannello accende `bBots`, calcola `FriendlyBotQuota = SoloEnemies − 1`
  e spegne `bLoseWhenAllPlayersDead`, così la partita continua finché combattono i compagni.
  "Comincia senza giocatori" vale solo nelle versus: in cooperativa farebbe partire il round con la
  squadra vuota, persa in partenza.
- **Sempre insorgenti**: nelle modalità versus il pannello imposta `SwitchTeamsEveryRound=0`.
  L'esito dei round si legge da `LastWinningTeam`.
- **Il pak del soldato**: il pannello legge `DefaultBotSkillConfig` (e, se richiesto,
  `HardcoreBotSkillConfig`) dai pak del gioco. Applica i valori, aggiungendo le proprietà che
  l'asset non salva perché uguali al default C++, ricalcola name map, hash dei nomi e offset del
  pacchetto e scrive un pak v9 non compresso con priorità `_P`. I client non ne hanno bisogno:
  l'IA gira solo sul server.

## Reverse engineering

Tutto con strumenti stdlib e verifiche sul server acceso, senza modificare il binario.

- **Proprietà di configurazione**: `tools/re/extract_config_props.py` legge le strutture di
  reflection compilate di UE 4.25 (`FClassParams`, `FPropertyParams`). Trova 5066 classi e 1364
  proprietà `Config`, di cui 355 nel modulo Insurgency. La verifica sui dump runtime di
  `listgamemodeproperties` (11 modalità) dà 3000 corrispondenze su 3000.
  Vedi [`docs/re-ia.md`](docs/re-ia.md) e `docs/re-config-properties.json`.
- **Console variables e comandi Exec**: `docs/re-cvars.json` e `docs/re-exec-functions.json`.
- **BotSkillConfig**: `tools/re/extract_botskill.py` trova il costruttore nativo di
  `UBotSkillConfig` e ne ricostruisce i default di tutte le 73 proprietà e di `FFirearmAIConfig`,
  in accordo con gli asset cotti. Vedi [`docs/botskill.md`](docs/botskill.md) e
  `docs/botskill-schema.json`.
- **Pacchetti e pak**: `server/panel/ue4pkg.py` legge e riscrive i `.uasset`/`.uexp` cotti di
  UE 4.25 (proprietà tagged, struct e mappe annidate, hash `Strihash_DEPRECATED` e `StrCrc32`
  dei nomi) e gli archivi pak v9. La rilettura e riscrittura degli asset originali è identica
  byte per byte. Da riga di comando: `tools/uasset.py dump|check FILE.uasset`.
- **Catalogo di gioco**: `docs/catalogo/` contiene le uscite RCON (`maps`, `scenarios`,
  `listgamemodeproperties` per modalità); `tools/build_gamedata.py` ne genera
  `server/panel/data/gamedata.json`.

Per rifare l'estrazione (circa 20 s):
`python3 -I -B tools/re/run_all.py --cfg <cartella con gli ini estratti dai pak>`.
Gli ini si estraggono con `tools/pakx.py`.

## Configurazione e API

`server/config.json` (creato da `installa.sh`, permessi 600). Le chiavi principali:

| Chiave | Significato |
|---|---|
| `server_name`, `http_port`, `public_host` | nome, porta del pannello (8027), IP mostrato ai giocatori |
| `admin_user`, `admin_password` | accesso admin; password vuota = accesso disattivato |
| `game.root`, `game.wineprefix`, `game.nice` | cartella del server, prefisso Wine, priorità |
| `game.port`, `game.query_port`, `game.rcon_port` | 27102 UDP, 27131 UDP, 27015 TCP (solo 127.0.0.1) |
| `game.log_filters`, `game.tick_rate` | `-LogCmds` (predefinito `LogSoldier off`), tick massimo |
| `session.*` | scenario, luce, hardcore, mutator, rotazione, `overrides` per ambito, `ai`, `botskill` |
| `limits.bots_recommended`, `limits.bots_max` | 90 e 120 |
| `autostart` | `false`: il server di gioco parte solo a richiesta |

**API pubbliche** (JSON): `GET /api/info`, `/api/state`, `/api/meta`, `/api/history`,
`/api/history/<id>`, `/api/stats`, `/api/library`; WebSocket `/ws` con i messaggi `snapshot`,
`status`, `live`, `event`, `metric`, `settings`, `history_changed` e, solo admin, `log` e `sys`.

**API admin** (cookie da `POST /api/login {user, password}`; le richieste che modificano devono
avere la stessa origine):
- **impostazioni**: `GET|POST /api/admin/settings {session, apply: none|travel|restart}`,
  `POST /api/admin/preset`, `/server-settings`, `/password`, `GET /api/admin/preview`;
- **server**: `POST /api/admin/start`, `/stop`, `/restart`, `/travel`, `/next`,
  `/cmd {cmd: say|kick|ban|permban|unban|listbans|restartround|raw, arg}`;
- **dal vivo**: `GET /api/admin/liveprops`, `POST /api/admin/liveprop`;
- **log e storico**: `GET /api/admin/log`, `/logfile`, `DELETE /api/admin/history/<id>`;
- **battaglie**: `POST /api/admin/library/apply {id, action: load|play}`, `/library/save`,
  `DELETE /api/admin/library/<id>`.

## Struttura del repository

| Percorso | Contenuto |
|---|---|
| `server/panel/` | pannello: `core.py` (controller), `supervisor.py` (Wine), `rcon.py`, `logtail.py`, `sysmon.py`, `history.py`, `gamedata.py`, `ai.py`, `botskill.py`, `ue4pkg.py`, `library.py`, `app.py` |
| `server/panel/data/` | `gamedata.json` (mappe, scenari, modalità, proprietà, mutator), `botskill-schema.json` |
| `server/static/` | pagine, CSS e JS senza dipendenze |
| `deploy/`, `systemd/` | installazione, pubblicazione remota, unità `sandlan-panel` |
| `tools/` | `rcon.py`, `pakx.py`, `uasset.py`, `build_gamedata.py`, `re/` (reverse engineering), `prova/` (catalogo RCON e prove di carico) |
| `docs/` | collaudo, reverse engineering, catalogo RCON, schema di BotSkillConfig, immagini |
| `tests/` | test automatici (`python3 -m unittest discover -s tests`) |

## Limiti noti

- **Build fissa**: offset, catalogo e formati sono quelli della 148558. Con un'altra versione
  servono un nuovo catalogo (`tools/prova/catalogo.sh`, poi `tools/build_gamedata.py`) e una nuova estrazione.
- **Niente elenco dei server**: sotto Wine, senza Steam, la query A2S sulla porta 27131 non
  risponde, quindi si entra con `open IP:porta`.
- **Uccisioni e round** si leggono dal log di gioco, che il server scrive a blocchi: arrivano
  con qualche secondo di ritardo, mentre il tempo degli eventi è quello scritto nel log.
- **Pak del soldato**: vale per l'asset generale e, a scelta, per Hardcore. Gli asset speciali
  (Outpost, Frenzy, attentatori) restano originali.
- **I significati di alcuni parametri** del soldato (unità di `TurnSpeed*`, semantica esatta
  delle `Chance*`) sono dedotti da nomi e valori; il pannello mostra sempre accanto i valori del
  gioco.

## Domande frequenti

**Serve Steam sul server?** No. Il server gira sotto Wine senza client Steam; per questo non
compare nell'elenco dei server e si entra con `open IP:27102` dalla console.

**Funziona con la versione attuale del gioco?** Il client deve avere la **stessa versione** del
server. Il progetto è tarato sulla build 148558: con un'altra versione servono un nuovo catalogo e
una nuova estrazione (vedi [Limiti noti](#limiti-noti)). Per le versioni recenti esiste anche un
server Linux nativo, ma questo pannello è costruito attorno a Wine.

**I giocatori devono installare il pak del soldato?** No. L'IA gira solo sul server, e il pak lo
monta solo lui.

**Posso giocare con amici, non solo contro i bot?** Sì: è un normale server LAN. Le modalità
cooperative mettono gli umani contro l'IA, quelle versus riempiono le squadre di bot.

**Perché da solo non avevo compagni bot, e dopo la morte aspettavo la fine dell'obiettivo?** In
Checkpoint il gioco tiene spento `bBots`: senza, non schiera compagni e i rinforzi "Solo" non
valgono (`SoloWaves` è 1), quindi alla prima morte si resta a guardare o si perde. Il pannello
accende `bBots`, bilancia la squadra e dà 100 rinforzi con rientro dopo 8 secondi; tutto si regola
in *Partita › Forze in campo › Rientri in battaglia*.

**Senza partite classificate non salgo mai di livello: le classi restano bloccate?** No. Il gioco
limita alcune classi in base al livello del giocatore (`bRestrictClassByPlayerLevel`), e il pannello
spegne questo vincolo in tutte le modalità. Armi e accessori non dipendono dal livello: li limitano
solo i punti equipaggiamento (`InitialSupply`/`MaximumSupply`), che si alzano in *Forze in campo ›
Equipaggiamento*; il mutator *AllYouCanEat* li rende illimitati. Gli elementi estetici dipendono dal
profilo sui server del gioco e dal server dedicato non si sbloccano.

**Quanti bot posso mettere?** Dipende dalla CPU, perché l'IA usa un core. La Diagnostica mostra il
tick reale: sopra 50 è fluido, sotto 30 si sente.

**Il pannello è esposto su Internet?** È pensato per la rete di casa: RCON ascolta solo su
127.0.0.1, l'accesso admin ha cookie `HttpOnly`/`SameSite=Strict`, controllo dell'origine e attesa
dopo i tentativi sbagliati. Esporlo fuori casa richiede almeno un proxy HTTPS.

## Sviluppi futuri

- **Regista della battaglia**: regolare ondate, rinforzi e morale durante la partita in base a
  come sta andando, via RCON.
- **Profili di squadra**: tiratori scelti, mitraglieri e reclute con BotSkillConfig diversi,
  tramite i `CustomBotSkillConfig` delle squadre.
- **Scenari personalizzati** sulle 13 mappe, con mappe del 2021 compatibili se se ne trovano.
- **Esportazione** dello storico in CSV e confronto tra preset.

## Storico delle versioni

- **1.3.0**: tutte le classi disponibili da subito (vincolo di livello spento, dato che senza
  partite classificate non si fa esperienza) e sezione *Equipaggiamento* in *Forze in campo* con i
  punti equipaggiamento iniziali e massimi della modalità.
- **1.2.0**:
  - squadra bilanciata in cooperativa: `bBots` acceso dal pannello (senza, il gioco non schiera
    compagni), compagni = nemici − 1, rinforzi "Solo" (100) e rientro dopo 8 s, partita non persa
    alla morte del giocatore; sezione *Rientri in battaglia* anche per le ondate del Push;
  - "comincia senza giocatori" solo per le versus (in cooperativa svuotava la squadra);
  - regole cambiate = riavvio rapido (l'URL del `travel` ne applica solo poche);
  - storico senza doppioni dopo i riavvii del pannello e solo con partite giocate da umani.
- **1.1.0**:
  - caduti per fazione e armi più letali letti dal log (`LogGameplayEvents`), anche tra soli bot;
  - round registrati una volta sola, da qualunque fonte arrivi l'esito;
  - filtro del log anche in `[Core.Log]` (prima `-LogCmds` veniva ignorato: decine di migliaia di
    righe l'ora in meno sul disco);
  - password RCON mascherata in anteprima e log;
  - grafico a barre dei minuti al giorno, pagine più comode su telefono, README con galleria.
- **1.0.0**: prima versione: pannello, IA su tre livelli, pak del soldato, reverse engineering,
  libreria delle battaglie, statistiche.

## Crediti e licenze

*Insurgency: Sandstorm* è un marchio di New World Interactive / Focus Entertainment. Questo
progetto non è affiliato né approvato da loro e **non distribuisce file del gioco**. Il reverse
engineering è servito a capire come configurare il proprio server, per interoperabilità.
Per giocare serve una propria copia del gioco.

Codice: **GPL-3.0** ([LICENSE](LICENSE)). Pannello derivato da UTLAN e DukeLAN.
