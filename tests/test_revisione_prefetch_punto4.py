"""Test aggiuntivi sul referto del revisore avversariale, punto 4 (prefetch).

Non toccano codice di produzione: coprono, in isolamento e senza rete ne'
modello, i difetti numerati nel referto (26 set 2026). Alcuni test fissano
il comportamento RISCHIOSO di oggi (passano: servono da sentinella se qualcuno
lo cambia senza saperlo); altri chiedono il comportamento corretto e oggi
FALLISCONO: quello e' l'esito atteso finche' il difetto non viene deciso e
corretto altrove. Nessun test qui va "aggiustato" per farlo passare.

Difetti coperti: 1 (osint_situazione non e' di sola lettura + fuori profilo
Financial), 2 (quotazione/notizie attribuite al soggetto sbagliato), 3 (task
del decisore orfano su rotta lenta), 4 (cancello armato da un falso positivo
del lessico), 5 (doppia chiamata Finnhub per nome), 6 (cache non protetta tra
thread), 7 (ASML/SAP sul listino europeo invece del ticker che userebbe LFM).

Aggiornato dopo la correzione (26 set 2026): i test che fissavano il difetto
(1, 2, 3, 4) ora chiedono il comportamento corretto. Resta rosso di proposito
quello sul filtro di briefing.notizie ("eni" in Armenia): difetto vero ma
fuori dal codice del punto 4; il prefetch ora non lo amplifica piu'.
"""

from __future__ import annotations

import asyncio
import collections
import json
import threading

import pytest

from src.shadowbroker import finanza, prefetch, system_one


def _voto(lettera, p):
    return system_one.Voto(lettera, p, 0.9, {lettera: p})


def _pronto_finto(strumento="fin_mercati", arguments='{"titolo":"Leonardo"}'):
    desc = f"registry: {strumento} {json.dumps(json.loads(arguments))}"
    return desc, {"output": "ok", "exit_code": 0}


def _avvia_e_attendi(messaggio, **kw):
    async def _run():
        pf = prefetch.avvia(
            messaggio,
            modello=kw.pop("modello", "lfm"),
            endpoint_url=kw.pop("endpoint_url", "http://127.0.0.1:8012/v1"),
            **kw,
        )
        return pf, (await pf.esito() if pf is not None else None)

    return asyncio.run(_run())


@pytest.fixture
def leva_accesa(monkeypatch):
    monkeypatch.setenv("ODYSSEUS_RIFLESSI_PREFETCH", "1")
    monkeypatch.delenv("ODYSSEUS_STARTUP_PROFILE", raising=False)
    monkeypatch.setattr(prefetch, "_quote_recenti", collections.deque())
    monkeypatch.setattr(finanza, "_budget_finnhub", {})
    eseguiti = []

    async def _esegui(c, **k):
        eseguiti.append((c.strumento, c.arguments))
        return _pronto_finto(c.strumento, c.arguments)

    monkeypatch.setattr(prefetch, "_esegui", _esegui)
    return eseguiti


# ── difetto 1: osint_situazione non e' di sola lettura ────────────────────

def test_difetto1_finance_tool_names_esclude_osint_situazione():
    """`osint_situazione` non compare mai nel paniere del profilo Financial:
    se il prefetch lo anticipa in quel profilo il loop lo scartera' sempre
    (agent_loop.py, il controllo su `_pf_offerti`)."""
    from src.agent_tools.shadowbroker_tools import FINANCE_TOOL_NAMES
    assert "osint_situazione" not in FINANCE_TOOL_NAMES


def test_difetto1_prefetch_non_esegue_piu_osint_situazione(leva_accesa, monkeypatch):
    """Corretto: osint_situazione e' fuori dal prefetch (consuma gli avvisi
    del watchdog). Nemmeno col voto D sicuro lo strumento parte, in nessun
    profilo, e la domanda sul mondo non disturba piu' il decisore."""
    assert "osint_situazione" not in prefetch.PREFETCHABILI
    assert "osint_situazione" not in prefetch.SOLO_DECISORE
    monkeypatch.setattr(system_one, "decidi_strumento", lambda *a, **k: _voto("D", 0.93))
    for profilo in ("Financial", "Intelligence", "Generale"):
        pf, esito = _avvia_e_attendi("Cosa succede nel mondo in questo momento?", profilo=profilo)
        assert pf is None and esito is None
    assert leva_accesa == []


