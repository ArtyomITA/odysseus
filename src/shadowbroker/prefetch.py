"""Prefetch: il dato in sola lettura PRIMA del primo giro di LFM.

Fase 3, punto 4 del piano riflessi (26 set 2026). Un giro di LFM costa 5-45 s,
e per "come sta Leonardo in borsa?" il primo giro serve solo a scrivere
`fin_mercati(titolo="Leonardo")`. Se il messaggio dice con certezza quale dato
servira', Odysseus lo chiede subito, mentre prepara il contesto, e lo mette
nella storia del turno come coppia tool_call + risultato, identica a una
chiamata vera: LFM parte coi dati e salta un giro.

Due motori, stesso stile del riflesso mappa (src/shadowbroker/riflesso.py):

  * LESSICO (certezza in codice): un titolo di `ALBERO_TITOLI`/`NOMI` con una
    domanda di quotazione, oppure un luogo di `POSTI` o un titolo subito dopo
    "notizie/novita'/news su". Niente rete per decidere.
  * SYSTEM ONE su LFM (src/shadowbroker/system_one.py, banco di fase 2): una
    lettera sola, soglia 0,7. Sopra soglia puo' VETARE il lessico (sceglie con
    sicurezza un'altra cosa, per esempio `calcola`) e puo' aggiungere
    `fin_mercati` generale (nessun argomento) quando il lessico tace. Sotto
    soglia non conta nulla: il referto dice che li' tira a caso.
    `osint_situazione` no: svuota la coda degli avvisi delle sorveglianze
    (POST /api/ai/channel/poll e' una lettura distruttiva), e un prefetch
    scartato li perderebbe.

Regole, tutte in codice:
  * leva `ODYSSEUS_RIFLESSI_PREFETCH`, predefinita 0 (tocca cio' che legge il
    modello: nasce spenta e si accende solo dopo una misura);
  * solo strumenti di sola lettura (verifica su src/tool_capabilities.py);
  * mai nel prefisso di sistema: la coppia va dopo il messaggio utente;
  * tetto 1,5 s dall'avvio: se il dato non c'e', fa LFM come sempre;
  * Finnhub free: 60 richieste al minuto condivise. Il prefetch di una
    quotazione rinuncia se l'ultimo residuo visto e' sotto 8 e non ne fa piu'
    di 10 al minuto; la cache sui dati (finanza.py, 60 s per simbolo) evita
    che la chiamata del modello rifaccia la stessa richiesta.
"""

from __future__ import annotations

import asyncio
import collections
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from src.shadowbroker.finanza import ALBERO_TITOLI, NOMI
from src.shadowbroker.riflesso import (
    LUNGHEZZA_MASSIMA,
    _normalizza,
    _posti,
    nome_leggibile,
    profilo_con_shadowbroker,
)

logger = logging.getLogger(__name__)

LEVA = "ODYSSEUS_RIFLESSI_PREFETCH"

# Tetto complessivo dall'avvio del prefetch all'inizio del primo giro.
TETTO_S = 1.5
# Il decisore ha meno tempo: senza la sua risposta il lessico vale da solo.
TETTO_DECISORE_S = 0.8

# Quali strumenti puo' anticipare, e quali il decisore da solo (senza argomenti).
# Fuori `osint_situazione`: dichiarato in sola lettura, ma consuma gli avvisi del
# watchdog; se il risultato si scarta (tetto, veto, profilo) gli avvisi sono persi.
PREFETCHABILI = frozenset({"fin_mercati", "osint_notizie"})
SOLO_DECISORE = frozenset({"fin_mercati"})

# Finnhub: margine sul residuo e tetto proprio del prefetch.
MARGINE_FINNHUB = 8
QUOTE_AL_MINUTO = 10


def leva_attiva() -> bool:
    return os.getenv(LEVA, "0").strip() == "1"


def _tetto() -> float:
    try:
        return max(0.0, float(os.getenv("ODYSSEUS_RIFLESSI_PREFETCH_TETTO", "") or TETTO_S))
    except ValueError:
        return TETTO_S


# ── candidato ────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Candidato:
    strumento: str
    argomenti: Dict[str, Any] = field(hash=False)
    origine: str = "lessico"        # "lessico" | "decisore"
    motivo: str = ""

    @property
    def arguments(self) -> str:
        """Gli argomenti come li scrive llama.cpp nelle tool_calls: JSON compatto."""
        return json.dumps(self.argomenti, ensure_ascii=False, separators=(",", ":"))


