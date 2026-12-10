"""Geografia: distanze vere e nomi dei posti.

Esiste perche' i filtri geografici di ShadowBroker non sono affidabili, e i due
difetti sono del tipo peggiore — non danno errore, danno il numero sbagliato:

  * `/api/ai/news-near` legge **solo** `radius`. Passando `radius_km` o
    `radius_miles` il valore viene ignorato e si ricade su 500 miglia:
    "notizie entro 50 km da Kyiv" restituisce Mosca e Varsavia.

  * `brief_area` mescola due cose in una risposta. `nearby` e' davvero locale,
    ma `context_layers` sono i **primi N mondiali senza filtro**. Chiedendo la
    zona di Kyiv i terremoti restituiti erano in Filippine, Indonesia e Cina —
    un modello che legge quel blocco dira' che c'e' stato un 5.1 vicino a Kyiv.

Da cui: **ogni distanza viene ricalcolata qui**, e ogni elemento consegnato al
modello porta con se' quanto dista, cosi' puo' dire "a 480 km" invece di far
finta che sia li'.

I nomi dei posti servono perche' GT etichetta le regioni con le coordinate
grezze (`"12.86,30.22"`), che a voce non significano niente.
"""

from __future__ import annotations

import logging
import math
import re
import threading
import time
import unicodedata
from dataclasses import dataclass, replace
from typing import Any, Dict, Iterable, List, Optional, Tuple

logger = logging.getLogger(__name__)

RAGGIO_TERRA_KM = 6371.0088
KM_PER_MIGLIO = 1.609344


def distanza_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Distanza sul grande cerchio (haversine)."""
    p = math.radians
    dlat = p(lat2 - lat1)
    dlng = p(lng2 - lng1)
    a = (math.sin(dlat / 2) ** 2
         + math.cos(p(lat1)) * math.cos(p(lat2)) * math.sin(dlng / 2) ** 2)
    return 2 * RAGGIO_TERRA_KM * math.asin(math.sqrt(min(1.0, a)))


def coordinate_di(elemento: Dict[str, Any]) -> Optional[Tuple[float, float]]:
    """Estrae (lat, lng) da un elemento, qualunque forma abbia.

    ShadowBroker usa almeno quattro convenzioni: `lat`/`lng`, `lat`/`lon`,
    `coords` come coppia, e la `geometry` GeoJSON (dove l'ordine e'
    **lng, lat** — invertito rispetto a tutto il resto, ed e' un classico modo
    di finire in mezzo all'oceano).
    """
    if not isinstance(elemento, dict):
        return None

    lat = elemento.get("lat")
    lng = elemento.get("lng", elemento.get("lon"))
    if isinstance(lat, (int, float)) and isinstance(lng, (int, float)):
        return float(lat), float(lng)

    c = elemento.get("coords")
    if isinstance(c, (list, tuple)) and len(c) >= 2:
        if isinstance(c[0], (int, float)) and isinstance(c[1], (int, float)):
            return float(c[0]), float(c[1])

    g = elemento.get("geometry")
    if isinstance(g, dict):
        coord = g.get("coordinates")
        # Solo i punti: per poligoni e linee il centroide sarebbe fuorviante.
        if (isinstance(coord, (list, tuple)) and len(coord) >= 2
                and isinstance(coord[0], (int, float))
                and isinstance(coord[1], (int, float))):
            return float(coord[1]), float(coord[0])
    return None


def punto_piu_vicino(elemento: Dict[str, Any], lat: float, lng: float) -> Optional[Tuple[float, float]]:
    """Il punto del riquadro `bounds` dell'elemento piu' vicino a (lat, lng): il punto stesso se e' dentro il riquadro. None se
    l'elemento non ha un riquadro valido (allora vale il suo punto).
    shortcut: si trova limitando lat e lng al riquadro, a 100 km sbaglia di pochi km."""
    b = elemento.get("bounds")
    if isinstance(b, dict):
        try:
            sud, ovest, nord, est = (float(b[k]) for k in ("south", "west", "north", "east"))
        except (KeyError, TypeError, ValueError):
            return None
        if sud <= nord and ovest <= est:
            return min(max(lat, sud), nord), min(max(lng, ovest), est)
    return None


def _distanza_da(elemento: Dict[str, Any], lat: float, lng: float, c: Tuple[float, float]) -> float:
    """Distanza dal punto a un elemento: al suo riquadro `bounds` se ce l'ha, altrimenti al suo punto.

    Un'allerta di zona (MeteoAlarm Italia: una regione) vale per ogni posto
    dentro la regione, non solo vicino al suo centro. Dentro il riquadro la
    distanza e' 0, fuori e' quella dal bordo piu' vicino. Riquadro assente o
    rovinato: vale il punto, come prima.
    """
    return distanza_km(lat, lng, *(punto_piu_vicino(elemento, lat, lng) or c))


def entro(elementi: Iterable[Dict[str, Any]], lat: float, lng: float,
          raggio_km: float, senza_coordinate: str = "escludi") -> List[Dict[str, Any]]:
    """Filtra per distanza vera e annota `_km` su ogni superstite.

    `senza_coordinate`:
      - `escludi`  (predefinito) — un elemento senza posizione non puo' essere
        dichiarato vicino. Silenzio meglio di una bugia.
      - `includi`  — lo tiene con `_km = None`, per i casi in cui l'assenza di
        coordinate e' comune e la pertinenza viene da altro (le notizie: solo
        17 su 40 sono geolocalizzate).
    """
    fuori: List[Dict[str, Any]] = []
    for e in elementi:
        c = coordinate_di(e)
        if c is None:
            if senza_coordinate == "includi":
                fuori.append({**e, "_km": None})
            continue
        d = _distanza_da(e, lat, lng, c)
        if d <= raggio_km:
            fuori.append({**e, "_km": round(d)})
    fuori.sort(key=lambda x: (x.get("_km") is None, x.get("_km") or 0))
    return fuori


# ── nomi dei posti ───────────────────────────────────────────────────────
# `reverse_geocoder` e' fra le dipendenze di ShadowBroker (non di Odysseus),
# quindi puo' non esserci: l'import e' pigro e il fallimento e' silenzioso.

_rg = None
_rg_provato = False
_rg_lock = threading.Lock()


def _geocoder():
    global _rg, _rg_provato
    with _rg_lock:
        if _rg_provato:
            return _rg
        _rg_provato = True
        try:
            import reverse_geocoder  # type: ignore
            _rg = reverse_geocoder
            logger.info("[shadowbroker] reverse_geocoder disponibile")
        except Exception:
            _rg = None
            logger.info("[shadowbroker] reverse_geocoder assente: i posti restano coordinate")
        return _rg


_cache_nomi: Dict[Tuple[float, float], str] = {}


def nome_del_posto(lat: float, lng: float) -> str:
    """"Kadugli, Southern Kordofan, SD" da 12.86, 30.22.

    Torna stringa vuota quando non si puo' determinare: chi chiama deve
    ripiegare sulle coordinate, non inventare un nome.
    """
    chiave = (round(lat, 2), round(lng, 2))
    if chiave in _cache_nomi:
        return _cache_nomi[chiave]
    rg = _geocoder()
    nome = ""
    if rg is not None:
        try:
            r = rg.search((lat, lng), mode=1, verbose=False)[0]
            parti = [r.get("name"), r.get("admin1"), r.get("cc")]
            nome = ", ".join(p for p in parti if p)
        except Exception:
            nome = ""
    _cache_nomi[chiave] = nome
    return nome


def etichetta(elemento: Dict[str, Any]) -> str:
    """Il nome piu' leggibile disponibile per un elemento."""
    for campo in ("name", "place", "title", "region_label", "site_name", "callsign"):
        v = elemento.get(campo)
        if isinstance(v, str) and v.strip():
            return v.strip()
    c = coordinate_di(elemento)
    if c:
        n = nome_del_posto(*c)
        if n:
            return n
        return f"{c[0]:.2f}, {c[1]:.2f}"
    return "(senza posizione)"


