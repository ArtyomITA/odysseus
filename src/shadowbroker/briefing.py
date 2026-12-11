"""I briefing: dove Python decide cosa e' importante.

Questo modulo e' il 90% del lavoro. Il modello non sceglie mai cosa conta — lo
riceve gia' deciso, ordinato e con le motivazioni.

Il motivo e' che ShadowBroker **ha gia' calcolato le classifiche**, e sono
migliori di qualunque cosa un 9B possa improvvisare leggendo righe di JSON:

    threat_level     fusione pesata a 7 componenti -> 0-100 + livello + motivi
    correlations     eventi che si sovrappongono in piu' layer, con `drivers`
    tracked_flights  113 aerei su 139 gia' classificati (Plane-Alert, 16.077 velivoli)
    GT analytics     1.641 regioni con probabilita' per dominio e interpretazione
    gdelt            `num_articles` = quanto il mondo ne parla; `goldstein` = quanto e' grave

Ogni briefing dichiara **cosa non ha potuto vedere**. Un layer vuoto per
mancanza di chiave non e' "niente da segnalare": e' un buco, e va detto,
altrimenti il modello afferma con sicurezza che non succede nulla.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src.shadowbroker import geo, sagome, testo as mod_testo
from src.shadowbroker.store import get_store

logger = logging.getLogger(__name__)

# Layer che dovrebbero avere dati; se sono vuoti e' un buco da dichiarare, non
# un "tutto tranquillo". Con il motivo, quando lo conosciamo.
BUCHI_NOTI = {
    "prediction_markets": "mercati predittivi assenti — e pesano il 25% di threat_level, che risulta quindi sottostimato",
    "fishing_activity": "manca la chiave GFW_API_TOKEN",
    "sar_anomalies": "richiede un account NASA Earthdata",
    "cctv": "nessuna telecamera caricata",
    "gps_jamming": "nessuna zona rilevata ora (pesa il 10% di threat_level)",
    "liveuamap": "feed vuoto",
    "financial": "mercati finanziari non caricati",
    "volcanoes": "feed vuoto",
    "ukraine_alerts": "feed allerte aeree vuoto",
}


def _ora() -> datetime:
    return datetime.now(timezone.utc)


def _num(v: Any) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _limite_data(giorni: float) -> str:
    """GDELT usa AAAAMMGG."""
    return (_ora() - timedelta(days=giorni)).strftime("%Y%m%d")


def _pubblicato_dopo(elemento: Dict[str, Any], soglia: datetime) -> Optional[bool]:
    """True/False, oppure None quando la data manca o non si legge.

    None non e' False: un elemento senza data non va escluso in silenzio da una
    finestra temporale — va segnalato.
    """
    p = elemento.get("published")
    if isinstance(p, str) and p:
        try:
            from email.utils import parsedate_to_datetime
            return parsedate_to_datetime(p) >= soglia
        except Exception:
            pass
    ed = elemento.get("event_date")
    if isinstance(ed, (str, int)):
        try:
            return str(ed) >= soglia.strftime("%Y%m%d")
        except Exception:
            pass
    return None


# ── mattoni ──────────────────────────────────────────────────────────────

def _voce_gdelt(e: Dict[str, Any], con_urls: bool = True) -> Dict[str, Any]:
    """Un cluster GDELT ridotto a cio' che serve per rispondere."""
    titoli = mod_testo.titoli_puliti(e.get("_headlines_list") or [], e.get("_urls_list") or [])
    leggibili = [t for t in titoli if t["leggibile"]]
    voce: Dict[str, Any] = {
        "id": e.get("_id"),
        "dove": e.get("name"),
        "articoli": e.get("num_articles"),
        "fonti": e.get("num_sources"),
        "gravita": e.get("goldstein"),      # -10..+10, negativo = conflittuale
        "tono": round(e["avg_tone"], 1) if isinstance(e.get("avg_tone"), (int, float)) else None,
        "data": e.get("event_date"),
        "attori": e.get("actors"),
        "titoli": [t["titolo"] for t in leggibili[:4]],
    }
    if e.get("_km") is not None:
        voce["km"] = e["_km"]
    if con_urls:
        voce["urls"] = [t["url"] for t in titoli[:5]]
    illeggibili = len(titoli) - len(leggibili)
    if illeggibili:
        # Dichiarato, non nascosto: quegli articoli esistono, solo il titolo
        # non e' ricavabile dall'URL.
        voce["titoli_non_ricavabili"] = illeggibili
    return {k: v for k, v in voce.items() if v not in (None, [], "")}


def _voce_volo(e: Dict[str, Any]) -> Dict[str, Any]:
    voce = {
        "id": e.get("_id"),
        "sigla": e.get("callsign") or e.get("registration"),
        "tipo": e.get("model") or e.get("military_type") or e.get("alert_type"),
        "operatore": e.get("alert_operator") or e.get("operator") or e.get("force"),
        "categoria": e.get("alert_category"),
        "tag": e.get("alert_tags"),
        "lat": e.get("lat"), "lng": e.get("lng"),
        "quota_m": round(e["alt"]) if isinstance(e.get("alt"), (int, float)) else None,
        "da": e.get("origin_name"), "a": e.get("dest_name"),
        "in_attesa": e.get("holding") or None,
    }
    if e.get("_km") is not None:
        voce["km"] = e["_km"]
    return {k: v for k, v in voce.items() if v not in (None, [], "", "UNKNOWN")}


def _voce_news(e: Dict[str, Any]) -> Dict[str, Any]:
    voce = {
        "id": e.get("_id"),
        "titolo": e.get("title"),
        "fonte": e.get("source"),
        "quando": e.get("published"),
        "rischio": e.get("risk_score"),
        "oracolo": e.get("oracle_score"),
        "giudizio": e.get("machine_assessment"),
        "url": e.get("link"),
        "in_evidenza": e.get("breaking") or None,
    }
    c = geo.coordinate_di(e)
    if c:
        voce["lat"], voce["lng"] = round(c[0], 3), round(c[1], 3)
    if e.get("_km") is not None:
        voce["km"] = e["_km"]
    return {k: v for k, v in voce.items() if v not in (None, [], "")}


def _buchi(conteggi: Dict[str, int], interessanti: List[str]) -> List[str]:
    fuori = []
    for layer in interessanti:
        if conteggi.get(layer, 0) == 0:
            motivo = BUCHI_NOTI.get(layer)
            fuori.append(f"{layer}: {motivo}" if motivo else f"{layer}: nessun dato ora")
    return fuori


# ── luoghi ───────────────────────────────────────────────────────────────
# Una sola strada per tutti i briefing: `geo.trova_posto` (dizionario, poi
# geocoder di ShadowBroker). Un luogo che non si trova nemmeno cosi' e' un
# errore che dice come recuperare, mai il mondo intero spacciato per locale.
# I testi per il MODELLO sono in inglese.

# Niente coordinate d'esempio: un modello obbediente le copierebbe per
# qualunque posto.
AIUTO_LUOGO = (
    "Call osint_geocode with the English place name, then pass luogo as "
    "'lat,lng' (decimal degrees)."
)


def _posto(luogo: Any, solo_aree: bool = False) -> Optional[geo.Posto]:
    return geo.trova_posto(luogo, rango_massimo=geo.RANGO_AREA if solo_aree else geo.RANGO_LUOGO)


def _raggio(raggio_km: Optional[float], posto: Optional[geo.Posto],
            predefinito: float) -> float:
    """Il raggio chiesto; se manca, quello dell'area (i mari), poi il predefinito."""
    if raggio_km is not None:
        return float(raggio_km)
    if posto is not None and posto.raggio_km:
        return float(posto.raggio_km)
    return float(predefinito)


def _voce_centro(luogo: Any, posto: geo.Posto, raggio_km: float) -> Dict[str, Any]:
    voce: Dict[str, Any] = {"nome": luogo, "lat": posto.lat, "lng": posto.lng,
                            "raggio_km": raggio_km}
    if posto.fonte == "geocoder" and posto.etichetta:
        # Nominatim puo' sbagliare posto: il nome completo lo rende visibile.
        voce["trovato_come"] = posto.etichetta
    if posto.ambiguo:
        voce["ambiguo"] = posto.ambiguo
    return voce