# ── dizionari ────────────────────────────────────────────────────────────

def _indice_titoli() -> Dict[str, str]:
    out: Dict[str, str] = {}
    for comparti in ALBERO_TITOLI.values():
        for nomi in comparti.values():
            for nome, sym in nomi.items():
                out.setdefault(nome, sym)
    return out


_TITOLI = _indice_titoli()
_TITOLI_RE = re.compile(
    r"(?<!\w)("
    + "|".join(r"\s+".join(re.escape(p) for p in k.split())
               for k in sorted(_TITOLI, key=len, reverse=True))
    + r")(?!\w)"
)
# Simboli scritti come tali dall'utente (AAPL, LDO.MI). Le coppie Binance no:
# nessuno scrive BINANCE:BTCUSDT, si scrive bitcoin o BTC (che sta fra i nomi).
_SIMBOLI = frozenset(NOMI) | frozenset(s for s in _TITOLI.values() if ":" not in s)
_TICKER_RE = re.compile(r"(?<![\w.:$])\$?([A-Z][A-Z0-9]{1,7}(?:\.[A-Z]{1,2})?)(?![\w.])")
# Simboli che sono anche parole o prodotti (processori ARM, la meta): come i marchi.
_TICKER_MARCHIO = frozenset({"ARM", "META"})

# Nomi che sono SOLO titoli di borsa: basta una domanda di prezzo.
# Le banche no: "quanto costa il conto Unicredit" e' un prodotto.
_NETTI = frozenset({
    "stellantis", "palantir", "fincantieri", "prysmian", "stmicroelectronics", "tenaris",
    "saipem", "snam", "rheinmetall", "bae systems", "dassault aviation", "safran",
    "asml", "lvmh", "alphabet", "lockheed martin", "lockheed", "raytheon", "northrop grumman",
    "northrop", "general dynamics", "l3harris", "leonardo drs", "ftse mib",
})
# Persone, squadre, parole comuni: serve il lessico di borsa esplicito.
_SOLO_BORSA = frozenset({"leonardo", "ferrari", "generali", "intesa", "meta", "tim", "terna",
                         "shell", "sap", "poste italiane", "unipol"})
# Parole comuni: valgono solo scritte con la maiuscola (come Mosca e Mali).
_MAIUSCOLA = frozenset({"generali", "intesa", "meta", "tim", "terna", "shell", "sap"})
# Tutti gli altri nomi sono marchi (Apple, Tesla, Nvidia, Eni...): "prezzo di
# una Tesla" e "quanto costa Netflix" sono prodotti, non azioni. Per loro vale
# il lessico di borsa, oppure "quanto sta X" / "X e' in calo" attaccati al nome.


@dataclass(frozen=True)
class _Titolo:
    inizio: int          # posizione nel testo normalizzato (-1 per un ticker)
    fine: int
    simbolo: str
    argomento: str       # come lo passerebbe il modello: "Leonardo", "AAPL"
    classe: str          # cripto | ticker | netto | solo_borsa | marchio
    testo: str           # la chiave normalizzata o il ticker


def _titoli(normale: str, originale: str) -> List[_Titolo]:
    fuori: List[_Titolo] = []
    for m in _TITOLI_RE.finditer(normale):
        chiave = re.sub(r"\s+", " ", m.group(1))
        if chiave in _MAIUSCOLA and not re.search(
            rf"(?<!\w)(?:{re.escape(chiave.capitalize())}|{re.escape(chiave.upper())})(?!\w)", originale
        ):
            continue
        sym = _TITOLI[chiave]
        if sym.startswith("BINANCE:"):
            classe = "cripto"
        elif chiave in _NETTI:
            classe = "netto"
        elif chiave in _SOLO_BORSA:
            classe = "solo_borsa"
        else:
            classe = "marchio"
        fuori.append(_Titolo(m.start(), m.end(), sym, nome_leggibile(chiave), classe, chiave))
    for m in _TICKER_RE.finditer(originale):
        tok = m.group(1)
        if tok not in _SIMBOLI or (len(tok) < 3 and "." not in tok):
            continue
        if tok.lower() in _TITOLI:
            # RTX, AMD: anche nomi di prodotti (una RTX 4090, un AMD Ryzen).
            # Vale la classe del nome, gia' trovata sopra.
            continue
        classe = "marchio" if tok in _TICKER_MARCHIO else "ticker"
        fuori.append(_Titolo(-1, -1, tok, tok, classe, tok.lower()))
    return fuori


