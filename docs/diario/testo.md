**Insurgency: Sandstorm: battaglie campali dalla parte degli insorgenti**

Su Balthasar c'è un server nuovo, per la rete di casa: *Insurgency: Sandstorm*, lo sparatutto tattico di New World Interactive, nella versione del 2021. Gira sotto Wine e si accende solo quando serve, da un pannello web costruito sullo stampo di UTLAN: **SandLAN**.

**Dalla parte dei ribelli, contro un esercito.** Si gioca sempre con gli insorgenti, anche da soli, con decine di bot alleati e nemici, fino a vere battaglie campali. Balthasar regge circa 90 bot a 60 tick pieni, abbastanza per due compagnie da quaranta uomini che si contendono i campi di Farmhouse. Nel pannello ci sono nove battaglie pronte (di notte, hardcore, al fronte, in campo aperto) e se ne salvano di nuove con un clic.

**Un'IA da soldati, non da bersagli né da cecchini infallibili.** Per capire che cosa si poteva cambiare ho studiato a fondo il binario del server: la reflection di Unreal Engine, con oltre 1300 proprietà di configurazione confrontate con il server acceso, e il costruttore dell'asset che descrive ogni bot. Così il pannello regola tre livelli. La tattica: imboscate, pattuglie, territori, contrattacchi. La percezione: visione periferica e memoria. E il singolo soldato, che gli ini del gioco non raggiungono: precisione, tempi di reazione, vista, udito, mimetismo, soppressione, morale e granate, circa settanta parametri. Il pannello li scrive in un pacchetto caricato solo dal server, quindi chi gioca non deve installare nulla. Con il preset *Realistico* i nemici reagiscono in tempi umani, impiegano qualche istante a stringere la mira, sotto il fuoco si riparano e sbagliano di più, e dopo perdite pesanti la squadra ripiega invece di combattere fino all'ultimo uomo.

**Il resto del pannello.** Gli scenari delle 13 mappe, di giorno o di notte, con mutator e rotazione; tutte le regole delle nove modalità, modificabili anche a partita in corso e senza riavvii; la cronaca della battaglia dal vivo, con obiettivi e round; statistiche, console RCON e diagnostica con tick, CPU e temperatura.

Il codice del pannello e il reverse engineering sono liberi, sotto licenza GPL-3.0, sul [repository GitHub](https://github.com/Indr1d-C0ld/Sandstorm_LAN), con la descrizione completa e altre schermate. Il server si raggiunge solo dalla rete di casa, e per giocare serve una propria copia del gioco nella stessa versione.

Nelle immagini: la pagina dal vivo durante una battaglia da 80 bot; la libreria delle battaglie; i parametri del singolo soldato; la diagnostica.