def test_difetto1_situazione_consuma_gli_avvisi_a_ogni_chiamata(monkeypatch):
    """`SituazioneTool.run` toglie gli avvisi dalla coda del watchdog a OGNI
    esecuzione (POST /channel/poll e' distruttiva lato ShadowBroker): se
    l'esecuzione viene buttata via (prefetch scartato, timeout, veto), quegli
    avvisi sono persi per sempre. La capacita' dichiarata resta pero'
    "sola lettura": e' la stessa incoerenza che il referto segnala."""
    from src.agent_tools import shadowbroker_tools as st
    from src.shadowbroker import briefing, client

    chiamate = {"n": 0}

    class _ClientFinto:
        def avvisi_watchdog(self, timeout=6):
            chiamate["n"] += 1
            return [{"testo": f"avviso #{chiamate['n']}"}]

    monkeypatch.setattr(briefing, "situazione", lambda **k: {"tipo": "situazione"})
    monkeypatch.setattr(client, "get_client", lambda: _ClientFinto())

    tool = st.SituazioneTool()
    tool.run({}, {})
    tool.run({}, {})
    assert chiamate["n"] == 2, "ogni run() consuma la coda una volta in piu', senza modo di riproporla"
    assert prefetch.sola_lettura("osint_situazione") is True
    # Per questo il prefetch lo esclude a mano, oltre la verifica di sola lettura.
    assert "osint_situazione" not in prefetch.PREFETCHABILI


# ── difetto 2: il dato di un titolo attribuito a un altro ─────────────────

_DIFETTO2_FRASI_AMBIGUE = [
    # (frase, soggetto vero che l'utente chiede, NON quello del dizionario)
    "Tesla ha superato Toyota in borsa, a quanto sta Toyota?",
    "Quanto vale in borsa l'azienda che produce i chip per Apple?",
    "Dopo l'accordo con Nvidia, come va in borsa Supermicro?",
    "Il CEO di Nvidia ha parlato di Samsung: quanto sta Samsung in borsa?",
    "Microsoft investe in OpenAI: a che valutazione e' quotata OpenAI?",
    "Il fornitore di Ferrari, Brembo, com'e' andato in borsa oggi?",
    "Cosa ha detto Tim Cook sulla borsa?",
    "Intesa raggiunta: la borsa di Mosca riapre?",
    "Generali russi arrestati, la borsa di Mosca crolla",
]


@pytest.mark.parametrize("frase", _DIFETTO2_FRASI_AMBIGUE)
def test_difetto2_non_deve_quotare_un_titolo_che_lutente_non_ha_chiesto(frase):
    """Il lessico riconosce SOLO il nome che sta nel suo dizionario e lo tratta
    come "il titolo della frase", anche quando la frase nomina o intende
    un'altra azienda (Toyota, Supermicro, Samsung, OpenAI, Brembo) o non
    chiede affatto una quotazione (Tim Cook, "borsa di Mosca"). Il prefetch
    non dovrebbe inserire nulla in questi casi: oggi lo fa, con la
    quotazione sbagliata (schema degli scenari S2.4/S3.5 del braccio lungo).
    """
    c = prefetch.riconosci(frase)
    assert c is None, f"{frase!r} -> {c.argomenti if c else None}"