# ── posti noti ───────────────────────────────────────────────────────────
# Dizionario locale per i casi frequenti: nessuna rete, nessuna attesa.
# Non e' un geocoder completo. Il ripiego su Nominatim (tramite ShadowBroker,
# `/api/geocode/search`) sta in `trova_posto`, che e' la sola porta d'ingresso
# degli strumenti; `risolvi_posto` resta SOLO locale, per chi non puo'
# aspettare la rete.
#
# Le chiavi sono gia' normalizzate (minuscolo, senza accenti, niente trattini)
# e si cercano a PAROLA INTERA, le piu' lunghe prima: il confronto per pezzo di
# testo mandava "Romania" a Roma, "Somalia" in Mali, "Nigeria" in Niger,
# "Tirana" a Teheran (per via di "iran") e "South China Sea" a Pechino.
# Mai parole comuni da sole ("nero", "mare"): valgono dentro qualunque frase.

POSTI: Dict[str, Tuple[float, float]] = {
    "kyiv": (50.45, 30.52), "kiev": (50.45, 30.52), "ucraina": (49.0, 32.0),
    "ukraine": (49.0, 32.0), "odessa": (46.48, 30.73), "odesa": (46.48, 30.73),
    "kharkiv": (49.99, 36.23), "donetsk": (48.02, 37.80), "crimea": (45.3, 34.4),
    "mosca": (55.75, 37.62), "moscow": (55.75, 37.62), "russia": (55.75, 37.62),
    "bielorussia": (53.9, 27.57), "belarus": (53.9, 27.57), "minsk": (53.9, 27.57),
    "gaza": (31.5, 34.47), "israele": (31.78, 35.22), "israel": (31.78, 35.22),
    "libano": (33.89, 35.5), "lebanon": (33.89, 35.5), "beirut": (33.89, 35.5),
    "siria": (33.51, 36.28), "syria": (33.51, 36.28), "damasco": (33.51, 36.28),
    "iran": (35.69, 51.39), "teheran": (35.69, 51.39), "tehran": (35.69, 51.39),
    "iraq": (33.31, 44.36), "baghdad": (33.31, 44.36),
    "yemen": (15.35, 44.21), "sanaa": (15.35, 44.21),
    "mar rosso": (15.0, 42.0), "red sea": (15.0, 42.0),
    "hormuz": (26.57, 56.25), "stretto di hormuz": (26.57, 56.25),
    "golfo persico": (26.5, 52.0), "persian gulf": (26.5, 52.0),
    "taiwan": (23.7, 121.0), "cina": (39.9, 116.4), "china": (39.9, 116.4),
    "corea del nord": (39.03, 125.75), "north korea": (39.03, 125.75),
    "sudan": (15.5, 32.55), "khartoum": (15.5, 32.55),
    "libia": (32.89, 13.19), "libya": (32.89, 13.19),
    "sahel": (14.5, 0.0), "mali": (12.65, -8.0), "niger": (13.51, 2.11),
    "venezuela": (10.48, -66.9), "caracas": (10.48, -66.9),
    "afghanistan": (34.53, 69.17), "kabul": (34.53, 69.17),
    "pakistan": (33.68, 73.05), "india": (28.61, 77.21),
    "polonia": (52.23, 21.01), "poland": (52.23, 21.01), "varsavia": (52.23, 21.01),
    "baltico": (57.0, 20.0), "baltic": (57.0, 20.0),
    "mar baltico": (57.0, 20.0), "baltic sea": (57.0, 20.0),
    "italia": (41.9, 12.5), "italy": (41.9, 12.5), "roma": (41.9, 12.5),
    "londra": (51.51, -0.13), "london": (51.51, -0.13),
    "parigi": (48.86, 2.35), "paris": (48.86, 2.35),
    "berlino": (52.52, 13.4), "berlin": (52.52, 13.4),
    # "Madrid" da solo andava al geocoder, che sceglieva quella della Colombia (8 dic, Q10 di VERIFICA)
    "madrid": (40.42, -3.7),
    "washington": (38.9, -77.04), "new york": (40.71, -74.01),
    "europa": (50.0, 15.0), "europe": (50.0, 15.0),
    # Prima "Unione Europea" arrivava all'Europa per pezzo di testo ("europe"
    # dentro "europea"): col confronto a parola intera servono le voci.
    "unione europea": (50.0, 15.0), "european union": (50.0, 15.0),
    "medio oriente": (31.0, 40.0), "middle east": (31.0, 40.0),
    # Mari e stretti (27 set, caso Mar Nero). Centro del Mar Nero dalla
    # verifica: con 650 km restano dentro Sebastopoli, Odessa, il Bosforo,
    # Varna, Sochi e Batumi (632 km).
    "mar nero": (43.4, 34.3), "mare nero": (43.4, 34.3), "black sea": (43.4, 34.3),
    "mar d'azov": (46.1, 36.6), "mare d'azov": (46.1, 36.6),
    "sea of azov": (46.1, 36.6), "azov": (46.1, 36.6),
    "stretto di kerch": (45.3, 36.5), "kerch strait": (45.3, 36.5), "kerch": (45.3, 36.5),
    "bosforo": (41.1, 29.05), "stretto del bosforo": (41.1, 29.05),
    "bosphorus": (41.1, 29.05), "bosporus": (41.1, 29.05),
    "dardanelli": (40.2, 26.4), "dardanelles": (40.2, 26.4),
    "mediterraneo": (35.5, 18.0), "mar mediterraneo": (35.5, 18.0),
    "mediterranean": (35.5, 18.0), "mediterranean sea": (35.5, 18.0),
    "mar egeo": (38.5, 25.0), "egeo": (38.5, 25.0), "aegean": (38.5, 25.0),
    "aegean sea": (38.5, 25.0),
    "adriatico": (43.0, 15.5), "mar adriatico": (43.0, 15.5),
    "adriatic": (43.0, 15.5), "adriatic sea": (43.0, 15.5),
    "mar caspio": (42.0, 50.5), "caspio": (42.0, 50.5),
    "caspian": (42.0, 50.5), "caspian sea": (42.0, 50.5),
    "mare del nord": (56.0, 3.0), "north sea": (56.0, 3.0),
    "mare di barents": (74.0, 38.0), "barents": (74.0, 38.0), "barents sea": (74.0, 38.0),
    "mar cinese meridionale": (12.0, 114.0), "south china sea": (12.0, 114.0),
    "mar cinese orientale": (29.0, 125.0), "east china sea": (29.0, 125.0),
    "stretto di taiwan": (24.0, 119.5), "taiwan strait": (24.0, 119.5),
    "golfo di aden": (12.5, 48.0), "gulf of aden": (12.5, 48.0),
    "bab el mandeb": (12.58, 43.33), "bab al mandab": (12.58, 43.33),
    "suez": (30.5, 32.35), "canale di suez": (30.5, 32.35), "suez canal": (30.5, 32.35),
    "oceano indiano": (-10.0, 75.0), "indian ocean": (-10.0, 75.0),
    # Paesi e citta' attorno al Mar Nero e nei falsi positivi di prima.
    "istanbul": (41.01, 28.98),
    "turchia": (39.93, 32.86), "turkey": (39.93, 32.86), "turkiye": (39.93, 32.86),
    "ankara": (39.93, 32.86),
    "sebastopoli": (44.6, 33.52), "sevastopol": (44.6, 33.52),
    "novorossiysk": (44.72, 37.77), "novorossijsk": (44.72, 37.77),
    "sochi": (43.6, 39.73), "mariupol": (47.1, 37.55),
    "kherson": (46.64, 32.61), "cherson": (46.64, 32.61),
    "zaporizhzhia": (47.84, 35.14), "zaporizhia": (47.84, 35.14),
    "mykolaiv": (46.97, 32.0),
    "kaliningrad": (54.71, 20.51),
    "bulgaria": (42.7, 23.32), "varna": (43.21, 27.91),
    "romania": (44.43, 26.1), "bucarest": (44.43, 26.1), "bucharest": (44.43, 26.1),
    "constanta": (44.18, 28.63),
    "moldavia": (47.01, 28.86), "moldova": (47.01, 28.86), "chisinau": (47.01, 28.86),
    "georgia": (41.72, 44.79), "tbilisi": (41.72, 44.79), "batumi": (41.64, 41.63),
    "somalia": (2.05, 45.32), "mogadiscio": (2.05, 45.32), "mogadishu": (2.05, 45.32),
    "nigeria": (9.08, 7.4), "abuja": (9.08, 7.4),
}

