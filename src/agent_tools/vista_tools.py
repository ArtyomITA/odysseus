"""Handler dei tool `vista_*` — gli occhi sullo schermo.

Stessa forma dei tool ShadowBroker (_Base: run() in thread, ritorno
{"output"}/{"error"}). Gli occhi (1C) guardano, qui si orchestra: scomposizione in UNA
domanda per chiamata, zoom automatico sui target piccoli, frame singoli per il
video. Al modello arriva solo testo/JSON.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
import unicodedata
from typing import Any, Dict, Optional

from src.agent_tools.shadowbroker_tools import _Base, _args, _consegna, _errore  # noqa: F401

logger = logging.getLogger(__name__)

_IMMAGINI = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
_VIDEO = {".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi"}


def _allegato_recente(ctx: Dict[str, Any], nome: str = "", estensioni=_IMMAGINI) -> Optional[Dict[str, Any]]:
    """Cerca l'allegato nell'indice upload: per nome se dato, altrimenti il piu'
    recente dell'owner con estensione compatibile."""
    try:
        from src.constants import UPLOAD_DIR
        indice = os.path.join(UPLOAD_DIR, "uploads.json")
        with open(indice, encoding="utf-8") as f:
            voci = json.load(f)
    except Exception:
        return None
    owner = ctx.get("owner")
    nome_l = (nome or "").strip().lower()
    candidati = []
    for v in voci.values():
        p = v.get("path") or ""
        if not p or not os.path.exists(p):
            continue
        if os.path.splitext(p)[1].lower() not in estensioni:
            continue
        if owner and v.get("owner") and v.get("owner") != owner:
            continue
        orig = (v.get("original_name") or "").lower()
        if nome_l and nome_l not in orig and nome_l not in os.path.basename(p).lower():
            continue
        candidati.append(v)
    if not candidati:
        return None
    candidati.sort(key=lambda v: v.get("last_accessed") or v.get("uploaded_at") or "", reverse=True)
    return candidati[0]


def _apri(percorso: str):
    from PIL import Image
    return Image.open(percorso).convert("RGB")


def _vista_pronta():
    from src.vista.client import VistaNonDisponibile, get_vista
    v = get_vista()
    if not v.attiva:
        raise VistaNonDisponibile(
            "Gli occhi non sono attivi in questo profilo/chat (modello lfm)."
        )
    v.avvia(attendi=True)
    return v


async def _snapshot_mcp() -> Dict[str, Any]:
    """Albero a11y di Windows-MCP (Snapshot), in-loop. Ritorna {"albero": str}
    o {"errore": str}. Mai solleva: se il server non c'e', gli occhi bastano."""
    try:
        from src.tool_utils import get_mcp_manager
        mm = get_mcp_manager()
        if not mm:
            return {"errore": "Windows-MCP non collegato"}
        nome = next((t["qualified_name"] for t in mm.get_all_tools() if t.get("name") == "Snapshot"), None)
        if not nome:
            # Testo in inglese: lo legge il modello. Senza albero non puo'
            # cliccare nulla, e deve dirlo invece di indovinare dalle sole
            # parole degli occhi (che non fanno OCR).
            logger.warning(
                "[vista] Snapshot non disponibile: Windows-MCP non collegato "
                "(controlla Impostazioni > MCP, lo stato del server 'windows')"
            )
            return {"errore": (
                "The Windows-MCP server is not connected, so there is no "
                "clickable UI tree and no window list. Do not guess window "
                "names from the screen description: say the PC control server "
                "is offline and that it must be reconnected in Settings > MCP."
            )}
        r = await mm.call_tool(nome, {})
        if r.get("error"):
            return {"errore": str(r["error"])[:200]}
        return {"albero": (r.get("stdout") or r.get("output") or "")}
    except Exception as e:
        return {"errore": f"{type(e).__name__}: {str(e)[:160]}"}