# ── lessico ──────────────────────────────────────────────────────────────
# Tutto sul testo normalizzato (minuscolo, senza accenti: "è" diventa "e").

# Chi rinuncia agli strumenti lo dice: nessun prefetch.
_RINUNCIA = re.compile(
    r"(?<!\w)(?:senza (?:cercare|usare|consultare|strumenti|internet|tool)"
    r"|non (?:cercare|controllare|consultare|usare (?:gli )?strumenti|serve cercare)"
    r"|a memoria|dalla tua memoria|without (?:searching|tools))(?!\w)"
)
# Chi chiede anche schermo, note, file, posta o mappa: il risultato esterno
# anticipato armerebbe il cancello di sicurezza PRIMA di quella lettura privata,
# che diventerebbe una richiesta di approvazione. Nessun prefetch.
_ALTRA_AZIONE = re.compile(
    r"(?<!\w)(?:schermo|screenshot|finestra|nota|note|appunti|file|cartella|documento|documenti"
    r"|allegat[oi]|e-?mail|posta|calendario|agenda|promemoria|mappa|desktop|clipboard|portafoglio)(?!\w)"
)

# Lessico di borsa: vale ovunque nel messaggio.
# "azioni" da sola no: in italiano sono anche le azioni di un governo o di
# un'azienda; vale solo attaccata al nome ("azioni Tesla", "azioni di Meta").
_BORSA = re.compile(
    r"(?<!\w)(?:bors[ae]|piazza affari|wall street|nasdaq|dow jones|listino|azionari[oa]"
    r"|quotazion[ei]|quotat[oa]|ticker|capitalizzazione|market cap|stocks?|share price|stock price)(?!\w)"
)
# Domande di prezzo generiche: bastano per cripto, ticker e nomi "netti".
_PREZZO = re.compile(
    r"(?<!\w)(?:(?:a )?quanto (?:sta|stanno|vale|valgono|quota|quotano|scambia|tratta|costa|costano)"
    r"|prezz[oi]|valore|quotazion[ei]"
    r"|come (?:sta|va|vanno|stanno|si muove|si muovono|sta andando|e andat[oa]|e messa|e messo)"
    r"|sale o scende|scende o sale|in (?:rialzo|ribasso|calo|salita|discesa|perdita|crescita)"
    r"|(?:sta|stanno) (?:salendo|scendendo|crollando|volando)|ha chiuso|chiusura|apertura"
    r"|how much|price)(?!\w)"
)
_ART = r"(?:(?:il|lo|la|i|gli|le) |l')?"
_TEMPO = r"(?: (?:oggi|adesso|ora|al momento|stamattina|in questo momento))?"


def _nome_re(chiave: str) -> str:
    return r"\s+".join(re.escape(p) for p in chiave.split())


def _attaccate_borsa(normale: str, chiave: str) -> bool:
    """Lessico di borsa attaccato al nome: "il titolo Leonardo", "azioni Tesla"."""
    e = _nome_re(chiave)
    return bool(re.search(rf"(?<!\w)(?:titol[oi]|azion[ei]) (?:di |del |della |dell')?{e}(?!\w)", normale))


def _attaccate_prezzo(normale: str, chiave: str) -> bool:
    """Domande di quotazione attaccate al nome: valgono anche per i marchi.
    "quanto sta Nvidia", "Nvidia quanto sta", "Nvidia oggi e' in calo"."""
    e = _nome_re(chiave)
    forme = (
        rf"(?<!\w)(?:a )?quanto (?:sta|stanno|quota|quotano|scambia|tratta){_TEMPO} {_ART}{e}(?!\w)",
        rf"(?<!\w){e}{_TEMPO} (?:a )?quanto (?:sta|stanno|quota|quotano)(?!\w)",
        rf"(?<!\w){e}{_TEMPO} (?:sale o scende|scende o sale"
        rf"|(?:e'?|sono|va|vanno) in (?:rialzo|ribasso|calo|salita|discesa|perdita|crescita)"
        rf"|(?:sta|stanno) (?:salendo|scendendo|crollando))(?!\w)",
    )
    return any(re.search(f, normale) for f in forme)