# Raggio predefinito delle aree grandi, usato quando il modello non passa
# `raggio_km`: 200 km di `osint_zona` coprono un terzo del Mar Nero. I paesi
# restano senza: il loro punto e' la capitale, un raggio "da paese" li'
# sarebbe una finzione. Solo le aree NUOVE del 27 set: Baltico, Mar Rosso e
# Golfo Persico c'erano gia' e restano coi predefiniti di ogni strumento
# (militare e allerte 1000 km, zona 200, notizie 400). Un raggio d'area li'
# restringeva in silenzio militare e allerte (Baltico 1000 -> 600: fuori San
# Pietroburgo e il Golfo di Finlandia).
RAGGI_KM: Dict[str, float] = {
    **dict.fromkeys(("mar nero", "mare nero", "black sea"), 650.0),
    **dict.fromkeys(("mar d'azov", "mare d'azov", "sea of azov", "azov"), 200.0),
    **dict.fromkeys(("stretto di kerch", "kerch strait", "kerch"), 60.0),
    **dict.fromkeys(("bosforo", "stretto del bosforo", "bosphorus", "bosporus"), 60.0),
    **dict.fromkeys(("dardanelli", "dardanelles"), 80.0),
    **dict.fromkeys(("mediterraneo", "mar mediterraneo", "mediterranean",
                     "mediterranean sea"), 1500.0),
    **dict.fromkeys(("mar egeo", "egeo", "aegean", "aegean sea"), 350.0),
    **dict.fromkeys(("adriatico", "mar adriatico", "adriatic", "adriatic sea"), 400.0),
    **dict.fromkeys(("mar caspio", "caspio", "caspian", "caspian sea"), 600.0),
    **dict.fromkeys(("mare del nord", "north sea"), 500.0),
    **dict.fromkeys(("mare di barents", "barents", "barents sea"), 700.0),
    **dict.fromkeys(("mar cinese meridionale", "south china sea"), 1000.0),
    **dict.fromkeys(("mar cinese orientale", "east china sea"), 600.0),
    **dict.fromkeys(("stretto di taiwan", "taiwan strait"), 250.0),
    **dict.fromkeys(("golfo di aden", "gulf of aden"), 400.0),
    **dict.fromkeys(("bab el mandeb", "bab al mandab"), 100.0),
    **dict.fromkeys(("suez", "canale di suez", "suez canal"), 150.0),
    **dict.fromkeys(("oceano indiano", "indian ocean"), 3000.0),
}

