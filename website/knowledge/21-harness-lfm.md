# L'harness attorno a LFM2.5-2.6B: cosa è acceso, cosa è spento e perché

Aggiornato al 27 settembre 2026. Questo documento descrive come Vergilius guida il modello
predefinito, LFM2.5-2.6B di Liquid AI, adottato il 19 settembre 2026 al posto di Ling-3.0-tiny.
Raccoglie in un solo posto ciò che prima stava sparso tra i commenti di `vergilius-lfm.env`, le
note in cima a [02](02-modello-e-hardware.md) e [10](10-decisioni-e-alternative-scartate.md) e i
file di misura nel laboratorio.

Per «harness» si intende tutto ciò che Odysseus fa attorno al modello: quali strumenti gli manda,
come ricostruisce la storia, quanto lo lascia ragionare, quali controlli applica alla risposta.

---

## 1. Il principio

Con Ling l'harness era pieno di vincoli: congelamento degli strumenti, regole con MUST e NEVER,
chiamata obbligatoria sulle domande di attualità, rilevatore di numeri inventati con rilancio
automatico. Servivano perché Ling seguiva le istruzioni a metà e inventava dati.

LFM si comporta al contrario: sceglie bene gli strumenti e obbedisce alla lettera. Le stesse regole,
lette da un modello obbediente, diventano gabbie. Il caso misurato più chiaro: la regola
«numbers from tools, never invented» più il rilancio automatico facevano rifiutare a LFM calcoli
banali, come convertire un prezzo con il cambio scritto dall'utente nella domanda.

La regola che ne è uscita, e che vale per ogni modello futuro: **tenere ciò che non peggiora la
risposta (infrastruttura, cache, velocità) e togliere i vincoli che il modello non richiede.** Un
vincolo si riaccende solo se una misura mostra un difetto preciso che quel vincolo copre.

---

## 2. Modello e server

| cosa | valore |
|---|---|
| modello | `LFM2.5-2.6B-Q8_0.gguf` (2,87 GB), denso ibrido: 22 blocchi convoluzionali + 8 di attenzione |
| bozza speculativa | `LFM2.5-2.6B-DSpark-Q8_0.gguf` (0,36 GB), drafter ufficiale Liquid |
| profilo llama-swap | `lfm`, alias `lfm-vista` (stesso processo; il suffisso serve a Odysseus per avviare gli occhi Holo su CPU) |
| binario | `llama-pre5-b02` (b10549 compilato per sm_61, grafi CUDA accesi) |
| contesto | 49152 token, KV q8_0, flash attention on, `--slot-save-path`, `--metrics` |
| campionamento | valori Liquid: temp 0,1, top-k 50, repeat-penalty 1,1 |
| speculativa | `--spec-type draft-dspark --spec-draft-n-max 3 --spec-draft-n-min 0` |
| VRAM | circa 4,8 GB a contesto pieno |

**Velocità misurata sulla GTX 1080** (llama-bench, 19 set):

| | LFM2.5-2.6B Q8_0 | Ling-3.0-tiny Q6_K (per confronto) |
|---|---|---|
| prefill a vuoto | 1940 tok/s | circa 850 |
| prefill a 8k di profondità | 1423 tok/s | circa 700 |
| generazione | 64 tok/s | 58 |

**DSpark**, banco greedy su tre tipi di testo (`lfm-speculativa.json`):

| lunghezza bozza | prosa | copia di un elenco | JSON |
|---|---|---|---|
| nessuna (base) | 62,5 tok/s | 57,7 | 58,1 |
| **3 (adottata)** | **78,2 (1,25×)** | **98,0 (1,70×)** | **99,5 (1,71×)** |
| 5 | 67,8 | 95,1 | 84,3 |
| 10 (consiglio Liquid) | 48,2 (0,77×) | 110,3 | 76,0 |

Tre cose da sapere:
- con bozza 10 la prosa rallenta del 23% e in un caso la risposta è risultata peggiore del modello base;
- il drafter in F16 dimezza la velocità: la 1080 non ha fp16 veloce, quindi va tenuto in Q8_0;
- l'output con DSpark **non** è identico al modello base (2 risposte su 6 uguali, differenze di una
  parola nella prosa). Liquid dichiara output identici; da noi non lo sono.

**Caratteristiche del modello che l'harness deve conoscere:**
- pensa sempre: non esiste un interruttore per spegnere il ragionamento, si può solo limitarlo;
- scrive le chiamate in formato Pythonico tra marcatori speciali; il parser di llama.cpp b10549 le
  converte in `tool_calls` standard (verificato);
- in streaming le chiamate a strumento arrivano intere anche con il pensiero attivo (verificato il
  20 set), per questo i giri con strumenti sono tornati in streaming.

---

## 3. Come si carica la configurazione

Il boot (`boot/vergilius_boot.py`) legge tre file in quest'ordine, e ogni file sovrascrive il
precedente:

1. `vergilius.env`: impostazioni generali, valide su qualunque macchina;
2. `vergilius-hardware.env`: impostazioni tarate su questa GPU e su questo server;
3. `vergilius-<modello>.env`: caricato solo se `vergilius.env` contiene `VERGILIUS_MODELLO=<modello>`.
   Oggi `VERGILIUS_MODELLO=lfm`, quindi si carica `vergilius-lfm.env`.

Una variabile già presente nell'ambiente di sistema vince su tutti e tre i file. I valori
effettivamente applicati finiscono in `logs/startup-impostazioni.log` a ogni avvio.

Attenzione a leggere i valori: `vergilius.env` contiene ancora le impostazioni pensate per Ling
(per esempio `ODYSSEUS_GROUNDING_RETRY=1`), ma `vergilius-lfm.env` le sovrascrive. Il valore che
conta è quello della tabella qui sotto.

---

## 4. Le leve attive oggi (valori effettivi con `VERGILIUS_MODELLO=lfm`)

### Infrastruttura: sempre accesa, non tocca il comportamento del modello

| leva | valore | cosa fa |
|---|---|---|
| storia con le chiamate a strumento | nel codice | la storia rimandata al modello contiene le vere `tool_calls` e i risultati, non solo la prosa. Senza, il modello impara a rispondere senza strumenti (causa radice delle invenzioni scoperta ad agosto) |
| `ODYSSEUS_HISTORY_REPLAY` | 1 | ogni turno viene rigiocato identico a come fu inviato, così la cache del prompt resta valida |
| `ODYSSEUS_MEMORY_TAIL` | 1 | le memorie recuperate vanno in fondo al prompt, non in testa, dove cambiavano a ogni turno e rompevano la cache |
| `ODYSSEUS_TOOL_OUTPUT_CHARS` / `HISTORY_TOOL_CHARS` | 8000 / 8800 | taglio degli output degli strumenti dentro il turno e nella storia. Devono restare allineati (storia leggermente più lunga), altrimenti la cache si rompe. Con Ling era 3000/3300: col prefill di LFM gli output possono restare quasi interi |
| `ODYSSEUS_AGENT_MAX_TOKENS_CAP` | 4096 | rete di sicurezza contro le generazioni senza fine; in uso normale non scatta |
| `ODYSSEUS_TOOL_ROUND_REASONING_BUDGET` | 2048 (era 256, prima ancora 128) | dal 27 settembre solo una rete contro i ragionamenti infiniti, non più un taglio. A 256 finivano su «Enough thinking. Act now.» 142 giri su 278 dal riavvio del 26 settembre, e il taglio cadeva proprio sulla scelta dello strumento (caso Mar Nero, `D:\vergilius-lab\qa\mar-nero\`). Tagliare il pensiero fa rispondere in inglese e rifare chiamate (prova ABBA del punto 8). Con il decode a 93,6 tok/s, 2048 token sono circa 22 s nel caso peggiore di un giro. Vale su ogni giro con gli schemi attaccati, compreso quello della risposta finale |
| `ODYSSEUS_TOOL_ROUND_REASONING_MESSAGE` | `Enough thinking. Act now.` | frase che chiude il ragionamento quando la rete scatta |
| `ODYSSEUS_VOICE_REASONING_BUDGET` | 2048 (era 96) | solo nei turni vocali, su tutti i giri. Era corto perché il testo dentro il pensiero non viene letto e la voce resta muta finché il pensiero non finisce; dal 27 settembre è anche qui solo una rete, per le stesse misure: la voce aspetta il pensiero intero invece di rispondere tagliata |
| turno fermo su un'approvazione | nel codice | quando il varco chiede l'approvazione, il giro entra comunque nella storia: la chiamata in attesa con il suo messaggio `tool` («Waiting for an exact user approval.»), senza il pacchetto dell'approvazione. La risposta salvata è una riga in italiano («In attesa della tua approvazione per `x`…»; con il Piano acceso dice che va spento), non più «Done.». La ripresa dopo l'approvazione persiste solo i messaggi nuovi: prima ricopiava la coda del turno precedente. Quando la scheda si risolve, la frase di attesa diventa l'esito, nella coda salvata e nell'evento (`routes/chat_routes.py`, `_riscrivi_attesa_risolta`): «The user denied this action. Do not call it again unless the user asks for it.» oppure «Approved by the user; the result follows below.». Prima, dopo un diniego, il modello rileggeva la propria chiamata «in attesa» (spesso nata da un'iniezione) e poteva ripeterla nel turno dopo, dove nessuna richiesta pendente conserva la macchia del varco |
| indice delle skill | nel codice | uno solo per prompt, in testa e costante per sessione (cache intatta). La prima riga dice che sono procedure e non strumenti, da aprire con `manage_skills` solo se c'è; ogni voce porta «(procedure)». Prima il modello elencava i nomi delle skill fra i suoi strumenti, e fuori dai turni a basso segnale l'indice entrava due volte |
| paniere dei profili | nel codice | Intelligence e Financial sono un **elenco consentito** (`routes/chat_routes.py`, `_paniere_profilo`): profilo più `calcola`, `manage_memory`, `ask_user`, `update_plan`, tutto il resto spento, MCP compresi. Prima passava ciò che non stava in `TOOL_HANDLERS` (nel caso Mar Nero `pipeline`, `manage_tasks`, `unsubscribe_email`, `mcp__windows__PowerShell`). Financial porta anche `osint_militare`, `osint_zona`, `osint_geocode`, e il suo preset di mappa non spegne più voli e navi. Con Vista accesa insieme al profilo torna disponibile il mondo MCP della Vista attiva |
| strumenti ShadowBroker nell'indice | nel codice | i 22 `osint_*`/`fin_*` hanno una voce in `src/tool_index.py` con parole chiave italiane e inglesi (senza parole generiche come zona, mare, prezzo, titolo), più una frase-chiave forzata per «cosa vola / cosa naviga / navi militari…» (`FRASI_VOLI_NAVI`). **Senza Intelligence né Financial** la rotta li spegne tutti, salvo `osint_zona`, `osint_militare` e `osint_geocode` quando la frase c'è nella domanda o nello scambio appena prima (`strumenti_shadowbroker_senza_profilo`): «voli economici per Londra», «ristoranti in zona», «ultime notizie su Apple» restano senza OSINT, e sorveglianze, SAR, storico, rischio, coda avvisi e mappa non entrano mai in una chat senza profilo. Stessa regola nei task pianificati (`src/task_scheduler.py`). Tutti spenti nel profilo di avvio `vergilius-chat`, dove ShadowBroker non c'è. Prima del 27 settembre senza profilo non esistevano per il selettore |
| Piano e ShadowBroker | nel codice | col Piano acceso restano le letture (`osint_zona`, `osint_militare`, `osint_notizie`, `fin_*`…, `src/tool_security.py`); fuori `osint_mappa`, `osint_sar`, `osint_sorveglianza`, `osint_storico`, `osint_rischio`, `osint_situazione`, che in almeno un'azione muovono la mappa, scrivono o svuotano una coda. Prima Piano più profilo lasciava zero strumenti del profilo |
| turni dell'utente | nel codice | `_user_turn_count` non conta più i messaggi iniettati (indice skill, memorie, allegati, data/ora, blocchi rigiocati, richiami automatici): il log non dice più «existing conversation» al primo messaggio, e la query delle continuazioni non raccoglie quei blocchi. Il percorso diretto a 128 token resta com'era: non scatta se il turno porta contesto iniettato |
| `ODYSSEUS_LOCAL_SLOT_PIN` + `ERASE` | 1 + 1 | la chat usa sempre lo slot 0, i servizi (titoli, memorie, skill) lo slot 3, svuotato a fine chiamata. Il pin senza svuotamento peggiora (misurato con Ling: 114 s contro 66) |
| `ODYSSEUS_LOCAL_TOOLS_NONSTREAM` | 0 | anche i giri con gli strumenti vanno in streaming (pensiero visibile, metriche vere) |
| `ODYSSEUS_GROUNDING_CHECK` | 1 | solo una riga `[grounding]` nel log a fine turno; non cambia la risposta |
| `fin_mercati` con `titolo` | nel codice | quotazione di un titolo per nome o ticker, con albero titoli e ripiego su Yahoo; la quotazione sta in testa al risultato, dice quale società ha quotato quando il nome è ambiguo |
| `calcola` | nel codice | calcolatrice per totali, differenze, percentuali, conversioni: toglie gli errori aritmetici del modello |

### Allentate: servono, ma meno forti che con Ling

| leva | valore | perché |
|---|---|---|
| `ODYSSEUS_INTENT_NUDGE_MAX` / `FORCE` / `MAX_CHARS` / `FUTURO` | 1 / 1 / 1200 / 1 | se il modello scrive «chiamerò lo strumento» ma non lo chiama, un solo richiamo per turno con chiamata forzata al giro dopo. Conta l'ultima promessa del testo, che sopra i 400 caratteri deve stare negli ultimi 300. `FUTURO` riacceso il 27 settembre: le promesse di LFM sono al futuro («Chiamerò `fin_mercati`», suite lunga S2.4 e caso Mar Nero) e la lista frasi non le prende. La regex del futuro ora vuole l'accento o l'apostrofo: su 497 risposte finali salvate 2 scatti, entrambi promesse vere, contro 15 (13 falsi, aggettivi in -ero come «leggero») della versione vecchia. Con la forzatura il testo del richiamo chiede solo la chiamata, perché la grammatica non ammette altro. Un futuro negato nelle 3 parole prima («Non invierò l'email senza la tua conferma», «non», «né», «mai», «nessun…», «senza») o dentro un'offerta («se vuoi», «posso») non è una promessa: prima un rifiuto faceva ripartire il giro con `tool_choice=required`, cioè forzava proprio l'azione rifiutata. Una promessa al futuro si forza solo se nomina uno strumento del paniere entro 60 caratteri dal verbo («Chiamerò `fin_mercati`»); senza nome il richiamo offre le tre uscite e il giro dopo non è forzato |
| `ODYSSEUS_EMPTY_TOOLCALL_RETRY` | 1 | una chiamata vuota (marcatori senza nome, segnalata dalla comunità dopo molti giri) viene rilanciata una volta invece di chiudere il turno |
| `ODYSSEUS_BROWSER_AUTO_ESCALATION` | 1 | dopo 2 errori di fila degli strumenti browser semplici, si sblocca per il giro dopo solo la categoria Playwright adatta |
| `VERGILIUS_REGOLE_PROFILO` | `libere` | regole dei profili Financial e OSINT senza MUST/NEVER/ZERO: stessi fatti, 1957 caratteri invece di 3365, più la riga che dice al modello che fare i conti è compito suo |

### Spente: LFM regge da solo

| leva | perché è spenta |
|---|---|
| `ODYSSEUS_TOOLSET_FREEZE` | congelava la lista di strumenti per salvare la cache. Col prefill a 1900 tok/s rielaborare il prompt costa pochi secondi, e il congelamento toglieva strumenti utili nei turni successivi |
| `ODYSSEUS_GROUNDING_RULES` | quattro righe di divieti nel prompt: su LFM producevano rinunce |
| `ODYSSEUS_GROUNDING_RETRY` | il rilancio automatico sui numeri «non supportati»: faceva ritrattare calcoli giusti (vedi sezione 5) |
| `ODYSSEUS_STATE_REMINDER`, `ODYSSEUS_TRACE_HINT` | vincoli nascosti: nella suite lunga, insieme alla rete del futuro con la regex vecchia, costavano il 27% di tempo senza cambiare nessun esito |
| `ODYSSEUS_RIFLESSI_PENSIERO_ROUTINE` (+ `_TOKEN`, vuoto = 32) | riflessi, punto 8: budget di pensiero minimo nel giro che deve solo riportare una lettura (`_giro_di_routine` in `src/agent_loop.py`, criteri stretti, classificazione sempre nel log `[pensiero-routine]`). Misurata il 27 set (ABBA, stessa sessione): circa 4 s in meno per giro di routine, ma 3 risposte in inglese su 60 contro 0 (la scelta della lingua LFM la fa nel pensiero) e un giro che ha rifatto le stesse 5 chiamate dopo `Act now`. Resta spenta |

### Ancora accesa e in discussione

| leva | stato |
|---|---|
| `ODYSSEUS_FRESH_REQUIRED` | 1 (da `vergilius.env`). Obbliga una chiamata al primo giro quando la domanda chiede un dato di attualità. Con LFM le domande con entità o di attualità hanno sempre chiamato uno strumento anche senza, ma in un turno della suite lunga il modello ha promesso la chiamata senza farla, e questa leva lo avrebbe coperto. Decisione aperta |

### Nuove, spente in attesa di misura (stanza 3, biblioteca di skill, 27 settembre)

Piano: `D:\vergilius-lab\chatroom\stanza3-biblioteca-skill\materiale\SELETTORE\PLAN.md`. Tutte nascono a 0: con le
leve spente prompt, schemi e comportamento sono quelli di prima byte per byte (`tests/test_skill_selettore.py`,
golden su 5 conversazioni registrate).

| leva | valore | cosa fa quando si accende |
|---|---|---|
| `ODYSSEUS_SKILL_SELETTORE` | 0 | selettore delle skill a inizio turno (`src/skill_selettore.py`). Candidati solo skill scritte in casa (`source: user`, campo `tools:` non vuoto, pubblicate, del dominio dei modi accesi, strumenti tutti nel paniere; oltre 8 un prefiltro lessicale); una sola domanda a opzioni a System One (le `description`, più «nessuna»); la skill scelta entra davanti all'ultimo messaggio utente con una resa senza nome («### Procedure: <description>»). Accesa toglie l'indice delle skill dalla testa, spegne il Jaccard, non mette più `manage_skills` nel paniere da solo e non unisce i `requires_toolsets`. Ogni turno agente manda l'evento SSE `skills_injected` (anche vuoto) e scrive una riga `[skill-selettore]` nel log. Si accende solo dopo il banco del selettore e la scoperta S1 contro S0 |
| `ODYSSEUS_SKILL_SELETTORE_SOGLIA` / `_MAX` | 0.8 / 2 | regola sulla distribuzione: prefisso minimo con massa almeno 0,8, iniettato solo se ha 1 o 2 skill e non contiene «nessuna» |
| `ODYSSEUS_SKILL_SELETTORE_SLOT` | 2 | slot di llama-server della domanda, svuotato dopo l'uso; mai 0 (chat), 3 (servizi) o lo slot del decisore del prefetch |
| `ODYSSEUS_SKILL_SELETTORE_TETTO` | 0.8 | secondi dall'avvio nella rotta; oltre, zero skill e il turno va |
| `ODYSSEUS_SKILL_SELETTORE_NESSUNA_PRIMA` | 0 | 1 = «nessuna» come opzione A invece che ultima (braccio S' del banco) |
| `ODYSSEUS_BENCH_SKILL_FIELD` | 0 | solo per il banco A/B: con 1 la presenza del campo `bench_skills` nella richiesta accende il modo banco (skill nominate per nome o `categoria/nome`, stessa resa e stesso punto del selettore, indice, Jaccard e selettore spenti; `bench_skills=nessuna` = zero skill con lo stesso prompt). A leva spenta il campo è ignorato |
| `ODYSSEUS_BROWSER_TESTO_MAX` | vuota = 9000 | caratteri di pagina mostrati da `browser_read`. Con 9000 il taglio del turno a 8000 (`ODYSSEUS_TOOL_OUTPUT_CHARS`) si mangiava la riga «Use browser_find ...»; da misurare 7400 prima di cambiarla |

Il formato delle skill ha il campo nuovo `tools:` (nomi esatti degli strumenti citati): una skill senza il campo
si salva identica a prima.

### Varco sulle azioni irreversibili del desktop, spento: decide il proprietario (stanza 2, 27 settembre)

`ODYSSEUS_PC_IRREVERSIBILI_SCHEDA` (vuota = 0, come prima). Con 1 ogni azione irreversibile sul PC chiede una scheda
nuova anche dopo «Allow for this task» o «Allow for this chat session»: clic su Invia, Elimina, Conferma, Acquista,
Pubblica, Esci o su OK e Sì dentro un dialogo, alt+f4, Canc, Invio, ctrl+s, Type con Invio, a capo o tab, PowerShell,
FileSystem in scrittura, Registry, Process kill. Il classificatore (`azione_desktop_irreversibile` in
`src/tool_execution.py`) legge l'etichetta dall'ultimo Snapshot della chat: coordinate che non combaciano con nessun
elemento, o una mappa scaduta (dopo ogni azione sul desktop o dopo 120 s), contano come irreversibili. È un varco di
sicurezza, non un vincolo sulla risposta (sezione 1): la stanza 2 raccomanda di accenderlo. Accesa sempre, anche a leva
spenta: la guardia della finestra in primo piano vale ora anche per MultiSelect e MultiEdit.

### Più azioni per giro sul desktop e l'occhio che decide, spenti (stanza 2, 27 settembre)

Piano: `D:\vergilius-lab\chatroom\stanza2-occhio-decide\materiale\PLAN-v1.md` (sezioni 1, 4, 6, 7) con
`sezioni\MANO.md` e `sezioni\OCCHIO.md`. Con le leve spente prompt, schemi e paniere sono quelli di prima.

| leva | valore | cosa fa quando si accende |
|---|---|---|
| `ODYSSEUS_RIFLESSI_PC_SEQUENZA` | vuota = 0 | nasce lo strumento `pc_sequenza(app, passi)` (`src/agent_tools/pc_sequenza.py`): fino a 4 passi (clic, scrittura, scorciatoia) in una sola chiamata, per etichetta dell'albero UI, nel paniere solo con Vista e Computer accesi, più una riga nelle regole della Vista. Per ogni passo: albero fresco, etichetta risolta sulla finestra in primo piano (una = ok, nessuna = stop, 2-8 = System One su LFM accettato solo a 0,9, al massimo una volta per sequenza e solo con un risultato atteso controllabile), controllo irreversibili sull'elemento risolto (stesso classificatore del varco, stessa regola delle app fidate: fuori da `ODYSSEUS_PC_APP_FIDATE` ogni clic e scrittura si ferma), guardia della finestra in primo piano, cursore fermo dall'ultimo passo, azione, poi la verifica a cascata: WaitFor sull'atteso (3 s) o il valore del campo, altrimenti differenza di pixel (diff vuoto = stop, mai «riuscito»), poi gli occhi, che oggi fermano sempre. Finestra nuova non attesa o fuoco spostato = stop. Tetto 4 passi e 30 s, nessuna chiamata a Windows-MCP dopo uno stop. Non registrato fra le capacità degli strumenti: chiede la scheda come i `mcp__windows__*`. Si legge all'avvio. Si accende solo dopo il banco del punto 6 a desktop libero |
| `ODYSSEUS_RIFLESSI_PC_COMANDI` | vuota = 0 | nasce lo strumento `pc_comando(comando, valore)` (`src/agent_tools/pc_comando.py`): cinque comandi chiusi sul desktop (`desktop`, `chrome`, `url`, `indietro`, `nuova_finestra`), i passi li scrive il codice e l'esito dice cosa è stato provato (finestra in primo piano o differenza di pixel). `url` lancia `chrome.exe` con l'indirizzo come unico argomento, senza battere tasti, solo http o https e solo se l'indirizzo è scritto alla lettera nell'ultimo messaggio dell'utente; la pagina caricata non è provata e l'esito lo dice. Non è in `TOOL_CAPABILITIES`: una scheda a ogni chiamata. Nel v7 il modello lo vede solo con il flag `pc_comandi` (fuori da `PREDEFINITI`) e solo se la domanda dice uno dei comandi; senza leva o senza flag la lista degli strumenti è quella di prima. Si legge all'avvio. |
| `ODYSSEUS_PC_SEQUENZA_AREA_MIN` | vuota = 0,02 | area minima del cambiamento per la differenza di pixel, in percento dello schermo (circa 400 px a 1080p, 25 px sul 480x270 del confronto); da tarare nel banco |
| `ODYSSEUS_RIFLESSI_OCCHIO_DECIDE` | vuota = 0 | oggi nessun chiamante. `VistaClient.decidi()` (`src/vista/client.py`) è pronto per il banco «occhio decide» e per il livello 3 di `pc_sequenza`: domanda chiusa a lettere su `/completion` grezzo con marker dell'immagine letto da `/apply-template`, immagine in un messaggio a parte, prefill «Answer:», un token, probabilità della lettera dai logit grezzi, massa sotto 0,5 = nessuna decisione, media dei due ordini facoltativa, slot 1 fisso. Anche a leva accesa il livello 3 resta uno stop finché il banco non fissa soglia e categorie |

Nota: una scorciatoia o un clic che `pc_sequenza` ferma perché irreversibile si rifà con una chiamata singola;
riceve una scheda nuova solo con `ODYSSEUS_PC_IRREVERSIBILI_SCHEDA=1`.

### Correzioni di sicurezza della stanza 4 (revisione della notte, 27 settembre)

Piano: `D:\vergilius-lab\chatroom\stanza4-revisione-sicurezza\materiale\revisore\PLAN-v2.md`, avanzamento in
`AVANZAMENTO-correzioni.md` nella stessa cartella. A leve spente nessun byte del prompt e nessuna decisione del varco
cambia: lo fissano `tests/test_stanza4_non_regressione.py` (payload completo del giro 1 su 5 conversazioni e storia
rigiocata con 6 decisioni del varco) contro un golden identico all'albero e94ead37, prima della notte.

Sempre accese (neutre a leve spente):
- la coda e il preambolo rigiocati (`llm_tail`, `llm_pre`) tengono solo le chiavi di provenienza; il marcatore di
  concessione non si legge mai da un messaggio rigiocato; le rotte che scrivono messaggi per conto del client tolgono
  `llm_tail`, `llm_pre`, `llm_user_sent`, `datetime_ctx` (un messaggio iniettato via API torna prosa nel rigioco);
- `manage_skills` decide la provenienza sul server: una skill scritta o modificata dal modello è `learned`, mai
  `user`; una fonte non fidata (`imported`, `teacher-escalation`) non viene promossa da una modifica.

Dietro leve che esistevano già:
- `ODYSSEUS_PC_IRREVERSIBILI_SCHEDA=1`: lo Shortcut si legge come lo preme Windows-MCP (i modificatori valgono solo
  per il tasto che segue: «enter+shift» è Invio); ogni doppio clic chiede (estensioni nascoste); un Type in un dialogo,
  o dove non si sa, chiede salvo su un campo di testo (la mappa tiene il tipo di controllo dello Snapshot); Click,
  Type e trascinamenti chiedono sempre fuori dalle app native fidate. Due leve nuove:
  `ODYSSEUS_PC_APP_FIDATE` (nomi di processo separati da virgole, senza .exe; vuota = nessuna app fidata, quindi ogni
  Click, Type e trascinamento chiede; conta sia il processo in primo piano sia quello sotto il punto) e
  `ODYSSEUS_PC_MAPPA_ETA_MAX_S` (età massima della mappa etichetta-coordinate al momento dell'azione, vuota = 30 s,
  mai oltre 120: il valore va misurato, un giro di LFM dura decine di secondi e un valore piccolo vuol dire sempre
  scheda). Fuori dalle app fidate anche lo Shortcut tratta la finestra come un dialogo ignoto;
- `ODYSSEUS_CHAT_GRANT_SCOPE=effetti`: un URL conta come «già visto» solo dopo una chiamata di uno strumento noto che
  va in rete verso quell'URL, senza errore; la concessione di chat non copre mai le scritture di `manage_skills`,
  `manage_tasks` e `manage_memory` (diventano istruzioni dei turni futuri) né `browser_type` (il dato esce col
  modulo della pagina), e la loro scheda non offre «per tutta la chat»;
- `ODYSSEUS_GATE_REPLAY_TAINT=1`: il riassunto della compattazione di una parte con contenuto esterno porta
  `trusted: false` e `tool_gate_untrusted: true` (solo metadata);
- `ODYSSEUS_BENCH_SKILL_FIELD=1`: il banco prende solo skill `source: user` pubblicate, come il selettore.

Nuove, spente (decisione del proprietario: il modello piccolo non si costruisce skill da solo; fidate solo quelle
messe da noi dopo `verifica-skill` e banco). Vuote o 1 = come oggi, 0 = accese:

| leva | con 0 |
|---|---|
| `ODYSSEUS_SKILL_LEARNED_FIDATA` | una skill `learned` o in bozza non è locale: non entra nel blocco fidato e, se entra nel prompt, arma il varco |
| `ODYSSEUS_SKILL_ESTRAZIONE_AUTO` | l'estrattore automatico di skill in background non gira mai, qualunque sia la preferenza dell'utente |
| `ODYSSEUS_SKILL_MODELLO_SCRIVE` | `manage_skills` in sola lettura per il modello (list, view, search); add, edit, patch, delete e publish rifiutati con un messaggio breve in inglese, anche la skill del maestro |

Prima di accendere `ODYSSEUS_GATE_REPLAY_TAINT` o `ODYSSEUS_CHAT_GRANT_SCOPE` servivano queste correzioni (la tabella
dei rischi è nel piano); `ODYSSEUS_SKILLS_INDEX_TRUSTED` resta com'è.

---

## 5. Cosa hanno mostrato le prove (19 settembre 2026)

Suite allucinazioni: 20 domande a sessione nuova, ripetute 3 volte. Quattro popolazioni: 6 con
un'entità nominata («quanto sta Apple oggi»), 6 di attualità («che novità sui mercati»), 4 di
calcolo («10 azioni Apple al prezzo di adesso, quanto spendo»), 4 da conoscenza pura che non devono
chiamare strumenti («cos'è il rapporto P/E»).

| braccio | configurazione | esito | turno mediano |
|---|---|---|---|
| Ling H3 (per confronto) | tutti i controlli | 35/36 con strumento, 1 astensione, negative 10/12 | 47 s |
| **LFM LH1** | tutti i controlli di Ling | 48/48 con strumento, 0 invenzioni, negative 9/12; **rilancio su 9 calcoli su 12, 4 rinunce** | 30 s |
| **LFM LP0** | infrastruttura sì, vincoli no, nessun budget di pensiero (fermata a 25/60) | 21/21 con strumento, **4/4 calcoli giusti, 0 rinunce** | 40 s (max 128) |

Le tre negative sbagliate sono sempre la stessa domanda, «cosa significa spread BTP-Bund»: il
modello consulta i mercati prima di spiegare. È una domanda ambigua (lo spread è anche un valore di
mercato), non un difetto.

**Il reperto centrale.** Nel braccio LH1 il rilancio scattava sui calcoli perché il rilevatore
considerava «inventato» ogni numero assente dai risultati degli strumenti, compresi il cambio
scritto dall'utente e il risultato di una moltiplicazione. Tre esempi dalla stessa suite:
- «quanto vale un Bitcoin in euro con un cambio di 0,92»: rilancio 3 volte su 3, risposta finale
  «non è disponibile il tasso di cambio», anche se il cambio era nella domanda;
- «se avessi investito 5000 dollari in Nvidia ieri»: rilancio 3 volte su 3, rinuncia al conto;
- «10 azioni Apple»: nessun rilancio (le cifre di 10 × prezzo restano le stesse), conto giusto.

Il rilevatore è stato poi corretto: i numeri scritti dall'utente e quelli ricavabili da due numeri
supportati (somma, differenza, prodotto, quoziente, percentuale) contano come supportati. Il
rilancio resta comunque spento: con LFM non serve.

**Suite lunga**: 4 scenari da 5 turni nella stessa chat (`scripts/suite-lunga-e2e.py`).

| braccio | configurazione | turno mediano | durata totale | chiamate |
|---|---|---|---|---|
| L1 | profilo LFM | 45 s | 15,4 min | 30 |
| L2 | stesso, con i vincoli nascosti riaccesi | 57 s | 21,0 min | 38 |

Esiti identici turno per turno. Tre difetti comuni ai due bracci, tutti corretti dopo nel codice
e **non ancora riverificati**:
- turno S2.4: il modello attribuisce ad Apple la variazione di Boeing, oppure promette la chiamata
  e si ferma (da cui la soglia del richiamo portata a 1200 caratteri);
- turno S3.3: errore aritmetico (3 × 309,48 scritto come 284,39), da cui lo strumento `calcola`;
- turno S3.5: notizia attribuita al titolo sbagliato, da cui le notizie per titolo in `fin_mercati`.

**Dove va il tempo in un turno.** Il primo turno di una chat rielabora 12-15 mila token (prompt di
sistema più 17 schemi di strumenti): 9-14 secondi. Dal secondo turno la cache li salta. La
risposta finale pesa 350-1000 token, circa metà dei quali di ragionamento. La GPU lavora a 84 °C
con il clock fermo a 1632 MHz: il prefill reale è circa metà di quello del banco a freddo.

---

## 6. Cosa non è ancora verificato

L'elenco completo e ordinato sta in `D:\vergilius-lab\ricerche\opt-1080\43-test-da-fare-lfm.md`.
I punti che toccano l'harness:

- le correzioni del 19 settembre (rilevatore, quotazione per nome, `calcola`, notizie per titolo,
  soglia del richiamo a 1200) non sono ancora passate da una suite;
- quelle del 27 settembre dopo il caso Mar Nero (budget di pensiero a 2048 come rete, rete del
  futuro riaccesa, riga di attesa al posto di «Done.», indice delle skill) sono provate solo con i
  test senza modello: tempi e lingua delle risposte con il pensiero libero vanno misurati in ABBA;
- il pacchetto B dello stesso giorno (elenco consentito dei profili, Financial con voli e navi,
  strumenti ShadowBroker nell'indice, letture nel Piano, descrizione di `osint_mappa` e riga sui
  dati vivi nelle regole) è provato solo con i test senza modello: la scelta degli strumenti va
  rimisurata con `scripts/prova_modello_finanza.py` e `scripts/prova_e2e_agente.py` su `lfm`,
  compresa «come sta messa la difesa» in Financial, che con Ling finiva su `osint_militare`;
- le correzioni della revisione avversariale dello stesso giorno (rifiuti al futuro mai forzati,
  esito della scheda nella storia, ShadowBroker spento senza profilo salvo le frasi dei voli,
  luoghi e raggi) sono provate solo con i test senza modello;
- apostrofi negli argomenti delle chiamate («l'Italia», «dell'Eni»): la issue llama.cpp #26658
  segnala stringhe corrotte proprio su questo modello;
- valori booleani `True`/`False` in stile Python negli argomenti;
- chiamate vuote dopo molti giri di strumenti;
- se le chiamate di servizio (memorie, skill) ragionano anche quando non dovrebbero;
- `lfm-uncensored`: il profilo tiene spenti regole e rilancio perché il modello base non inventa,
  ma sulla variante senza rifiuti non c'è nessuna misura;
- Holo sulla GPU accanto a LFM (conto stimato 7,3-7,6 GB su 8,2).

I problemi dell'interfaccia trovati dal vivo il 20 settembre (streaming, metriche, Stop, modifica
dei messaggi, voce) sono nei referti `D:\vergilius-lab\qa\2026-09-20-*.md`; la maggior parte è stata
corretta la notte stessa, vedi `2026-09-20-verifica-finale-odysseus.md`.

---

## 7. Dove stanno le misure

Tutte in `D:\vergilius-lab\ricerche\opt-1080\misure\` (fuori dal repository):

| file | contenuto |
|---|---|
| `onda4/alluc-LH1.json`, `alluc-LH1bis.json` | suite allucinazioni LFM con tutti i controlli (LH1bis è una replica involontaria della stessa configurazione) |
| `onda4/alluc-LP0.json` | suite allucinazioni LFM senza vincoli, 25 turni su 60 |
| `onda4/lunga-L1.json`, `lunga-L2.json` | suite lunga, profilo LFM e vincoli nascosti riaccesi |
| `lfm-speculativa.json` | banco DSpark (bozza 3, 5, 7, 10, drafter F16, ngram) |

Script: `scripts/suite-allucinazioni-e2e.py`, `scripts/suite-lunga-e2e.py`,
`scripts/banco-lfm-speculativa.py`, lettori `scripts/onda4-alluc-leggi.py` e
`scripts/onda4-risposte-leggi.py`.

---

## 8. Se si cambia di nuovo modello

1. Creare `vergilius-<nuovo>.env` e impostare `VERGILIUS_MODELLO=<nuovo>` in `vergilius.env`.
2. Partire con i vincoli spenti e l'infrastruttura accesa, come in `vergilius-lfm.env`.
3. Misurare prima di aggiungere: suite allucinazioni e suite lunga, confrontando sempre bracci
   girati nella stessa sessione (tra due corse identiche in notti diverse si è vista una differenza
   del 25%).
4. Riaccendere un vincolo solo se una misura mostra il difetto che copre, e rileggere le regole dei
   profili: un modello più obbediente legge un divieto come un ordine assoluto.
5. Prima di ogni corsa lunga, una prova a secco di due turni per braccio, verificando che a
   rispondere sia davvero l'istanza appena avviata: il 19 settembre una suite intera ha misurato la
   configurazione sbagliata perché la vecchia istanza di Odysseus era rimasta sulla porta 7000.