def _luogo_non_trovato(tipo: str, luogo: Any, anche_mondo: bool = False) -> Dict[str, Any]:
    aiuto = AIUTO_LUOGO + (" Omit luogo for the whole world." if anche_mondo else "")
    return {"tipo": tipo,
            "errore": f"place not found, not even by the geocoder: {luogo}",
            "come_recuperare": aiuto}


# ── soggetto: confronto a parola intera ──────────────────────────────────
# Il confronto per pezzo di testo faceva combaciare "mar" con DENMARK, Mark,
# Martyred e "market" (caso Mar Nero, 27 set) ed "eni" con Armenia. Ora ogni
# parola del soggetto deve comparire INTERA, e un soggetto di piu' parole le
# vuole tutte ("Poste Italiane" non e' ogni testo che dice "italiane").

_VUOTE_SOGGETTO = frozenset({
    "di", "del", "della", "dello", "dei", "degli", "delle", "da", "dal", "dalla",
    "in", "nel", "nella", "su", "sul", "sulla", "per", "con", "e", "ed", "il", "lo",
    "la", "le", "gli", "un", "una", "uno", "the", "of", "and", "an", "on", "for",
    "to", "news", "notizie", "novita", "ultime", "latest", "oggi", "today",
})


def _parole_soggetto(soggetto: Any) -> List[str]:
    tutte = re.findall(r"\w+", geo.normalizza(soggetto))
    parole = [p for p in tutte if len(p) >= 2 and p not in _VUOTE_SOGGETTO]
    if not parole:
        parole = [p for p in tutte if len(p) >= 2] or tutte
    return list(dict.fromkeys(parole))


def _filtro_soggetto(parole: List[str]):
    """Funzione testo -> bool: True se TUTTE le parole compaiono intere."""
    schemi = [re.compile(rf"(?<!\w){re.escape(p)}(?!\w)") for p in parole]

    def nomina(*testi: Any) -> bool:
        if not schemi:
            return False
        t = geo.normalizza(" ".join(str(x) for x in testi if x))
        return all(s.search(t) for s in schemi)

    return nomina


# ── eta' dei dati dei layer in movimento ─────────────────────────────────
# Quando un layer si spegne sulla mappa (il preset financial fa `set_layers
# solo`), ShadowBroker ferma il suo fetcher ma `get_layer_slice` continua a
# dare l'ultima istantanea, senza data. `ora_utc` del briefing e' l'ora di
# adesso, non quella dei dati: senza questo controllo voli e navi di mezz'ora
# prima passavano per attuali. L'ora vera sta in `freshness` di /api/health
# (source_timestamps, UTC senza fuso).

_SORGENTI_LAYER: Dict[str, Tuple[str, ...]] = {
    "military_flights": ("military_flights",),
    # tracked_flights non ha una chiave sua: lo riscrivono i due fetcher dei voli.
    "tracked_flights": ("military_flights", "commercial_flights"),
    "ships": ("ships",),
}
# I fetcher dei layer in movimento girano ogni 60 s: oltre 10 minuti il dato
# non e' "adesso".
ETA_MASSIMA_S = 600.0
_FRESCHEZZA_TTL_S = 20.0
_FRESCHEZZA_TIMEOUT_S = 3.0
_freschezza: Dict[str, Any] = {"quando": 0.0, "dati": None}
_freschezza_lock = threading.Lock()


def _freschezza_sorgenti() -> Optional[Dict[str, Any]]:
    """`freshness` di /api/health, o None. Un colpo solo, tetto corto: e' un
    avviso in piu', non deve rallentare ne' far fallire il briefing."""
    ora = time.time()
    with _freschezza_lock:
        if ora - _freschezza["quando"] < _FRESCHEZZA_TTL_S:
            return _freschezza["dati"]
    dati = None
    try:
        from src.shadowbroker.client import get_client
        base = str(get_client().base).rstrip("/")
        with urllib.request.urlopen(f"{base}/api/health",
                                    timeout=_FRESCHEZZA_TIMEOUT_S) as r:
            corpo = json.loads(r.read().decode("utf-8"))
        fr = corpo.get("freshness") if isinstance(corpo, dict) else None
        dati = fr if isinstance(fr, dict) else None
    except Exception as e:
        logger.info("[briefing] eta' dei layer non disponibile: %s", str(e)[:120])
    with _freschezza_lock:
        _freschezza["quando"] = ora
        _freschezza["dati"] = dati
    return dati