# Aggettivi etnici -> chiave di POSTI. Col confronto a parola intera "aerei
# iraniani" non conterrebbe piu' "iran": prima funzionava per caso, ora per
# scelta. Valgono solo se nel testo non c'e' un nome di posto vero ("base
# russa in Siria" e' la Siria). "indiana" manca apposta (lo stato USA), e
# "Oceano Indiano" e' una chiave di POSTI, quindi vince lei.
# Revisione del pacchetto C: niente russo e cinese. Paesi enormi con coste su
# piu' mari: la capitale non e' mai il posto giusto ("navi cinesi", "Mar
# Cinese" e "flotta russa" finivano a Pechino e a Mosca); meglio il geocoder o
# l'errore che dice come recuperare. E un aggettivo accanto a un mare, un golfo,
# una costa o un confine qualifica quello, non il paese (_ELEMENTI_GEOGRAFICI).
AGGETTIVI: Dict[str, str] = {
    **dict.fromkeys(("iraniano", "iraniani", "iraniana", "iraniane",
                     "iranian", "iranians"), "iran"),
    **dict.fromkeys(("ucraino", "ucraini", "ucraine", "ukrainian", "ukrainians"), "ucraina"),
    **dict.fromkeys(("israeliano", "israeliani", "israeliana", "israeliane",
                     "israeli", "israelis"), "israele"),
    **dict.fromkeys(("palestinese", "palestinesi", "palestinian", "palestinians"), "gaza"),
    **dict.fromkeys(("siriano", "siriani", "siriana", "siriane", "syrian", "syrians"), "siria"),
    **dict.fromkeys(("libanese", "libanesi", "lebanese"), "libano"),
    **dict.fromkeys(("iracheno", "iracheni", "irachena", "irachene", "iraqi", "iraqis"), "iraq"),
    **dict.fromkeys(("yemenita", "yemeniti", "yemeni"), "yemen"),
    **dict.fromkeys(("turco", "turchi", "turca", "turche", "turkish"), "turchia"),
    **dict.fromkeys(("polacco", "polacchi", "polacca", "polacche", "polish"), "polonia"),
    **dict.fromkeys(("bielorusso", "bielorussi", "bielorussa", "bielorusse",
                     "belarusian"), "bielorussia"),
    **dict.fromkeys(("taiwanese", "taiwanesi"), "taiwan"),
    **dict.fromkeys(("nordcoreano", "nordcoreani", "nordcoreana", "nordcoreane",
                     "north korean"), "corea del nord"),
    **dict.fromkeys(("sudanese", "sudanesi"), "sudan"),
    **dict.fromkeys(("libico", "libici", "libica", "libiche", "libyan"), "libia"),
    **dict.fromkeys(("venezuelano", "venezuelani", "venezuelana", "venezuelane",
                     "venezuelan"), "venezuela"),
    **dict.fromkeys(("afghano", "afghani", "afghana", "afghane", "afgano", "afgani",
                     "afgana", "afgane", "afghan"), "afghanistan"),
    **dict.fromkeys(("pakistano", "pakistani", "pakistana", "pakistane"), "pakistan"),
    **dict.fromkeys(("indiano", "indiani", "indiane", "indian"), "india"),
    **dict.fromkeys(("rumeno", "rumeni", "rumena", "rumene", "romeno", "romeni",
                     "romanian"), "romania"),
    **dict.fromkeys(("bulgaro", "bulgara", "bulgare", "bulgarian"), "bulgaria"),
    **dict.fromkeys(("georgiano", "georgiani", "georgiana", "georgiane"), "georgia"),
    **dict.fromkeys(("somalo", "somali", "somala", "somale"), "somalia"),
    **dict.fromkeys(("nigeriano", "nigeriani", "nigeriana", "nigeriane",
                     "nigerian"), "nigeria"),
}