# ── Albero UI: filtro deterministico (piano riflessi, fase 1 punto 2) ─────
# Formato reale dello Snapshot di Windows-MCP (registrato il 26 set 2026):
# - arriva come LISTA JSON con una sola stringa (`["\n    Cursor Position..."]`):
#   FastMCP serializza cosi' il `[testo]` restituito dallo strumento. Una sola
#   riga fisica, quindi il vecchio taglio a 120 righe non tagliava MAI nulla e
#   il modello riceveva tutto, con i `\n` doppiamente escapati;
# - intestazione: Cursor Position, Visible Displays, tabelle Active Desktop,
#   All Desktops, Focused Window, Opened Windows (tabulate, righe di trattini);
# - `UI Tree:` con `desktop` e i rami `├── window "Nome"`: SOLO la finestra in
#   primo piano (per prima) + barra delle applicazioni e finestre di sistema.
#   Le altre app aperte stanno solo nella tabella Opened Windows;
# - elementi `(x,y) tipo "etichetta"  [action: click]  [meta]`, con il tipo
#   LOCALIZZATO (pulsante, modifica, voce di menu, voce di elenco...);
#   contenitori senza coordinate (`pannello "..."`, `gruppo "..."`);
# - etichette su piu' righe fisiche (Orologio, OneDrive, Rete) e caratteri
#   invisibili di direzione del testo nelle date.
# Il filtro tiene sempre le tabelle delle finestre, scarta decorazioni e
# contenitori, ordina gli elementi per pertinenza alla richiesta (a parita',
# finestra in primo piano e tipo interattivo) e li rimette nell'ordine
# originale, raggruppati per finestra, dentro lo stesso budget di righe.

_RIGA_OMESSE = "… [{n} righe omesse: chiedi uno Snapshot mirato se serve]"
_RE_NODO = re.compile(r"^[ \t│]*[├└]── (.*)$")
_RE_ELEMENTO = re.compile(r"^\((-?\d+),\s*(-?\d+)\) (.*)$")
_INVISIBILI = dict.fromkeys(map(ord, "​‎‏‪‫‬‭‮⁦⁧⁨⁩﻿"))
_BLOCCHI_INTESTAZIONE = {"Active Desktop", "All Desktops", "Focused Window", "Opened Windows"}
_BLOCCHI_SCARTATI = {"Active Desktop", "All Desktops"}  # desktop virtuali: nessun clic li riguarda

_PAROLE_VUOTE = frozenset("""
il lo la i gli le l un uno una di a da in con su per tra fra e ed o od che chi cui del dello della dei
degli delle dell al allo alla ai agli alle all dal dallo dalla dai dagli dalle nel nello nella nei negli
nelle nell sul sullo sulla sui sugli sulle sull col coi mi ti ci vi si me te ne questo questa questi
queste quello quella quelli quelle poi adesso subito anche solo pure mio mia miei mie tuo tua suo sua
puoi potresti vorrei voglio fammi fai fare favore grazie ciao vergilius clicca cliccare cliccaci clic
click premi premere pigia tocca seleziona selezionare schiaccia usa usare vai andare dove come cosa
quale quali sono c e sopra sotto dentro pulsante bottone tasto finestra schermo barra voce elemento
casella campo the an of to on at for with and or please my your it its this that these those is are
be can could would you what which where how now then just press tap select hit go use button window
screen bar item element field box
""".split())

# Gruppi di sinonimi italiano/inglese, normalizzati (minuscole, senza accenti).
_SINONIMI = [
    "salva salvare salvalo salvataggio save", "chiudi chiudere chiudila chiudilo close esci exit",
    "apri aprire aprila aprilo open apertura", "cerca cercare ricerca ricercare search find trova trovare",
    "nuovo nuova nuovi nuove new crea creare create", "indietro back precedente previous torna tornare",
    "avanti forward successivo next", "riduci minimizza minimize minimise",
    "ingrandisci massimizza maximize maximise zoom allarga", "stampa stampare print",
    "elimina eliminare cancella cancellare delete remove rimuovi",
    "impostazioni settings opzioni options preferenze preferences", "annulla cancel",
    "aggiorna refresh ricarica reload", "scheda schede tab tabs",
    "indirizzo indirizzi address percorso path", "cartella cartelle folder folders directory",
    "documenti documento documents document",
    "immagini immagine images image foto photo photos picture pictures",
    "musica music", "download downloads scaricati", "calcolatrice calculator",
    "blocco notepad", "esplora explorer", "copia copy", "incolla paste", "taglia cut",
    "volume audio suono sound", "orologio ora ore orario clock time data date",
    "rete network wifi internet", "notifiche notifica notifications notification",
    "condividi share", "rinomina rename", "ordina sort", "visualizza view vista",
    "modifica edit", "guida help aiuto", "invia send spedisci", "riproduci play",
    "pausa pause", "meno minus sottrai", "piu plus somma", "dividi diviso divide",
    "moltiplica moltiplicato multiply times", "uguale equals risultato", "sistema system",
    "desktop scrivania", "zero 0", "uno 1 one", "due 2 two", "tre 3 three", "quattro 4 four",
    "cinque 5 five", "sei 6 six", "sette 7 seven", "otto 8 eight", "nove 9 nine",
]
_CONCETTO = {p: g.split()[0] for g in _SINONIMI for p in g.split()}