# Domande che non chiedono un prezzo di adesso, anche se ne nominano uno.
_NON_QUOTA = re.compile(
    r"(?<!\w)(?:cos'e|cosa e|che cos'e|cosa significa|che significa|cosa vuol dire|significato"
    r"|definizione|spiega(?:mi|ci|re)?|chi e|chi era|chi sono|chi ha fondato|fondat(?:o|a|ore|rice)"
    r"|storia|come funziona|nel (?:19|20)\d\d|anni fa|previsione|previsioni|prevedi|target"
    r"|arrivera|conviene|dovrei (?:comprare|vendere)|consigli(?:ami|o)?"
    r"|azioni legali|azione legale|class action)(?!\w)"
)
# Riferimenti indiretti: "l'azienda che produce i chip per Apple", "il
# fornitore di Ferrari". Il titolo nominato non e' quello chiesto.
_INDIRETTO = re.compile(
    r"(?<!\w)(?:(?:azienda|aziende|societa|ditta|ditte|impresa|imprese|gruppo) che(?!\w)"
    r"|(?:fornitor[ei]|concorrent[ei]|rival[ei]|client[ei]|partner|controllat[ae]|filial[ei])"
    r" (?:(?:di|del|della|dello|dei|degli|delle)(?!\w)|d'|dell'))"
)
# Nomi propri che il lessico non conosce (Toyota, Supermicro, Cook): la domanda
# puo' riguardare loro, e il titolo del dizionario sarebbe quello sbagliato.
# Parola con maiuscola iniziale e almeno una minuscola, non a inizio frase.
_PAROLA_MAIUSCOLA = re.compile(r"(?<!\w)[A-ZÀ-ÖØ-Þ][^\W_]*")
_INIZIO_FRASE = re.compile(r"(?:^|[.!?:;\n])[\s\"'«“(\[-]*$")
_NOMI_AMMESSI = frozenset({"vergilius", "euro", "dollaro", "dollari"})


def _altri_nomi_propri(normale: str, originale: str, titoli: List[_Titolo]) -> bool:
    noti = set(_NOMI_AMMESSI)
    for t in titoli:
        noti.update(t.testo.split())
    for m in _BORSA.finditer(normale):
        noti.update(m.group(0).split())
    for m in _PAROLA_MAIUSCOLA.finditer(originale):
        parola = m.group(0)
        if parola.isupper() or _INIZIO_FRASE.search(originale[:m.start()]):
            continue
        if _normalizza(parola) not in noti:
            return True
    return False
# Prezzo scritto dall'utente: e' un conto (`calcola`), salvo che chieda anche adesso.
_PREZZO_DATO = re.compile(r"\d+(?:[.,]\d+)*\s?(?:€|euro|eur|\$|dollar[oi]|usd)(?!\w)|(?:€|\$)\s?\d")
_ADESSO = re.compile(
    r"(?<!\w)(?:oggi|adesso|ora|attual\w*|in questo momento|al momento|stamattina|stasera"
    r"|in tempo reale|live)(?!\w)"
)


def _quotazione(normale: str, originale: str) -> Optional[Candidato]:
    titoli = _titoli(normale, originale)
    if not titoli or len({t.simbolo for t in titoli}) != 1:
        return None
    if _NON_QUOTA.search(normale):
        return None
    # Un solo nome nel messaggio e una sola richiesta: con un luogo ("la borsa
    # di Mosca"), un nome ignoto, un riferimento indiretto o anche le notizie,
    # il titolo trovato puo' non essere quello chiesto. Decide LFM.
    if (_posti(normale, originale) or _INDIRETTO.search(normale) or _NOTIZIE.search(normale)
            or _altri_nomi_propri(normale, originale, titoli)):
        return None
    if _PREZZO_DATO.search(normale) and not _ADESSO.search(normale):
        return None
    borsa = bool(_BORSA.search(normale)) or any(_attaccate_borsa(normale, t.testo) for t in titoli)
    prezzo_attaccato = any(_attaccate_prezzo(normale, t.testo) for t in titoli)
    classi = {t.classe for t in titoli}
    if classi & {"cripto", "ticker", "netto"}:
        ok = borsa or prezzo_attaccato or bool(_PREZZO.search(normale))
    elif "solo_borsa" in classi:
        # "Leonardo" e "Ferrari" sono anche una persona e una squadra: solo il
        # lessico di borsa, non "quanto sta" o "e' in calo".
        ok = borsa
    else:
        ok = borsa or prezzo_attaccato
    if not ok:
        return None
    # Un ticker scritto come tale vince sul nome: e' quello che userebbe il modello.
    scelto = next((t for t in titoli if t.classe == "ticker"), titoli[0])
    return Candidato("fin_mercati", {"titolo": scelto.argomento}, "lessico",
                     f"quotazione {scelto.simbolo}")