def _istante(v: Any) -> Optional[datetime]:
    if not isinstance(v, str) or not v.strip():
        return None
    try:
        d = datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _dati_vecchi(layer_con_dati: Iterable[str]) -> Optional[Dict[str, Any]]:
    """{layer: {ora_dati_utc, minuti_fa}} per i layer in movimento fermi da
    oltre ETA_MASSIMA_S. None se sono freschi o se l'eta' non si puo' sapere."""
    layer = [x for x in dict.fromkeys(layer_con_dati) if x in _SORGENTI_LAYER]
    if not layer:
        return None
    fr = _freschezza_sorgenti()
    if fr is None:
        return None
    adesso = _ora()
    vecchi: Dict[str, Any] = {}
    for nome in layer:
        istanti = [i for i in (_istante(fr.get(k)) for k in _SORGENTI_LAYER[nome]) if i]
        if not istanti:
            vecchi[nome] = {"ora_dati_utc": "unknown"}
            continue
        ultimo = max(istanti)
        eta = (adesso - ultimo).total_seconds()
        if eta > ETA_MASSIMA_S:
            vecchi[nome] = {"ora_dati_utc": ultimo.strftime("%Y-%m-%dT%H:%M:%SZ"),
                            "minuti_fa": int(eta // 60)}
    if not vecchi:
        return None
    vecchi["nota"] = (
        "These layers stopped updating (feed off, e.g. the layer is hidden on the "
        "map): positions are from that time, not now. Say the time in the answer."
    )
    return vecchi


# ── briefing 1: situazione globale ───────────────────────────────────────

def situazione(quanti: int = 8, con_testo: bool = False) -> Dict[str, Any]:
    """"Cosa sta succedendo di importante adesso" / "fammi una classifica".

    Unisce le quattro classifiche gia' calcolate. Il modello riceve numeri e
    motivazioni, non righe grezze da interpretare.
    """
    store = get_store()

    # Un solo giro HTTP a cache fredda. Riepilogo, i quattro layer e la
    # classifica GT sono indipendenti fra loro — nessuno usa il risultato di un
    # altro — quindi partono insieme sul canale batch, che lato ShadowBroker li
    # esegue in parallelo. Se il batch cade, `istantanea` torna da sola alle tre
    # chiamate singole di prima; un singolo comando caduto degrada solo la sua
    # sezione, come prima.
    istantanea = store.istantanea(
        ["gdelt", "threat_level", "correlations", "news"],
        extra=[{"cmd": "gt_top_alerts", "args": {}}],
    )
    conteggi = istantanea["conteggi"]
    dati = istantanea["layer"]
    gt, gt_errore = istantanea["extra"][0]

    fuori: Dict[str, Any] = {"tipo": "situazione_globale", "ora_utc": _ora().isoformat(timespec="seconds")}

    # Livello di minaccia globale — gia' calcolato, motivazioni comprese.
    tl = (dati.get("threat_level") or [{}])[0]
    if tl:
        fuori["minaccia_globale"] = {
            "punteggio": tl.get("score"),
            "livello": tl.get("level"),
            "perche": tl.get("drivers") or [],
            "scala": "0-100; livelli GREEN < BLUE < YELLOW < ORANGE < RED",
        }

    # R4 (correzione 11, u1/c11): "quanti voli e quante navi" e "quante telecamere" chiedevano numeri che questa
    # risposta non aveva: il 2B inventava ("circa 290 voli", u1) o rispondeva "non ho il totale" (c11). I conti per
    # layer del riepilogo (get_summary) escono qui, con la riga che dice cosa e' il livello di allerta.
    conti = {k: conteggi[k] for k in ("commercial_flights", "military_flights", "ships", "satellites",
                                      "cctv", "kiwisdr", "earthquakes") if isinstance(conteggi.get(k), int)}
    if conti:
        fuori["conteggi_layer"] = conti
        fuori["leggi_cosi"] = ("'minaccia_globale.livello' is the global alert level, the answer to 'livello di allerta' "
                               "(GREEN < BLUE < YELLOW < ORANGE < RED): the severity of one weather alert is not it. "
                               "'conteggi_layer' is how many items each layer holds right now, from the live summary: "
                               "say THESE numbers for 'quanti voli/navi/telecamere', never a count of your own. To list "
                               "the items of one layer use osint_zona (in an area) or osint_telecamere (cameras).")

    # Cosa domina la copertura mondiale. `num_articles` e' la misura piu' onesta
    # di "importante": quanti giornali al mondo ne stanno parlando.
    gdelt = dati.get("gdelt") or []
    top = sorted(gdelt, key=lambda e: -(e.get("num_articles") or 0))[:quanti]
    voci = [_voce_gdelt(e) for e in top]
    if con_testo:
        mod_testo.arricchisci(voci, quante=3)
    fuori["piu_coperti"] = voci
    fuori["nota_classifica"] = (
        f"ordinati per numero di articoli nel mondo; {len(gdelt)} eventi geolocalizzati in totale"
    )

    # Anomalie fra layer diversi.
    corr = dati.get("correlations") or []
    if corr:
        fuori["anomalie"] = [{
            "tipo": c.get("type"), "gravita": c.get("severity"), "punteggio": c.get("score"),
            "perche": c.get("drivers"), "dove": geo.etichetta(c),
            "lat": c.get("lat"), "lng": c.get("lng"),
        } for c in sorted(corr, key=lambda c: -(c.get("score") or 0))[:5]]

    # Notizie giudicate critiche dal loro oracolo.
    news = dati.get("news") or []
    critiche = [n for n in news if (n.get("oracle_score") or 0) >= 7]
    critiche.sort(key=lambda n: -(n.get("oracle_score") or 0))
    if critiche:
        fuori["notizie_critiche"] = [_voce_news(n) for n in critiche[:5]]

    # GT: classifica per regione. Le regioni arrivano come coordinate grezze,
    # qui diventano nomi.
    try:
        if gt_errore:
            raise RuntimeError(gt_errore)
        allerte = (gt or {}).get("alerts") or []
        if allerte:
            fuori["regioni_a_rischio"] = [{
                "dove": geo.nome_del_posto(a["lat"], a["lng"]) or a.get("region_label"),
                "rischio": round(a.get("risk") or 0, 3),
                "conflitto": round(a.get("conflict") or 0, 2),
                "disordini": round(a.get("unrest") or 0, 2),
                "contagio": round(a.get("contagion") or 0, 2),
                "accensione": a.get("ignition"),
                "lat": a.get("lat"), "lng": a.get("lng"),
            } for a in allerte[:6]]
            fuori["nota_gt"] = (
                f"{gt.get('engine_regions', '?')} regioni analizzate, "
                f"{gt.get('tracked_regions', '?')} tracciate (probabilita' 0-1)"
            )
    except Exception as e:
        fuori["gt_non_disponibile"] = str(e)[:150]

    buchi = _buchi(conteggi, ["prediction_markets", "gps_jamming", "liveuamap", "cctv", "financial"])
    if buchi:
        fuori["non_osservabile"] = buchi
    return fuori


# ── briefing 2: notizie di una zona / su un tema ─────────────────────────

# I dati (GDELT, RSS) sono indicizzati in inglese, ma il modello — nonostante
# la regola — ogni tanto cerca in italiano: `tema="guerra conflitto"` filtrava
# TUTTO a zero e il turno moriva li'. Tradurre le parole comuni qui costa
# niente ed e' piu' robusto di qualunque regola nel prompt. Frase multi-parola
# = OR sulle singole parole, ognuna tradotta se la conosciamo.
_TEMA_IT_EN = {
    "guerra": "war", "conflitto": "conflict", "conflitti": "conflict",
    "attacco": "attack", "attacchi": "attack", "difesa": "defense",
    "missile": "missile", "missili": "missile", "droni": "drone",
    "drone": "drone", "bombardamento": "bombing", "esplosione": "explosion",
    "mercati": "market", "mercato": "market", "borsa": "stock",
    "petrolio": "oil", "gas": "gas", "energia": "energy",
    "sanzioni": "sanctions", "nucleare": "nuclear", "spia": "spy",
    "terremoto": "earthquake", "incendio": "fire", "alluvione": "flood",
    "elezioni": "election", "protesta": "protest", "proteste": "protest",
    "ucraina": "ukraine", "cina": "china", "iran": "iran",
    "israele": "israel", "gaza": "gaza", "taiwan": "taiwan",
}


def _espandi_tema(tema: str) -> List[str]:
    """'guerra conflitto' -> ['guerra', 'war', 'conflitto', 'conflict']."""
    fuori: List[str] = []
    for parola in str(tema).lower().split():
        if parola not in fuori:
            fuori.append(parola)
        tradotta = _TEMA_IT_EN.get(parola)
        if tradotta and tradotta not in fuori:
            fuori.append(tradotta)
    return fuori or [str(tema).lower()]


def _e_un_titolo(luogo: Any) -> bool:
    """True se `luogo` e' il nome di una societa' che conosciamo ("Leonardo",
    "Poste Italiane", "Boeing"): va cercata nel testo, non geocodificata
    (Nominatim troverebbe un paesino omonimo)."""
    try:
        from src.shadowbroker import finanza
    except Exception:
        return False
    t = geo.normalizza(luogo)
    if not t:
        return False
    for comparti in finanza.ALBERO_TITOLI.values():
        for nomi in comparti.values():
            if t in nomi:
                return True
    return any(t == geo.normalizza(n) for n in finanza.NOMI.values()) or (
        len(t) >= 3 and t.upper() in finanza.NOMI)


def notizie(luogo: Optional[str] = None, tema: Optional[str] = None,
            giorni: float = 2, raggio_km: Optional[float] = None,
            quante: int = 10, con_testo: bool = True,
            soggetto: Optional[str] = None) -> Dict[str, Any]:
    """"Ultime notizie sull'Ucraina", "cercami news su Boeing".

    Passa dal layer gdelt **grezzo**, non dal loro `/api/ai/news-near`: quello
    ignora il raggio se non si chiama esattamente `radius`, e non porta le date
    dei singoli eventi. Qui distanza e finestra temporale si applicano davvero.

    `soggetto` = azienda/persona/organizzazione che DEVE comparire nel testo.
    Nato da un bug misurato: il modello metteva "Boeing" in `luogo`, il
    geocoder non lo risolveva, e la ricerca globale per solo-tema pescava
    proteste in Svezia. Il soggetto non si geocodifica: si CERCA nel testo —
    e se `luogo` non e' un posto, diventa soggetto da solo. Con un soggetto,
    Python aggrega da solo le tre fonti: gdelt, wire finanziario
    (finnhub_news), e web come ripiego se il raccolto e' magro.
    """
    store = get_store()
    dati = store.carica_molti(["gdelt", "news", "telegram_osint"])
    gdelt = dati.get("gdelt") or []

    fuori: Dict[str, Any] = {
        "tipo": "notizie",
        "ora_utc": _ora().isoformat(timespec="seconds"),
        "finestra": f"ultimi {giorni:g} giorni",
    }

    candidati = gdelt
    centro: Optional[Tuple[float, float]] = None
    raggio = _raggio(raggio_km, None, 400)
    if luogo:
        # Solo aree (paesi, regioni, citta', mari): un nome di societa' o un
        # edificio omonimo trovato dal geocoder non e' il luogo della notizia.
        posto = None if _e_un_titolo(luogo) else _posto(luogo, solo_aree=True)
        if posto is None:
            # Non e' un posto: quasi sempre e' il SOGGETTO messo nel campo
            # sbagliato. Convertire in silenzio no: si dichiara.
            soggetto = f"{soggetto} {luogo}".strip() if soggetto else luogo
            fuori["luogo_come_soggetto"] = (
                f"'{luogo}' non e' un posto riconosciuto: letto come "
                f"soggetto da cercare nel testo."
            )
            luogo = None
        else:
            centro = posto.coordinate
            raggio = _raggio(raggio_km, posto, 400)
            fuori["centro"] = _voce_centro(luogo, posto, raggio)
            candidati = geo.entro(candidati, centro[0], centro[1], raggio)

    nomina = None
    if soggetto:
        fuori["soggetto"] = soggetto
        parole_sogg = _parole_soggetto(soggetto)
        nomina = _filtro_soggetto(parole_sogg)

        def _con_soggetto(e: Dict[str, Any]) -> bool:
            return nomina(e.get("name"), *(e.get("actors") or []),
                          *(e.get("_headlines_list") or []))

        candidati = [e for e in candidati if _con_soggetto(e)]

    limite = _limite_data(giorni)
    nella_finestra, senza_data = [], 0
    for e in candidati:
        ed = e.get("event_date")
        if ed is None:
            senza_data += 1
            nella_finestra.append(e)
        elif str(ed) >= limite:
            nella_finestra.append(e)

    if tema:
        parole = _espandi_tema(tema)

        def pertinente(e: Dict[str, Any], campi_extra: Tuple[str, ...] = ()) -> bool:
            campi = [e.get("name") or ""]
            campi += [str(x) for x in (e.get("actors") or [])]
            campi += [str(x) for x in (e.get("_headlines_list") or [])]
            for c in campi_extra:
                v = e.get(c)
                if v:
                    campi.append(str(v))
            testo = " ".join(campi).lower()
            return any(p in testo for p in parole)

        fuori["tema"] = tema
        if parole != [tema.lower()]:
            fuori["tema_espanso"] = parole

        # Scala a tre gradini. Un filtro che restituisce zero secco manda un
        # modello piccolo in spirale di sinonimi (misurato: 9/9 a vuoto, 36%
        # delle chiamate sprecate). Quindi: prima il match normale, poi una
        # ricerca APPROFONDITA (finestra x3 e piu' campi), e se fallisce anche
        # quella si consegna il non-filtrato dichiarando l'incapacita' e le
        # alternative — mai il buco.
        filtrati = [e for e in nella_finestra if pertinente(e)]
        if filtrati:
            nella_finestra = filtrati
        else:
            giorni_larghi = min(giorni * 3, 14)
            limite_largo = _limite_data(giorni_larghi)
            larghi = [e for e in candidati
                      if e.get("event_date") is None
                      or str(e.get("event_date")) >= limite_largo]
            profondi = [e for e in larghi
                        if pertinente(e, ("title", "description", "summary"))]
            if profondi:
                nella_finestra = profondi
                fuori["tema_approfondito"] = (
                    f"tema trovato solo allargando a {giorni_larghi:g} giorni "
                    f"e piu' campi. Dillo nella risposta."
                )
            else:
                coda = ("Sotto: i piu' coperti senza filtro. "
                        if nella_finestra else
                        "Zero eventi gdelt qui: usa le sezioni "
                        "notizie_finanziarie/web se presenti. ")
                fuori["tema_non_trovato"] = (
                    f"tema fallito anche in modalita' approfondita "
                    f"({giorni_larghi:g} giorni, tutti i campi): {parole} "
                    f"non e' nelle chiavi indicizzate. Strumento NON capace "
                    f"su questo tema: dillo all'utente, NON riprovare con "
                    f"sinonimi. {coda}"
                    f"Alternative valide: `luogo` (sempre indicizzato), o "
                    f"`osint_situazione` poi `osint_notizie` con `id`."
                )

    nella_finestra.sort(key=lambda e: -(e.get("num_articles") or 0))
    voci = [_voce_gdelt(e) for e in nella_finestra[:quante]]
    if con_testo:
        mod_testo.arricchisci(voci, quante=3)
    fuori["eventi"] = voci
    fuori["trovati"] = len(nella_finestra)
    if len(nella_finestra) > quante:
        fuori["nota_taglio"] = f"mostrati {quante} di {len(nella_finestra)}, ordinati per copertura"
    if senza_data:
        fuori["nota_date"] = f"{senza_data} eventi senza data: inclusi comunque, non scartati in silenzio"

    # Con un soggetto, le altre due fonti: SEMPRE il wire finanziario, e il
    # web come ripiego se gdelt e' magro. L'aggregazione la fa Python, non il
    # modello: "cercami news su X" deve essere UNA mossa, non tre.
    if soggetto:
        wire = store.carica("finnhub_news") or []
        fin_trovate = []
        for v in wire:
            if nomina(v.get("title"), v.get("summary"), v.get("ticker")):
                fin_trovate.append({
                    "titolo": v.get("title"),
                    "ticker": v.get("ticker") or None,
                    "fonte": v.get("source"),
                    "quando": v.get("published"),
                    "url": v.get("url"),
                })
        if fin_trovate:
            fuori["notizie_finanziarie"] = fin_trovate[:5]

        if len(nella_finestra) < 3:
            try:
                from services.search.core import searxng_search_results
                filtro_tempo = "week" if giorni > 2 else "day"
                grezzi_web = searxng_search_results(
                    f"{soggetto} news", count=6, time_filter=filtro_tempo) or []
                voci_web = []
                for r in grezzi_web:
                    if not isinstance(r, dict) or not r.get("title"):
                        continue
                    voci_web.append({
                        "titolo": r.get("title"),
                        "url": r.get("url") or r.get("href"),
                        "estratto": (r.get("snippet") or r.get("body") or "")[:200] or None,
                    })
                if voci_web:
                    fuori["web"] = voci_web[:6]
                    fuori["nota_web"] = (
                        "gdelt magro sul soggetto: integrate dal web. Per il "
                        "testo intero: `osint_notizie` con l'url."
                    )
            except Exception as e:
                logger.warning("[briefing] ripiego web fallito: %s", e)

    # Il layer news e' piccolo (54) e solo il 40% geolocalizzato, ma ha titoli
    # puliti e data al minuto: complementare, non alternativo.
    news = dati.get("news") or []
    if centro:
        vicine = geo.entro(news, centro[0], centro[1], raggio, senza_coordinate="escludi")
    else:
        vicine = list(news)
    if tema:
        parole_rss = _espandi_tema(tema)
        vicine = [n for n in vicine
                  if any(p in (n.get("title") or "").lower() for p in parole_rss)]
    if nomina is not None:
        # Con un soggetto anche l'RSS deve nominarlo: prima usciva la testa
        # del feed mondiale, qualunque cosa si fosse chiesto.
        vicine = [n for n in vicine if nomina(n.get("title"), n.get("description"))]
    vicine.sort(key=lambda n: -(n.get("oracle_score") or 0))
    if vicine:
        fuori["notizie_rss"] = [_voce_news(n) for n in vicine[:5]]
    elif centro:
        fuori["nota_rss"] = (
            f"nessuna notizia RSS geolocalizzata entro {raggio:g} km "
            f"(il feed ha {len(news)} articoli, di cui pochi con coordinate)"
        )

    # Telegram: l'unica fonte con il testo vero del messaggio.
    tg = dati.get("telegram_osint") or []
    if centro and tg:
        tg = geo.entro(tg, centro[0], centro[1], raggio)
    if nomina is not None and tg:
        tg = [t for t in tg if nomina(t.get("title"), t.get("description"),
                                       t.get("summary"))]
    if tema and tg:
        # come per l'RSS: senza, con un tema uscivano i 4 post piu' "a rischio" del mondo, su tutt'altro
        parole_tg = _espandi_tema(tema)
        tg = [t for t in tg if any(p in " ".join(str(t.get(k) or "") for k in ("title", "description", "summary")).lower()
                                   for p in parole_tg)]
    if tg:
        tg = list(tg)
        tg.sort(key=lambda t: -_num(t.get("risk_score")))  # arriva come stringa ('1')
        fuori["telegram"] = [{
            "id": t.get("_id"),
            "titolo": t.get("title"),
            # nei post il testo ripete il titolo: lo si da' solo se aggiunge qualcosa
            "testo": None if t.get("title") and str(t.get("description") or t.get("summary") or "").startswith(
                str(t["title"])[:80]) else (t.get("description") or t.get("summary") or "")[:300] or None,
            "canale": t.get("channel") or t.get("source"),
            "rischio": t.get("risk_score"),
            "url": t.get("link"),
            "km": t.get("_km"),
        } for t in tg[:4]]
    # "Nessuna notizia" solo se NESSUNA fonte nomina il soggetto. Prima si
    # guardava solo GDELT e il testo diceva al modello di dirlo anche con il
    # wire o il web pieni proprio su quel soggetto (revisione del pacchetto C,
    # Rheinmetall): LFM obbedisce alla lettera.
    if soggetto and not nella_finestra and not any(
            fuori.get(k) for k in ("notizie_finanziarie", "web", "notizie_rss", "telegram")):
        fuori["soggetto_non_trovato"] = (
            f"No event in the last {giorni:g} days names '{soggetto}' (every word, "
            f"as a whole word). Say so; do not present other events as related."
        )
    return fuori


def fimi(tema: Optional[str] = None, quante: int = 5) -> Dict[str, Any]:
    """Narrazioni di disinformazione catalogate da EUvsDisinfo (livello `fimi`, un oggetto solo con `narratives`).
    LOTTO 1a notizie2. Con un tema tiene quelle che lo nominano; senza, le piu' recenti."""
    grezzo = get_store().carica("fimi")
    d = grezzo[0] if grezzo and isinstance(grezzo[0], dict) else {}
    narr = [n for n in (d.get("narratives") or []) if isinstance(n, dict)]
    fuori: Dict[str, Any] = {"fonte": "EUvsDisinfo (EU East StratCom)"}
    if not narr:
        fuori["nota"] = ("The EUvsDisinfo feed is empty right now (not fetched yet or the fetch failed): say there is "
                         "no catalogued disinformation data at the moment, do not invent narratives.")
        return fuori
    if tema:
        parole = [p for p in _espandi_tema(tema) if len(p) > 2] or [str(tema).lower()]
        prese = [n for n in narr if any(p in " ".join(
            [str(n.get("title") or ""), str(n.get("snippet") or "")]
            + [str(x) for x in (n.get("targets") or []) + (n.get("disinfo_keywords") or [])]).lower() for p in parole)]
        if not prese:
            fuori["nota_tema"] = f"no catalogued narrative names {parole}: below the most recent ones, say so"
        narr = prese or narr
    narr.sort(key=lambda n: str(n.get("published") or ""), reverse=True)
    fuori["narrazioni"] = [{"titolo": n.get("title"), "data": str(n.get("published") or "")[:25] or None,
                            "estratto": (n.get("snippet") or "")[:200] or None, "bersagli": (n.get("targets") or [])[:4],
                            "attori": (n.get("actors") or [])[:4], "url": n.get("link")} for n in narr[:quante]]
    if d.get("major_wave"):
        fuori["ondata"] = f"major wave in progress, main target: {d.get('major_wave_target')}"
    fuori["come_leggere"] = ("These are claims that EUvsDisinfo catalogued as disinformation, NOT facts: report them as "
                             "'narrativa segnalata come disinformazione', with date and link.")
    return fuori


# ── briefing 3: movimenti militari ───────────────────────────────────────

# I tag vengono dal database Plane-Alert (16.077 velivoli) e sono gia' scritti
# in inglese leggibile. Attenzione: `alert_tags` e' una **stringa** separata da
# virgole, non una lista — iterarla direttamente da' i singoli caratteri.
GRUPPI_TAG = {
    "VIP / governativi": ("VIP", "Office In The Sky", "Head of State"),
    "rifornimento in volo": ("Air2Air", "Tanker"),
    "trasporto tattico": ("Tactical Airlift", "Globemaster", "Airlift"),
    "sorveglianza / ISR": ("ISR", "Surveillance", "Recon", "Sensitive Mission",
                           "SIGINT", "Spy", "Eye In The Sky"),
    "caccia": ("Fighter", "Fast Jet", "Fighter Jet"),
    "elicotteri": ("Helicopter", "Rotary", "Chopper"),
}

# `tracked_flights` NON e' un elenco di velivoli militari: e' la lista
# Plane-Alert dei velivoli *notevoli*. Le categorie osservate comprendono
# "Flying Doctors" (24), "Aerial Firefighter" (16), "As Seen on TV" (13),
# "Dogs with Jobs" (4). Chiedendo "quali forze militari si muovono" restituire
# ambulanze aeree e Labcorp sarebbe una risposta sbagliata.
CATEGORIE_MILITARI = (
    "usaf", "navy", "army", "marine", "air force", "coast guard", "coastguard",
    "government", "state/law", "military", "toy soldiers", "hired gun",
    "police forces", "nato", "raf", "defence", "defense",
)


def _e_militare(t: Dict[str, Any]) -> bool:
    campi = " ".join(str(t.get(c) or "") for c in
                     ("alert_category", "alert_operator", "force", "military_type")).lower()
    return any(k in campi for k in CATEGORIE_MILITARI)


def _tag_lista(v: Any) -> List[str]:
    """`alert_tags` arriva come stringa "VIP, Office In The Sky, Not A Bus"."""
    if isinstance(v, str):
        return [p.strip() for p in v.split(",") if p.strip()]
    if isinstance(v, (list, tuple)):
        return [str(p).strip() for p in v if str(p).strip()]
    return []


# Il layer `ships` e' TUTTO l'AIS (petroliere, cargo, passeggeri, diporto)
# piu' le portaerei stimate dalle notizie: `navi_militari` le elencava tutte.
# Tipi dal classificatore AIS di ShadowBroker (`ais_stream.classify_vessel`) e
# dal tracciatore delle portaerei; `plan_force` marca le navi della marina e
# della guardia costiera cinesi riconosciute per MMSI.
_TIPI_NAVE_MILITARE = frozenset({"military_vessel", "carrier"})


def _nave_militare(n: Dict[str, Any]) -> bool:
    tipo = str(n.get("type") or "").strip().lower()
    return tipo in _TIPI_NAVE_MILITARE or bool(n.get("plan_force"))


def _voce_nave(n: Dict[str, Any]) -> Dict[str, Any]:
    voce = {
        "id": n.get("_id"), "nome": n.get("name"), "tipo": n.get("type"),
        "forza": n.get("plan_force"), "bandiera": n.get("country"),
        "dove": n.get("desc"), "lat": n.get("lat"), "lng": n.get("lng"),
        "affidabilita_posizione": n.get("position_confidence"),
        "stimata": True if n.get("estimated") else None,
        "km": n.get("_km"),
    }
    return {k: v for k, v in voce.items() if v not in (None, "", [], "UNKNOWN")}


def militare(luogo: Optional[str] = None, raggio_km: Optional[float] = None,
             quanti: int = 20) -> Dict[str, Any]:
    """"Quali forze militari si stanno muovendo ora".

    `tracked_flights` e' la fonte buona: 113 velivoli su 139 arrivano gia'
    classificati per categoria, operatore e tag.
    """
    if luogo and geo.e_mondo(luogo):
        luogo = None
    posto = _posto(luogo) if luogo else None
    if luogo and posto is None:
        # Prima si ripiegava sul mondo intero con un solo campo di avviso: il
        # modello presentava i voli del mondo come quelli della zona.
        return _luogo_non_trovato("movimenti_militari", luogo, anche_mondo=True)

    store = get_store()
    dati = store.carica_molti(["tracked_flights", "military_flights", "ships"])

    fuori: Dict[str, Any] = {"tipo": "movimenti_militari",
                             "ora_utc": _ora().isoformat(timespec="seconds")}

    tracciati = dati.get("tracked_flights") or []
    militari = dati.get("military_flights") or []

    centro = posto.coordinate if posto else None
    raggio = _raggio(raggio_km, posto, 1000)
    if posto:
        fuori["centro"] = _voce_centro(luogo, posto, raggio)
        tracciati = geo.entro(tracciati, centro[0], centro[1], raggio)
        militari = geo.entro(militari, centro[0], centro[1], raggio)

    con_alert = [t for t in tracciati if t.get("alert_category") or t.get("alert_tags")]
    mil = [t for t in con_alert if _e_militare(t)]
    civili = [t for t in con_alert if not _e_militare(t)]
    fuori["totali"] = {
        "velivoli_notevoli_tracciati": len(tracciati),
        "di_cui_militari_o_governativi": len(mil),
        "voli_militari_da_adsb": len(militari),
    }

    # Raggruppamento per ruolo: piu' utile di un elenco piatto quando la
    # domanda e' "cosa si sta muovendo".
    gruppi: Dict[str, List[Dict[str, Any]]] = {}
    assegnati = set()
    for t in mil:
        tag = " ".join(_tag_lista(t.get("alert_tags"))).lower()
        for nome, chiavi in GRUPPI_TAG.items():
            if any(k.lower() in tag for k in chiavi):
                # Dentro un gruppo, `tag` e `categoria` ripetono il nome del
                # gruppo stesso: a 6 gruppi per 8 velivoli sono ~900 token di
                # pura ridondanza.
                v = _voce_volo(t)
                v.pop("tag", None)
                v.pop("categoria", None)
                gruppi.setdefault(nome, []).append(v)
                assegnati.add(t.get("_id"))
                break
    if gruppi:
        fuori["per_ruolo"] = {
            k: {"quanti": len(v), "primi": v[:4]}
            for k, v in sorted(gruppi.items(), key=lambda kv: -len(kv[1]))
        }

    # Per operatore: risponde a "di chi sono".
    per_operatore: Dict[str, int] = {}
    for t in mil:
        op = t.get("alert_operator") or t.get("alert_category") or "ignoto"
        per_operatore[op] = per_operatore.get(op, 0) + 1
    if per_operatore:
        fuori["per_operatore"] = dict(sorted(per_operatore.items(), key=lambda kv: -kv[1])[:10])

    restanti = [t for t in mil if t.get("_id") not in assegnati]
    if restanti:
        rimasti = max(0, quanti - len(assegnati))
        if rimasti:
            fuori["altri_militari"] = [_voce_volo(t) for t in restanti[:rimasti]]

    # I civili notevoli si contano ma non si elencano: la domanda era militare,
    # e sommergere la risposta di ambulanze aeree la rende inutile.
    if civili:
        from collections import Counter
        fuori["esclusi_perche_civili"] = {
            "quanti": len(civili),
            "categorie": dict(Counter(c.get("alert_category") or "?" for c in civili).most_common(6)),
        }

    if militari:
        fuori["voli_militari_non_tracciati"] = [_voce_volo(m) for m in militari[:8]]

    in_attesa = [t for t in tracciati + militari if t.get("holding")]
    if in_attesa:
        # Un aereo che gira in tondo e' un segnale: attesa, sorveglianza, o
        # aeroporto chiuso.
        fuori["in_circuito_di_attesa"] = [_voce_volo(t) for t in in_attesa[:5]]

    navi = dati.get("ships") or []
    if centro and navi:
        navi = geo.entro(navi, centro[0], centro[1], raggio)
    navi_mil = [n for n in navi if _nave_militare(n)]
    fuori["totali"]["navi_militari"] = len(navi_mil)
    if navi_mil:
        elenco = navi_mil[:8]
        fuori["navi_militari"] = [_voce_nave(n) for n in elenco]
        if any(n.get("estimated") or str(n.get("type") or "").lower() == "carrier"
               for n in elenco):
            fuori["nota_navi"] = (
                "le posizioni delle portaerei sono STIME ricavate da notizie, non AIS"
            )
    civili = [n for n in navi if not _nave_militare(n)]
    if civili:
        from collections import Counter
        fuori["navi_civili_escluse"] = {
            "quante": len(civili),
            "per_tipo": dict(Counter(str(n.get("type") or "?") for n in civili).most_common(6)),
        }

    usati = [nome for nome, elementi in (("tracked_flights", tracciati),
                                         ("military_flights", militari),
                                         ("ships", navi)) if elementi]
    vecchi = _dati_vecchi(usati)
    if vecchi:
        fuori["dati_non_aggiornati"] = vecchi
    return fuori


# ── briefing 4: allerte ──────────────────────────────────────────────────

_PESO_GRAVITA = {"extreme": 5, "severe": 4, "high": 4, "moderate": 3,
                 "medium": 3, "minor": 2, "low": 2}

# Bollettino della Protezione Civile (raccoglitore di ShadowBroker, sezione 21
# dei contratti): una voce per zona di allerta GIALLA O PEGGIO, oggi e domani.
# Un giorno tutto verde non ha voci: senza una nota il modello risponde "non lo so".
_FONTE_DPC = "Protezione Civile"
# Riquadro grezzo dell'Italia (sud, nord, ovest, est): decide solo se vale la pena
# dire al modello cosa significa "nessuna voce" qui. Nizza, Lugano e Lubiana ci
# cadono dentro: la nota lo dice (dove "non e' in Italia" basta un'altra risposta).
_RIQUADRO_ITALIA = (35.3, 47.2, 6.5, 18.9)
# Vero sempre, anche fra la mezzanotte e il bollettino nuovo (REVISORE #1745): "oggi e domani" no.
_COPRE = " (copre il giorno di uscita e il successivo)"


def _giorno_dpc(onset: Any) -> Optional[str]:
    """'domani' se la zona entra in allerta dopo oggi (ora d'Italia), 'oggi' se e' gia' in corso o parte oggi.
    Il bollettino copre solo oggi e domani. None se l'inizio non si legge."""
    d = _istante(onset)
    if d is None:
        return None
    oggi = _ora()
    try:
        from zoneinfo import ZoneInfo
        d, oggi = d.astimezone(ZoneInfo("Europe/Rome")), oggi.astimezone(ZoneInfo("Europe/Rome"))
    except Exception:  # senza tzdata: date UTC, meglio di niente
        d = d.astimezone(timezone.utc)
    return "domani" if d.date() > oggi.date() else "oggi"


def _valida_solo_oggi(scade: Any) -> bool:
    """Vero se la scadenza e' la mezzanotte (ora d'Italia) che chiude OGGI: la zona vale solo per oggi."""
    d = _istante(scade)
    if d is None:
        return False
    try:
        from zoneinfo import ZoneInfo
        d, oggi = d.astimezone(ZoneInfo("Europe/Rome")), _ora().astimezone(ZoneInfo("Europe/Rome"))
    except Exception:  # senza tzdata non si afferma niente
        return False
    return d.hour == 0 and d.minute == 0 and (d.date() - oggi.date()).days == 1


# Il bollettino DPC esce verso le 14 (ultimi 5 giorni: 13:48-14:20, REVISORE #2001) e copre il giorno di uscita e il successivo.
# Prima di quell'ora quello letto e' di ieri: finisce stanotte e di domani NON dice niente (ne' allerte ne' verde).
_ORA_BOLLETTINO_DOMANI = 15


def _bollettino_di_domani_uscito() -> bool:
    """Vero se in Italia sono le 15 o piu': il bollettino di oggi, che copre anche domani, dovrebbe esserci.
    shortcut: l'ora e' una stima, un bollettino in ritardo oltre le 15 darebbe ancora la frase; senza tzdata non si afferma."""
    try:
        from zoneinfo import ZoneInfo
        return _ora().astimezone(ZoneInfo("Europe/Rome")).hour >= _ORA_BOLLETTINO_DOMANI
    except Exception:
        return False


def _voce_meteo(e: Dict[str, Any]) -> Dict[str, Any]:
    v = {"fonte": "meteo", "origine": e.get("source"), "id": e.get("_id"), "cosa": e.get("event"),
         "testo": e.get("headline"), "gravita": e.get("severity"),
         "urgenza": e.get("urgency"), "certezza": e.get("certainty"),
         "scade": e.get("expires"), "km": e.get("_km")}
    if e.get("source") == _FONTE_DPC:
        # La descrizione (300 caratteri) comincia con la fonte e porta l'elenco dei
        # comuni della zona: e' cio' che risponde a "c'e' un'allerta a <comune>".
        v.update({"zona": e.get("area"), "dal": e.get("onset"), "descrizione": e.get("description")})
        g = _giorno_dpc(e.get("onset"))
        if g:
            v["giorno"] = g
            if g == "domani":
                # vivo5/vivo5b (REVISORE #1873): col solo `dal` in ISO il 2B diceva "c'e' un'allerta" per una che parte
                # domani; `testo` e' la riga che il modello cita, quindi la parola va li' (nelle due lingue)
                v["testo"] = ("(da domani / starts tomorrow) " + str(v.get("testo") or "")).strip()
            elif _valida_solo_oggi(e.get("expires")):
                # 11 dic (VERIFICA #1959, dal vivo): "scade il 12 dicembre 00:00" veniva letto come "valida anche domani";
                # e' la mezzanotte che chiude oggi, e `testo` e' la riga che il modello cita
                v["testo"] = ("(valida solo oggi, fino alle 24:00 / valid today only, until midnight tonight) "
                              + str(v.get("testo") or "")).strip()
    return v


def _peso_meteo(e: Dict[str, Any]) -> float:
    p = _PESO_GRAVITA.get(str(e.get("severity", "")).lower(), 1) \
        + (1 if str(e.get("urgency", "")).lower() == "immediate" else 0)
    # A parita' di gravita' la voce ufficiale (DPC) passa avanti alla copia regionale di MeteoAlarm.
    return p + (0.5 if e.get("source") == _FONTE_DPC else 0)


def _data_aggiornamento_meteo() -> Optional[str]:
    """gg/mm/aaaa (ora d'Italia) dell'ultimo giro riuscito del livello meteo, dal
    timbro di freschezza di ShadowBroker. Quel timbro lo muovono anche MeteoAlarm e
    NWS: dice quando il livello e' stato rinnovato, non quale bollettino DPC c'e'."""
    fr = _freschezza_sorgenti()
    d = _istante(fr.get("weather_alerts")) if isinstance(fr, dict) else None
    if d is None:
        return None
    try:
        from zoneinfo import ZoneInfo
        d = d.astimezone(ZoneInfo("Europe/Rome"))
    except Exception:  # senza tzdata: la data UTC, meglio di niente
        pass
    return d.strftime("%d/%m/%Y")


def _nota_protezione_civile(posto: Optional[geo.Posto], voci: List[Dict[str, Any]],
                            meteo: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Cosa deve sapere il modello sulla Protezione Civile per questa risposta, o None.

    Compare quando il luogo e' (grosso modo) in Italia o quando una voce DPC e'
    fra quelle trovate. Il verde non e' un'allerta: nessuna voce vicina vuol dire
    "nessuna allerta gialla o peggiore", e va detto con la data, non con "non lo so".
    """
    dpc = [v for v in voci if v.get("origine") == _FONTE_DPC]
    s, n, o, e = _RIQUADRO_ITALIA
    in_italia = bool(posto) and s <= posto.lat <= n and o <= posto.lng <= e
    if not (in_italia or dpc):
        return None
    # Con un luogo il raggio predefinito e' 1000 km: le zone DPC arrivano da tutta Italia.
    # Solo `km` 0 (il posto sta nel riquadro della zona) e' un'allerta PER il posto.
    sul_posto = [v for v in dpc if posto and v.get("km") == 0]
    nota: Dict[str, Any] = {
        "fonte": "Dipartimento della Protezione Civile, bollettino di criticita' idrogeologica e idraulica "
                 "(CC BY 4.0), zone in allerta GIALLA O PEGGIO, nel giorno di uscita e nel successivo",
        "ufficiale": "Protezione Civile entries are the OFFICIAL Italian alerts. MeteoAlarm Italia entries for the "
                     "same area are a regional, non-official copy: give the Protezione Civile one first and name "
                     "the source; do not count the two as separate alerts."}
    if posto:
        nota["zone_sul_posto"] = len(sul_posto)
        nota["zone_altrove"] = len(dpc) - len(sul_posto)
        if dpc:
            nota["giorno"] = ("each Protezione Civile entry has `giorno`: 'oggi' = in force today, 'domani' = starts "
                              "tomorrow: say which when you name it; an entry marked 'valida solo oggi' ends at midnight "
                              "tonight: it is NOT in force tomorrow, never say it covers tomorrow")
            nota["km"] = ("km 0 = the place is inside the zone (an alert FOR the place); km above 0 = another "
                          "zone that far away: name it as elsewhere, never as an alert for the place")
    if dpc and all(v.get("giorno") == "oggi" and _valida_solo_oggi(v.get("scade")) for v in dpc):
        # 11 dic (VERIFICA #1993, dal vivo): "domani Campania?" 3 volte su 4 "si', domani ci sono allerte" anche con la frase
        # "valida solo oggi" sulle righe: il 2B legge "scade 12/12 00:00" come domani. Lo dice il codice, con la frase da usare.
        if _bollettino_di_domani_uscito():
            nota["per_domani"] = ("nessuna allerta Protezione Civile per domani nelle zone cercate: tutte le voci elencate "
                                  "valgono solo oggi, fino alle 24:00. To a question about tomorrow answer with this sentence "
                                  "(name the source) and never say that today's entries cover tomorrow.")
        else:
            # 11 dic (REVISORE #2001, dal vivo 03:24): dopo mezzanotte e prima delle ~14 il bollettino letto e' quello di ieri e
            # "domani" e' un giorno che non copre: la frase sul "nessuna allerta" sarebbe una garanzia falsa
            nota["per_domani"] = ("the Protezione Civile bulletin that covers tomorrow is not out yet (it comes out around 14:00 "
                                  "Italian time; the one read now ends tonight at midnight): there is NO data about tomorrow. To a "
                                  "question about tomorrow say exactly that (name the source) and that the entries listed are valid "
                                  "today only; never say there are no alerts for tomorrow and never say today's entries cover tomorrow.")
        nota = {"per_domani": nota.pop("per_domani"), **nota}  # primo campo: e' la risposta a "e domani?"
    if sul_posto or not in_italia:
        return nota
    data = _data_aggiornamento_meteo()
    nota["risposta"] = (("nessuna allerta gialla o peggiore nel bollettino del " + data) if data
                        else "nessuna allerta gialla o peggiore nel bollettino letto adesso") + _COPRE
    nota["come"] = ("The bulletin lists only zones at yellow or worse and none covers this place: answer with the "
                    "sentence in `risposta` (name the source), never with 'non lo so' and never as if a green "
                    "alert existed: the bulletin covers the day it was issued AND the next one (after midnight, "
                    "before the new bulletin, 'today' is already its second day), so never say only 'today'. If the "
                    "place is not in Italy this note does not apply.")
    if not any(x.get("source") == _FONTE_DPC for x in meteo):
        nota["non_provato"] = ("No Protezione Civile entry exists anywhere in the weather layer: either today is all "
                               "green, or the bulletin was not read (older ShadowBroker, failed read). The date is "
                               "the last renewal of the weather layer, not proof of the bulletin: say so if asked.")
    return nota


def allerte(luogo: Optional[str] = None, raggio_km: Optional[float] = None,
            quante: int = 15) -> Dict[str, Any]:
    """"Quali sono gli allarmi più importanti adesso".

    Mette insieme le fonti che hanno una gravita' dichiarata dal server, e le
    ordina fra loro. Ogni voce dice da dove viene.
    """
    if luogo and geo.e_mondo(luogo):
        luogo = None
    posto = _posto(luogo) if luogo else None
    if luogo and posto is None:
        return _luogo_non_trovato("allerte", luogo, anche_mondo=True)

    store = get_store()
    dati = store.carica_molti([
        "weather_alerts", "earthquakes", "internet_outages",
        "correlations", "news", "space_weather", "firms_fires", "wastewater",
        "gps_jamming", "ukraine_alerts", "crowdthreat",
    ])
    conteggi = store.riepilogo()
    centro = posto.coordinate if posto else None
    raggio_km = _raggio(raggio_km, posto, 1000)

    fuori: Dict[str, Any] = {"tipo": "allerte", "ora_utc": _ora().isoformat(timespec="seconds")}
    if posto:
        fuori["centro"] = _voce_centro(luogo, posto, raggio_km)

    voci: List[Dict[str, Any]] = []

    def aggiungi(elementi, costruttore, peso_fn):
        lista = elementi
        if centro:
            lista = geo.entro(lista, centro[0], centro[1], raggio_km)
        for e in lista:
            v = costruttore(e)
            if v:
                v["_peso"] = peso_fn(e)
                voci.append(v)

    aggiungi(dati.get("weather_alerts") or [], _voce_meteo, _peso_meteo)

    aggiungi(dati.get("earthquakes") or [],
             lambda e: {"fonte": "sismico", "origine": e.get("source"), "id": e.get("_id"),
                        "cosa": f"terremoto M{e.get('mag')}", "testo": e.get("place"),
                        "lat": e.get("lat"), "lng": e.get("lng"), "km": e.get("_km")},
             lambda e: (e.get("mag") or 0) - 1.5)

    aggiungi(dati.get("internet_outages") or [],
             lambda e: {"fonte": "rete", "id": e.get("_id"),
                        "cosa": f"blackout internet {e.get('region_name') or e.get('country_name')}",
                        "gravita": e.get("severity"), "testo": e.get("level"),
                        "lat": e.get("lat"), "lng": e.get("lng"), "km": e.get("_km")},
             lambda e: _PESO_GRAVITA.get(str(e.get("severity", "")).lower(), 2))

    aggiungi(dati.get("correlations") or [],
             lambda e: {"fonte": "correlazione", "id": e.get("_id"), "cosa": e.get("type"),
                        "testo": "; ".join(e.get("drivers") or []), "gravita": e.get("severity"),
                        "punteggio": e.get("score"), "lat": e.get("lat"), "lng": e.get("lng"),
                        "km": e.get("_km")},
             lambda e: _PESO_GRAVITA.get(str(e.get("severity", "")).lower(), 2) + 1)

    critiche = [n for n in (dati.get("news") or []) if (n.get("oracle_score") or 0) >= 7]
    aggiungi(critiche,
             lambda e: {"fonte": "notizia", "id": e.get("_id"), "cosa": e.get("title"),
                        "testo": e.get("machine_assessment"), "url": e.get("link"),
                        "quando": e.get("published"), "km": e.get("_km")},
             lambda e: (e.get("oracle_score") or 0) / 2)

    incendi = sorted(dati.get("firms_fires") or [],
                     key=lambda f: -(f.get("frp") or 0))[:40]
    aggiungi(incendi,
             lambda e: ({"fonte": "incendio", "id": e.get("_id"),
                         "cosa": f"incendio, potenza {round(e.get('frp') or 0)} MW",
                         "lat": e.get("lat"), "lng": e.get("lng"), "km": e.get("_km")}
                        if (e.get("frp") or 0) >= 50 else None),
             lambda e: min(5, (e.get("frp") or 0) / 200))

    sw = dati.get("space_weather") or []
    if sw and isinstance(sw[0], dict):
        kp = sw[0].get("kp_index")
        if isinstance(kp, (int, float)) and kp >= 5:
            voci.append({"fonte": "meteo spaziale", "cosa": f"tempesta geomagnetica Kp {kp}",
                         "testo": sw[0].get("kp_text"), "_peso": kp - 1})

    # Feed gia' attivi ma mai portati nel briefing (agganciati 20 ago).
    aggiungi(dati.get("gps_jamming") or [],
             lambda e: {"fonte": "jamming GPS", "id": e.get("_id"),
                        "cosa": f"interferenza GPS {e.get('region') or e.get('region_name') or ''}".strip(),
                        "gravita": e.get("severity") or e.get("intensity") or e.get("level"),
                        "lat": e.get("lat"), "lng": e.get("lng"), "km": e.get("_km")},
             lambda e: _PESO_GRAVITA.get(str(e.get("severity", "")).lower(), 2) + 1)

    aggiungi(dati.get("ukraine_alerts") or [],
             lambda e: ({"fonte": "allarme aereo (UA)", "id": e.get("_id"),
                         "cosa": f"allarme aereo {e.get('region') or e.get('oblast') or e.get('location_title') or ''}".strip(),
                         "lat": e.get("lat"), "lng": e.get("lng"), "km": e.get("_km")}
                        if (e.get("active") is None or e.get("active")) else None),
             lambda e: 3)

    aggiungi(dati.get("crowdthreat") or [],
             lambda e: {"fonte": "segnalazione", "id": e.get("_id"),
                        "cosa": e.get("category") or e.get("type") or "segnalazione",
                        "testo": e.get("title") or e.get("description") or e.get("summary"),
                        "gravita": e.get("severity"), "lat": e.get("lat"), "lng": e.get("lng"),
                        "km": e.get("_km")},
             lambda e: _PESO_GRAVITA.get(str(e.get("severity", "")).lower(), 1) + 0.5)

    # 11 dic (VERIFICA #1993: Salerno, la zona del posto era la 5a di 15 dopo le righe MeteoAlarm): con un luogo, le voci DPC
    # che lo contengono (km 0) vanno in cima; il resto resta ordinato per gravita' e niente e' tolto (D3).
    voci.sort(key=lambda v: (0 if posto and v.get("origine") == _FONTE_DPC and v.get("km") == 0 else 1,
                             -(v.get("_peso") or 0)))
    for v in voci:
        v.pop("_peso", None)
    # 11 dic (VERIFICA #2023, dal vivo: "domani Campania?" 0 P su 3 con la nota giusta): il 2B legge le voci e salta la nota che
    # veniva dopo le 15 righe (e un taglio per caratteri la toglie per prima): la nota sta PRIMA delle voci, nulla e' tolto (D3).
    pc = _nota_protezione_civile(posto, voci, dati.get("weather_alerts") or [])
    if pc:
        fuori["protezione_civile"] = pc
    fuori["allerte"] = [{k: x for k, x in v.items() if x not in (None, "", [])}
                        for v in voci[:quante]]
    fuori["trovate"] = len(voci)
    if len(voci) > quante:
        fuori["nota_taglio"] = f"mostrate {quante} di {len(voci)}, ordinate per gravita'"

    # Gli aerei classificati sono allerte in senso proprio, ma vanno contati a
    # parte: sono decine e sommergerebbero le altre.
    tracciati = store.carica("tracked_flights")
    con_alert = [t for t in tracciati if t.get("alert_category")]
    if con_alert:
        fuori["velivoli_segnalati"] = {
            "quanti": len(con_alert),
            "dettaglio": "usa osint_militare per l'elenco",
        }

    buchi = _buchi(conteggi, ["gps_jamming", "ukraine_alerts", "volcanoes", "cctv"])
    if buchi:
        fuori["non_osservabile"] = buchi
    return fuori


# ── briefing 5: tutto attorno a un punto ─────────────────────────────────

LAYER_ZONA = ["gdelt", "news", "military_flights", "tracked_flights", "earthquakes",
              "weather_alerts", "firms_fires", "internet_outages", "military_bases",
              "power_plants", "datacenters", "telegram_osint", "ships",
              "gps_jamming", "ukraine_alerts", "crowdthreat"]


def zona(luogo: str, raggio_km: Optional[float] = None, per_layer: int = 5) -> Dict[str, Any]:
    """"Cosa c'e' vicino a Odessa" — tutto quello che sta davvero li'.

    Non usa il loro `brief_area`: quello restituisce `nearby` (locale) mescolato
    a `context_layers` (i primi N **mondiali**, non filtrati). Chiedendo Kyiv i
    terremoti erano in Indonesia.
    """
    posto = _posto(luogo)
    if posto is None:
        return _luogo_non_trovato("zona", luogo)

    store = get_store()
    dati = store.carica_molti(LAYER_ZONA)
    lat, lng = posto.coordinate
    raggio_km = _raggio(raggio_km, posto, 200)

    fuori: Dict[str, Any] = {
        "tipo": "zona",
        "ora_utc": _ora().isoformat(timespec="seconds"),
        "centro": _voce_centro(luogo, posto, raggio_km),
        "vicino": {},
    }
    vuoti: List[str] = []
    for layer in LAYER_ZONA:
        elementi = dati.get(layer) or []
        if not elementi:
            vuoti.append(layer)
            continue
        dentro = geo.entro(elementi, lat, lng, raggio_km)
        if not dentro:
            continue
        if layer == "gdelt":
            ridotti = [_voce_gdelt(e, con_urls=False) for e in
                       sorted(dentro, key=lambda e: -(e.get("num_articles") or 0))[:per_layer]]
        elif layer in ("military_flights", "tracked_flights"):
            ridotti = [_voce_volo(e) for e in dentro[:per_layer]]
        elif layer == "news":
            ridotti = [_voce_news(e) for e in dentro[:per_layer]]
        else:
            ridotti = sagome.comprimi(layer, dentro, massimo=per_layer)
        fuori["vicino"][layer] = {"quanti": len(dentro), "primi": ridotti}
    if vuoti:
        fuori["layer_vuoti"] = vuoti
    vecchi = _dati_vecchi(fuori["vicino"])
    if vecchi:
        fuori["dati_non_aggiornati"] = vecchi
    fuori["nota"] = "distanze ricalcolate qui, non fornite da ShadowBroker"
    return fuori
