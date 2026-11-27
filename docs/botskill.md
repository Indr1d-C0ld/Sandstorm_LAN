# UBotSkillConfig: schema e default nativi

Binario: `InsurgencyServer-Win64-Shipping.exe` (CL 148558, UE 4.25), analisi solo statica.
Dati completi: `docs/botskill-schema.json`. Rigenerazione:

```
python3 -I -B tools/re/extract_botskill.py \
  sandstorm_server/Insurgency/Binaries/Win64/InsurgencyServer-Win64-Shipping.exe \
  tools/re/work/all.json docs/botskill-schema.json \
  <estratti>/Insurgency/Content/Game/Data/Bots/DefaultBotSkillConfig \
  <estratti>/Insurgency/Content/Game/Data/Bots/HardcoreBotSkillConfig
```

Gli asset sono facoltativi e servono solo alla validazione. Il parser degli asset cotti
(`tools/re/parse_botskill_asset.py`) si può usare anche da solo.

## Metodo

1. **Proprietà**: si parte dal `FClassParams` già trovato da `extract_config_props.py`
   (`work/all.json`, `0x14710a680`). Lo struct si trova cercando un `FStructParams` il cui
   `NameUTF8` (a +24) punta a `"FirearmAIConfig"`. Il layout dei `F*PropertyParams` è quello già
   noto (Offset a +36). Per i bool si leggono `ElementSize` (+36) e `SetBitFunc` (+48). Il
   setter (`mov byte [rcx+off], 1`) dà offset e maschera.
2. **Costruttore della classe**: `StaticClass()` (`0x1445e0a10`) passa a
   `GetPrivateStaticClassBody` la dimensione (`0x210` = 528 byte) e
   `InternalConstructor<UBotSkillConfig>` (`0x1445e0c70`, `mov rcx,[rcx]; test; jne`), che salta
   a `UBotSkillConfig::UBotSkillConfig` (`0x14426e230`).
3. **Costruttore dello struct**: `StructOpsFunc` del `FStructParams` crea un
   `TCppStructOps<FFirearmAIConfig>`. Il suo `vtable[3]` (`Construct`, `0x1445e0cc0`) contiene
   gli stessi 10 `mov dword [rdx+off], imm32` che la classe ripete inline per
   `DefaultCategoryConfig`.
4. **Decodifica**: `r2` (`pDj`, sola lettura) disassembla le funzioni in un'unica sessione.
   Un piccolo emulatore simbolico segue `this` (`rcx`→`rdi`, `lea rbx,[rdi+0x130]`), i registri
   azzerati (`xor eax,eax`, `xorps`), le costanti `movss xmm,[rip]` (nessuna in questo
   costruttore) e gli `or` sui bitfield (nessuno, i 5 bool sono `bool` nativi). Ricostruisce così
   l'immagine in byte del CDO. Per ogni proprietà i byte vengono convertiti secondo il tipo. Le
   chiamate `X::StaticClass()` seguite da `TSet::Add(this+0x130, &cls)` danno il contenuto di
   `ValidBehaviors`. I byte mai scritti restano a zero perché gli UObject sono allocati azzerati
   (`default_source = "zero-init"`).
5. **Controlli interni**: nessuna istruzione con destinazione `[this+off]` è rimasta non
   modellata. Le sole scritture fuori dalle proprietà scalari sono gli header interni di
   `TMap`/`TSet` (`0xb8..0x104`, `0x130..0x17c`). Il costruttore scrive esplicitamente tutte le 73 proprietà
   tranne `WeaponCategoryConfigs`, che resta vuota.

## Validazione con gli asset cotti

`DefaultBotSkillConfig` e `HardcoreBotSkillConfig` sono istanze della classe nativa (template
`Default__BotSkillConfig`, 1 export, proprietà con tag 4.25). UE serializza **solo le proprietà
diverse dal CDO** e, per gli struct, solo i campi diversi:

- tutti gli scalari presenti negli asset (9 in Default, 17 in Hardcore) **differiscono** dal
  default ricostruito. Nessun valore serializzato coincide con il default, cosa che sarebbe una
  contraddizione. È un controllo in una sola direzione: non conferma i default che nessun asset
  sovrascrive;
- in `DefaultCategoryConfig` entrambi gli asset omettono proprio `MaxDistance` e
  `MinAttackDegreesClose`, e scrivono gli altri 6 campi. I due valori omessi coincidono con
  quelli del costruttore (30000 e 20), i 6 scritti ne differiscono. È una conferma diretta dei
  default dello struct;