# Intenti della richiesta -> categoria di tipo che guadagna punti.
_INTENTI = {
    "campo": set("scrivi scrivere digita digitare inserisci inserire compila compilare type write "
                 "enter fill campo field casella textbox".split()) | {"cerca"},
    "menu": {"menu"},
    "scheda": {"scheda"},
    "link": {"link", "collegamento", "collegamenti"},
    "spunta": set("spunta spuntare attiva attivare disattiva disattivare abilita disabilita "
                  "check uncheck toggle opzione".split()),
    "elenco": {"cartella", "file"},
    "clic": {"clicca", "cliccare", "click", "clic", "premi", "premere", "press", "tocca", "pigia"},
}

# Tipo localizzato (it/en, normalizzato) -> categoria. Ordine: dal piu' specifico.
_CATEGORIE_TIPO = [
    ("menu", ("voce di menu", "menu item", "pulsante di menu", "menu button")),
    ("spunta", ("casella di controllo", "check box", "checkbox", "pulsante di opzione", "radio button",
                "interruttore", "toggle switch")),
    ("scheda", ("voce di scheda", "elemento scheda", "tab item")),
    ("elenco", ("voce di elenco", "elemento di elenco", "elemento elenco", "list item", "elemento albero",
                "elemento di albero", "tree item", "elemento dati", "data item")),
    ("campo", ("modifica", "edit", "casella di testo", "text box", "textbox", "casella di ricerca",
               "search box", "casella combinata", "combo box", "combobox", "documento", "document")),
    ("link", ("collegamento", "hyperlink", "link")),
    ("pulsante", ("pulsante", "button")),
    ("scorrimento", ("barra di scorrimento", "scroll bar", "scrollbar", "dispositivo di scorrimento",
                     "slider", "elenco", "list", "riquadro", "pane")),
    ("parola", ("word", "parola")),
]
_PESO_TIPO = {"menu": 3.0, "scheda": 3.0, "campo": 3.0, "pulsante": 3.0, "spunta": 2.5, "link": 2.5,
              "elenco": 2.0, "scorrimento": 0.8, "parola": 0.3}
_CLICCABILI = {"pulsante", "menu", "scheda", "elenco", "link", "spunta"}
# Frecce delle barre di scorrimento: rumore, salvo che la richiesta le nomini.
_FRECCE = frozenset({
    "linea in alto", "linea in basso", "pagina precedente", "pagina seguente",
    "riduzione piccola verticale", "riduzione grande verticale", "incremento piccolo verticale",
    "incremento grande verticale", "riduzione piccola orizzontale", "riduzione grande orizzontale",
    "incremento piccolo orizzontale", "incremento grande orizzontale", "line up", "line down",
    "page up", "page down", "page left", "page right", "column left", "column right",
})