# Parole che vogliono dire "tutto il mondo": per militare e allerte sono il
# luogo vuoto, non un posto da cercare.
_MONDO = frozenset({
    "mondo", "il mondo", "tutto il mondo", "nel mondo", "globale", "globo", "pianeta",
    "ovunque", "world", "the world", "whole world", "worldwide", "global", "everywhere",
})

_APOSTROFI = str.maketrans({"’": "'", "‘": "'", "`": "'", "´": "'",
                            "ʼ": "'"})


def normalizza(testo: Any) -> str:
    """Minuscolo, senza accenti, apostrofo dritto, trattini come spazi."""
    t = str(testo or "").translate(_APOSTROFI)
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[-‐-―_]", " ", t.lower())
    return re.sub(r"\s+", " ", t).strip()


def _regex_parole(chiavi: Iterable[str]) -> "re.Pattern[str]":
    """Stesso schema del riflesso mappa (riflesso.py): parola intera, le
    chiavi piu' lunghe prima, spazi elastici fra le parole di una chiave."""
    ordinate = sorted({normalizza(k) for k in chiavi}, key=len, reverse=True)
    return re.compile(
        r"(?<!\w)("
        + "|".join(r"\s+".join(re.escape(p) for p in k.split()) for k in ordinate)
        + r")(?!\w)"
    )