- `ValidBehaviors` è serializzato come delta del set: 0 rimossi, +`OutpostPrepare` e
  +`ClearObjective` (Default), +`ClearObjective` (Hardcore). È coerente con un CDO di 22 classi
  che non le contiene;
- `WeaponCategoryConfigs`: 0 chiavi rimosse, quindi la mappa è vuota nel CDO, come risulta dal
  costruttore. I valori della mappa sono scritti per intero (8 campi): i valori di mappa non
  hanno default per il delta.

## UBotSkillConfig (super `UDataAsset`, 528 byte)

`UDataAsset` contribuisce solo `NativeClass` (offset 40). Nella build la superclasse diretta è
`DataAsset`, non `PrimaryDataAsset`. Offset in byte. "=" significa che l'asset non sovrascrive il
default C++. Le colonne asset mostrano il valore effettivo, cioè CDO più delta.

| Off | Proprietà | Tipo | Default C++ | Default asset | Hardcore asset | Significato presunto |
|---:|---|---|---:|---:|---:|---|
| 48 | `HearAwareDistanceRadial` | Float | 3000 | = | = | cm: raggio entro cui un rumore generico rende il bot consapevole della fonte |
| 52 | `HearAwareDistanceGunshot` | Float | 5000 | = | = | cm: distanza a cui uno sparo rende il bot consapevole del tiratore |
| 56 | `HearAwareDistanceSprintFootstep` | Float | 2000 | = | = | cm: consapevolezza da passi in sprint |
| 60 | `HearAwareDistanceFootsteps` | Float | 500 | = | = | cm: consapevolezza da passi normali |
| 64 | `HearAwareDistanceBreach` | Float | 1000 | = | = | cm: consapevolezza da sfondamento (breach) |
| 68 | `HearAwareDistanceDoor` | Float | 500 | = | = | cm: consapevolezza da porte aperte |
| 72 | `HearAwareDistanceRigExplosive` | Float | 500 | = | = | cm: consapevolezza da piazzamento di esplosivo |
| 76 | `HearDistanceFootstepsSprinting` | Float | 3500 | = | = | cm: distanza massima a cui si sentono passi in sprint |
| 80 | `HearDistanceFootstepsRunning` | Float | 2000 | = | = | cm: distanza massima a cui si sentono passi in corsa |
| 84 | `SightRangeAlert` | Float | 20000 | = | = | cm: raggio visivo in allerta o combattimento |
| 88 | `SightRangeIdle` | Float | 5000 | = | = | cm: raggio visivo a riposo |
| 92 | `SightRangeWithinSmokeGrenade` | Float | 1500 | = | = | cm: vista attraverso o dentro il fumo |
| 96 | `SightRangeWithinSmokeGrenadeEye` | Float | 250 | = | = | cm: vista con l'occhio del bot dentro il fumo |
| 100 | `SightRangeSmokeEyeFrac` | Float | 0.8 | = | = | frazione 0..1: soglia di "occhio nel fumo" |
| 104 | `TurnSpeedMaxAngleThreshold` | Float | 90 | = | = | °: errore angolare oltre cui si usa TurnSpeedMaxAngle |
| 108 | `TurnSpeedMinAngleThreshold` | Float | 5 | = | = | °: errore angolare sotto cui si usa TurnSpeedMinAngle |
| 112 | `TurnSpeedMaxAngle` | Float | 20 | 60 | 30 | velocità di rotazione (°/s?) a errore angolare grande |
| 116 | `TurnSpeedMinAngle` | Float | 45 | 90 | 60 | velocità di rotazione (°/s?) a errore angolare piccolo |
| 120 | `AccuracyMultiplier` | Float | 1 | = | 1.25 | moltiplicatore globale di precisione |
| 124 | `SuppressionAccuracyMultiplier` | Float | 0.4 | 0.3 | 0.1 | effetto della soppressione sulla precisione |
| 128 | `AttackDelayClose` | Float | 0.5 | = | 0.4 | s: ritardo prima di sparare a corto raggio |
| 132 | `AttackDelayDistant` | Float | 1.2 | 1.5 | 1.3 | s: ritardo prima di sparare a lunga distanza |
| 136 | `AttackDelayMelee` | Float | 0.5 | = | = | s: ritardo prima di un attacco corpo a corpo |
| 140 | `DistanceRange` | Float | 10000 | 15000 | 15000 | cm: distanza "lontana" per le interpolazioni Chance/AttackDelay |
| 144 | `CloseRange` | Float | 1000 | 500 | 500 | cm: distanza "vicina" per le interpolazioni Chance/AttackDelay |
| 148 | `ChanceAtDistanceStanding` | Float | 10 | 5 | 5 | %: probabilità (di individuazione?) per un bersaglio in piedi a DistanceRange |
| 152 | `ChanceAtCloseRangeStanding` | Float | 100 | = | = | %: idem a CloseRange |
| 156 | `ChanceAtDistanceCrouched` | Float | 2.5 | 2 | 2 | %: bersaglio accovacciato a DistanceRange |
| 160 | `ChanceAtCloseRangeCrouched` | Float | 50 | = | = | %: bersaglio accovacciato a CloseRange |
| 164 | `ChanceAtDistanceProne` | Float | 0 | = | = | %: bersaglio prono a DistanceRange |
| 168 | `ChanceAtCloseRangeProne` | Float | 20 | = | = | %: bersaglio prono a CloseRange |
| 172 | `ChanceSprintMultiplier` | Float | 2 | = | = | moltiplicatore della Chance se il bersaglio è in sprint |
| 176 | `ChanceMovingMultiplier` | Float | 1.25 | = | = | moltiplicatore della Chance se il bersaglio si muove |
| 184 | `WeaponCategoryConfigs` | Map<Enum<EFirearmCategory>, Struct<FirearmAIConfig>> | vuota | 7 voci | 7 voci | parametri di mira per categoria d'arma (vedi sotto) |
| 264 | `DefaultCategoryConfig` | Struct `FFirearmAIConfig` | vedi struct | (30000, 1, 20, 2, 5, 2, (25, 25), (175, 100)) | (30000, 1, 20, 2, 4, 1.5, (25, 25), (175, 100)) | parametri di mira per le categorie assenti dalla mappa |
| 304 | `ValidBehaviors` | Set<Class<BotBehavior>> | 22 classi | +2 (24) | +1 (23) | comportamenti abilitati (classi BotBehavior_*) |
| 384 | `DoorBreachAwareDistance` | Float | 3000 | = | = | cm: distanza di consapevolezza di uno sfondamento di porta |
| 388 | `FragGrenadeMinDetonateTime` | Float | 1.5 | = | = | s: tempo residuo minimo della granata (rilancio o fuga?) |
| 392 | `bOnlyGrenadeUnreachable` | bool (nativo, mask 0xFF) | false | = | = | granate solo contro bersagli non raggiungibili |
| 393 | `bCanGrenadeWithLOS` | bool (nativo, mask 0xFF) | false | = | = | può lanciare granate anche con linea di vista sul bersaglio |
| 396 | `GrenadeMinimumDistance` | Float | 1000 | = | = | cm: distanza minima dal bersaglio per lanciare |
| 400 | `GrenadeInaccuracyMaxDistance` | Float | 1500 | = | = | cm: distanza a cui l'errore di lancio raggiunge il massimo |
| 404 | `SquadGrenadeCooldown` | Float | 45 | = | = | s: pausa fra due granate della stessa squadra |
| 408 | `GrenadeInaccuracyMin` | Struct `FVector2D` | (200, 200) | = | = | cm (X, Y): errore di lancio minimo |
| 416 | `GrenadeInaccuracyMax` | Struct `FVector2D` | (400, 400) | = | = | cm (X, Y): errore di lancio massimo |
| 424 | `RocketMinimumDistance` | Float | 2000 | = | = | cm: distanza minima per usare un lanciarazzi |
| 428 | `RocketSquadCooldown` | Float | 45 | = | = | s: pausa fra due razzi della squadra |
| 432 | `RocketMinimumClusterSize` | Int | 2 | = | = | nemici raggruppati necessari per un razzo |
| 436 | `ZeroTimeMultiplierEasy` | Float | 3 | = | 1.25 | moltiplicatore di ProjectileSpreadZeroTime* a difficoltà 0 |
| 440 | `ZeroTimeMultiplierHard` | Float | 0.5 | = | = | moltiplicatore di ProjectileSpreadZeroTime* a difficoltà 1 |
| 444 | `BloatBoxMultiplierEasy` | Float | 2 | = | 1.25 | moltiplicatore della BloatBox a difficoltà 0 |
| 448 | `BloatBoxMultiplierHard` | Float | 0.5 | = | = | moltiplicatore della BloatBox a difficoltà 1 |
| 452 | `BloatBoxMultiplierDistance` | Float | 2 | 2.5 | = | moltiplicatore della BloatBox a BloatBoxMultiplierMaxDistance |
| 456 | `BloatBoxMultiplierMaxDistance` | Float | 10000 | = | = | cm: distanza a cui vale BloatBoxMultiplierDistance |
| 460 | `BloatBoxMultiplierMinDistance` | Float | 2000 | = | = | cm: distanza sotto cui il moltiplicatore di distanza è 1 |
| 464 | `bBotIgnoresDamage` | bool (nativo, mask 0xFF) | false | = | = | bot invulnerabile (debug) |
| 465 | `bBotHasInfiniteAmmo` | bool (nativo, mask 0xFF) | false | = | = | munizioni infinite |
| 466 | `bBotUsesVehicles` | bool (nativo, mask 0xFF) | true | = | = | il bot può usare veicoli |
| 468 | `MemoryMaxAge` | Float | 90 | = | = | s: per quanto il bot ricorda un nemico o uno stimolo |
| 472 | `CoverSuppressionToCowerCombat` | Float | 0.75 | = | 0.1 | soppressione 0..1 che fa rannicchiare il bot in combattimento |
| 476 | `CoverSuppressionToCower` | Float | 0.5 | = | 0 | soppressione 0..1 che fa rannicchiare il bot |
| 480 | `CoverSuppressionToRecover` | Float | 0.25 | = | 0 | soppressione 0..1 sotto cui il bot si riprende |
| 484 | `CoverCowerMinTime` | Float | 2.5 | = | = | s: durata minima del rannicchiamento |
| 488 | `AmbushBonusDistance` | Float | 2000 | = | = | cm: distanza extra di ingaggio in imboscata |
| 492 | `AmbushReactionTimeMultiplier` | Float | 1.6 | = | 2.2 | moltiplicatore del tempo di reazione in imboscata |
| 496 | `AmbushAccuracyMultiplier` | Float | 1.25 | = | 1.6 | moltiplicatore della precisione in imboscata |
| 500 | `AmbushTurnSpeedMultiplier` | Float | 1.8 | = | = | moltiplicatore della velocità di rotazione in imboscata |
| 504 | `MoraleRestoreTime` | Float | 10 | = | = | s: tempo di recupero del morale |
| 508 | `MoraleLostOnHeadShot` | Float | 50 | = | = | morale perso (scala 0..100?) se un compagno muore di headshot |
| 512 | `MoraleLostOnDeath` | Float | 15 | = | = | morale perso per la morte di un compagno |
| 516 | `MoraleLostOnGruesomeDeath` | Float | 35 | = | = | morale perso per una morte cruenta (smembramento) |
| 520 | `MoraleToRetreat` | Float | 10 | = | = | soglia di morale sotto cui il bot si ritira |
| 524 | `MoraleToRecover` | Float | 90 | = | = | soglia di morale sopra cui il bot torna a combattere |

