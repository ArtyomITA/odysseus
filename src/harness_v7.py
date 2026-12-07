"""Vergilius, harness v7 (6 dic 2026). Le riparazioni della revisione di Fable (ricerche/harness-lfm/06-revisione-fable.md),
misurate sul banco vero (scripts/banco-vero, varianti_vero.py). Stesse trasformazioni del banco, applicate qui al
payload finale che Odysseus manda al modello, cosi' il modello riceve esattamente cio' che il banco ha misurato.

Accensione: VERGILIUS_HARNESS=v7 (P5 si spegne). Interruttori: VERGILIUS_HARNESS_V7="fresco,tetto,lingua,..."
(vuoto = insieme scelto dal banco, vedi PREDEFINITI). Solo con il profilo Intelligence/Financial acceso.
  fresco     tool_choice=required solo se la domanda chiede davvero un dato (niente fughe sui saluti con "today")
  tetto      max_tokens 4096 per giro
  lingua     via "answer in Italian"; risposta nella lingua dell'utente + riga "Reply language" calcolata dal codice
  pulisci    via direttiva map/navigation, local-machine mode, blocchi UNTRUSTED (skill, memorie) e turni U+2063,
             righe che nominano strumenti non offerti
  strumenti  lista fissa (harness_v7_strumenti.json: chip Intelligence+Financial+Vista+Computer+Browser, senza media
             e file, + osint_situazione e osint_allerte), meno cio' che il profilo disabilita
  descrizioni description ritoccate (App, Clipboard, manage_memory, osint_*, fin_mercati), valori in inglese
  ricette    ricette P5 scelte dal lessico accanto alla domanda (system invariato)
  appunti    domanda con appunti/clipboard senza ricorda/memoria -> manage_memory non offerta
  intenti    strumento d'intento mostra_sulla_mappa(cosa, dove): il codice prende i dati e li evidenzia
  pensiero / obbligo / prossimo / ciclo: comportamenti del loop (agganci in agent_loop.py)
  giorno     (6 dic pom.) con risposta in italiano, la data di oggi gia' in italiano accanto alla domanda
             (il modello traduceva "Sunday" in "sabato")
  descrizioni3 (6 dic pom.) browser_open: solo se l'utente chiede di aprire una pagina (si fermava sull'approvazione)
  rilancio   (6 dic pom., loop) giro con required finito a parole: il rilancio tiene required, poi uno senza
  giorno2    (6 dic pom.) come giorno, ma la data italiana nel blocco di contesto (accanto alla domanda la leggeva
             come detta dall'utente)
  panoramica (6 dic pom., loop) panoramica finanziaria: dopo un fin_ il risultato chiede i fin_ della ricetta mancanti
  browser    (6 dic pom.) browser_* offerti solo se la domanda chiede di aprire, visitare o navigare
  confine    (6 dic sera) "User's message: " prima della frase dell'utente: attaccata al blocco di contesto il modello
             la leggeva come contesto ("the user hasn't asked anything yet", t6 rispondeva "noted" a parole)
  memoria    (6 dic sera, con ricette) "ricordati che / remember that" -> riga che chiede manage_memory
  scrivi     (6 dic sera, con ricette) app aperta in un turno prima + "scrivici/write" -> riga che chiede Type
  meteo / meteo2 / mappa2  (6 dic sera, in prova; commento accanto a schema_meteo) get_weather sempre / solo sul meteo;
             "mostra solo X" con livelli se X e' un livello della mappa
"""
import datetime
import copy
import json
import os
import re
from pathlib import Path

from src import harness_p5 as h

# Variante scelta dal banco vero: H9 la notte del 6 dic (72/76), H10d il pomeriggio (87/88 contro 82/88 di H9, banco v3),
# H11c la sera (H10d + confine, memoria, scrivi: banco v4 con turni PC e memoria, H11b 96/98 contro 91/98, m7 4/4),
# H12b la notte del 7 (H11c + meteo2: get_weather sulle domande di meteo, 117/118 contro 114/118 su 59 domande)
PREDEFINITI = ("appunti,articolo,browser,ciclo,confine,descrizioni,descrizioni2,descrizioni3,fresco,giorno2,intenti,lingua,"
               "memoria,meteo2,obbligo,obbligo2,panoramica,percorso,prossimo,pulisci,recon,ricette,rilancio,scrivi,strumenti,"
               "telecamere,tetto8k")
_FILE_STRUMENTI = Path(__file__).with_name("harness_v7_strumenti.json")


def attivo() -> bool:
    return (os.getenv("VERGILIUS_HARNESS", "") or "").strip().lower() == "v7"


def flag() -> set:
    v = (os.getenv("VERGILIUS_HARNESS_V7", "") or PREDEFINITI).strip()
    return {x.strip() for x in v.split(",") if x.strip()}


# ── lingua ─────────────────────────────────────────────────────────────────────
_IT = re.compile(r"(?i)\b(il|lo|la|le|gli|che|di|del|della|dei|per|non|sono|cosa|come|sulla|sul|negli|nel|questo|"
                 r"questi|ciao|grazie|oggi|apri|aprimi|mostrami|metti|chi|qual|quanto|quanti|ricordati|segnami|"
                 r"adesso|tutto|sta|stai|e'|è|anche|ultimi|giorni|mondo|schermo|appunti|scrivi)\b")
_EN = re.compile(r"(?i)\b(the|what|who|which|how|is|are|on|in|of|to|and|my|me|you|your|today|now|right|show|open|"
                 r"put|remember|that|does|mean|any|over|have|done|last|few|days|much|spend|total|write|hi|good|"
                 r"morning|help|with|can|latest|moved|ones|runs|since|when)\b")


def lingua(testo: str) -> str:
    t = str(testo or "")
    return "it" if len(_IT.findall(t)) >= len(_EN.findall(t)) else "en"