def test_difetto2_fresh_required_non_si_spegne_per_un_prefetch_sul_titolo_sbagliato():
    """Effetto a valle del difetto 2 (agent_loop.py): quando il prefetch
    inserisce una chiamata, la leva ODYSSEUS_FRESH_REQUIRED non forza piu'
    nessuna chiamata al giro 1. Corretto alla fonte: sulle frasi con un altro
    nome o con due richieste il lessico tace, quindi niente viene inserito e
    la chiamata obbligatoria resta."""
    for frase in (
        "Tesla ha superato Toyota in borsa, a quanto sta Toyota?",
        "Novita su Apple? e il prezzo di adesso qual e'?",
        "notizie su Nvidia? quanto e' salita oggi?",
        "Quanto sta Nvidia oggi e che notizie ci sono?",
    ):
        assert prefetch.riconosci(frase) is None, frase


@pytest.mark.parametrize("frase", ["notizie su Eni", "news su TIM?", "novita su Sap?",
                                   "notizie su Intel", "news su Poste Italiane"])
def test_difetto2_niente_notizie_anticipate_su_soggetti_rumorosi(frase):
    """Il filtro del soggetto di briefing.notizie cerca pezzi di testo: per i
    nomi corti, comuni o di piu' parole il prefetch non anticipa le notizie."""
    assert prefetch.riconosci(frase) is None


@pytest.mark.xfail(strict=True, reason="difetto aperto in briefing.notizie (sottostringa senza confini di parola): "
                   "si corregge nel giro di correzioni dopo l'analisi della sessione Mar Nero; strict=True fa "
                   "fallire il test quando il difetto e' risolto, cosi' ci si ricorda di togliere questo segno")
def test_difetto2_notizie_su_nome_corto_non_deve_prendere_parole_a_caso(monkeypatch):
    """`briefing.notizie(soggetto=...)` filtra per sottostringa senza confini
    di parola: "eni" (3 lettere, sopra la soglia minima) trova anche
    "Armenia". Il prefetch inserisce questo risultato rumoroso come se fosse
    la risposta che il modello stesso avrebbe cercato."""
    from src.shadowbroker import briefing

    eventi = [
        {"name": "Eni annuncia un accordo in Libia", "actors": [], "num_articles": 12},
        {"name": "Eni pubblica i risultati del trimestre", "actors": [], "num_articles": 9},
        {"name": "Tensioni diplomatiche in Armenia orientale", "actors": [], "num_articles": 20},
    ]

    class _StoreFinto:
        def carica_molti(self, nomi, forza=False):
            return {"gdelt": eventi, "news": [], "telegram_osint": []}

        def carica(self, layer, forza=False, limite=None):
            return []

    monkeypatch.setattr(briefing, "get_store", lambda: _StoreFinto())
    risultato = briefing.notizie(soggetto="Eni", con_testo=False)
    dove = {e.get("dove") for e in risultato["eventi"]}
    assert "Eni annuncia un accordo in Libia" in dove
    assert "Tensioni diplomatiche in Armenia orientale" not in dove, (
        "'eni' come sottostringa di 'Armenia' non e' una notizia su Eni"
    )


# ── difetto 3: il task del decisore resta orfano su una rotta lenta ───────

_MERCATI = "Come vanno i mercati stamattina?"


def test_difetto3_oltre_il_tetto_lo_strumento_del_decisore_non_parte():
    """Se `esito()` viene chiamato quando il tetto e' gia' scaduto (la rotta
    ha impiegato piu' di 1,5 s prima del giro 1: misurato una volta, 8,57 s)
    e lo strumento non era gia' partito, non parte piu': sarebbe lavoro
    buttato. Un voto che arriva dopo `esito()` non fa partire nulla."""

    async def _run():
        ciclo = asyncio.get_running_loop()
        decisore = ciclo.create_future()
        decisore.set_result(_voto("A", 0.93))
        partito = {"si": False}

        async def _lavoro():
            partito["si"] = True
            await asyncio.sleep(0.05)
            return _pronto_finto("fin_mercati", "{}")

        pf = prefetch.Prefetch(
            _MERCATI,
            None,
            decisore,
            lambda c: ciclo.create_task(_lavoro()),
            inizio=ciclo.time() - 2.0,  # rotta gia' durata piu' del tetto
            tetto=1.5,
            soglia=0.7,
        )
        esito = await pf.esito()
        assert esito is None, "il tetto e' scaduto: corretto non inserire nulla"
        # Si cede il controllo: anche la callback del voto, ora, gira.
        await asyncio.sleep(0.15)
        assert partito["si"] is False and pf._strumento is None

    asyncio.run(_run())