_NOTIZIE = re.compile(r"(?<!\w)(?:ultime notizie|notizie|news|novita|aggiornamenti)(?!\w)")
_RIEMPITIVI_NOTIZIE = frozenset({
    "su", "sul", "sulla", "sullo", "sull'", "sui", "sugli", "sulle",
    "di", "del", "della", "dello", "dell'", "dei", "degli", "delle", "d'",
    "da", "dal", "dalla", "dallo", "dall'", "dai", "dagli", "dalle",
    "riguardo", "per", "in", "a", "ci", "sono", "c'e", "ce", "ne",
    "recenti", "fresche", "importanti", "principali", "ultime",
    "il", "lo", "la", "l'", "i", "gli", "le",
    "the", "on", "about", "from", "of", "any", "latest",
})
_MAX_RIEMPITIVI = 4
# Una finestra di tempo esplicita cambia gli argomenti (giorni): decide LFM.
_FINESTRA = re.compile(
    r"(?<!\w)(?:ultim[ie] (?:\w+ )?(?:giorni|settimane|ore|mesi)|nelle ultime|negli ultimi"
    r"|questa settimana|questo mese|settimana scorsa|mese scorso|ieri|l'altro ieri)(?!\w)"
)
# Dopo il nome solo la fine, la punteggiatura o un "oggi": "Leonardo da Vinci" no.
_CODA_NOTIZIE = re.compile(
    r"\s*(?:$|[?.!,;:]|(?:oggi|adesso|di oggi|recenti|ultimamente|stamattina|per favore|grazie|please)(?!\w))"
)
# Dopo la coda niente altra richiesta: "notizie su Nvidia? quanto e' salita
# oggi?" chiede anche un prezzo, e il prefetch farebbe saltare quella chiamata.
_FINE_NOTIZIE = re.compile(r"[\s?.!,;:]*(?:(?:grazie|per favore|please)[\s?.!,;:]*)?")
# Il filtro del soggetto in briefing.notizie cerca ogni parola del nome come
# pezzo di testo: un nome corto, comune o di piu' parole pesca notizie estranee
# ("eni" in Armenia, "tim" in Times, "intel" in intelligence, "italiane" in
# Poste Italiane). Per questi titoli niente prefetch delle notizie.
_SOGGETTI_RUMOROSI = frozenset({"intel"})


def _soggetto_preciso(chiave: str) -> bool:
    return (" " not in chiave and len(chiave) >= 4 and chiave not in _MAIUSCOLA
            and chiave not in _SOGGETTI_RUMOROSI)


def _solo_riempitivi(tratto: str) -> bool:
    if not re.fullmatch(r"[\w\s']*", tratto):
        return False
    parole = re.findall(r"\w+'?|'", tratto)
    return len(parole) <= _MAX_RIEMPITIVI and all(p in _RIEMPITIVI_NOTIZIE for p in parole)


def _entita(normale: str, originale: str) -> List[Tuple[int, int, str, str, str]]:
    """(inizio, fine, tipo, chiave, argomento) di luoghi e titoli, in ordine."""
    fuori = [(i, f, "luogo", k, nome_leggibile(k)) for i, f, k in _posti(normale, originale)]
    for t in _titoli(normale, originale):
        if t.classe != "ticker":
            fuori.append((t.inizio, t.fine, "soggetto", t.testo, t.argomento))
    return sorted(fuori)


def _notizie(normale: str, originale: str) -> Optional[Candidato]:
    if _FINESTRA.search(normale):
        return None
    entita = _entita(normale, originale)
    if len({e[3] for e in entita}) != 1:
        return None
    for m in _NOTIZIE.finditer(normale):
        for inizio, fine, tipo, chiave, arg in entita:
            if inizio < m.end():
                continue
            coda = _CODA_NOTIZIE.match(normale, fine)
            if (_solo_riempitivi(normale[m.end():inizio]) and coda
                    and _FINE_NOTIZIE.fullmatch(normale, coda.end())
                    and (tipo == "luogo" or _soggetto_preciso(chiave))):
                return Candidato("osint_notizie", {tipo: arg}, "lessico", f"notizie {tipo} {chiave}")
            break
    return None