_DATO = re.compile(r"(?i)notizi|news|prezz|price|quot|bors|stock|share|market|mercat|titol|contratt|contract|appalt|"
                   r"allert|alert|allarm|meteo|weather|guerra|war\b|bellic|militar|aere|aircraft|flight|vol[io]\b|"
                   r"nav[ei]\b|ship|succed|happening|going on|situazion|insider|mspr|ceo|guida|runs\b|chi e'|who('s| is)|"
                   r"finanz|financ|econom|quadro|overview|panoram")  # 6 dic: e2e "quadro generale... info finanziarie"

def vuole_dato(domanda: str) -> bool:
    """F1 "fresco": la domanda chiede davvero un dato. Lo usa anche agent_loop per non mettere required dove
    l'harness lo toglierebbe (se no un saluto con "oggi" faceva scattare il rilancio del giro required)."""
    return bool(_DATO.search(str(domanda or "")))


_DESC_PREPEND = {
    "mcp__windows__App": "Open, start or switch to an app NOW when the user asks ('open X', 'apri X', 'aprimi X'): "
                         "mode='launch', name='X'. Do it; do not explain the steps. ",
    "mcp__windows__Clipboard": "Windows clipboard ('appunti' in Italian). 'put X in the clipboard' / 'metti negli "
                               "appunti X' / 'copia X' -> mode='set', text='X'. ",
    "manage_memory": "Long-term facts about the user ('remember that...', 'ricordati che...'). NOT the clipboard: "
                     "'appunti' = clipboard. ",
    "osint_notizie": "Call with NO arguments for the top world events right now (wars, attacks, strikes, bombings). ",
    "osint_situazione": "What is happening in the world right now: wars, attacks, strikes, bombings, crises "
                        "('what's going on', 'cosa succede'). ",
    "osint_allerte": "Alerts right now ('alerts', 'allerte', 'allarmi'), also for one country or region. ",
    "fin_mercati": "Stock prices and markets ('defense stocks', 'titoli della difesa' = shares, not news headlines). ",
}
_DESC_VIA = {
    "mcp__windows__App": "If launching an application is known to take focus or disrupt the user, obtain permission "
                         "first, reusing existing authorization.",
    "mcp__windows__Clipboard": "Avoid using it merely to pass data between tools and coordinate known interference "
                               "with the user.",
}
_DESC_PREPEND2 = {  # H7, interruttore "descrizioni2" (si somma a "descrizioni"), uguale al banco
    "mcp__windows__App": "After launching, to write text in the app call mcp__windows__Type(text=...) right away: the "
                         "new window already has focus, no need to look at the screen first. ",
    "fin_insider": "MSPR = Monthly Share Purchase Ratio, the insider-sentiment score from -100 to +100 ('cos'e' "
                   "l'MSPR', 'what does MSPR mean'): ALWAYS answer it with this tool, never from the web or memory. ",
}
_DESC_PREPEND3 = {  # interruttore "descrizioni3", uguale al banco
    "browser_open": "Opens a VISIBLE browser on the user's PC and first asks the user's approval: use it only when the "
                    "user asks to open, visit or browse a site. To answer a question (who, what, since when), "
                    "osint_web already returns the facts. ",
}
# "browser" (H10d): strumenti browser_* solo se la domanda chiede di aprire, visitare o navigare (dopo osint_web il
# modello apriva i link: dal vivo si fermava sull'approvazione, nel banco girava a vuoto fino a risposta rotta)
_NAVIGA = re.compile(r"(?i)\b(apri|aprimi|open|visita|visit|vai su|go to|naviga|browse|sito|site|pagina|page|browser|"
                     r"link|url|youtube)\b|https?://|www\.")
_GIORNI = ("lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica")
_MESI = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre",
         "novembre", "dicembre")
_OGGI = re.compile(r"Today is [^(\n]*\((\d{4})-(\d{2})-(\d{2})\)")
# "confine" e "memoria" (6 dic sera, t6: "remember that I work from home on Tuesdays" letto come parte del contesto)
CONFINE = "User's message: "
_RICORDA = re.compile(r"(?i)\b(ricordati|ricorda che|memorizza|segnati|tieni a mente|non dimenticare|remember that|"
                      r"keep in mind|don't forget)\b")
RICETTA_MEMORIA = ("- 'Remember that...', 'ricordati che...': a fact about the user to save -> "
                   "manage_memory(action='add', text=...) first, then confirm in one line.")
# "scrivi" (6 dic sera, m7): app aperta in un turno PRIMA + "scrivici 'X'" -> il modello leggeva solo 'X' e chiedeva
_SCRIVI = re.compile(r"(?i)\b(scrivi|scrivici|scrivilo|scrivila|digita|write|type)\b")
RICETTA_SCRIVI = ("- An app was opened in an earlier turn: 'scrivici X', 'scrivi X', 'write X' = type X in that window "
                  "-> mcp__windows__Type(text=X) right away, nothing to ask.")


def app_aperta_prima(messaggi, k) -> bool:
    """mcp__windows__App chiamato nei turni prima del turno utente k (non in quello in corso: prefisso stabile)."""
    return any(str((c.get("function") or {}).get("name")) == "mcp__windows__App"
               for x in messaggi[:k] if x.get("role") == "assistant" for c in x.get("tool_calls") or [])


