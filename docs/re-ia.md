# Reverse engineering: proprietà Config e cvar per l'IA dei bot

Binario: `InsurgencyServer-Win64-Shipping.exe` (CL 148558, UE 4.25, image base `0x140000000`),
analizzato solo staticamente, senza modificarlo. Script in `tools/re/` (solo stdlib):

```
python3 -I -B tools/re/run_all.py --cfg <cartella delle ini estratte dai pak>
```

Il comando produce `docs/re-config-properties.json` (tutte le proprietà Config e GlobalConfig),
`docs/re-cvars.json` (tutte le console variable con il loro testo di help) e
`docs/re-exec-functions.json` (UFUNCTION `Exec`, cioè comandi da console). Stampa anche l'esito
della validazione.

## Metodo

1. **FClassParams**: scansione di `.rdata` e `.data` per strutture da 80 byte con questa forma:
   un puntatore a `.text` (StaticClass), un puntatore opzionale a una stringa ASCII (config), tre
   puntatori dati, poi `NumDependencies`, `NumFunctions`, `NumProperties`, `NumInterfaces` e
   `ClassFlags`. Le coerenze tra puntatori e conteggi sono verificate. Risultato: 5066 classi.
2. **Nome, package e config della classe**: da `StaticClass()` (o dal suo thunk `jmp`) si leggono
   le `lea` a stringhe UTF-16 passate a `GetPrivateStaticClassBody`: `rcx` è il package
   (`/Script/Insurgency`), `rdx` è il nome. L'altra stringa è `StaticConfigName()`, cioè il file
   di config effettivo, ereditato compreso. I limiti delle funzioni vengono da `.pdata`.
3. **Superclasse**: `DependencySingletonFuncArray[0]` punta a `Z_Construct_UClass_<Super>`, che
   passa in `rdx` l'indirizzo del FClassParams della superclasse.
4. **Proprietà**: `PropertyArray[i]` punta a `F*PropertyParams`, con layout verificato
   empiricamente (flat, 4.25 shipping): `Name@0`, `RepNotify@8`, `PropertyFlags u64@16`,
   `EPropertyGenFlags u8@24`, `ObjectFlags@28`, `ArrayDim@32` e `Offset@36`, più
   `ClassFunc/StructFunc/EnumFunc@40` (`MetaClass` per le Class). I bool non hanno offset. Gli
   "inner" di Array, Set, Map ed Enum seguono il contenitore e sono esclusi.
5. **Cvar**: nei dynamic initializer si cerca `lea rdx,[Nome UTF-16]` con una
   `lea r8/r9,[Help UTF-16]` entro ±48 byte e una call subito dopo (`TAutoConsoleVariable` e
   `FAutoConsoleVariableRef`). Risultato: 2474 voci.
6. **Comandi Exec**: `FClassFunctionLinkInfo` → `Z_Construct_UFunction_*` → `FFunctionParams`,
   da cui si leggono `FunctionFlags` (bit `FUNC_Exec` 0x200) e i nomi dei parametri.

## Validazione

L'estrazione statica è stata confrontata con 11 dump runtime di `listgamemodeproperties`:
`docs/gamemodeproperties-{checkpoint,push}.txt` e `docs/catalogo/props-*.txt`, che coprono
Checkpoint, CheckpointHardcore, Push, Outpost, Frontline, Firefight, Skirmish, TDM e Domination.
Ogni dump contiene l'intera catena di ereditarietà, fino ad `Actor` e `Object`.

- 3000 proprietà runtime in totale, tutte trovate.
- Flag `Config`: 3000 concordanze, 0 discordanze. Per Checkpoint, 121 proprietà Config su 121.
- Tipi: tutti concordanti.
- La catena di superclassi ricostruita coincide, per esempio
  `INSCheckpointGameMode → INSCoopMode → INSMultiplayerMode → INSGameMode → GameMode → …`.
- Due FClassParams restano senza nome (classi engine senza proprietà Config, irrilevanti).

## Risultato principale

**Le classi IA non hanno nessuna proprietà Config.** Il conteggio vale per
`INSAISoldierController`, `INSAIPerception`, `INSAIDirector`, `INSAISquad`,
`INSAIVehicleController`, `AIHelicopterController` e per tutte le `Bot*Handler`, `BotBehavior_*`
e `BotInvestigation`: 0 proprietà Config.