# Chiavi ambigue (revisione del pacchetto C): da sole valgono il paese, dentro
# una frase no. "Atlanta, Georgia" e "Stato della Georgia USA" finivano a
# Tbilisi senza passare dal geocoder, anche in osint_notizie.
_SOLO_ESATTE = frozenset({"georgia", "turkey"})

# Parole che fanno di un aggettivo il qualificativo di un luogo fisico, non il
# paese: "Mar Cinese", "costa libica", "confine russo-ucraino".
_ELEMENTI_GEOGRAFICI_RE = re.compile(
    r"(?<!\w)(?:mar|mare|mari|oceano|golfo|stretto|canale|costa|coste|confine|"
    r"confini|frontiera|sea|ocean|gulf|strait|channel|coast|border)(?!\w)"
)

_INDICE_POSTI: Dict[str, str] = {normalizza(k): k for k in POSTI}
_POSTI_RE = _regex_parole(k for k in POSTI if k not in _SOLO_ESATTE)
_INDICE_AGGETTIVI: Dict[str, str] = {normalizza(k): v for k, v in AGGETTIVI.items()}
_AGGETTIVI_RE = _regex_parole(AGGETTIVI)


@dataclass(frozen=True)
class Posto:
    """Un luogo risolto, con la strada da cui e' arrivato.

    `fonte`: coordinate | dizionario | aggettivo | geocoder. `etichetta` c'e'
    solo col geocoder (il nome completo che ha trovato: va mostrato, perche'
    Nominatim puo' sbagliare). `raggio_km` solo per le aree grandi.
    """
    lat: float
    lng: float
    nome: str
    fonte: str
    raggio_km: Optional[float] = None
    etichetta: Optional[str] = None
    # Testo per il MODELLO (inglese): lo stesso nome esiste anche in un altro
    # paese ("Madrid" Spagna e Colombia). Solo col geocoder.
    ambiguo: Optional[str] = None

    @property
    def coordinate(self) -> Tuple[float, float]:
        return self.lat, self.lng


def _coordinate_testuali(t: str) -> Optional[Tuple[float, float]]:
    """ "43.4,34.3", "43.4, 34.3", "(43.4, 34.3)". """
    s = t.strip().strip("()[]").strip()
    if "," not in s:
        return None
    pezzi = [p.strip() for p in s.split(",")]
    if len(pezzi) != 2:
        return None
    try:
        lat, lng = float(pezzi[0]), float(pezzi[1])
    except ValueError:
        return None
    if -90 <= lat <= 90 and -180 <= lng <= 180:
        return lat, lng
    return None


def _da_chiave(chiave: str, fonte: str) -> "Posto":
    lat, lng = POSTI[chiave]
    return Posto(lat, lng, chiave, fonte, RAGGI_KM.get(chiave))


def posto_locale(testo: Any) -> Optional[Posto]:
    """Coordinate, poi voce esatta di POSTI, poi il primo nome a parola intera
    (il piu' lungo in quel punto; le chiavi ambigue solo esatte), poi un
    aggettivo etnico se non qualifica un mare, una costa o un confine.
    Nessuna rete."""
    grezzo = str(testo or "").strip()
    if not grezzo:
        return None
    c = _coordinate_testuali(grezzo)
    if c is not None:
        return Posto(c[0], c[1], f"{c[0]:g},{c[1]:g}", "coordinate")
    t = normalizza(grezzo)
    if not t:
        return None
    chiave = _INDICE_POSTI.get(t)
    if chiave is not None:
        return _da_chiave(chiave, "dizionario")
    m = _POSTI_RE.search(t)
    if m is not None:
        return _da_chiave(_INDICE_POSTI[re.sub(r"\s+", " ", m.group(1))], "dizionario")
    m = _AGGETTIVI_RE.search(t)
    if m is not None and not _ELEMENTI_GEOGRAFICI_RE.search(t):
        return _da_chiave(_INDICE_AGGETTIVI[re.sub(r"\s+", " ", m.group(1))], "aggettivo")
    return None


def risolvi_posto(testo: str) -> Optional[Tuple[float, float]]:
    """Da un nome (o "lat,lng") a coordinate, SOLO dal dizionario. None se non
    riconosciuto. Gli strumenti usano `trova_posto`, che ripiega sul geocoder."""
    p = posto_locale(testo)
    return p.coordinate if p is not None else None


def e_mondo(testo: Any) -> bool:
    """True per "mondo", "worldwide" e simili: il luogo vuoto, non un posto."""
    return normalizza(testo) in _MONDO


def nome_leggibile(nome: str) -> str:
    """'mar nero' -> 'Mar Nero', 'stretto di hormuz' -> 'Stretto di Hormuz'."""
    minori = {"di", "del", "della", "dello", "dei", "degli", "delle", "of", "el", "al"}
    return " ".join(p if p in minori else p[:1].upper() + p[1:] for p in str(nome).split())