# Prova del 6 dic sera, ancora da misurare (attese vecchie di prova_modello_finanza). Il system di profilo dice "meteo =
# fuori tema, niente strumenti" e "livelli non serve a nascondere": qui le alternative.
# "meteo": get_weather (Open-Meteo, gia' in Odysseus) sempre nella lista fissa; "meteo2": solo se la domanda parla di
# meteo. Con tutti e due il meteo non e' piu' "fuori tema" nel system.
# Integrazione (7 dic): chat_routes._paniere_profilo spegne get_weather nei profili Intelligence/Financial (lo
# riaccende chat_routes solo se lo aveva spento il profilo); agent_loop lo spegne se la domanda non ha parole inglesi di
# meteo (_weather_tool_relevant) tranne se offri_meteo(); strumenti_fissi(domanda=) lo mette nella lista del turno.
# Con la ricerca web spenta resta bloccato (get_weather e' in tool_policy.WEB_TOOL_NAMES).
# niente "forecast" da solo ("sales forecast") e niente "cold war" (Sonnet, 7 dic)
_METEO = re.compile(r"(?i)\b(meteo|che tempo|tempo fa|piove|piover[aà]|pioggia|nevica|nevicher[aà]|ombrello|"
                    r"temperatura|freddo|caldo|weather|temperature|rain|raining|snow|umbrella|cold(?!\s+war)|sunny)\b")
METEO_FUORI_TEMA = ("Off-topic requests (weather, recipes, code, chit-chat) get a short direct answer, no tool call.",
                    "Off-topic requests (recipes, code, chit-chat) get a short direct answer, no tool call. Weather: "
                    "get_weather(location=...).")
# "mappa2": "mostra solo X / nascondi tutto tranne X" -> livelli se X e' un livello della mappa, se no dati + evidenzia
MAPPA2_SISTEMA = ("azione='livelli' switches off what the operator is watching, so it is not the way to hide things.",
                  "azione='livelli' with accendi=[...] keeps ONLY those map layers on: right for 'show only the ships "
                  "/ the military flights, switch off the rest'. Contracts, news and events are not layers: fetch "
                  "them, then evidenzia.")
MAPPA2_RICETTA = ("'Nascondi tutto tranne X' / 'mostra solo X' = fetch X, then osint_mappa(azione='evidenzia', ids=...): "
                  "nothing to ask.",
                  "'Nascondi tutto tranne X' / 'mostra solo X': X a map layer (military_flights, ships, "
                  "commercial_flights, private_jets, satellites, earthquakes, firms_fires, military_bases) -> "
                  "osint_mappa(azione='livelli', accendi=[X]); X contracts, news or events -> fetch X, then "
                  "osint_mappa(azione='evidenzia', ids=...). Nothing to ask.")


def schema_meteo() -> dict:
    from src.tool_schemas import FUNCTION_TOOL_SCHEMAS
    return copy.deepcopy(next(s for s in FUNCTION_TOOL_SCHEMAS if _nome(s) == "get_weather"))


# "recon" (7 dic notte, T7): osint_recon (sanzioni, IP/GeoIP, whois, CVE) e osint_cyber (C2, botnet, KEV) non sono nella
# lista fissa (+22,8% di schemi per ogni domanda): entrano nella lista del turno solo se la domanda li chiama, come
# get_weather con meteo2. Lessico stretto: "le sanzioni alla Russia" (notizie), "il dominio dell'aria", "Ip Man" no.
_RECON = re.compile(
    r"(?i)(?:\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b|\bindirizzo\s+ip\b|\bip\s+address\b"
    r"|\bip\s+(?:di|of|for)\b|\bgeoip\b|\bgeolocalizz\w*\s+(?:l['’]?\s*)?(?:ip|indirizzo)\b"
    r"|\bwhois\s+(?:(?:di|of|for)\b|[\w-]+\.[a-z]{2,}\b)|\bnslookup\b|\breverse\s+dns\b|\bdns\b|\b(?:asn|bgp)\b|(?-i:\bAS\d{2,6}\b)"
    r"|\bcertificat\w+\s+(?:ssl|tls)\b|\bsotto\s?domin\w+|\bsubdomain\w*"
    r"|\bCVE-\d{4}-\d{3,}\b|\bsanzionat\w+|\bsotto\s+sanzion\w+|\bsanctioned\b|\bsanctions?\s+(?:list|check|screening)\b"
    r"|\bofac\b|\bsdn\b|\bentity\s+list\b|\b1260h\b|\buflpa\b|\bcovered\s+list\b|\blista\s+(?:nera|delle\s+sanzioni)\b|\blista\s+(?:\w+\s+){0,2}sanzion\w+|\bsanzion\w+\s+(?:us|usa|americane?|ofac)\b"
    r"|\bip\s+blacklist\w*)")
_CYBER = re.compile(
    r"(?i)(?:\bC2\s+(?:server|servers|attivi|infrastruttur\w*|in|ip|botnet|malware)\b"
    r"|\b(?:malware|botnet|server|infrastruttur\w*)\s+C2\b|\bbotnet\w*|\bcobalt\s+strike\b|\bfeodo\b"
    r"|\bcommand\s+and\s+control\b|(?-i:\bKEV\b)|\bknown\s+exploited\b|\bactively\s+exploited\b|(?-i:\bCISA\b)"
    r"|\bvulnerabilit\w+['’]?\s+(?:(?:sono|vengono|risultano)\s+)?(?:note|sfruttat\w+|critiche\s+attive)"
    r"|\brischio\s+(?:informatico|cibernetico|cyber)\b|\bcyber\s*risk\b)")
RICETTA_RECON = ("- Sanctions, IP, domain, botnet C2 and CVE lookups: osint_recon(tipo, valore) or osint_cyber(azione). "
                 "A sanctions hit is a match by name: say which list from 'datasets' (OFAC SDN = sanction; Trade CSL / "
                 "BIS Entity List = export control; DoD Chinese military companies = 1260H; FCC Covered List = "
                 "telecom security) and that it is not proof of identity.")
_NOMI_RECON = ("osint_recon", "osint_cyber")


