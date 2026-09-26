"""Riflesso mappa: centra la mappa PRIMA del giro di LFM.

Fase 1, punto 10 del piano riflessi (26 set 2026). Un giro di LFM costa 5-45 s;
"mostrami il Mar Rosso" non ha bisogno del modello per decidere dove guardare.
Se il messaggio dell'utente contiene un luogo del dizionario `POSTI` E un
intento di mappa esplicito, la mappa si centra subito (`map_focus` sul canale
OpenClaw, lo stesso comando di `osint_mappa centra`) e il browser apre il
pannello come quando il modello la muove.

Regole, tutte in codice e non affidate a un modello:
  * solo luoghi del dizionario: niente rete, niente geocoder esterno;
  * solo con intento mappa esplicito ("mappa", "mostrami X", "centra",
    "zoom su", "dov'e' X"); il luogo da solo non basta ("che tempo fa a Gaza");
  * mai nel profilo senza ShadowBroker (`vergilius-chat`);
  * mai con la leva `ODYSSEUS_RIFLESSI_MAPPA=0` (predefinita 1: e' solo vista);
  * silenzioso se ShadowBroker non risponde: un tentativo, tetto corto.

E' SOLA VISTA: sposta la telecamera del cruscotto, non accende livelli, non
scrive note. Per questo il proprietario l'ha voluta senza approvazione (vedi
`_VIEW_ONLY_ACTIONS` in src/tool_capabilities.py). Il modello riceve una riga
in coda al turno (mai nel prefisso: romperebbe la cache KV) che gli dice che
la mappa e' gia' centrata; se la ricentra comunque, e' innocuo.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src.shadowbroker.geo import POSTI

logger = logging.getLogger(__name__)

LEVA = "ODYSSEUS_RIFLESSI_MAPPA"
PROFILO_SENZA_SHADOWBROKER = "vergilius-chat"

# Stesso zoom predefinito di `osint_mappa centra`.
ZOOM = 6.0
# Tetto della chiamata a ShadowBroker: un colpo solo, poi silenzio.
TETTO_S = 2.0
# Messaggi lunghi (testo incollato, articoli) non sono comandi di mappa.
LUNGHEZZA_MASSIMA = 400

# Nomi di POSTI che sono anche parole comuni: valgono solo scritti con la
# maiuscola ("una mosca", "i mali del mondo" non sono Mosca e il Mali).
_AMBIGUI = frozenset({"mosca", "mali"})

_APOSTROFI = str.maketrans({"’": "'", "‘": "'", "`": "'", "´": "'"})

# ── lessico ──────────────────────────────────────────────────────────────
# Tutto sul testo normalizzato: minuscolo, senza accenti, apostrofo dritto,
# spazi singoli, e le varianti di "dov'e'" ridotte a una.

# Intento FORTE: basta che nel messaggio ci sia anche un luogo, ovunque.
_FORTE = re.compile(
    r"(?<!\w)(?:"
    # "mappa", "mappe", ma non la mappa concettuale o quella del tesoro
    r"mapp[ae](?!\w)(?!\s+(?:concettual|mental|del\s+tesoro|dei\s+concetti|"
    r"stradal|astral|stellar|genetic|catastal|del\s+sito))"
    r"|cartin[ae](?!\w)"
    # "centra", "centrami", "centrare": non "che centra" / "non centra"
    # (il c'entra scritto male) e non "centrale"
    r"|(?<!che )(?<!cosa )(?<!non )centra(?:re|mi|la|lo|le|li)?(?!\w)"
    # "zoom su", "zooma sulla", "zoom in on": non "call su Zoom con"
    r"|zoom(?:a|ma|are)?\s+(?:(?:su|sul|sulla|sullo|sui|in|on|to|into)(?!\w)|sull')"
    # inglese: "on the map", "map of"; non "mind map", "roadmap"
    r"|(?<!mind )(?<!road )(?<!site )(?<!heat )maps?(?!\w)"
    r"|cent(?:er|re)\s+(?:on|the\s+map)(?!\w)"
    r")"
)

# Intento DEBOLE: il luogo deve seguire subito, con in mezzo solo parole vuote
# ("mostrami il Mar Rosso" si', "mostrami le notizie su Gaza" no).
_DEBOLE = re.compile(
    r"(?<!\w)(?:"
    r"mostra(?:mi|ci|melo|mela|meli|mele|celo|cela)"
    # "Mostra Gaza" solo a inizio frase, e non "Mostra di Roma" (l'esposizione)
    r"|(?:^|(?<=[.!?;:] ))mostra(?!\s+d(?:i|el|ella|ello|ell'|ei|egli|elle|')(?!\w))"
    r"|fa(?:mmi|cci|i)\s+vedere"
    r"|dov'e|dove\s+(?:si\s+trova(?:no)?|sta|stanno|sono)"
    r"|show\s+me|where\s+is|where's|where\s+are"
    r")(?!\w)"
)

_RIEMPITIVI = frozenset({
    "il", "lo", "la", "i", "gli", "le", "l'", "un", "una", "uno", "un'",
    "su", "sul", "sulla", "sullo", "sull'", "sui", "sugli", "sulle",
    "in", "nel", "nella", "nello", "nell'", "nei", "negli", "nelle",
    "a", "al", "alla", "allo", "all'", "ai", "agli", "alle",
    "di", "del", "della", "dello", "dell'", "dei", "degli", "delle", "d'",
    "dove", "dov'", "e", "si", "trova", "trovano", "sta", "stanno", "sono",
    "per", "favore", "zona", "area", "regione",
    "the", "is", "are", "where", "on", "to", "of", "me", "us",
})
_MAX_RIEMPITIVI = 5

# Richieste che non riguardano la mappa di ShadowBroker, o che la escludono.
_NEGATIVI = re.compile(
    r"(?<!\w)(?:"
    r"google\s*maps?|google\s*earth|street\s*view|apple\s*maps?|openstreetmap|waze"
    r"|percors[oi]|itinerari(?:o)?|come\s+(?:ci\s+)?arriv(?:o|are)|navigatore"
    r"|non\s+(?:aprire|apri|aprirmi|mostrare|mostrarmi|mostrarla|centrare|"
    r"spostare|muovere|toccare|usare)"
    r"|senza\s+(?:la\s+)?mappa|niente\s+mappa|no\s+mappa"
    r")(?!\w)"
)

_CHIAVI = sorted(POSTI, key=len, reverse=True)
_POSTI_RE = re.compile(
    r"(?<!\w)("
    + "|".join(r"\s+".join(re.escape(p) for p in k.split()) for k in _CHIAVI)
    + r")(?!\w)"
)
_MINORI = frozenset({"di", "del", "della", "dello", "dei", "degli", "delle"})


def _normalizza(testo: str) -> str:
    t = str(testo or "").translate(_APOSTROFI)
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"\s+", " ", t.lower()).strip()
    # "dov'è", "dov'e'", "dove è", "dov e" -> "dov'e"
    return re.sub(r"(?<!\w)dov(?:e\s+|\s*'\s*|\s+)e(?!\w)'?", "dov'e", t)


def _posti(normale: str, originale: str) -> List[Tuple[int, int, str]]:
    """(inizio, fine, chiave) dei luoghi del dizionario, in ordine."""
    fuori = []
    for m in _POSTI_RE.finditer(normale):
        chiave = re.sub(r"\s+", " ", m.group(1))
        if chiave in _AMBIGUI and not re.search(
            rf"(?<!\w)(?:{chiave.capitalize()}|{chiave.upper()})(?!\w)", originale
        ):
            continue
        fuori.append((m.start(), m.end(), chiave))
    return fuori


def _solo_riempitivi(tratto: str) -> bool:
    if not re.fullmatch(r"[\w\s']*", tratto):
        return False
    parole = re.findall(r"\w+'?|'", tratto)
    return len(parole) <= _MAX_RIEMPITIVI and all(p in _RIEMPITIVI for p in parole)


def nome_leggibile(chiave: str) -> str:
    """'stretto di hormuz' -> 'Stretto di Hormuz'."""
    return " ".join(
        p if p in _MINORI else p[:1].upper() + p[1:] for p in chiave.split()
    )


def riconosci(messaggio: Any) -> Optional[Tuple[str, Tuple[float, float]]]:
    """(chiave di POSTI, (lat, lng)) se il messaggio chiede di vedere un luogo
    noto sulla mappa; None altrimenti. Nessuna rete, nessun modello."""
    if not isinstance(messaggio, str):
        return None
    grezzo = messaggio.strip()
    if not grezzo or len(grezzo) > LUNGHEZZA_MASSIMA or grezzo.startswith("/"):
        return None
    t = _normalizza(grezzo)
    if _NEGATIVI.search(t):
        return None
    posti = _posti(t, grezzo)
    if not posti:
        return None
    if _FORTE.search(t):
        chiave = posti[0][2]
        return chiave, POSTI[chiave]
    for m in _DEBOLE.finditer(t):
        for inizio, _fine, chiave in posti:
            if inizio < m.end():
                continue
            if _solo_riempitivi(t[m.end():inizio]):
                return chiave, POSTI[chiave]
            break
    return None


def leva_attiva() -> bool:
    return os.getenv(LEVA, "1").strip() != "0"


def profilo_con_shadowbroker() -> bool:
    profilo = os.getenv("ODYSSEUS_STARTUP_PROFILE", "").strip().lower()
    return profilo != PROFILO_SENZA_SHADOWBROKER


def riga_contesto(chiave: str) -> str:
    """Testo per il MODELLO (inglese, corto), in coda al turno.

    Tutto minuscolo e con parole scelte: il loop agente legge l'ultimo
    messaggio utente con euristiche a sottostringa. Una parola con maiuscola
    diventa un'entita' che il controllo di ancoraggio pretende negli esiti
    degli strumenti (rilancio a vuoto), "note"/"doc"/"setting" fanno scattare
    gli strumenti di gestione, "again" il ritentativo. Qui nessuna di queste.
    """
    luogo = re.sub(r"\s+", " ", str(chiave or "")).strip().lower()
    return f"[map already centered on {luogo} by the app; no need to center it.]"


def aggiungi_riga_in_coda(messages: List[Dict[str, Any]], riga: str) -> bool:
    """Appende `riga` all'ULTIMO messaggio utente, cioe' in coda al turno.

    Mai nel system (e' il prefisso della cache KV) e mai un messaggio nuovo.
    Il dizionario viene sostituito, non modificato: la storia della sessione
    e gli altri elenchi che lo condividono restano come erano.
    """
    for i in range(len(messages) - 1, -1, -1):
        m = messages[i]
        if not isinstance(m, dict) or m.get("role") != "user":
            continue
        contenuto = m.get("content")
        if isinstance(contenuto, list):
            nuovo: Any = list(contenuto) + [{"type": "text", "text": f"\n\n{riga}"}]
        else:
            nuovo = f"{contenuto or ''}\n\n{riga}"
        messages[i] = {**m, "content": nuovo}
        return True
    return False


def _centra(lat: float, lng: float) -> Any:
    from src.shadowbroker.client import get_client
    return get_client().comando_rapido(
        "map_focus", {"lat": float(lat), "lng": float(lng), "zoom": ZOOM},
        timeout=TETTO_S,
    )


def _ignora_esito(task: "asyncio.Future") -> None:
    # Un riflesso mai atteso non deve lasciare "exception was never retrieved".
    if not task.cancelled():
        task.exception()


class RiflessoMappa:
    """Una centratura partita all'inizio del turno."""

    def __init__(self, chiave: str, lat: float, lng: float, task: "asyncio.Future"):
        self.chiave = chiave
        self.nome = nome_leggibile(chiave)
        self.lat = lat
        self.lng = lng
        self.riuscito = False
        self._task = task
        task.add_done_callback(_ignora_esito)

    async def esito(self, attesa: float = 1.5) -> Optional[Dict[str, Any]]:
        """L'evento per il browser se la centratura e' riuscita, altrimenti
        None (e nessun rumore)."""
        try:
            await asyncio.wait_for(asyncio.shield(self._task), timeout=attesa)
        except asyncio.TimeoutError:
            logger.info("[riflesso-mappa] ShadowBroker lento: niente pannello, niente nota")
            return None
        except Exception as e:
            logger.info("[riflesso-mappa] ShadowBroker non risponde (%s): silenzio",
                        type(e).__name__)
            return None
        self.riuscito = True
        return {"type": "map_reflex", "luogo": self.nome,
                "lat": self.lat, "lng": self.lng}

    def aggiungi_in_coda(self, messages: List[Dict[str, Any]]) -> bool:
        if not self.riuscito:
            return False
        return aggiungi_riga_in_coda(messages, riga_contesto(self.chiave))


def avvia(messaggio: Any, disabilitati: Optional[Iterable[str]] = None) -> Optional[RiflessoMappa]:
    """Parte subito, in un thread, se tutte le regole lo consentono.

    Va chiamata dentro il ciclo di eventi della rotta. Non blocca: la chiamata
    HTTP gira in `asyncio.to_thread` mentre la rotta prepara il contesto.
    """
    if not leva_attiva() or not profilo_con_shadowbroker():
        return None
    try:
        if disabilitati and "osint_mappa" in set(disabilitati):
            return None
    except TypeError:
        return None
    trovato = riconosci(messaggio)
    if trovato is None:
        return None
    chiave, (lat, lng) = trovato
    try:
        ciclo = asyncio.get_running_loop()
    except RuntimeError:
        return None
    task = ciclo.create_task(asyncio.to_thread(_centra, lat, lng))
    logger.info("[riflesso-mappa] centro su %s (%.2f, %.2f) prima del giro del modello",
                chiave, lat, lng)
    return RiflessoMappa(chiave, lat, lng, task)