def test_difetto3_lo_strumento_parte_col_voto_e_arriva_anche_su_rotta_lenta():
    """Il candidato del decisore parte appena arriva il voto: con una rotta
    da 1,6 s e uno strumento da 0,3 s il dato e' pronto e si inserisce."""

    async def _run():
        ciclo = asyncio.get_running_loop()
        decisore = ciclo.create_future()

        async def _lavoro():
            await asyncio.sleep(0.3)
            return _pronto_finto("fin_mercati", "{}")

        pf = prefetch.Prefetch(_MERCATI, None, decisore, lambda c: ciclo.create_task(_lavoro()),
                               inizio=ciclo.time(), tetto=1.5, soglia=0.7)
        await asyncio.sleep(0.1)
        decisore.set_result(_voto("A", 0.93))
        await asyncio.sleep(1.5)  # la rotta arriva al giro 1 a 1,6 s
        esito = await pf.esito()
        assert esito is not None and (esito.strumento, esito.origine) == ("fin_mercati", "decisore")

    asyncio.run(_run())


def test_difetto3_strumento_in_corsa_annullato_quando_non_serve_piu():
    """Veto del decisore sul lessico: lo strumento gia' partito si annulla,
    non resta a girare fino alla fine."""

    async def _run():
        ciclo = asyncio.get_running_loop()
        decisore = ciclo.create_future()
        decisore.set_result(_voto("F", 0.95))

        async def _lavoro():
            await asyncio.sleep(5)
            return _pronto_finto()

        c = prefetch.riconosci("Quanto sta Nvidia oggi?")
        pf = prefetch.Prefetch("Quanto sta Nvidia oggi?", c, decisore, lambda c: ciclo.create_task(_lavoro()),
                               inizio=ciclo.time(), tetto=1.5, soglia=0.7)
        assert await pf.esito() is None
        await asyncio.sleep(0.01)
        assert pf._strumento.cancelled()

    asyncio.run(_run())


# ── difetto 4: il cancello si arma per un falso positivo del lessico ──────

@pytest.mark.parametrize("frase", [
    "Cosa ha detto Tim Cook sulla borsa?",
    "Guarda lo schermo: Nvidia in borsa sta scendendo?",
    "Apri la mia nota sul portafoglio e dimmi a quanto sta il bitcoin",
    "Leggi il file report.txt e dimmi come va Stellantis in borsa",
    "Notizie su Gaza e mostrale sulla mappa",
])
def test_difetto4_niente_prefetch_che_armi_il_cancello_prima_di_una_lettura_privata(frase):
    """Il cancello si arma dopo ogni risultato esterno, ed e' giusto cosi'
    (sotto). Il prefetch pero' non deve portare quel risultato PRIMA di una
    lettura privata o di un'azione sull'interfaccia chiesta nello stesso
    messaggio, ne' per un falso positivo: in questi casi il lessico tace."""
    assert prefetch.riconosci(frase) is None


def test_difetto4_il_cancello_resta_armato_dopo_un_risultato_esterno():
    """Sentinella di sicurezza: la correzione non indebolisce il cancello."""
    from src.tool_capabilities import ToolRunSecurityContext

    ctx = ToolRunSecurityContext()
    risultato = {"titolo_richiesto": "Nvidia", "simbolo": "NVDA", "prezzo": 131.4, "disponibile": True}
    ctx.observe_tool_result("fin_mercati", risultato, '{"titolo":"Nvidia"}')
    assert not ctx.decision_for("manage_notes").allowed
    assert ctx.decision_for("calcola").allowed


# ── difetto 5: due chiamate Finnhub per una quotazione chiesta per nome ───