def schemi_recon(domanda: str) -> list:
    """osint_recon / osint_cyber (copie, nell'ordine di OSINT_TOOL_SCHEMAS) se la domanda li chiama; [] se no."""
    from src.shadowbroker.schemi import OSINT_TOOL_SCHEMAS
    t = h.pulisci(domanda)
    voluti = {n for n, rx in zip(_NOMI_RECON, (_RECON, _CYBER)) if rx.search(t)}
    return [copy.deepcopy(s) for s in OSINT_TOOL_SCHEMAS if _nome(s) in voluti]


# "telecamere" (7 dic notte, T8): osint_telecamere (telecamere stradali pubbliche di ShadowBroker + un fotogramma guardato
# dagli occhi) entra nella lista del turno solo se la domanda parla di telecamere E di un luogo, di una strada o di una
# diretta. Fuori: "la mia webcam", "accendi la telecamera", "camera d'albergo", telecamere del telefono o di Teams.
_CAM_PAROLA = re.compile(
    r"(?i)\b(?:telecamer\w*|webcam\w*|cctv|videocamer\w*|(?:traffic|road|highway|street|public|live|city)\s+cam(?:era)?s?"
    r"|cameras)\b")
_CAM_CONTESTO = re.compile(
    r"(?i)\b(?:traffico|traffic|strad\w*|autostrad\w*|raccord\w*|incroci\w*|passo|passi|ponte|porto|piazza|diretta|dal\s+vivo"
    r"|live|highway|road|street|near|around|nearby|vicin\w*|intorno|lungo|sulla|sul)\b"
    r"|(?-i:\b(?:a|di|in|su|near|around|at|of|from)\s+(?:the\s+)?[A-Z][\w'-]+)")
_CAM_NO = re.compile(
    r"(?i)\b(?:mia|mio|miei|mie|my|frontal\w*|posterior\w*|selfie|telefon\w*|cellulare|smartphone|iphone|android|pc|computer"
    r"|portatile|laptop|schermo|screen|screenshot|accendi|spegni|attiva|disattiva|zoom|teams|meet|obs|linux|windows|macos"
    r"|driver|funziona|non\s+parte|near\s+me|vicino\s+a\s+me|qui\s+vicino|di\s+casa|a\s+casa|home|security\s+cameras?"
    r"|videosorveglian\w*|legal\w*|illegal\w*|lecit\w*|normativ\w*|privacy|gdpr|legge|leggi)\b")
RICETTA_CAMERE = ("- Public traffic cameras (USA, Canada, UK, Spain, Netherlands, Finland, Nordics, Hong Kong, Taiwan, "
                  "Australia, New Zealand; not Italy): ONE call to osint_telecamere(luogo, domanda). domanda = ONE question "
                  "about the scene (traffic, snow, rain, visibility); the frame is looked at inside the call. Say what the "
                  "frame shows and which camera; never identify people or read plates; no camera in the area = say so.")
_NOME_CAMERE = "osint_telecamere"


def vuole_telecamere(domanda: str) -> bool:
    t = h.pulisci(domanda)
    return bool(_CAM_PAROLA.search(t) and _CAM_CONTESTO.search(t) and not _CAM_NO.search(t))


def schemi_telecamere(domanda: str) -> list:
    """osint_telecamere (copia) se la domanda parla di telecamere pubbliche; [] se no."""
    if not vuole_telecamere(domanda):
        return []
    from src.shadowbroker.schemi import OSINT_TOOL_SCHEMAS
    return [copy.deepcopy(s) for s in OSINT_TOOL_SCHEMAS if _nome(s) == _NOME_CAMERE]


# "articolo" (7 dic notte, T9): osint_articolo apre sul cruscotto il dossier di una notizia del feed. Entra solo se la
# domanda dice "apri/mostrami + la notizia/l'articolo/il dossier". "leggi / riassumi l'articolo" e' osint_notizie.
_ARTICOLO = re.compile(
    r"(?i)\b(?:apri|aprimi|apra|mostrami|mostra|fammi\s+vedere|portami|open|show\s+me|bring\s+up|pull\s+up)\s+"
    r"(?:(?:la|il|lo|l['’]|the|an?|that|quella|quello|questa|questo)\s*)?"
    r"(?:notizia|articolo|dossier(?!\s+(?:su|sul|sull\w*|sui|sugli|sulle|di|del|dell\w*|dello|della|dei|degli|delle|on|about|for|per)\b)"
    r"|article|story|news\s+item)\b|\bdossier\s+della\s+notizia\b")
RICETTA_ARTICOLO = ("- To SHOW a news item to the user on the dashboard: osint_articolo(url) with the exact url of an "
                    "osint_notizie / osint_dettaglio result; with no url, call osint_notizie first. It only requests the "
                    "display: say 'requested', never 'opened'. To READ an article, use osint_notizie with its url.")
_NOME_ARTICOLO = "osint_articolo"


def schemi_articolo(domanda: str) -> list:
    """osint_articolo (copia) se la domanda chiede di aprire una notizia; [] se no."""
    if not _ARTICOLO.search(h.pulisci(domanda)):
        return []
    from src.shadowbroker.schemi import OSINT_TOOL_SCHEMAS
    return [copy.deepcopy(s) for s in OSINT_TOOL_SCHEMAS if _nome(s) == _NOME_ARTICOLO]


# "percorso" (7 dic notte, T10): osint_percorso (strada fra due luoghi, incidenti, telecamere lungo il tragitto) entra se la
# domanda ha una parola da percorso E due luoghi ("da X a Y", "from X to Y", "tra X e Y"). Fuori: treni, navi, aerei, rete.
_PERC_PAROLA = re.compile(
    r"(?i)\b(?:percors\w*|itinerari\w*|indicazioni\s+stradali|quanto\s+(?:ci\s+vuole|tempo\s+(?:ci\s+vuole|in\s+(?:macchina|auto)))"
    r"|in\s+(?:macchina|auto)|traffico\s+(?:sulla|lungo|tra)|strada\s+tra|route\s+(?:from|between)|driving\s+(?:directions|route)"
    r"|(?:drive|driving)\s+(?:from|time)|how\s+long\s+(?:to|does\s+it\s+take\s+to)\s+drive|road\s+(?:conditions|closures)"
    r"|closures\s+on\s+the\s+road|chiusure\s+(?:stradali|sulla\s+strada))\b")