def riconosci(messaggio: Any) -> Optional[Candidato]:
    """Il candidato del LESSICO, o None. Nessuna rete, nessun modello."""
    if not isinstance(messaggio, str):
        return None
    grezzo = messaggio.strip()
    if not grezzo or len(grezzo) > LUNGHEZZA_MASSIMA or grezzo.startswith("/"):
        return None
    t = _normalizza(grezzo)
    if _RINUNCIA.search(t) or _ALTRA_AZIONE.search(t):
        return None
    return _quotazione(t, grezzo) or _notizie(t, grezzo)


# Domande a cui il decisore puo' dare uno strumento senza argomenti: senza una
# di queste parole non lo si disturba (mezzo secondo di GPU risparmiato, e fino
# a 0,8 s di attesa prima del giro 1). Solo mercati: `osint_situazione` non si
# anticipa piu', le parole del quadro mondiale non avrebbero esito.
_MERITA_DECISORE = re.compile(
    r"(?<!\w)(?:mercat[io]|bors[ae]|classifica|finanz\w*|economi\w*)(?!\w)"
)


def merita_decisore(messaggio: Any) -> bool:
    if not isinstance(messaggio, str):
        return False
    grezzo = messaggio.strip()
    if not grezzo or len(grezzo) > LUNGHEZZA_MASSIMA or grezzo.startswith("/"):
        return False
    t = _normalizza(grezzo)
    return not _RINUNCIA.search(t) and bool(_MERITA_DECISORE.search(t))


def ha_entita(messaggio: Any) -> bool:
    if not isinstance(messaggio, str):
        return False
    grezzo = messaggio.strip()
    t = _normalizza(grezzo)
    return bool(_entita(t, grezzo)) or any(x.classe == "ticker" for x in _titoli(t, grezzo))


def candidato_dal_voto(voto: Any, soglia: float, messaggio: Any) -> Optional[Candidato]:
    """Il decisore da solo: solo strumenti senza argomenti, solo sopra soglia,
    e mai se il messaggio nomina un luogo o un titolo (la domanda e' specifica
    e il lessico non l'ha capita: meglio LFM)."""
    if voto is None or getattr(voto, "confidenza", 0.0) < soglia:
        return None
    strumento = getattr(voto, "strumento", None)
    if strumento not in SOLO_DECISORE or ha_entita(messaggio):
        return None
    return Candidato(strumento, {}, "decisore", f"{voto.lettera} p={voto.confidenza:.2f}")


def veto(candidato: Candidato, voto: Any, soglia: float) -> bool:
    """Il decisore sicuro (sopra soglia) di un'altra scelta ferma il lessico."""
    if voto is None or getattr(voto, "confidenza", 0.0) < soglia:
        return False
    return getattr(voto, "strumento", None) != candidato.strumento


# ── sola lettura e Finnhub ───────────────────────────────────────────────

def sola_lettura(strumento: str, contenuto: Any = None) -> bool:
    from src.tool_capabilities import ToolEffect, capabilities_for_action
    caps = capabilities_for_action(strumento, contenuto)
    lettura = {ToolEffect.READ_PUBLIC, ToolEffect.BROKERED_NETWORK_READ}
    return bool(caps.known and caps.effects and set(caps.effects) <= lettura)


_quote_recenti: "collections.deque[float]" = collections.deque()


def _finnhub_permette() -> bool:
    try:
        from src.shadowbroker.finanza import budget_finnhub
        b = budget_finnhub()
    except Exception:  # noqa: BLE001
        b = None
    if b is not None and b[1] < 60.0 and b[0] < MARGINE_FINNHUB:
        logger.info("[prefetch] Finnhub al margine (%d residue): niente quotazione anticipata", b[0])
        return False
    try:
        tetto = int(os.getenv("ODYSSEUS_RIFLESSI_PREFETCH_QUOTE_MINUTO", "") or QUOTE_AL_MINUTO)
    except ValueError:
        tetto = QUOTE_AL_MINUTO
    ora = time.monotonic()
    while _quote_recenti and ora - _quote_recenti[0] > 60.0:
        _quote_recenti.popleft()
    if len(_quote_recenti) >= tetto:
        logger.info("[prefetch] %d quotazioni anticipate nell'ultimo minuto: basta", tetto)
        return False
    _quote_recenti.append(ora)
    return True