Il tuning fine (mira, reazione, vista, udito, soppressione, morale, granate) sta nel
**DataAsset `UBotSkillConfig`**. Ha 74 proprietà, nessuna Config, quindi **non si può impostare
da ini**. È referenziato da `INSAISoldierController.DefaultAIConfig/AIConfig` e da
`SquadLayout.CustomBotSkillConfig`. Gli asset sono `/Game/Game/Data/Bots/DefaultBotSkillConfig`,
`HardcoreBotSkillConfig`, `SuicideBomberSkillConfig`, `Outpost_*` e `Frenzy_*`. Si modificano
solo tramite una mod o un pak (ModKit).

Il costruttore di `AINSAISoldierController` imposta in codice questi valori dei sensi:
`SightConfig.SightRadius = 5000`, `LoseSightRadius = 20000`, `HearingConfig.HearingRange = 3000`
e affiliazione = tutti. Questi valori quindi ignorano le ini.

In ini restano due gruppi di leve: quelle a livello di **modalità di gioco** (difficoltà
globale, numero di nemici, imboscate, raggi d'azione, respawn) e alcune **leve engine
dell'AIModule**.

Totale nel modulo Insurgency: **355 proprietà Config in 44 classi**. In tutto il binario sono
**1364 proprietà in 194 classi**.

## Proprietà Config utili per l'IA (Game.ini)

Le sezioni ereditano: un valore messo in `[/Script/Insurgency.INSCoopMode]` passa al CDO di
Checkpoint e Outpost, ma la sezione della classe concreta ha la precedenza. Conviene quindi usare
la classe della modalità in uso. "Runtime" indica il valore osservato sul server via RCON (default
C++ o scenario). Nelle `Default*.ini` dei pak **nessuna** di queste proprietà è impostata: lì ci
sono solo `INSGameMode.ServerHostname`, `INSSoldier.ServerUpdateFreeaimTimeout=2.0`, le ID admin
in `INSGameSession`, RecastNavMesh e NavigationSystemV1.

| Classe / sezione | Proprietà | Tipo | Runtime | Significato (ipotesi) |
|---|---|---|---|---|
| `[/Script/Insurgency.INSCoopMode]` | AIDifficulty | float | 0.5 | Difficoltà globale 0..1. Probabilmente interpola i campi `*Easy`/`*Hard` di BotSkillConfig (ZeroTime, BloatBox, cioè tempo di mira e dispersione) |
| | MinimumEnemies / MaximumEnemies | int32 | 3 / 12 | Numero di nemici, scalato coi giocatori |
| | MaxPlayersToScaleEnemyCount | int32 | 8 | Giocatori oltre i quali non si scala più |
| | SoloEnemies | int32 | 6 | Nemici con un solo giocatore |
| | FriendlyBotQuota | int32 | 4 | Bot alleati in coop |
| | bBotsUseHumanLoadouts | bool | False | I bot usano gli equipaggiamenti dei giocatori |
| | AlarmDuration | float | 15 | Durata dell'allarme (stato di allerta) |
| | bUseVehicleInsertion | bool | True | Inserimento con veicolo |
| | bLoseWhenAllPlayersDead, SoloWaves, SoloWaveIncrementOnObjectiveCapture, SoloReinforcementTime, SoloRoundTime | | 1, 1, 10, 420 | Regole coop e solo |
| `[/Script/Insurgency.INSMultiplayerMode]` | BotAmbushRatio | float | 0.25 | Quota di bot in imboscata o difesa statica |
| | BotAmbushRadius | float | 5000 | Raggio delle posizioni d'imboscata attorno all'obiettivo |
| | BotWanderRadius | float | 10000 (Push 5000) | Raggio di pattuglia |
| | BotTerritoryRadius | float | 10000 (Push 12000) | Raggio del territorio difeso |
| | BotQuota / bBots | int32 / bool | 16 / True (coop) | Numero di bot e bot attivi (PvP) |
| | bFireSupportAllowed | bool | True | Supporto di fuoco (artiglieria, elicotteri) consentito |
| `[/Script/Insurgency.INSCheckpointGameMode]` | BotAmbushRatioCheckpointMinDeaths / MaxDeaths | float | 0.2 / 0.6 | Quota d'imboscata in funzione delle perdite |
| | RespawnDPR / RespawnDelay | float | 0.1 / 20 | Respawn nemico (DPR = dead player ratio) |
| | CounterAttackRespawnDPR / CounterAttackRespawnDelay | float | 0.2 / 20 | Respawn durante il contrattacco |
| | ObjectiveTotalEnemyRespawnMultiplierMin / Max | float | 0.6 / 0.8 | Riserva di nemici per obiettivo |
| | FinalCacheBotQuotaMultiplier | float | 1.5 | Moltiplicatore di bot sull'ultimo cache |
| | bCounterAttackReinforce, bUseRandomCounterAttackTypes | bool | False / True | Contrattacchi |
| | DefendTimer, DefendTimerFinal, RetreatTimer, PostCaptureRushTimer | float | 90, 180, 10, 30 | Tempi di contrattacco |
| `[/Script/Insurgency.INSOutpostGameMode]` | MinimumBotsPerAdditionalObjective / Maximum… | int32 | 2 / 6 | Bot aggiuntivi per obiettivo |
| | MinimumBotsPerCompletedWave / Maximum… | float | 0.5 / 1.0 | Crescita per ondata |
| | BotDPRRespawnFirst / BotDPRRespawnFinal / BotDPRMinimumTimeRemaining | float | 0.3 / 0.1 / 15 | Respawn dei bot |
| | MaximumBotFireSupportPerWave / BotFireSupportCooldown / …FinalWave | int32 / float | 1 / 0 / 2 / 45 | Supporto di fuoco chiamato dai bot |
| `[/Script/Insurgency.INSPushGameMode]` | AttackerWaveDPR, DefenderWaveDPR, *WaveTimer, *WavesPerObjective | | 0.25, 20/35, 5 | Ondate |
| `[/Script/Insurgency.INSSoldier]` | ServerUpdateFreeaimTimeout | float | 2.0 (DefaultGame.ini) | Non riguarda l'IA |

Elenco completo, con tipo, flag, file e sezione: `docs/re-config-properties.json` (filtrare su
`package == "Insurgency"`). Altre classi del modulo con proprietà Config: BulletManager
(GlobalConfig), le mutator `Mutator_HeadshotOnly` (`bAffectsBots`) e `Mutator_HotPotato`
(`bBotsOnly`), TeamInfo, i voti e le impostazioni di UI.

## Leve engine (AIModule)

L'esito di queste leve va verificato in gioco, perché Sandstorm usa una percezione propria
(`UINSAIPerception`) sopra `AIPerceptionComponent`. Le proprietà ereditate vanno nella sezione e
nel file della **sottoclasse**: per esempio `AISense.DefaultExpirationAge` di AISense_Sight va in
Game.ini, sezione `[/Script/AIModule.AISense_Sight]`. Le GlobalConfig vanno sempre nella sezione
della classe che le dichiara.

| File / sezione | Proprietà | Note |
|---|---|---|
| Game.ini `[/Script/AIModule.AISenseConfig_Sight]` | PeripheralVisionAngleDegrees, AutoSuccessRangeFromLastSeenLocation | Non impostate dal costruttore, quindi probabilmente efficaci (default UE 90° e -1). SightRadius e LoseSightRadius sono invece sovrascritte dal costruttore |
| Game.ini `[/Script/AIModule.AISense_Sight]` | MaxTracesPerTick, MaxTimeSlicePerTick, MinQueriesPerTimeSliceCheck, HighImportanceQueryDistanceThreshold, MaxQueryImportance, SightLimitQueryImportance, DefaultExpirationAge | Budget dei raycast di vista: con molti bot alzarlo li rende più reattivi |
| Game.ini `[/Script/AIModule.AISense_Hearing]` | SpeedOfSoundSq, DefaultExpirationAge | |
| Game.ini `[/Script/AIModule.AIPerceptionSystem]` | PerceptionAgingRate | Invecchiamento degli stimoli |
| Game.ini `[/Script/AIModule.EnvQueryManager]` | MaxAllowedTestingTime, bTestQueriesUsingBreadth | Budget EQS. Sono EQS le query di copertura, aggiramento, LOS e indagine (`EQS_FindCoverFromTarget`, `EQS_FindFlank`, …) |
| Engine.ini `[/Script/AIModule.AISystem]` (GlobalConfig) | bForgetStaleActors, AcceptanceRadius, bAllowStrafing, bAcceptPartialPaths, DefaultSightCollisionChannel | |
| Engine.ini `[/Script/NavigationSystem.RecastNavMesh]` | già in DefaultEngine.ini | La navmesh è statica e cotta nelle mappe, quindi cambiarla non serve |

## Cvar e comandi

Nessuna cvar di gioco regola il comportamento dei bot: quelle del modulo Insurgency sono solo di
debug. Si impostano in Engine.ini, sezioni `[SystemSettings]` o `[ConsoleVariables]`.

| Cvar | Help |
|---|---|
| AIDebugSensing | Set to 1 to see AI sensing visualizations |
| AIDebugWeapons | Set to 1 to see AI weapon visualizations |
| AIDebugGrenade | Enable to show grenade debug information |
| AIDebugInvestigations | Enable to show investigation debug information |
| DebugAILocomotion / DebugAIVaulting | Locomozione e vaulting dei bot (debug) |
| DebugGrenades, DebugFireSupport, ShowBulletTraces, ShowBulletImpacts, ShowBulletPenetration | Debug di granate, supporto di fuoco e proiettili |
| HaltonSequence | Use Halton Sequence to generate random bullet spread (anche per i bot) |
| ai.crowd.* (9), ai.NavCollisionAvailable, BehaviorTree.RecordFrameSearchTimes | Cvar engine di debug |

Comandi `Exec` utili (`docs/re-exec-functions.json`):

- **Admin**, da RCON: `gamemodeproperty <nome> <valore>` (`AdminSetGamemodeProperty`) cambia a
  caldo le proprietà del game mode della tabella sopra. È il modo più rapido per provare i valori
  prima di scriverli in Game.ini.
- **Cheat**, tramite `INSCheatManager` (richiede i cheat attivi): `AIDifficulty <f>`,
  `AIModifyMorale <f>`, `AISetBotsAmount <n>`, `AINoTargetPlayer`, `AiPerceptionToggle`,
  `AIDebugHUD`, `AIDebugThreats`, `AIRespawnBots`, `AIPurge*`, `SuppressMe <s> <hold>`,
  `BlindMe`.

## Campi di BotSkillConfig (solo via mod)

- **Udito**: HearAwareDistance{Radial, Gunshot, SprintFootstep, Footsteps, Breach, Door,
  RigExplosive}, HearDistanceFootsteps{Sprinting, Running}.
- **Vista**: SightRange{Alert, Idle, WithinSmokeGrenade, WithinSmokeGrenadeEye},
  SightRangeSmokeEyeFrac.
- **Mira e reazione**: TurnSpeed{Max,Min}Angle{,Threshold}, AccuracyMultiplier,
  SuppressionAccuracyMultiplier, AttackDelay{Close, Distant, Melee}, DistanceRange, CloseRange,
  ChanceAt{Distance,CloseRange}{Standing,Crouched,Prone}, ChanceSprintMultiplier,
  ChanceMovingMultiplier, ZeroTimeMultiplier{Easy,Hard}, BloatBoxMultiplier{Easy, Hard, Distance,
  MaxDistance, MinDistance}, WeaponCategoryConfigs, DefaultCategoryConfig.
- **Granate e razzi**: FragGrenadeMinDetonateTime, bOnlyGrenadeUnreachable, bCanGrenadeWithLOS,
  GrenadeMinimumDistance, GrenadeInaccuracy{MaxDistance, Min, Max}, SquadGrenadeCooldown,
  RocketMinimumDistance, RocketSquadCooldown, RocketMinimumClusterSize.
- **Copertura e soppressione**: CoverSuppressionToCowerCombat, CoverSuppressionToCower,
  CoverSuppressionToRecover, CoverCowerMinTime.
- **Imboscata**: AmbushBonusDistance, Ambush{ReactionTime, Accuracy, TurnSpeed}Multiplier.
- **Morale**: MoraleRestoreTime, MoraleLostOn{HeadShot, Death, GruesomeDeath}, MoraleToRetreat,
  MoraleToRecover.
- **Altro**: MemoryMaxAge, DoorBreachAwareDistance, ValidBehaviors (set di classi
  `BotBehavior_*`, tra cui Ambush, FlushTarget, SuppressTarget, ThrowGrenadeAtWindows,
  ThrowBackGrenade, FleeGrenade, Retreat, RequestFireSupport), bBotIgnoresDamage,
  bBotHasInfiniteAmmo, bBotUsesVehicles.

## Avvertenze

- Il significato delle proprietà è dedotto dal nome. I valori "runtime" sono quelli osservati
  su un'istanza di prova: possono includere override di scenario o URL e non sono
  necessariamente i default C++.
- In UE4 da ini si possono impostare **solo** proprietà con CPF_Config. Le altre, comprese tutte
  quelle delle classi IA e di BotSkillConfig, vengono ignorate.
- Gli `Offset` sono quelli della build CL 148558. Le estrazioni vanno rifatte se il binario
  cambia.
- `PeripheralVisionAngleDegrees` e gli altri parametri AIModule potrebbero essere sovrascritti
  da Blueprint (sottoclassi BP del controller) o non usati dalla percezione custom. Vanno
  provati con `AIDebugSensing 1`.
- La scansione delle cvar è euristica: potrebbe perdere registrazioni con un pattern diverso.
  Nessuna cvar AI di gioco "nascosta" compare comunque nelle stringhe UTF-16.