_PERC_LUOGHI = re.compile(
    r"(?i)\b(?:da|from|tra|between)\s+[\w'’.-]+(?:\s+[\w'’.-]+){0,3}?\s+(?:a|to|e|and)\s+[\w'’.-]{2,}")
_PERC_NO = re.compile(
    r"(?i)\b(?:nav\w*|ship\w*|vessel\w*|aere\w*|volo|voli|flight\w*|aereo|treno|treni|train\w*|rete|network\w*|bgp|pacchett\w*"
    r"|packet\w*|missil\w*|drone\w*|satellit\w*|orbit\w*|bus|autobus|bici\w*|a\s+piedi|walking"
    r"|formativ\w*|carriera|career|lavorativ\w*|professional\w*|studi\w*|junior|senior|stagista|manager|apprendist\w*"
    r"|didattic\w*|terapeutic\w*|clinic\w*|training|learning|crescita)\b")
RICETTA_PERCORSO = ("- Driving route between two places: ONE call osint_percorso(da, a); never repeat the same pair. Report "
                    "distance, time, closures and cameras from the result. No incident listed means none in the feeds "
                    "(8 US states, California, London, Netherlands), not that the road is clear.")
_NOME_PERCORSO = "osint_percorso"


def vuole_percorso(domanda: str) -> bool:
    t = h.pulisci(domanda)
    return bool(_PERC_PAROLA.search(t) and _PERC_LUOGHI.search(t) and not _PERC_NO.search(t))


def schemi_percorso(domanda: str) -> list:
    """osint_percorso (copia) se la domanda chiede una strada fra due luoghi; [] se no."""
    if not vuole_percorso(domanda):
        return []
    from src.shadowbroker.schemi import OSINT_TOOL_SCHEMAS
    return [copy.deepcopy(s) for s in OSINT_TOOL_SCHEMAS if _nome(s) == _NOME_PERCORSO]


def data_italiana(testo: str) -> str:
    """'Today is Sunday, ... (2026-12-06)' del blocco di contesto -> 'domenica 6 dicembre 2026' ('' se manca)."""
    t = _OGGI.search(str(testo or ""))
    if not t:
        return ""
    d = datetime.date(int(t[1]), int(t[2]), int(t[3]))
    return f"{_GIORNI[d.weekday()]} {d.day} {_MESI[d.month - 1]} {d.year}"


_MEDIA_FILE = {"inspect_media", "transcribe_media", "extract_text", "pdf_extract", "glob", "grep", "ls", "python",
               "read_file"}
_FANTASMI = {"get_workspace", "list_cookbook_servers", "manage_calendar", "manage_tasks", "manage_skills",
             "private_browser", "web_search", "web_fetch", "trigger_research", "youtube_tool", "host_shell", "bash",
             "browser_more", "osint_situazione", "osint_allerte", "osint_cerca", "osint_recon", "osint_rischio",
             "osint_storico"} | _MEDIA_FILE
_CONTESTO = "[Context — current date/time"
_STRUMENTI = None


def _nome(t):
    return (t.get("function") or {}).get("name") or t.get("name") or ""


def strumenti_fissi(disabilitati=(), domanda="") -> list:
    """Lista fissa (copie), meno gli strumenti che il profilo disabilita; + l'intento mappa se acceso; con "meteo2"
    e una domanda di meteo, get_weather in coda (cosi' agent_loop lo considera offerto; stesso posto del banco)."""
    global _STRUMENTI
    if _STRUMENTI is None:
        _STRUMENTI = json.loads(_FILE_STRUMENTI.read_text(encoding="utf-8"))
    via = set(disabilitati or ())
    lista = [copy.deepcopy(t) for t in _STRUMENTI if _nome(t) not in via]
    if "meteo" in flag() and "get_weather" not in via:
        lista.append(schema_meteo())
    if "recon" in flag():  # solo sulle domande di sanzioni/IP/CVE/C2 (T7); prima dell'intento, come nel banco
        lista += [s for s in schemi_recon(domanda) if _nome(s) not in via and not any(_nome(t) == _nome(s) for t in lista)]
    if "telecamere" in flag():  # solo sulle domande di telecamere pubbliche (T8); dopo recon, prima dell'intento
        lista += [s for s in schemi_telecamere(domanda) if _nome(s) not in via and not any(_nome(t) == _nome(s) for t in lista)]
    if "articolo" in flag():  # solo sulle domande "apri la notizia / l'articolo" (T9); dopo le telecamere
        lista += [s for s in schemi_articolo(domanda) if _nome(s) not in via and not any(_nome(t) == _nome(s) for t in lista)]
    if "percorso" in flag():  # solo sulle domande di strada fra due luoghi (T10)
        lista += [s for s in schemi_percorso(domanda) if _nome(s) not in via and not any(_nome(t) == _nome(s) for t in lista)]
    if "intenti" in flag():
        lista.append(copy.deepcopy(INTENTO_MAPPA))
    if ("meteo2" in flag() and "get_weather" not in via and _METEO.search(h.pulisci(domanda))
            and not any(_nome(t) == "get_weather" for t in lista)):  # con "meteo" e' gia' dentro
        lista.append(schema_meteo())
    return lista


def offri_meteo(domanda: str) -> bool:
    """agent_loop: get_weather da non disattivare in questo turno (meteo sempre, o meteo2 e domanda di meteo)."""
    fl = flag() if attivo() else set()
    return "meteo" in fl or ("meteo2" in fl and bool(_METEO.search(h.pulisci(domanda))))