# ── ripiego sul geocoder di ShadowBroker ─────────────────────────────────
# `/api/geocode/search` (Nominatim, cache 15 min lato loro, 30 richieste al
# minuto). E' lo stesso canale di `osint_geocode`: nessuna uscita nuova verso
# fuori, cambia solo che il recupero lo fa il codice e non un giro del modello.
#
# `place_rank` di Nominatim: 2 mari e continenti, 4 paesi, 8 regioni,
# 12 province, 16 citta', 18 cittadine, 19-20 villaggi, 26+ strade ed edifici.
# Si prende il PRIMO risultato valido: Nominatim li ordina per importanza
# (Madrid di Spagna prima di Madrid di Colombia, Valencia citta' prima della
# Comunita'). Prima si prendeva il rango piu' basso fra i primi tre, e dava la
# Madrid colombiana (rango 12 contro 15), la regione Valencia, lo stato di
# Cordoba (Q10 di VERIFICA, 8 dic). "Mar Nero" che e' anche un ristorante lo
# regge il tetto di rango (RANGO_LUOGO); senza tetto si preferiscono comunque
# i risultati fino a RANGO_LUOGO.

RANGO_AREA = 18
# Tetto per tutti gli altri strumenti (mappa, zona, militare, allerte,
# sorveglianza, radio, satellite): fino ai villaggi e ai quartieri, mai strade,
# edifici o locali (26+). Revisione del pacchetto C: senza tetto, se Nominatim
# restituiva solo una via o il "ristorante Mar Nero", vinceva quello. Chi non
# trova il posto riceve l'errore che dice come recuperare (osint_geocode).
RANGO_LUOGO = 20
_GEOCODER_RISULTATI = 5  # 5 e non 3: serve a vedere "Valencia" anche in Venezuela; e' una chiamata sola
_GEOCODER_TIMEOUT_S = 10.0
_GEOCODER_TTL_TROVATO_S = 6 * 3600.0
_GEOCODER_TTL_VUOTO_S = 600.0
_GEOCODER_MAX_VOCI = 256
_GEOCODER_MAX_CARATTERI = 80

_cache_geocoder: Dict[Tuple[str, Optional[int]], Tuple[float, Optional[Posto]]] = {}
_cache_geocoder_lock = threading.Lock()


def _cerca_geocoder(testo: str) -> List[Dict[str, Any]]:
    """Una chiamata a ShadowBroker. Le eccezioni salgono: le gestisce chi chiama."""
    from src.shadowbroker.client import get_client
    r = get_client().http_get("/api/geocode/search",
                              {"q": testo, "limit": _GEOCODER_RISULTATI},
                              timeout=_GEOCODER_TIMEOUT_S)
    risultati = r.get("results") if isinstance(r, dict) else None
    return [x for x in (risultati or []) if isinstance(x, dict)]


def _validi(risultati: List[Dict[str, Any]],
            rango_massimo: Optional[int]) -> List[Tuple[int, Dict[str, Any]]]:
    """(rango, risultato) nell'ordine di Nominatim: coordinate sensate e, col tetto, un rango ammesso."""
    validi = []
    for x in risultati[:_GEOCODER_RISULTATI]:
        lat, lng = x.get("lat"), x.get("lng")
        if not isinstance(lat, (int, float)) or not isinstance(lng, (int, float)):
            continue
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            continue
        rango = x.get("place_rank") if isinstance(x.get("place_rank"), int) else None
        if rango_massimo is not None and (rango is None or rango > rango_massimo):
            continue
        validi.append((rango if rango is not None else 99, x))
    return validi


def _scegli_risultato(risultati: List[Dict[str, Any]],
                      rango_massimo: Optional[int]) -> Optional[Dict[str, Any]]:
    """Il primo risultato valido: l'ordine di Nominatim e' per importanza."""
    validi = _validi(risultati, rango_massimo)
    if rango_massimo is None:  # senza tetto un ristorante non batte comunque un luogo
        validi = [v for v in validi if v[0] <= RANGO_LUOGO] or validi
    return validi[0][1] if validi else None


def _pezzi_etichetta(etichetta: Any) -> List[str]:
    return [p.strip() for p in str(etichetta or "").split(",") if p.strip()]


def _nome_breve(etichetta: Any) -> str:
    """"Madrid, Community of Madrid, Spain" -> "Madrid, Spain"."""
    p = _pezzi_etichetta(etichetta)
    return f"{p[0]}, {p[-1]}" if len(p) > 1 else (p[0] if p else "")