`ValidBehaviors` nel CDO (22): Ambush, AttackMelee, AttackRanged, DestroyObjective, FireRocket,
FleeGrenade, FlushTarget, FollowSquadLeader, Investigate, MoveToObjective, MoveToSeat, Pursue,
RequestFireSupport, Retreat, SuppressTarget, ThrowBackGrenade, ThrowGrenade,
ThrowGrenadeAtWindows, ThrowSmokeGrenade, UseSmartActor, Vehicle, Wander (tutte `BotBehavior_*`).
Gli asset aggiungono `ClearObjective` (entrambi) e `OutpostPrepare` (solo Default).

## FFirearmAIConfig (40 byte, align 4, costruttore `0x1445e0cc0`)

È il tipo di `DefaultCategoryConfig` e dei valori di `WeaponCategoryConfigs`. `FVector2D` (X a 0,
Y a 4, float) non ha un costruttore che inizializzi i campi: i suoi default sono sempre quelli
scritti dal contenitore.

| Off | Campo | Tipo | Default C++ | DefaultCategoryConfig (Default / Hardcore) | Significato presunto |
|---:|---|---|---:|---:|---|
| 0 | `MaxDistance` | Float | 30000 | 30000 / 30000 | cm: distanza massima di ingaggio per la categoria |
| 4 | `MinAttackDegrees` | Float | 0.2 | 1 / 1 | °: tolleranza o errore angolare minimo (a distanza) |
| 8 | `MinAttackDegreesClose` | Float | 20 | 20 / 20 | °: tolleranza angolare a corto raggio |
| 12 | `MaxAttackDegrees` | Float | 0.4 | 2 / 2 | °: tolleranza o errore angolare massimo |
| 16 | `ProjectileSpreadZeroTimeFar` | Float | 6 | 5 / 4 | s: tempo di convergenza della mira (lontano) |
| 20 | `ProjectileSpreadZeroTimeClose` | Float | 3 | 2 / 1.5 | s: tempo di convergenza della mira (vicino) |
| 24 | `BloatBoxMin` | Struct `FVector2D` | (150, 50) | (25, 25) / (25, 25) | cm (X larghezza, Y altezza): box di errore attorno al bersaglio a mira convergente |
| 32 | `BloatBoxMax` | Struct `FVector2D` | (300, 100) | (175, 100) / (175, 100) | cm (X, Y): box di errore all'inizio della mira |