# ── strumento d'intento: mostra_sulla_mappa (S1 della revisione di Fable) ──────────
INTENTO_MAPPA = {"type": "function", "function": {
    "name": "mostra_sulla_mappa",
    "description": ("Show things on the map the user is watching, in ONE step: the code fetches the live data and "
                    "highlights it. Use for 'show me on the map X', 'mostrami sulla mappa X', 'segnami sulla mappa X', "
                    "'evidenzia X', 'luoghi bombardati'. cosa: conflict_events (wars, attacks, strikes, bombings), "
                    "alerts (allerte, allarmi), military_flights (aerei e voli militari), ships (navi), "
                    "defense_contracts (commesse, appalti, Pentagon contracts), news (notizie). dove: optional place or "
                    "region, in English."),
    "parameters": {"type": "object", "properties": {
        "cosa": {"type": "string", "enum": ["conflict_events", "alerts", "military_flights", "ships",
                                            "defense_contracts", "news"]},
        "dove": {"type": "string", "description": "Optional place or region in English, e.g. 'Israel', 'Black Sea'."}},
        "required": ["cosa"]}}}
_ID = re.compile(r'"id":\s*"([a-z0-9_]+:[0-9a-f]{4,})"')


def piano_intento(args: dict):
    """mostra_sulla_mappa -> (strumento dei dati, argomenti). Uguale al banco (varianti_vero.piano_intento)."""
    cosa, dove = str(args.get("cosa") or ""), str(args.get("dove") or "").strip()
    if cosa == "alerts":
        return "osint_allerte", ({"luogo": dove} if dove else {})
    if cosa == "military_flights":
        return "osint_militare", ({"luogo": dove} if dove else {})
    if cosa == "ships":
        return "osint_zona", {"luogo": dove or "Mediterranean Sea"}
    if cosa == "defense_contracts":
        return "fin_appalti", {}
    if cosa == "news":
        return "osint_notizie", ({"luogo": dove} if dove else {})
    return ("osint_notizie", {"luogo": dove, "tema": "war"}) if dove else ("osint_situazione", {})


async def esegui_intento_mappa(content: str, ctx: dict) -> dict:
    """Gestore di mostra_sulla_mappa: dati con il gestore vero, poi osint_mappa evidenzia con gli id."""
    from src.agent_tools import TOOL_HANDLERS
    try:
        args = json.loads(content or "{}")
    except json.JSONDecodeError:
        args = {}
    dato, dargs = piano_intento(args)
    r = await TOOL_HANDLERS[dato](json.dumps(dargs, ensure_ascii=False), ctx or {})
    out = str((r or {}).get("output") or (r or {}).get("error") or "")
    ids = list(dict.fromkeys(_ID.findall(out)))[:10]
    if ids:
        await TOOL_HANDLERS["osint_mappa"](json.dumps({"azione": "evidenzia", "ids": ids}), ctx or {})
    testa = f"Shown on the map: {len(ids)} items highlighted." if ids else "No items with coordinates to highlight."
    return {"output": testa + "\n" + out[:4000], "exit_code": 0}


def _togli_righe_fantasma(testo: str, offerti: set) -> str:
    fuori = []
    for riga in testo.split("\n"):
        nominati = {n for n in _FANTASMI if re.search(rf"(?<![\w]){re.escape(n)}(?![\w])", riga)}
        if nominati - offerti:
            continue
        fuori.append(riga)
    return "\n".join(fuori)


def _togli_sezione(testo: str, titolo: str) -> str:
    i = testo.find(titolo)
    if i < 0:
        return testo
    righe = testo[i:].split("\n")
    j = 1
    while j < len(righe) and (righe[j].startswith("- ") or righe[j].startswith("  ")):
        j += 1
    return (testo[:i].rstrip("\n") + "\n" + "\n".join(righe[j:])).rstrip() + "\n"


def _turno_utente(messaggi):
    """Indice del messaggio utente vero del turno (quello col blocco di contesto), o l'ultimo utente."""
    for k in range(len(messaggi) - 1, -1, -1):
        if messaggi[k].get("role") == "user" and _CONTESTO in str(messaggi[k].get("content") or ""):
            return k
    for k in range(len(messaggi) - 1, -1, -1):
        if messaggi[k].get("role") == "user":
            return k
    return None


def domanda_del_turno(messaggi) -> str:
    k = _turno_utente(messaggi)
    if k is None:
        return ""
    c = str(messaggi[k].get("content") or "")
    if _CONTESTO in c and "\n\n\n\n" in c:
        c = c.rsplit("\n\n\n\n", 1)[1]
    for marca in ("Reply language:", "Hints for this request:"):  # gia' trasformato in un giro precedente
        if c.startswith(marca):
            c = c.split("\n\n", 1)[1] if "\n\n" in c else c
    c = c[len(CONFINE):] if c.startswith(CONFINE) else c
    return c.split("\n\n[", 1)[0].strip()


def _prima_della_domanda(messaggi, domanda, aggiunta):
    k = _turno_utente(messaggi)
    if k is None:
        return
    c = str(messaggi[k].get("content") or "")
    i = c.rfind(domanda)
    messaggi[k]["content"] = (c[:i] + aggiunta + c[i:]) if i >= 0 else (c + "\n\n" + aggiunta)