def _nota_ambiguo(risultati: List[Dict[str, Any]], scelto: Dict[str, Any],
                  rango_massimo: Optional[int]) -> Optional[str]:
    """Se lo stesso nome esiste anche in un altro paese fra i primi risultati,
    lo dice al modello: un luogo sbagliato in silenzio e' un errore grave per
    l'OSINT. Il nome deve coincidere (Valencia non e' la "Valencian Community"),
    il paese e' l'ultimo pezzo dell'etichetta."""
    pezzi = _pezzi_etichetta(scelto.get("label"))
    if not pezzi:
        return None
    nome, paese = normalizza(pezzi[0]), normalizza(pezzi[-1])
    visti, altri = {paese}, []
    for _, x in _validi(risultati, rango_massimo):
        if x is scelto:
            continue
        p = _pezzi_etichetta(x.get("label"))
        if len(p) > 1 and normalizza(p[0]) == nome and normalizza(p[-1]) not in visti:
            visti.add(normalizza(p[-1]))
            altri.append(_nome_breve(x.get("label")))
    if not altri:
        return None
    return (f"the name is ambiguous: I used {_nome_breve(scelto.get('label'))} (the first match found, not necessarily the one meant), but "
            f"{' / '.join(altri[:2])} exist{'s' if len(altri) == 1 else ''} too. If the user meant another one, "
            "say which and call again with its lat,lng.")


def geocodifica(testo: Any, rango_massimo: Optional[int] = None) -> Optional[Posto]:
    """Il posto secondo Nominatim, o None. Con cache nel processo.

    `rango_massimo` scarta strade, edifici e locali: serve a chi legge un
    nome sbagliato come posto ("Leonardo" non deve diventare un paesino).
    Un errore di rete non finisce in cache: al prossimo giro si riprova.
    """
    q = re.sub(r"\s+", " ", str(testo or "")).strip()
    t = normalizza(q)
    if not t or len(t) > _GEOCODER_MAX_CARATTERI or t in _MONDO:
        return None
    chiave = (t, rango_massimo)
    ora = time.time()
    with _cache_geocoder_lock:
        voce = _cache_geocoder.get(chiave)
        if voce is not None and voce[0] > ora:
            return voce[1]
    try:
        risultati = _cerca_geocoder(q)
    except Exception as e:
        logger.info("[geo] geocoder non disponibile per %r: %s", q, str(e)[:120])
        return None
    scelto = _scegli_risultato(risultati, rango_massimo)
    posto = None
    if scelto is not None:
        etichetta = str(scelto.get("label") or "").strip()[:160] or None
        posto = Posto(float(scelto["lat"]), float(scelto["lng"]), q, "geocoder",
                      None, etichetta, _nota_ambiguo(risultati, scelto, rango_massimo))
    scadenza = ora + (_GEOCODER_TTL_TROVATO_S if posto else _GEOCODER_TTL_VUOTO_S)
    with _cache_geocoder_lock:
        if len(_cache_geocoder) >= _GEOCODER_MAX_VOCI:
            for k in list(_cache_geocoder)[: _GEOCODER_MAX_VOCI // 4]:
                _cache_geocoder.pop(k, None)
        _cache_geocoder[chiave] = (scadenza, posto)
    logger.info("[geo] geocoder %r -> %s", q,
                f"{posto.lat:.2f},{posto.lng:.2f} ({posto.etichetta})" if posto else "niente")
    return posto


def trova_posto(testo: Any, rete: bool = True,
                rango_massimo: Optional[int] = RANGO_LUOGO) -> Optional[Posto]:
    """LA risoluzione dei luoghi degli strumenti (mappa, zona, militare,
    allerte, notizie, sorveglianza): dizionario locale, poi geocoder.
    `rango_massimo=None` toglie il tetto (nessuno strumento lo fa)."""
    p = posto_locale(testo)
    if p is None:
        return geocodifica(testo, rango_massimo=rango_massimo) if rete else None
    if rete and _solo_il_paese_dopo_la_virgola(testo, p):
        # "Milan, Italy" e "Aleppo, Syria": il dizionario conosceva solo il paese e
        # mandava a Roma o Damasco. Prima la citta' col geocoder; se non c'e' o non
        # risponde, il paese, ma dicendolo al modello.
        g = geocodifica(testo, rango_massimo=rango_massimo)
        if g is not None:
            return g
        prima = str(testo).split(",", 1)[0].strip()
        return replace(p, ambiguo=(
            f"'{prima}' was not found: I used the center of '{p.nome}' instead (the whole country or area, "
            "not the town the user named). Say so, and ask for lat,lng or a nearby known place."))
    return p


def _solo_il_paese_dopo_la_virgola(testo: Any, p: "Posto") -> bool:
    """True se "citta', paese" e' stato risolto solo dal paese: il pezzo prima
    della virgola e' un nome che il dizionario non conosce."""
    if p.fonte not in ("dizionario", "aggettivo"):
        return False
    prima, virgola, dopo = str(testo or "").partition(",")
    return bool(virgola and prima.strip() and dopo.strip()) and posto_locale(prima) is None