### WeaponCategoryConfigs negli asset (Default / **Hardcore** se diverso)

Chiave: `EFirearmCategory` (EnumProperty su uint8): AssaultRifle=0, LightMachineGun=1,
BoltRifle=2, MarksmanRifle=3, Carbine=4, Shotgun=5, SubmachineGun=6, Pistol=7, Launcher=8,
HeavyMachineGun=9, Count=10. AssaultRifle, Carbine e Pistol non sono nella mappa e quindi,
presumibilmente, usano `DefaultCategoryConfig`.

| Categoria | MaxDistance | MinAttackDegrees | MinAttackDegreesClose | MaxAttackDegrees | ZeroTimeFar | ZeroTimeClose | BloatBoxMin | BloatBoxMax |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Launcher | 30000 | 1 | 20 | 2 | 0 | 0 | (150, 50) | (200, 100) |
| MarksmanRifle | 30000 | 0.2 | 10 | 0.4 | 6 / **8** | 3 | (25, 25) / **(50, 50)** | (125, 80) / **(150, 100)** |
| BoltRifle | 30000 | 0.2 | 10 | 0.5 | 6 | 3 | (25, 25) | (125, 80) |
| Shotgun | 15000 | 1 | 20 | 2 | 5 | 2.5 | (75, 75) | (150, 150) |
| LightMachineGun | 30000 | 2 | 20 | 3 | 6 / **8** | 2 / **3** | (50, 50) / **(75, 75)** | (150, 150) |
| HeavyMachineGun | 50000 | 2 | 20 | 3 | 7 / **8** | 2 / **3** | (50, 50) / **(75, 75)** | (200, 100) / **(200, 150)** |
| SubmachineGun | 30000 | 1 | 20 | 2 | 6 / **5** | 1.5 | (25, 25) | (100, 75) |