# ── esecuzione ───────────────────────────────────────────────────────────

@dataclass
class Pronto:
    """Il risultato pronto da inserire: stessi pezzi di una chiamata vera."""
    strumento: str
    arguments: str
    desc: str
    result: Dict[str, Any]
    origine: str
    motivo: str
    voto: Optional[str] = None
    ms: int = 0


async def _esegui(candidato: Candidato, *, session_id: Any, owner: Any, tool_policy: Any,
                  disabilitati: Iterable[str]) -> Optional[Tuple[str, Dict[str, Any]]]:
    """Stessa strada di una chiamata del modello: blocco dal convertitore
    nativo, `execute_tool_block` con un contesto di sicurezza nuovo."""
    from src.tool_capabilities import ToolRunSecurityContext
    from src.tool_execution import execute_tool_block
    from src.tool_schemas import function_call_to_tool_block
    blocco = function_call_to_tool_block(candidato.strumento, candidato.arguments)
    if blocco is None or blocco.tool_type != candidato.strumento:
        return None
    if not sola_lettura(blocco.tool_type, blocco.content):
        return None
    return await execute_tool_block(
        blocco,
        session_id=session_id,
        disabled_tools=set(disabilitati or ()),
        owner=owner,
        tool_policy=tool_policy,
        security_context=ToolRunSecurityContext(),
    )


def _ignora_esito(task: "asyncio.Future") -> None:
    if not task.cancelled():
        task.exception()


async def _attendi(task: Optional["asyncio.Future"], attesa: float) -> Any:
    if task is None:
        return None
    if not task.done():
        if attesa <= 0:
            return None
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=attesa)
        except (asyncio.TimeoutError, Exception):  # noqa: BLE001
            return None
    if task.cancelled() or task.exception() is not None:
        return None
    return task.result()


class Prefetch:
    """Un prefetch partito all'inizio della rotta; `esito()` lo chiede il loop
    agente subito prima del primo giro."""

    def __init__(self, messaggio: str, candidato: Optional[Candidato],
                 decisore: Optional["asyncio.Future"],
                 avvia_strumento: Callable[[Candidato], "asyncio.Future"],
                 *, inizio: float, tetto: float, soglia: float):
        self.messaggio = messaggio
        self.candidato = candidato
        self._decisore = decisore
        self._avvia_strumento = avvia_strumento
        self.inizio = inizio
        self.tetto = tetto
        self.soglia = soglia
        self._strumento: Optional["asyncio.Future"] = None
        self._chiuso = False
        if decisore is not None:
            decisore.add_done_callback(_ignora_esito)
        if candidato is not None:
            self._avvia(candidato)
        elif decisore is not None:
            # Il candidato del decisore parte appena arriva il voto, non quando
            # il loop arriva al giro 1: con una rotta lenta il dato fa in tempo.
            decisore.add_done_callback(self._al_voto)

    def _avvia(self, candidato: Candidato) -> None:
        self._strumento = self._avvia_strumento(candidato)
        self._strumento.add_done_callback(_ignora_esito)

    def _al_voto(self, fut: "asyncio.Future") -> None:
        if self._chiuso or self._strumento is not None or fut.cancelled() or fut.exception() is not None:
            return
        candidato = candidato_dal_voto(fut.result(), self.soglia, self.messaggio)
        if candidato is not None:
            self._avvia(candidato)

    async def esito(self) -> Optional[Pronto]:
        try:
            return await self._esito()
        finally:
            # Da qui il dato non serve piu': un voto tardivo non fa partire
            # nulla e uno strumento ancora in corsa si annulla.
            self._chiuso = True
            if self._strumento is not None and not self._strumento.done():
                self._strumento.cancel()

    async def _esito(self) -> Optional[Pronto]:
        ciclo = asyncio.get_running_loop()
        scadenza = self.inizio + self.tetto
        voto = None
        if self._decisore is not None:
            fine_decisore = min(scadenza, self.inizio + TETTO_DECISORE_S)
            voto = await _attendi(self._decisore, fine_decisore - ciclo.time())
        testo_voto = (f"{voto.lettera}/{voto.strumento or 'nessuno'} p={voto.confidenza:.2f}"
                      if voto is not None else None)
        candidato = self.candidato
        if candidato is not None:
            if veto(candidato, voto, self.soglia):
                logger.info("[prefetch] %s vetato dal decisore (%s)", candidato.motivo, testo_voto)
                return None
        else:
            candidato = candidato_dal_voto(voto, self.soglia, self.messaggio)
            if candidato is None:
                if voto is not None:
                    logger.info("[prefetch] decisore %s: niente da anticipare", testo_voto)
                return None
            if self._strumento is None:
                # Voto appena letto, callback non ancora girata: si parte solo
                # se il tetto non e' gia' passato, altrimenti sarebbe lavoro buttato.
                if ciclo.time() >= scadenza:
                    logger.info("[prefetch] %s: tetto gia' passato, fa LFM", candidato.motivo)
                    return None
                self._avvia(candidato)
        fatto = await _attendi(self._strumento, scadenza - ciclo.time())
        ms = int((ciclo.time() - self.inizio) * 1000)
        if not fatto:
            logger.info("[prefetch] %s: dato non arrivato entro %.1f s, fa LFM", candidato.motivo, self.tetto)
            return None
        desc, result = fatto
        from src.tool_capabilities import tool_result_is_successful
        if not tool_result_is_successful(result):
            logger.info("[prefetch] %s: risultato con errore, fa LFM", candidato.motivo)
            return None
        logger.info("[prefetch] %s pronto in %d ms (%s, decisore %s)",
                    candidato.motivo, ms, candidato.origine, testo_voto)
        return Pronto(candidato.strumento, candidato.arguments, desc, result,
                      candidato.origine, candidato.motivo, testo_voto, ms)