def trasforma(p: dict, dom: str, fl: set) -> dict:
    """Payload (con messages, tools, tool_choice, max_tokens) -> payload v7. Stesso codice di varianti_vero.trasforma
    del banco (verificato in scripts/banco-vero/verifica_v7.py)."""
    p = copy.deepcopy(p)
    m = p["messages"]
    if "fresco" in fl and p.get("tool_choice") == "required" and not vuole_dato(dom):
        p.pop("tool_choice", None)
    if "tetto" in fl and p.get("max_tokens"):
        p["max_tokens"] = min(int(p["max_tokens"]), 4096)
    if "tetto8k" in fl and p.get("max_tokens"):
        p["max_tokens"] = min(int(p["max_tokens"]), 8192)
    if "descrizioni" in fl:
        for t in p.get("tools") or []:
            f = t.get("function") or {}
            n, d = f.get("name"), f.get("description") or ""
            gia = ((n in _DESC_PREPEND2 and "descrizioni2" in fl and d.startswith(_DESC_PREPEND2[n]))
                   or (n in _DESC_PREPEND and d.startswith(_DESC_PREPEND[n]))
                   or (n in _DESC_PREPEND3 and "descrizioni3" in fl and d.startswith(_DESC_PREPEND3[n]))
                   or (str(n or "").startswith(("osint_", "fin_")) and d.rstrip().endswith("unless a proper name.")))
            if gia:
                continue  # gia' ritoccata in un giro precedente (idempotenza; niente marcatori nello schema)
            if n in _DESC_VIA:
                d = d.replace(_DESC_VIA[n], "").replace("  ", " ")
            if n in _DESC_PREPEND:
                d = _DESC_PREPEND[n] + d
            if n and n.startswith(("osint_", "fin_")):
                d = d.rstrip() + " Argument values in English unless a proper name."
            if "descrizioni2" in fl and n in _DESC_PREPEND2:
                d = _DESC_PREPEND2[n] + d
            if "descrizioni3" in fl and n in _DESC_PREPEND3:
                d = _DESC_PREPEND3[n] + d
            f["description"] = d
    if "browser" in fl and not _NAVIGA.search(dom):  # prima di pulisci (righe fantasma)
        p["tools"] = [t for t in p.get("tools") or [] if not _nome(t).startswith("browser_")]
    if "pulisci" in fl:
        s = m[0]["content"] if m and m[0].get("role") == "system" else ""
        if s:
            if s.startswith("The user is asking for map/navigation"):
                s = s.split("\n\n", 1)[1] if "\n\n" in s else s
            s = _togli_sezione(s, "## Odysseus local-machine mode")
            offerti = {_nome(t) for t in p.get("tools") or []}
            m[0]["content"] = _togli_righe_fantasma(s, offerti)
        else:
            offerti = {_nome(t) for t in p.get("tools") or []}
        nuovi = [m[0]] if m else []
        salta = False
        for x in m[1:]:
            c = str(x.get("content") or "")
            if x.get("role") == "user" and c.startswith("UNTRUSTED SOURCE DATA"):
                salta = True
                continue
            if x.get("role") == "assistant" and salta and c.strip("⁣ \n") == "" and not x.get("tool_calls"):
                salta = False
                continue
            salta = False
            nuovi.append(x)
        k = _turno_utente(nuovi)
        if k is not None:
            # solo il blocco di contesto (prima della domanda): ai giri successivi i suggerimenti accanto alla domanda
            # restano come al giro 1 (idempotenza, prefisso stabile)
            c = str(nuovi[k]["content"])
            testa, sep, coda = c.rpartition("\n\n\n\n") if "\n\n\n\n" in c else (c, "", "")
            nuovi[k]["content"] = _togli_righe_fantasma(testa, offerti) + sep + coda
        p["messages"] = m = nuovi
    if "lingua" in fl and m:
        s = m[0]["content"]
        s = s.replace("Answer in Italian (these notes are in English, replies are not).",
                      "Reply in the language of the user's last message (these notes are in English).")
        s = s.replace("CRITICAL: answer in Italian. Rules in English.", "CRITICAL: reply in the user's language. "
                                                                       "Rules in English.")
        s = re.sub(r"(?i)\b(answer|reply) in Italian\b", r"\1 in the user's language", s)
        m[0]["content"] = s
        k = _turno_utente(m)
        if k is not None and "Reply language:" not in str(m[k].get("content") or ""):
            riga = f"Reply language: {'English' if lingua(dom) == 'en' else 'Italian'}."
            oggi = data_italiana(m[k].get("content")) if "giorno" in fl and lingua(dom) == "it" else ""
            _prima_della_domanda(m, dom, riga + (f" Oggi è {oggi}." if oggi else "") + "\n\n")
    if "giorno2" in fl and m and lingua(dom) == "it":
        # la data italiana nel blocco di contesto, non accanto alla domanda: li' il modello la leggeva come detta
        # dall'utente ("ricordati che il martedi'..." diventava un promemoria a parole, n6 del banco H10)
        k = _turno_utente(m)
        c = str(m[k].get("content") or "") if k is not None else ""
        t = _OGGI.search(c) if "; in Italian: " not in c else None
        if t:
            m[k]["content"] = c[:t.end() - 1] + f"; in Italian: {data_italiana(c)})" + c[t.end():]
    if "appunti" in fl and re.search(r"(?i)appunti|clipboard", dom) and not re.search(r"(?i)ricord|remember|memoria|memory", dom):
        p["tools"] = [t for t in p.get("tools") or [] if _nome(t) != "manage_memory"]
    if ("meteo" in fl or "meteo2" in fl) and m:
        m[0]["content"] = str(m[0].get("content") or "").replace(*METEO_FUORI_TEMA)
    if "meteo2" in fl and _METEO.search(dom) and not any(_nome(t) == "get_weather" for t in p.get("tools") or []):
        p["tools"] = list(p.get("tools") or []) + [schema_meteo()]
    if "mappa2" in fl and m:
        m[0]["content"] = str(m[0].get("content") or "").replace(*MAPPA2_SISTEMA)
    if "ricette" in fl:
        k = _turno_utente(m)
        righe = [h.RICETTE[d] for d in h.domini(dom) if d in h.RICETTE]
        if "mappa2" in fl:
            righe = [r.replace(*MAPPA2_RICETTA) for r in righe]
        if "memoria" in fl and _RICORDA.search(dom):
            righe.append(RICETTA_MEMORIA)
        if "scrivi" in fl and k is not None and _SCRIVI.search(dom) and app_aperta_prima(m, k):
            righe.append(RICETTA_SCRIVI)
        if "recon" in fl and any(_nome(t) in _NOMI_RECON for t in p.get("tools") or []):  # T7: solo se offerti
            righe.append(RICETTA_RECON)
        if "telecamere" in fl and any(_nome(t) == _NOME_CAMERE for t in p.get("tools") or []):  # T8: solo se offerta
            righe.append(RICETTA_CAMERE)
        if "articolo" in fl and any(_nome(t) == _NOME_ARTICOLO for t in p.get("tools") or []):  # T9: solo se offerto
            righe.append(RICETTA_ARTICOLO)
        if "percorso" in fl and any(_nome(t) == _NOME_PERCORSO for t in p.get("tools") or []):  # T10: solo se offerto
            righe.append(RICETTA_PERCORSO)
        if righe and k is not None and "Hints for this request:" not in str(m[k].get("content") or ""):
            _prima_della_domanda(m, dom, "Hints for this request:\n" + "\n".join(righe) + "\n\n")
    if "confine" in fl:  # per ultimo: l'etichetta resta attaccata alla frase dell'utente
        k = _turno_utente(m)
        if k is not None and CONFINE not in str(m[k].get("content") or ""):
            _prima_della_domanda(m, dom, CONFINE)
    return p