def test_difetto5_quotazione_per_nome_costa_due_chiamate_finnhub(monkeypatch):
    """`quotazione_titolo` fa sempre `/search` quando l'argomento non e' gia'
    scritto come ticker, poi `/quote`: due chiamate sul budget condiviso di
    60/min per una sola quotazione anticipata dal prefetch."""
    chiamate = []

    def _chiama(percorso, parametri, timeout=15.0):
        chiamate.append(percorso)
        if percorso == "/search":
            return {"result": []}
        return {"c": 900.0, "pc": 890.0, "o": 895, "h": 905, "l": 888}

    monkeypatch.setenv("ODYSSEUS_RIFLESSI_PREFETCH", "1")
    monkeypatch.setattr(finanza, "_chiama", _chiama)
    monkeypatch.setattr(finanza, "_cache_quote", {})
    finanza.quotazione_titolo("Nvidia")
    assert chiamate.count("/search") == 1 and chiamate.count("/quote") == 1

    chiamate.clear()
    finanza._cache_quote.clear()  # altrimenti "NVDA" trova gia' in cache il simbolo di "Nvidia"
    finanza.quotazione_titolo("NVDA")  # gia' un ticker: niente /search
    assert chiamate == ["/quote"]


# ── difetto 6: cache delle quotazioni non protetta tra thread ─────────────

def test_difetto6_cache_quotazioni_sotto_scrittura_concorrente(monkeypatch):
    """`_quota_in_cache` itera su `_cache_quote.items()` per ripulire le voci
    scadute mentre un altro thread puo' inserirne una nuova: puo' sollevare
    "dictionary changed size during iteration". Prova a secco, senza rete:
    tante chiavi sempre nuove da piu' thread, per aumentare le probabilita'
    di far incrociare iterazione e scrittura. Se il codice fosse protetto da
    un lock non si vedrebbe mai un errore qui."""
    prefetch_attivo_prima = finanza._cache_quote_attiva
    # Con monkeypatch: la leva non resta accesa per i test che seguono.
    monkeypatch.setenv("ODYSSEUS_RIFLESSI_PREFETCH", "1")
    monkeypatch.setattr(finanza, "_cache_quote", {})
    errori = []
    contatore = {"n": 0}
    lock_contatore = threading.Lock()

    def _worker(base):
        for i in range(300):
            with lock_contatore:
                contatore["n"] += 1
                mio = contatore["n"]
            try:
                finanza._quota_in_cache("finnhub", f"SYM{base}-{i}-{mio}", lambda: {"c": 1.0})
            except RuntimeError as e:
                errori.append(str(e))

    fili = [threading.Thread(target=_worker, args=(t,)) for t in range(12)]
    for f in fili:
        f.start()
    for f in fili:
        f.join()

    assert prefetch_attivo_prima is finanza._cache_quote_attiva  # non abbiamo toccato altro
    assert not errori, (
        f"{len(errori)} errori di concorrenza su {contatore['n']} scritture: {errori[:3]}"
    )


# ── difetto 7: ASML e SAP finiscono sul listino europeo, non sul ticker ──

def test_difetto7_asml_e_sap_finiscono_sul_listino_europeo_in_euro():
    """Se l'utente (o il modello) scrivesse il ticker "ASML"/"SAP" cosi'
    com'e', otterrebbe l'ADR/il listino Nasdaq in dollari. Il prefetch
    invece riconosce il nome minuscolo del dizionario e passa sempre il
    listino europeo (Amsterdam/Xetra, euro): un dato diverso da quello che
    LFM avrebbe chiesto lui stesso."""
    from src.shadowbroker.finanza import ALBERO_TITOLI

    c1 = prefetch.riconosci("Quanto sta ASML?")
    assert c1 is not None and c1.argomenti == {"titolo": "Asml"}
    c2 = prefetch.riconosci("Quanto sta SAP in borsa?")
    assert c2 is not None and c2.argomenti == {"titolo": "Sap"}

    indice = {n: s for comparti in ALBERO_TITOLI.values() for nomi in comparti.values() for n, s in nomi.items()}
    assert indice["asml"] == "ASML.AS"
    assert indice["sap"] == "SAP.DE"