## Grado di confidenza

- **Default di tutti i float, dell'int e dei Vector2D della classe**: molto alta. Sono immediati
  `mov dword [rdi+off], imm32` in un costruttore lineare, senza rami né costanti da `.rdata`.
  L'unico caso particolare, `ChanceAtDistanceProne = 0`, viene da un `mov qword [rdi+0xa0], imm32`
  che scrive anche i 4 byte alti a 0.
- **Default di FFirearmAIConfig**: molto alta. Due fonti indipendenti (il `Construct` dello struct
  e il costruttore della classe) danno gli stessi valori, confermati dai campi omessi negli asset.
- **Bool**: alta. Il tipo e l'offset vengono dai setter. I valori vengono da `mov word [+0x188], 0`,
  `mov word [+0x1d0], 0` e `mov byte [+0x1d2], 1`.
- **ValidBehaviors** (22 classi) e mappa vuota: alta, coerenti con il delta negli asset.
- **Significati**: bassi o medi, dedotti dai nomi e dai valori. In particolare le unità di
  `TurnSpeed*` e il verso di `SuppressionAccuracyMultiplier` e `Chance*` (individuazione o colpo)
  vanno verificati sul codice che li legge.

## Avvertenze

- Questi sono i default **C++** (CDO). In gioco valgono gli asset (Default, Hardcore,
  `SuicideBomberSkillConfig`, `Outpost_*`, `Frenzy_*`), selezionati dal controller o da
  `SquadLayout.CustomBotSkillConfig`. Nessuna proprietà è Config: si modificano solo con un
  mod o un pak.
- Il CDO potrebbe essere ritoccato dopo la costruzione (`PostInitProperties`, `PostLoad`). Nel
  costruttore non c'è nulla del genere, ma il resto non è stato verificato.
- Gli offset valgono solo per la build CL 148558.
- Il parser degli asset gestisce solo i tipi usati qui (tag 4.25, Vector2D binario, Set/Map
  delta). Altri asset (`Outpost_*`, `Frenzy_*`) non sono stati verificati.