def applica_payload(payload: dict) -> dict:
    """Aggancio in llm_core: payload OpenAI-compatibile del giro con strumenti -> payload v7."""
    fl = flag()
    msgs = payload.get("messages") or []
    dom = domanda_del_turno(msgs)
    if not dom:
        return payload
    if _turno_utente(msgs) != len(msgs) - 1:
        # giri dopo il primo: il required lo mette Odysseus (rilancio forzato, obbligo) e resta; nel banco F1 vale solo al giro 1
        fl = fl - {"fresco"}
    if ("meteo2" in fl and "strumenti" in fl and _METEO.search(dom)
            and not any(_nome(t) == "get_weather" for t in payload.get("tools") or [])):
        # domanda di meteo ma agent_loop non offre get_weather (ricerca web spenta, policy): come senza meteo2, se no il
        # modello lo vede, lo chiama e viene bloccato (un giro perso; Sonnet, 7 dic)
        fl = fl - {"meteo2"}
    return trasforma(payload, dom, fl)


# ── comportamenti del loop (agganci in agent_loop.py), uguali al banco (banco_vero.py) ──────────────────────────
OBBLIGO = "Do it now with your tools. Do not explain the steps and do not ask: call the tool."
_AZIONE = re.compile(r"(?i)\b(apri|aprimi|open|mostra|mostrami|show|segna|segnami|mark|metti|put|copia|copy|scrivi|"
                     r"write|clicca|click|evidenzia|highlight|ricorda|ricordati|remember|memorizza|salva)\b")
_FATTO = re.compile(r"(?i)\b(ho (aperto|copiato|registrato|salvato|evidenziato|scritto|messo|aggiunto|annotato|"
                    r"preso nota|memorizzato)|fatto[.!]|i(?:'ve| have) (opened|copied|saved|written|highlighted|put|"
                    r"noted|added)|noted[.!]|done[.!]|sono stato ricordato)")
_PASSI = re.compile(r"(?m)^\s*\d+[.)]|clicca|click|premi|press")
_MAPPA = re.compile(r"(?i)mapp|evidenzi|nascondi tutto|\bmap\b|highlight")
# H7, "obbligo2": anche i rifiuti ("non ho una funzione", "I can't") e i "terro' a mente" fanno scattare il rilancio
_RIFIUTO = re.compile(r"(?i)\b(non (ho|posso|riesco)|non c'[eè] (una|uno|un)|i can(?:'t|not)|i (?:don't|do not) have|"
                      r"keep (?:it |that |this )?in mind|terr[oò] a mente|terr[oò] presente|understood|capito)")


def serve_obbligo(domanda: str, testo: str, esteso: bool = False) -> bool:
    """S4: richiesta d'azione e risposta che chiede, spiega i passaggi o dice 'fatto' senza aver chiamato
    (con esteso=True, H7: anche rifiuti e 'terro' a mente')."""
    t = str(testo or "")
    return bool(_AZIONE.search(str(domanda or "")) and ("?" in t or _FATTO.search(t) or _PASSI.search(t)
                                                        or (esteso and _RIFIUTO.search(t))))


def vuole_mappa(domanda: str) -> bool:
    return bool(_MAPPA.search(str(domanda or "")))


# "panoramica" (6 dic pom., H10c): domanda di panoramica finanziaria -> dopo ogni fin_ il risultato finisce con i fin_
# della ricetta non ancora chiamati in questo turno (m1 / e2e: un solo fin_ nuovo, il resto preso dal turno prima)
_PANORAMICA = re.compile(r"(?i)quadro generale|panoramic|overview|tutte le info|all the (financial )?info|big picture")
RICETTA_PANORAMICA = ("fin_mercati", "fin_appalti", "fin_insider")


def riga_panoramica(domanda: str, chiamati) -> str:
    if not _PANORAMICA.search(str(domanda or "")):
        return ""
    manca = [n for n in RICETTA_PANORAMICA if n not in set(chiamati)]
    return ("\nNext: " + ", ".join(f"{n}()" for n in manca)) if manca else ""


def riga_prossimo(risultato) -> str:
    """N4: dopo i dati, il passo successivo con gli id veri ('' se non ci sono id)."""
    out = str((risultato or {}).get("output") or "") if isinstance(risultato, dict) else str(risultato or "")
    ids = list(dict.fromkeys(_ID.findall(out)))[:10]
    return ("\nNext: osint_mappa(azione='evidenzia', ids=" + json.dumps(ids) + ")") if ids else ""