def _parole(testo: str) -> list:
    """Minuscole, senza accenti, solo lettere e cifre."""
    t = unicodedata.normalize("NFKD", (testo or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.findall(r"[a-z0-9]+", t)


def _concetti(testo: str) -> set:
    return {_CONCETTO.get(p, p) for p in _parole(testo) if p not in _PAROLE_VUOTE}


def _combacia(parola: str, concetti: set) -> bool:
    """Stesso concetto, o stessa radice di almeno 5 lettere (salva/salvare)."""
    c = _CONCETTO.get(parola, parola)
    if c in concetti:
        return True
    if len(parola) >= 5:
        return any(len(q) >= 5 and q[:5] == parola[:5] for q in concetti)
    return False


def _categoria_tipo(tipo: str) -> str:
    t = " " + " ".join(_parole(tipo)) + " "
    for categoria, frasi in _CATEGORIE_TIPO:
        if any(f" {f} " in t for f in frasi):
            return categoria
    return ""


def _testo_snapshot(albero: str) -> str:
    """Toglie l'involucro JSON di FastMCP (`["..."]`) se c'e'."""
    t = (albero or "").strip()
    if t.startswith("["):
        try:
            v = json.loads(t)
        except (json.JSONDecodeError, ValueError):
            v = None
        if isinstance(v, list) and v and all(isinstance(p, str) for p in v):
            return "\n".join(v)
    return albero or ""


def _taglio_cieco(righe: list, max_righe: int) -> str:
    """Comportamento precedente: prime max_righe righe. Solo se il formato non
    e' quello atteso (niente `UI Tree:`)."""
    righe = [r.rstrip() for r in righe if r.strip()]
    if len(righe) <= max_righe:
        return "\n".join(righe)
    return "\n".join(righe[:max_righe]) + "\n" + _RIGA_OMESSE.format(n=len(righe) - max_righe)


def _intestazione(righe: list) -> tuple:
    """(righe da tenere, nome della finestra in primo piano)."""
    tenute, blocco, attiva, larghezza_nome, dopo_trattini = [], "", "", 0, False
    for riga in righe:
        s = riga.strip()
        if not s:
            continue
        if s.endswith(":") and s[:-1] in _BLOCCHI_INTESTAZIONE:
            blocco, dopo_trattini = s[:-1], False
            if blocco not in _BLOCCHI_SCARTATI:
                tenute.append(s)
            continue
        if blocco in _BLOCCHI_SCARTATI or s.startswith("Cursor Position:"):
            continue
        if set(s) <= {"-", " "}:
            # Righe di trattini di tabulate: decorazione, ma danno la larghezza
            # della colonna Name (i titoli possono contenere spazi doppi).
            larghezza_nome, dopo_trattini = len(s.split("  ")[0]), True
            continue
        if blocco == "Focused Window" and dopo_trattini and not attiva:
            attiva = (riga[:larghezza_nome] if larghezza_nome else re.split(r"\s{2,}", s)[0]).strip()
        tenute.append(s)
    return tenute, attiva


def _nodi_albero(righe: list) -> list:
    """[(rientro, testo)] con le etichette su piu' righe riunite in una."""
    nodi, chiuso = [], False
    for riga in righe:
        m = _RE_NODO.match(riga)
        if m:
            nodi.append([len(riga) - len(m.group(1)), m.group(1)])
        elif riga.lstrip().startswith("... [truncated"):
            chiuso = True  # nota di Windows-MCP sul limite di elementi: non serve al modello
        elif nodi and not chiuso:
            nodi[-1][1] += "\n" + riga
    uscita = []
    for rientro, testo in nodi:
        pezzi = [p.strip() for p in testo.translate(_INVISIBILI).split("\n")]
        uscita.append((rientro, " ".join(p for p in pezzi if p)))
    return uscita


def _finestra_combacia(bersaglio: str, nome: str) -> bool:
    b, n = (bersaglio or "").strip().lower(), (nome or "").lower()
    if not b or not n:
        return False
    candidati = {b}
    mod = sys.modules.get("src.tool_execution")
    candidati.update(getattr(mod, "_ALIAS_FINESTRE", {}).get(b, ()) if mod else ())
    return any(c and c in n for c in candidati)


def _compatta_albero(albero: str, max_righe: int = 120, richiesta: str = "",
                     finestra_bersaglio: str = "") -> str:
    """Albero a11y di Windows-MCP ridotto a max_righe righe senza tagliare alla
    cieca: tabelle delle finestre sempre, poi gli elementi interattivi piu'
    pertinenti a `richiesta` (parole dell'utente e dell'argomento di
    vista_schermo), a parita' quelli della finestra in primo piano. Ogni riga
    elemento resta `(x,y) tipo "etichetta"  [action: ...]` come la scrive
    Windows-MCP, senza i rami dell'albero. Il Snapshot intero su un desktop pieno
    (Esplora file, 180 elementi) arrivava al modello come ~7000 token LFM con il
    doppio escape JSON: troppi per un contesto da 49K insieme agli occhi."""
    testo = _testo_snapshot(albero)
    righe = testo.splitlines()
    inizio = next((i for i, r in enumerate(righe) if r.strip() == "UI Tree:"), None)
    if inizio is None:
        return _taglio_cieco(righe, max_righe)

    tenute, attiva = _intestazione(righe[:inizio])
    query = _concetti(richiesta)
    parole_query = set(_parole(richiesta))
    intenti = {nome for nome, parole in _INTENTI.items() if (parole & parole_query) or (parole & query)}

    finestre, elementi, visti, ripetuti = [], [], set(), {}
    contesto = []  # contenitori aperti sopra l'elemento: [(rientro, concetti)]
    for rientro, corpo in _nodi_albero(righe[inizio + 1:]):
        while contesto and contesto[-1][0] >= rientro:
            contesto.pop()
        if corpo.startswith('window "') and corpo.endswith('"'):
            finestre.append(corpo)
            contesto = []
            continue
        m = _RE_ELEMENTO.match(corpo)
        if not m or not finestre:
            contesto.append((rientro, _concetti(corpo)))  # pannello, gruppo, testo: solo contesto
            continue
        if corpo in visti:  # righe identiche: una basta
            continue
        visti.add(corpo)
        resto = m.group(3)
        i = resto.find(' "')
        tipo = resto[:i] if i >= 0 else resto
        dopo = resto[i + 1:] if i >= 0 else ""
        j = dopo.find('"  [action:')
        if j <= 0:
            j = dopo.rfind('"')
        etichetta = dopo[1:j] if j > 0 else ""
        elementi.append({
            "indice": len(elementi), "finestra": len(finestre) - 1, "riga": corpo,
            "tipo": tipo, "etichetta": etichetta,
            "contesto": set().union(*(c for _, c in contesto)) if contesto else set(),
        })
    if not elementi:
        return "\n".join(tenute + ["UI Tree:", "No elements found."])

    nomi = [f[len('window "'):-1] for f in finestre]
    primo_piano = next((k for k, n in enumerate(nomi) if attiva and n == attiva), None)
    if primo_piano is None:
        primo_piano = next((k for k, n in enumerate(nomi) if attiva and (attiva in n or n and n in attiva)), None)
    concetti_finestra = [_concetti(n) for n in nomi]

    for e in elementi:
        categoria = _categoria_tipo(e["tipo"])
        punti = _PESO_TIPO.get(categoria, 1.5)
        k = e["finestra"]
        if k == primo_piano:
            punti += 2.0
        elif finestra_bersaglio and _finestra_combacia(finestra_bersaglio, nomi[k]):
            punti += 2.0
        if query:
            parole_etichetta = [p for p in _parole(e["etichetta"]) if p not in _PAROLE_VUOTE]
            presi = {_CONCETTO.get(p, p) for p in parole_etichetta if _combacia(p, query)}
            punti += 6.0 * len(presi)
            if presi and len(presi) == len({_CONCETTO.get(p, p) for p in parole_etichetta}):
                punti += 3.0  # l'etichetta e' tutta nella richiesta ("Salva", "Chiudi")
            punti += min(2.0, 1.0 * sum(1 for c in e["contesto"] if c in query))
            if concetti_finestra[k] & query:
                punti += 1.5
        if categoria and categoria in intenti:
            punti += 3.0
        if "clic" in intenti and categoria in _CLICCABILI:
            punti += 1.0
        if "[focused]" in e["riga"]:
            punti += 1.5  # dove andrebbe ora la tastiera
        chiave = (k, e["tipo"], e["etichetta"])
        ripetuti[chiave] = ripetuti.get(chiave, 0) + 1
        # Celle ripetute riga per riga (Esplora file: Nome/Tipo/Dimensione per
        # ogni file): la prima resta, le altre scendono sotto le altre finestre.
        punti -= min(6.0, 2.5 * (ripetuti[chiave] - 1))
        nome = " ".join(_parole(e["etichetta"]))
        if not nome:
            punti -= 1.0
        elif nome in _FRECCE:
            punti -= 2.0
        e["punti"] = punti

    posti = max_righe - len(tenute) - 1
    scelti, finestre_usate = set(), set()
    for e in sorted(elementi, key=lambda x: (-x["punti"], x["indice"])):
        costo = 1 if e["finestra"] in finestre_usate else 2
        if costo > posti:
            continue
        scelti.add(e["indice"])
        finestre_usate.add(e["finestra"])
        posti -= costo
        if posti <= 0:
            break

    uscita = tenute + ["UI Tree:"]
    for k, intestazione in enumerate(finestre):
        dentro = [e["riga"] for e in elementi if e["finestra"] == k and e["indice"] in scelti]
        if dentro:
            uscita.append(intestazione)
            uscita.extend(dentro)
    omessi = len(elementi) - len(scelti)
    if omessi > 0:
        uscita.append(_RIGA_OMESSE.format(n=omessi))
    return "\n".join(uscita)


def _ultimo_messaggio_utente(session_id: Any) -> str:
    """Ultimo messaggio dell'utente della chat, letto dalla sessione gia' in
    memoria (nessuna lettura dal database). Vuoto se non c'e'."""
    if not session_id:
        return ""
    try:
        from core.models import get_session_manager_instance
        mgr = get_session_manager_instance()
        sessioni = getattr(mgr, "sessions", None) if mgr else None
        sess = sessioni.get(str(session_id)) if isinstance(sessioni, dict) else None
        storia = list(getattr(sess, "history", None) or [])
    except Exception:
        return ""
    for m in reversed(storia):
        ruolo = m.get("role") if isinstance(m, dict) else getattr(m, "role", None)
        if ruolo != "user":
            continue
        contenuto = m.get("content") if isinstance(m, dict) else getattr(m, "content", "")
        if isinstance(contenuto, list):
            contenuto = " ".join(b.get("text", "") for b in contenuto if isinstance(b, dict))
        return str(contenuto or "")[:800]
    return ""


def _richiesta_corrente(a: Dict[str, Any], ctx: Optional[Dict[str, Any]]) -> str:
    """Parole per ordinare l'albero: argomento di vista_schermo (di solito in
    inglese, scritto dal modello) + ultimo messaggio dell'utente (italiano)."""
    parti = [str(a.get(k)).strip() for k in ("focus", "domanda", "_testo")
             if isinstance(a.get(k), str) and a.get(k).strip()]
    messaggio = _ultimo_messaggio_utente((ctx or {}).get("session_id"))
    if messaggio:
        parti.append(messaggio)
    return " ".join(parti)[:1200]


def _bersaglio_dichiarato(session_id: Any) -> str:
    """Ultima app dichiarata con App(launch|switch) in questa chat, come la
    ricorda la guardia di tool_execution. Letta senza importare il modulo."""
    mod = sys.modules.get("src.tool_execution")
    tabella = getattr(mod, "_BERSAGLIO_PC", None) if mod else None
    if not isinstance(tabella, dict):
        return ""
    return str(tabella.get(str(session_id or ""), "") or "")


class SchermoTool(_Base):
    """vista_schermo — SEMPRE entrambi: albero a11y (coordinate cliccabili) +
    descrizione neutra degli occhi (contenuto, testo, badge). Scelta dell'utente
    (22 ago): niente preferenza tra i due, il cervello li legge insieme."""

    async def execute(self, content: str, ctx: dict) -> dict:
        import asyncio
        a = _args(content)
        try:
            snap_task = asyncio.create_task(_snapshot_mcp())
            occhi = await asyncio.to_thread(self._occhi, a)
            snap = await snap_task
            d = dict(occhi)
            if snap.get("albero"):
                sessione = (ctx or {}).get("session_id")
                # Stanza 2, R0: l'albero INTERO diventa la mappa etichetta ->
                # coordinate della chat (solo a leva accesa, vedi tool_execution).
                _registra = getattr(sys.modules.get("src.tool_execution"), "ricorda_albero_pc", None)
                if callable(_registra):
                    _registra(sessione, snap["albero"])
                d["albero_ui"] = _compatta_albero(
                    snap["albero"],
                    richiesta=_richiesta_corrente(a, ctx),
                    finestra_bersaglio=_bersaglio_dichiarato(sessione),
                )
                # Testo per il MODELLO: inglese e corto.
                d["come_usare_albero"] = (
                    "Each line '(x,y) type \"label\"' is clicked with mcp__windows__Click(loc=[x, y]). "
                    "Only the elements most relevant to the request are listed, grouped by window, "
                    "foreground window first."
                )
            else:
                d["albero_ui"] = ""
                d["albero_nota"] = snap.get("errore", "albero non disponibile")
            return _consegna(d)
        except Exception as e:
            logger.exception("[vista] vista_schermo fallito")
            return _errore(f"vista_schermo: {str(e)[:180]}")

    def _occhi(self, a: Dict[str, Any]) -> Dict[str, Any]:
        v = _vista_pronta()
        im = v.screenshot()
        # Niente domande chiuse agli occhi (yes-bias misurato): solo focus.
        focus = (a.get("focus") or a.get("domanda") or a.get("_testo") or "").strip()
        d = v.descrivi_schermo(im, focus=focus)
        d["schermo"] = f"{im.width}x{im.height}"
        if focus:
            d["focus_richiesto"] = focus
        d["nota"] = "Riferisci all'utente in italiano."
        return d

    def run(self, a: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
        try:
            d = self._occhi(a)
            # Il JSON degli occhi e' in inglese e trascina la lingua della
            # risposta (misurato nell'E2E: primo turno in inglese). La nota sta
            # nell'output del tool, non nel prompt: cache KV intatta.
            d["nota"] = "Riferisci all'utente in italiano."
            return _consegna(d)
        except Exception as e:
            return _errore(f"vista_schermo: {str(e)[:180]}")


class TrovaTool(_Base):
    """vista_trova — coordinate pixel di UN elemento sullo schermo attuale."""

    def run(self, a: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
        elemento = (a.get("elemento") or a.get("_testo") or "").strip()
        if not elemento:
            return _errore("vista_trova: serve 'elemento' (descrizione breve in inglese dell'elemento da trovare)")
        try:
            v = _vista_pronta()
            im = v.screenshot()
            r = v.trova(im, elemento)
            if not r.get("trovato"):
                r["suggerimento"] = ("Elemento non localizzato. Prova una descrizione piu' visiva "
                                     "(colore, posizione: 'the blue button at the bottom right') o usa Snapshot.")
            else:
                r["come_usare"] = f"Click at x={r['x']} y={r['y']} (screen {r['larghezza']}x{r['altezza']})."
            r["elemento"] = elemento
            return _consegna(r)
        except Exception as e:
            return _errore(f"vista_trova: {str(e)[:180]}")


class ImmagineTool(_Base):
    """vista_immagine — descrizione JSON o UNA domanda su un'immagine allegata."""

    def run(self, a: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
        nome = (a.get("file") or "").strip()
        domanda = (a.get("domanda") or "").strip()
        if not nome and not domanda and a.get("_testo"):
            domanda = a["_testo"].strip()
        voce = _allegato_recente(ctx, nome, _IMMAGINI)
        if voce is None and nome and os.path.exists(nome) and os.path.splitext(nome)[1].lower() in _IMMAGINI:
            voce = {"path": nome, "original_name": os.path.basename(nome)}
        if voce is None:
            return _errore("vista_immagine: nessuna immagine allegata trovata. Chiedi all'utente di allegarla.")
        try:
            v = _vista_pronta()
            im = _apri(voce["path"])
            if domanda:
                r = v.domanda(im, domanda)
                return _consegna({"file": voce.get("original_name"), "domanda": domanda, "risposta": r["risposta"]})
            d = v.descrivi_immagine(im)
            d["file"] = voce.get("original_name")
            d["dimensioni"] = f"{im.width}x{im.height}"
            return _consegna(d)
        except Exception as e:
            return _errore(f"vista_immagine: {str(e)[:180]}")


class VideoTool(_Base):
    """vista_video — frame campionati, una descrizione per frame con timestamp."""

    def run(self, a: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
        nome = (a.get("file") or a.get("_testo") or "").strip()
        try:
            fps = float(a.get("fps") or 0.5)
        except (TypeError, ValueError):
            fps = 0.5
        fps = max(0.1, min(2.0, fps))
        voce = _allegato_recente(ctx, nome, _VIDEO)
        if voce is None and nome and os.path.exists(nome) and os.path.splitext(nome)[1].lower() in _VIDEO:
            voce = {"path": nome, "original_name": os.path.basename(nome)}
        if voce is None:
            return _errore("vista_video: nessun video allegato trovato. Chiedi all'utente di allegarlo.")
        try:
            v = _vista_pronta()
            d = v.descrivi_video(voce["path"], fps=fps)
            d["file"] = voce.get("original_name")
            d["istruzione"] = "Racconta tu la sequenza in ordine di t_s; i frame sono descritti indipendentemente."
            return _consegna(d)
        except Exception as e:
            return _errore(f"vista_video: {str(e)[:180]}")


VISTA_TOOL_HANDLERS = {
    "vista_schermo": SchermoTool().execute,
    "vista_trova": TrovaTool().execute,
    "vista_immagine": ImmagineTool().execute,
    "vista_video": VideoTool().execute,
}

VISTA_TOOL_NAMES = frozenset(VISTA_TOOL_HANDLERS)