def avvia(messaggio: Any, *, profilo: str = "Generale", modello: Any = None,
          endpoint_url: Any = None, session_id: Any = None, owner: Any = None,
          tool_policy: Any = None, disabilitati: Optional[Iterable[str]] = None) -> Optional[Prefetch]:
    """Parte subito se le regole lo consentono; None altrimenti. Non blocca:
    decisore e strumento girano in task mentre la rotta prepara il contesto.
    Va chiamata dentro il ciclo di eventi della rotta."""
    if not leva_attiva() or not profilo_con_shadowbroker() or not isinstance(messaggio, str):
        return None
    try:
        ciclo = asyncio.get_running_loop()
    except RuntimeError:
        return None
    try:
        spenti = set(disabilitati or ())
    except TypeError:
        return None

    def _permesso(strumento: str) -> bool:
        if strumento in spenti or strumento not in PREFETCHABILI:
            return False
        try:
            return not (tool_policy is not None and tool_policy.blocks(strumento))
        except Exception:  # noqa: BLE001
            return False

    candidato = riconosci(messaggio)
    if candidato is not None and not _permesso(candidato.strumento):
        candidato = None
    if (candidato is not None and candidato.strumento == "fin_mercati"
            and candidato.argomenti.get("titolo") and not _finnhub_permette()):
        candidato = None

    from src.shadowbroker import system_one
    usa_decisore = (
        system_one.modello_ammesso(modello)
        and system_one.base_locale(endpoint_url) is not None
        and (candidato is not None or merita_decisore(messaggio))
    )
    if candidato is None and not usa_decisore:
        return None
    decisore = None
    if usa_decisore:
        decisore = ciclo.create_task(asyncio.to_thread(
            system_one.decidi_strumento, profilo, messaggio,
            endpoint_url=endpoint_url, modello=modello, timeout=TETTO_DECISORE_S,
        ))

    def _avvia_strumento(c: Candidato) -> "asyncio.Future":
        if not _permesso(c.strumento):
            fut = ciclo.create_future()
            fut.set_result(None)
            return fut
        return ciclo.create_task(_esegui(c, session_id=session_id, owner=owner,
                                         tool_policy=tool_policy, disabilitati=spenti))

    logger.info("[prefetch] avvio: lessico=%s decisore=%s",
                candidato.motivo if candidato else "-", "si" if decisore else "no")
    return Prefetch(messaggio, candidato, decisore, _avvia_strumento,
                    inizio=ciclo.time(), tetto=_tetto(), soglia=system_one.soglia())
