"""pc_sequenza: fino a 4 azioni sul desktop in un giro (stanza 2, punto 6).

Piano: D:\\vergilius-lab\\chatroom\\stanza2-occhio-decide\\materiale\\PLAN-v1.md
(sezione 4) e sezioni\\MANO.md (punto 6). Il modello porta l'INTENZIONE
(etichette dell'albero UI), l'harness porta le coordinate e controlla ogni
passo. Il guadagno cercato sono i giri di LFM (N -> 1), non le approvazioni.

Per ogni passo, in ordine:
  1. albero fresco (Snapshot): al primo passo si legge qui, poi e' quello letto
     subito dopo il passo precedente;
  2. risoluzione dell'etichetta sulla finestra in primo piano, a confronto
     esatto normalizzato: 1 = ok, 0 = stop, 2-8 = System One su LFM (formato
     elemento_ui del banco) accettato solo a confidenza >= 0,9, al massimo UNA
     volta per sequenza e solo con un controllo L1 disponibile; oltre 8 = stop.
     L'etichetta risolta combacia per costruzione con quella dichiarata (e
     approvata): la risoluzione non puo' uscire dall'approvato;
  3. controllo irreversibili sull'elemento RISOLTO col classificatore unico di
     src/tool_execution.py (azione_desktop_irreversibile), con la stessa regola
     A3 della stanza 4: fuori dalle app native fidate (ODYSSEUS_PC_APP_FIDATE)
     l'etichetta non prova niente. Irreversibile = stop PRIMA, il modello lo
     rifa' con una chiamata singola (a leva R0 accesa riceve la sua scheda);
  4. normalizzazione degli argomenti e guardia della finestra in primo piano
     (_guardia_finestra_pc, piu' `app` della sequenza), presidio del cursore
     (se il puntatore si e' mosso da quando l'abbiamo lasciato, il
     proprietario sta usando il PC: stop), poi l'azione;
  5. postcondizione a cascata: L1 UIA (WaitFor sull'atteso, 3 s; per Type il
     `[value:]` del campo) -> L2 diff pixel (prima + due dopo, maschera di
     stabilita', area minima tarabile; diff vuoto = "cambio non provato" = stop,
     mai "riuscito") -> L3 = STOP: gli occhi non decidono finche' il banco W2
     non passa. Finestra nuova non attesa (popup) o fuoco spostato = stop.
Tetto 4 passi e 30 s. Nessuna chiamata MCP dopo uno stop.

Sicurezza: NON registrato in TOOL_CAPABILITIES (fail-high come i
`mcp__windows__*`): la scheda mostra la sequenza intera dichiarata.
Leva ODYSSEUS_RIFLESSI_PC_SEQUENZA (vuota o 0 = spenta): il tool non esiste
(ne' handler, ne' schema, ne' TOOL_TAGS). Si legge all'avvio.

Il testo che legge il modello e' in inglese; lo stato per System One e' nel
formato del banco elemento_ui (italiano), come e' stato misurato.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from src.agent_tools.shadowbroker_tools import _Base, _args, _consegna, _errore
from src.vista.schemi import LEVA_PC_SEQUENZA, pc_sequenza_attiva  # noqa: F401

logger = logging.getLogger(__name__)

NOME = "pc_sequenza"
MAX_PASSI = 4
TETTO_S = 30.0
ATTESA_L1_S = 3.0
SOGLIA_AMBIGUA = 0.9
MAX_CANDIDATI = 8
MAX_AMBIGUE = 1
# Tempo residuo minimo per cominciare un'azione: L2 (0,9 s) + Snapshot dopo;
# il WaitFor di L1 si accorcia da solo sul tempo che resta.
MARGINE_AZIONE_S = 2.5
TIMEOUT_SYSTEM_ONE_S = 2.0

# L2, diff pixel (costo misurato ~35 ms a 480x270 grigio, sezioni/MANO.md).
DIFF_LATO = (480, 270)
DIFF_SOGLIA_GRIGIO = 24
AREA_MIN_ENV = "ODYSSEUS_PC_SEQUENZA_AREA_MIN"
AREA_MIN_PREDEFINITA = 0.02  # percento dello schermo (~400 px a 1080p): da tarare nel banco W5
BARRA_FRAZIONE = 48 / 1080  # barra delle applicazioni esclusa (48 px a 1080p)
RITARDO_DOPO1_S = 0.3
RITARDO_DOPO2_S = 0.9

AZIONI = {"click": "Click", "type": "Type", "shortcut": "Shortcut"}
CHIAVI_ATTESO = ("finestra", "testo", "elemento", "valore")
_ATTESO_WAITFOR = {
    "finestra": ("active_window", "window_name"),
    "testo": ("text_exists", "text"),
    "elemento": ("element_exists", "text"),
}
STRUMENTI_MCP = ("Snapshot", "Click", "Type", "Shortcut", "WaitFor")

# Formato elemento_ui del banco System One (scripts/banco-system-one.py).
DOMANDA_UI = "Quale elemento va cliccato per il passo da fare adesso?"
NESSUNO_UI = "nessuno adatto"

# Punti di aggancio per i test (niente desktop vero).
_adesso = time.monotonic
_dormi = asyncio.sleep

_BLOCCHI_TABELLE = {"Focused Window", "Opened Windows"}
_BLOCCHI_NOTI = {"Active Desktop", "All Desktops", "Focused Window", "Opened Windows"}
_RE_RIGA_TABELLA = re.compile(
    r"^(.*\S)\s{2,}(-?\d+)\s{2,}(\S+)\s{2,}(-?\d+)\s{2,}(-?\d+)\s{2,}(-?\d+)\s*$"
)
_RE_VALORE = re.compile(r'\[value:"(.*?)"\](?=\s{2}\[|\s*$)', re.S)
_INVISIBILI = dict.fromkeys(map(ord, "\u200b\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff"))


def _te():
    """src.tool_execution, importato tardi (il pacchetto agent_tools viene
    importato da tool_execution stesso, vedi l'HACK in _execute_tool_block_impl)."""
    from src import tool_execution
    return tool_execution


def _mcp():
    from src.tool_utils import get_mcp_manager
    return get_mcp_manager()


# ── lettura e controllo degli argomenti ──────────────────────────────────

def leggi_passi(a: Dict[str, Any]) -> Tuple[str, List[Dict[str, Any]], Optional[str]]:
    """(app, passi normalizzati, errore in inglese per il modello)."""
    app = str(a.get("app") or "").strip()
    if not app:
        return "", [], "`app` is required: the Start-menu name of the app in front, e.g. 'Calcolatrice'."
    grezzi = a.get("passi")
    if isinstance(grezzi, str):
        try:
            grezzi = json.loads(grezzi)
        except (json.JSONDecodeError, TypeError):
            grezzi = None
    if not isinstance(grezzi, list) or not grezzi:
        return app, [], "`passi` must be a list of 1 to 4 steps."
    if len(grezzi) > MAX_PASSI:
        return app, [], (f"at most {MAX_PASSI} steps per call (got {len(grezzi)}): "
                         "split the task and check the screen in between.")
    passi: List[Dict[str, Any]] = []
    for n, p in enumerate(grezzi, 1):
        if not isinstance(p, dict):
            return app, [], f"step {n} must be an object with `azione`."
        azione = str(p.get("azione") or "").strip().lower()
        if azione not in AZIONI:
            return app, [], f"step {n}: `azione` must be click, type or shortcut."
        elemento = str(p.get("elemento") or "").strip()
        testo = p.get("testo")
        testo = testo if isinstance(testo, str) else ("" if testo is None else str(testo))
        tasti = str(p.get("tasti") or "").strip()
        if azione in ("click", "type") and not elemento:
            return app, [], f"step {n}: `elemento` is required, the exact label from albero_ui."
        if azione == "type" and testo == "":
            return app, [], f"step {n}: `testo` is required for type."
        if azione == "shortcut" and not tasti:
            return app, [], f"step {n}: `tasti` is required for shortcut, e.g. 'ctrl+n'."
        atteso = p.get("atteso")
        if atteso in (None, "", {}):
            atteso_norm = None
        elif isinstance(atteso, dict):
            voci = [(k, str(v).strip()) for k, v in atteso.items()
                    if k in CHIAVI_ATTESO and v is not None and str(v).strip()]
            if len(voci) != 1 or len(voci) != len(atteso):
                return app, [], (f"step {n}: `atteso` takes exactly one key among "
                                 "finestra, testo, elemento, valore.")
            atteso_norm = voci[0]
            if atteso_norm[0] == "valore" and azione == "shortcut":
                return app, [], (f"step {n}: `atteso.valore` needs an element (click or type); "
                                 "for a shortcut use finestra, testo or elemento.")
        else:
            return app, [], f"step {n}: `atteso` must be an object like {{\"testo\": \"56\"}}."
        passi.append({"azione": azione, "elemento": elemento, "testo": testo,
                      "tasti": tasti, "atteso": atteso_norm})
    return app, passi, None


# ── albero UI ────────────────────────────────────────────────────────────

def _norma(testo: Any) -> str:
    """Confronto delle etichette: stesse parole del classificatore R0
    (minuscole, senza accenti ne' mnemonici &)."""
    return " ".join(_te()._parole_pc(testo))


def _spazi(testo: Any) -> str:
    t = unicodedata.normalize("NFKC", str(testo or "")).translate(_INVISIBILI)
    return re.sub(r"\s+", " ", t).strip().casefold()


def leggi_albero(albero: Any) -> Dict[str, Any]:
    """Snapshot di Windows-MCP -> elementi (punto, tipo, etichetta, finestra,
    contenitore, valore, dialogo), finestre aperte per handle, fuoco.

    Etichette e dialoghi si leggono come li legge il classificatore R0
    (_leggi_albero_pc): stessa etichetta, stesso "dentro un dialogo"."""
    te = _te()
    righe = te._testo_albero_pc(albero).splitlines()
    finestre: Dict[str, str] = {}
    fuoco_handle = ""
    blocco = ""
    inizio: Optional[int] = None
    for i, riga in enumerate(righe):
        s = riga.strip()
        if s == "UI Tree:":
            inizio = i + 1
            break
        if s.endswith(":") and s[:-1] in _BLOCCHI_NOTI:
            blocco = s[:-1]
            continue
        if blocco in _BLOCCHI_TABELLE:
            m = _RE_RIGA_TABELLA.match(s)
            if m:
                finestre[m.group(6)] = m.group(1).strip()
                if blocco == "Focused Window" and not fuoco_handle:
                    fuoco_handle = m.group(6)
    nodi: List[List[Any]] = []
    for riga in righe[inizio or len(righe):]:
        m = te._RE_NODO_PC.match(riga)
        s = riga.strip()
        if m:
            nodi.append([len(riga) - len(m.group(1)), m.group(1)])
        elif s.startswith('window "'):
            nodi.append([len(riga) - len(riga.lstrip()), s])
        elif s.startswith("... [truncated"):
            break
        elif nodi and s:
            nodi[-1][1] += " " + s
    mappa = te._leggi_albero_pc(albero)
    elementi: List[Dict[str, Any]] = []
    visti = set()
    finestra = ""
    contesto: List[Tuple[int, str]] = []
    for rientro, corpo in nodi:
        corpo = corpo.strip()
        while contesto and contesto[-1][0] >= rientro:
            contesto.pop()
        if corpo.startswith('window "') and corpo.endswith('"'):
            finestra = corpo[len('window "'):-1]
            contesto = []
            continue
        m = te._RE_ELEMENTO_PC.match(corpo)
        if not m:
            contesto.append((rientro, corpo))  # pannello, gruppo...: solo contesto
            continue
        resto = m.group(3)
        k = resto.find(' "')
        tipo = resto[:k].strip() if k >= 0 else ""
        dopo = resto[k + 1:] if k >= 0 else ""
        j = dopo.find('"  [action:')
        if j <= 0:
            j = dopo.rfind('"')
        etichetta = dopo[1:j] if j > 0 else dopo[1:]
        coda = dopo[j + 1:] if j > 0 else ""
        punto = (int(m.group(1)), int(m.group(2)))
        chiave = (punto, etichetta, tipo, finestra)
        if chiave in visti:
            continue
        visti.add(chiave)
        mv = _RE_VALORE.search(coda)
        dialogo = None
        for voce in mappa["punti"].get(punto, []):
            if voce[0] == etichetta and voce[1] == finestra:
                dialogo = voce[2]
                break
        elementi.append({
            "x": punto[0], "y": punto[1], "tipo": tipo, "etichetta": etichetta,
            "finestra": finestra, "contenitore": contesto[-1][1] if contesto else "",
            "valore": mv.group(1) if mv else None, "dialogo": dialogo,
        })
    return {"elementi": elementi, "finestre": finestre, "fuoco_handle": fuoco_handle,
            "primo_piano": mappa["primo_piano"], "punti": mappa["punti"]}


def candidati(vista: Dict[str, Any], etichetta: str, azione: str) -> List[Dict[str, Any]]:
    """Elementi della finestra in primo piano con la stessa etichetta
    normalizzata. Per Type, se ci sono campi di testo, solo quelli."""
    fuoco = vista.get("primo_piano")
    chiave = _norma(etichetta)
    if not fuoco or not chiave:
        return []
    uguali = [e for e in vista["elementi"]
              if e["finestra"] == fuoco[0] and _norma(e["etichetta"]) == chiave]
    if azione == "type":
        campi = [e for e in uguali if _te()._campo_di_testo(e["tipo"])]
        if campi:
            return campi
    return uguali


def _pulisci(testo: Any, massimo: int = 300) -> str:
    """Una riga, niente marcatori del template: il prompt di System One va a
    /completion grezzo, e le etichette vengono da app non fidate."""
    t = re.sub(r"\s+", " ", str(testo or "")).strip()
    t = t.replace("<|", "< |").replace("|>", "| >")
    return t[:massimo]


def opzione_ui(e: Dict[str, Any]) -> str:
    riga = f'({e["x"]},{e["y"]}) {_pulisci(e["tipo"], 60)} "{_pulisci(e["etichetta"], 200)}"'
    if e.get("contenitore"):
        riga += f" in {_pulisci(e['contenitore'], 120)}"
    return riga


def stato_ambigua(finestra: str, richiesta: str, passo: Dict[str, Any]) -> str:
    """Stato nel formato elemento_ui del banco System One."""
    elemento = _pulisci(passo["elemento"], 200)
    if passo["azione"] == "type":
        cosa = f'scrivere "{_pulisci(passo["testo"], 200)}" nell\'elemento "{elemento}"'
    else:
        cosa = f'cliccare l\'elemento "{elemento}"'
    if passo.get("atteso"):
        chiave, valore = passo["atteso"]
        cosa += f'; risultato atteso: {chiave} "{_pulisci(valore, 200)}"'
    return (f'Finestra in primo piano: "{_pulisci(finestra, 200)}"\n'
            f'Richiesta dell\'utente: "{_pulisci(richiesta, 400)}"\n'
            f"Passo da fare adesso: {cosa}")


# ── System One sulle etichette ambigue ───────────────────────────────────

def _endpoint_e_modello(sessione: str) -> Tuple[Any, Any]:
    """Endpoint e modello della chat (System One gira sullo stesso LFM)."""
    try:
        from core.models import get_session_manager_instance
        mgr = get_session_manager_instance()
        sessioni = getattr(mgr, "sessions", None) if mgr else None
        sess = sessioni.get(str(sessione)) if isinstance(sessioni, dict) else None
        return getattr(sess, "endpoint_url", None), getattr(sess, "model", None)
    except Exception:
        return None, None


def _richiesta_utente(sessione: str) -> str:
    try:
        from src.agent_tools.vista_tools import _ultimo_messaggio_utente
        return _ultimo_messaggio_utente(sessione)
    except Exception:
        return ""


def scegli_ambigua(stato: str, opzioni: List[str], sessione: str,
                   timeout: float) -> Tuple[Optional[int], float, str]:
    """(indice del candidato o None, confidenza, dettaglio). Bloccante."""
    from src.shadowbroker import system_one
    endpoint, modello = _endpoint_e_modello(sessione)
    voto = system_one.decidi(stato, DOMANDA_UI, opzioni + [NESSUNO_UI],
                             endpoint_url=endpoint, modello=modello, timeout=timeout)
    if voto is None:
        return None, 0.0, "System One gave no decision"
    i = system_one.LETTERE.index(voto.lettera)
    if i >= len(opzioni):
        return None, voto.confidenza, f"System One chose '{NESSUNO_UI}' ({voto.confidenza:.2f})"
    if voto.confidenza < SOGLIA_AMBIGUA:
        return None, voto.confidenza, (f"System One confidence {voto.confidenza:.2f} "
                                       f"is below {SOGLIA_AMBIGUA}")
    return i, voto.confidenza, f"System One {voto.lettera} {voto.confidenza:.2f}"


# ── irreversibili, guardia, presidio ─────────────────────────────────────

def argomenti_azione(passo: Dict[str, Any], elemento: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if passo["azione"] == "shortcut":
        return {"shortcut": passo["tasti"]}
    loc = [elemento["x"], elemento["y"]]
    if passo["azione"] == "type":
        return {"loc": loc, "text": passo["testo"], "press_enter": False}
    return {"loc": loc}


def irreversibile(passo: Dict[str, Any], elemento: Optional[Dict[str, Any]],
                  vista: Dict[str, Any]) -> Optional[str]:
    """Stesso giudizio che il varco R0 darebbe alla chiamata singola, ma
    sull'elemento RISOLTO nell'albero appena letto."""
    te = _te()
    nudo = AZIONI[passo["azione"]]
    args = argomenti_azione(passo, elemento)
    if nudo == "Shortcut":
        fuoco = vista.get("primo_piano")
        dialogo = fuoco[1] if fuoco else None
        if dialogo is False and te._finestra_in_primo_piano()[0] not in te._app_fidate():
            dialogo = None  # stanza 4, A3: fuori dalle app fidate il dialogo e' ignoto
        return te.azione_desktop_irreversibile(
            nudo, args, None, fuoco[0] if fuoco else None, in_dialogo=dialogo)
    punto = args["loc"]
    motivo = te._app_non_fidata(nudo, punto)
    if motivo:
        return motivo
    voci = vista["punti"].get((punto[0], punto[1])) or [
        (elemento["etichetta"], elemento["finestra"], elemento["dialogo"], elemento["tipo"].casefold())]
    for voce in voci:
        etichetta, finestra, dialogo = voce[:3]
        tipo = voce[3] if len(voce) > 3 else None
        motivo = te.azione_desktop_irreversibile(
            nudo, args, etichetta, finestra, in_dialogo=dialogo, tipo_controllo=tipo)
        if motivo:
            return motivo
    return None


def chiamata_singola(passo: Dict[str, Any], elemento: Optional[Dict[str, Any]]) -> str:
    """La chiamata che il modello deve fare da sola per un passo fermato."""
    args = argomenti_azione(passo, elemento)
    if passo["azione"] == "shortcut":
        return f"mcp__windows__Shortcut(shortcut={json.dumps(args['shortcut'], ensure_ascii=False)})"
    loc = f"loc=[{args['loc'][0]}, {args['loc'][1]}]"
    if passo["azione"] == "type":
        return f"mcp__windows__Type({loc}, text={json.dumps(args['text'], ensure_ascii=False)})"
    return f"mcp__windows__Click({loc})"


def guardia(qn: str, app: str, sessione: str) -> Optional[str]:
    te = _te()
    motivo = te._guardia_finestra_pc(qn, sessione)
    if motivo:
        return motivo
    processo, titolo = te._finestra_in_primo_piano()
    if not te._bersaglio_corrisponde(app, processo, titolo):
        return (f"the window in front is '{processo}' (\"{str(titolo)[:80]}\"), not '{app}'. "
                f"Bring it to front with mcp__windows__App(mode='switch', name='{app}').")
    return None


def _posizione_cursore() -> Optional[Tuple[int, int]]:
    try:
        import ctypes
        from ctypes import wintypes
        p = wintypes.POINT()
        if ctypes.windll.user32.GetCursorPos(ctypes.byref(p)):
            return (int(p.x), int(p.y))
    except Exception:
        pass
    return None


# ── L2: diff pixel ───────────────────────────────────────────────────────

def _area_minima() -> float:
    """Frazione dello schermo (la leva e' in percento)."""
    grezzo = os.getenv(AREA_MIN_ENV, "").strip()
    try:
        valore = float(grezzo) if grezzo else AREA_MIN_PREDEFINITA
    except ValueError:
        valore = AREA_MIN_PREDEFINITA
    if valore != valore or valore <= 0 or valore > 100:
        valore = AREA_MIN_PREDEFINITA
    return valore / 100.0


def _cattura():
    """Schermo primario ridotto a DIFF_LATO in grigio, piu' la misura vera."""
    from PIL import ImageGrab
    im = ImageGrab.grab()
    return im.convert("L").resize(DIFF_LATO), im.size


def diff_pixel(prima, dopo1, dopo2, schermo: Tuple[int, int] = (1920, 1080),
               area_min: Optional[float] = None) -> Dict[str, Any]:
    """Cambio stabile fra `prima` e `dopo2`, senza cio' che cambia fra i due
    "dopo" (cursore di testo, spinner, orologio, animazioni, tooltip che
    compaiono tardi) e senza la barra delle applicazioni."""
    from PIL import Image, ImageChops, ImageFilter

    def _grigio(im):
        im = im if im.mode == "L" else im.convert("L")
        return im if im.size == DIFF_LATO else im.resize(DIFF_LATO)

    a, b, c = _grigio(prima), _grigio(dopo1), _grigio(dopo2)
    soglia = DIFF_SOGLIA_GRIGIO
    cambiato = ImageChops.difference(a, c).point(lambda v: 255 if v > soglia else 0)
    instabile = ImageChops.difference(b, c).point(lambda v: 255 if v > soglia else 0)
    instabile = instabile.filter(ImageFilter.MaxFilter(3))
    netto = ImageChops.subtract(cambiato, instabile)
    larghezza, altezza = DIFF_LATO
    barra = int(round(altezza * BARRA_FRAZIONE))
    if barra:
        netto.paste(0, (0, altezza - barra, larghezza, altezza))
    area = netto.histogram()[255]
    frazione = _area_minima() if area_min is None else area_min
    minimo = max(1, int(frazione * larghezza * altezza))
    if area < minimo:
        return {"cambiato": False, "area": area, "minimo": minimo}
    x0, y0, x1, y1 = netto.getbbox() or (0, 0, 0, 0)
    sx, sy = schermo[0] / larghezza, schermo[1] / altezza
    return {"cambiato": True, "area": area, "minimo": minimo,
            "bbox": [int(x0 * sx), int(y0 * sy), int(x1 * sx), int(y1 * sy)]}


# ── L1: WaitFor e valore del campo ───────────────────────────────────────

async def attendi(mm, qn_wait: str, chiave: str, valore: str, timeout: float) -> Tuple[Optional[bool], str]:
    """WaitFor sull'atteso: (True/False/None = non disponibile, dettaglio)."""
    condizione, campo = _ATTESO_WAITFOR[chiave]
    args = {"condition": condizione, campo: valore, "timeout": round(max(0.5, timeout), 2)}
    r = await mm.call_tool(qn_wait, args)
    testo = str(r.get("stdout") or r.get("output") or "")
    if r.get("exit_code") or r.get("error"):
        return None, f"WaitFor failed: {str(r.get('error') or r.get('stderr') or testo)[:120]}"
    if "NOT met" in testo:
        return False, testo[:160]
    if "satisfied" in testo:
        return True, testo[:160]
    return None, testo[:160]


def valore_contiene(vista: Dict[str, Any], elemento: Dict[str, Any], testo: str) -> Tuple[Optional[bool], str]:
    """`[value:]` dell'elemento nell'albero dopo l'azione contiene `testo`?"""
    chiave = _norma(elemento["etichetta"])
    stessi = [e for e in vista["elementi"]
              if (e["x"], e["y"]) == (elemento["x"], elemento["y"]) and _norma(e["etichetta"]) == chiave]
    if not stessi:
        stessi = [e for e in vista["elementi"]
                  if e["finestra"] == elemento["finestra"] and _norma(e["etichetta"]) == chiave]
        if len(stessi) != 1:
            return None, "field not found again after the step"
    valore = stessi[0]["valore"]
    if valore is None:
        return None, "the field exposes no value"
    if _spazi(testo) in _spazi(valore):
        return True, f'value of "{elemento["etichetta"][:60]}" contains the text'
    return False, f'value of "{elemento["etichetta"][:60]}" is "{str(valore)[:60]}"'


def _combacia_finestra(nome: str, atteso: str) -> bool:
    return bool(atteso) and _spazi(atteso) in _spazi(nome)


# ── la sequenza ──────────────────────────────────────────────────────────

class _Sequenza:
    def __init__(self, mm, nomi: Dict[str, str], app: str, passi: List[Dict[str, Any]],
                 sessione: str) -> None:
        self.mm = mm
        self.nomi = nomi
        self.app = app
        self.passi = passi
        self.sessione = sessione
        self.inizio = _adesso()
        self.scadenza = self.inizio + TETTO_S
        self.esiti: List[Dict[str, Any]] = []
        self.albero: Optional[str] = None
        self.vista: Optional[Dict[str, Any]] = None
        self.cursore: Optional[Tuple[int, int]] = None
        self.ambigue = 0
        self.azioni = 0  # azioni partite davvero
        self.albero_dopo = 0  # quante azioni erano partite quando l'albero e' stato letto

    def _resto(self) -> float:
        return self.scadenza - _adesso()

    async def _snapshot(self) -> Optional[str]:
        """Albero fresco. Registra la mappa R0 (solo a leva R0 accesa)."""
        qn = self.nomi["Snapshot"]
        r = await self.mm.call_tool(qn, {})
        _te()._aggiorna_mappa_pc(qn, self.sessione, r)
        if r.get("exit_code") or r.get("error"):
            return None
        return str(r.get("stdout") or r.get("output") or "")

    async def _leggi(self) -> bool:
        albero = await self._snapshot()
        if albero is None:
            return False
        self.albero = albero
        self.vista = leggi_albero(albero)
        self.albero_dopo = self.azioni
        return True

    def _fine(self, fermato: Optional[int] = None, motivo: str = "", prossimo: str = "") -> Dict[str, Any]:
        d: Dict[str, Any] = {"result": "stopped" if fermato else "completed", "app": self.app,
                             "steps": self.esiti}
        if fermato:
            d["stopped_at"] = fermato
            d["reason"] = motivo
            fatti = {voce["step"] for voce in self.esiti}
            non_fatti = [k for k in range(fermato, len(self.passi) + 1) if k not in fatti]
            if non_fatti:
                d["not_run"] = non_fatti
            d["next"] = prossimo or ("Look at albero_ui below and go on with single "
                                     "mcp__windows__* calls, or tell the user what you see.")
        d["seconds"] = round(_adesso() - self.inizio, 1)
        if self.albero:
            try:
                from src.agent_tools.vista_tools import _compatta_albero
                richiesta = " ".join(p["elemento"] or p["tasti"] for p in self.passi)
                d["albero_ui"] = _compatta_albero(self.albero, max_righe=60, richiesta=richiesta,
                                                  finestra_bersaglio=self.app)
                if self.azioni > self.albero_dopo:
                    # Dopo uno stop non si chiama piu' Windows-MCP, nemmeno per leggere.
                    d["albero_ui_note"] = (f"read before step {self.albero_dopo + 1}, which ran after it: "
                                           "look again with vista_schermo")
            except Exception:
                logger.debug("[pc-sequenza] albero finale non compattato", exc_info=True)
        d["nota"] = "Riferisci all'utente in italiano."
        logger.info("[pc-sequenza] app=%s passi=%d esito=%s fermato=%s motivo=%s ambigue=%d secondi=%s",
                    self.app, len(self.passi), d["result"], fermato, motivo[:160], self.ambigue,
                    d["seconds"])
        # Niente `untrusted_content`: format_tool_result lo mostrerebbe al
        # modello, e il risultato di uno strumento senza capacita' registrate
        # arma gia' il varco (tool_result_should_arm_gate).
        return _consegna(d)

    def _esito(self, n: int, passo: Dict[str, Any], elemento: Optional[Dict[str, Any]],
               esito: str, prova: str) -> None:
        voce: Dict[str, Any] = {"step": n, "action": passo["azione"]}
        if passo["azione"] == "shortcut":
            voce["keys"] = passo["tasti"]
        else:
            voce["element"] = passo["elemento"]
        if elemento is not None:
            voce["at"] = [elemento["x"], elemento["y"]]
        voce["outcome"] = esito
        if prova:
            voce["proof"] = prova
        self.esiti.append(voce)

    async def _risolvi(self, n: int, passo: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], bool, str, str]:
        """(elemento, ambigua, prova, motivo di stop)."""
        if passo["azione"] == "shortcut":
            return None, False, "", ""
        vista = self.vista or {}
        fuoco = vista.get("primo_piano")
        uguali = candidati(vista, passo["elemento"], passo["azione"])
        if not uguali:
            dove = f"window \"{fuoco[0]}\"" if fuoco else "window in front (not found in the UI tree)"
            return None, False, "", (f"step {n}: no element labelled \"{passo['elemento']}\" in the "
                                     f"{dove}. Use a label exactly as albero_ui shows it.")
        if len(uguali) == 1:
            return uguali[0], False, "", ""
        if len(uguali) > MAX_CANDIDATI:
            return None, True, "", (f"step {n}: {len(uguali)} elements are labelled "
                                    f"\"{passo['elemento']}\"; do this step with a single call and "
                                    "the (x, y) of the right one.")
        if self.ambigue >= MAX_AMBIGUE:
            return None, True, "", (f"step {n}: \"{passo['elemento']}\" matches {len(uguali)} elements "
                                    "and one ambiguous label was already used in this sequence.")
        if not passo["atteso"] and passo["azione"] != "type":
            return None, True, "", (f"step {n}: \"{passo['elemento']}\" matches {len(uguali)} elements; "
                                    "add `atteso` so the result can be checked, or use a single call "
                                    "with the (x, y) of the right one.")
        stato = stato_ambigua(fuoco[0] if fuoco else "", _richiesta_utente(self.sessione), passo)
        opzioni = [opzione_ui(e) for e in uguali]
        tempo = max(0.3, min(TIMEOUT_SYSTEM_ONE_S, self._resto() - MARGINE_AZIONE_S))
        indice, _conf, dettaglio = await asyncio.to_thread(
            scegli_ambigua, stato, opzioni, self.sessione, tempo)
        self.ambigue += 1
        if indice is None:
            return None, True, "", (f"step {n}: \"{passo['elemento']}\" matches {len(uguali)} elements "
                                    f"and the choice is not sure ({dettaglio}).")
        return uguali[indice], True, dettaglio, ""

    async def _postcondizione(self, n: int, passo: Dict[str, Any], elemento: Optional[Dict[str, Any]],
                              ambigua: bool, prima, schermo, t_azione: float) -> Tuple[Optional[str], str]:
        """(motivo di stop o None, prova). Aggiorna self.vista con l'albero dopo il passo."""
        pre = self.vista or {"finestre": {}, "fuoco_handle": ""}
        atteso = passo["atteso"]
        l1: Optional[bool] = None
        prova = ""
        post_letto = False
        if atteso and atteso[0] in _ATTESO_WAITFOR:
            tempo = max(0.5, min(ATTESA_L1_S, self._resto() - 0.5))
            l1, prova = await attendi(self.mm, self.nomi["WaitFor"], atteso[0], atteso[1], tempo)
        elif elemento is not None and (
            (atteso and atteso[0] == "valore") or (not atteso and passo["azione"] == "type")
        ):
            if not await self._leggi():
                return f"step {n} was done but the screen could not be read after it", ""
            post_letto = True
            testo = atteso[1] if atteso else passo["testo"]
            l1, prova = valore_contiene(self.vista, elemento, testo)
        if l1 is not True:
            # L2: due "dopo" a +300 e +900 ms dall'azione (o subito, se L1 ha
            # gia' consumato quel tempo), 600 ms fra i due.
            attesa = t_azione + RITARDO_DOPO1_S - _adesso()
            if attesa > 0:
                await _dormi(attesa)
            dopo1, _ = await asyncio.to_thread(_cattura)
            await _dormi(RITARDO_DOPO2_S - RITARDO_DOPO1_S)
            dopo2, _ = await asyncio.to_thread(_cattura)
            d = diff_pixel(prima, dopo1, dopo2, schermo)
            dettaglio_l1 = f" ({prova})" if prova else ""
            if not d["cambiato"]:
                return (f"no visible change after step {n}{dettaglio_l1}: the change is not proven, "
                        "so the sequence stops"), ""
            if l1 is False or (l1 is None and atteso):
                # L3 = STOP: gli occhi non decidono finche' il banco W2 non passa.
                return self._livello3(n, atteso, dettaglio_l1, d["bbox"]), ""
            if ambigua:
                return (f"step {n} used an element chosen among several with the same label and its "
                        f"result could not be confirmed{dettaglio_l1}"), ""
            prova = f"screen changed in {d['bbox']}"
        if not post_letto and not await self._leggi():
            return f"step {n} was done but the screen could not be read after it", prova
        post = self.vista or {"finestre": {}, "fuoco_handle": ""}
        attesa_finestra = atteso[1] if atteso and atteso[0] == "finestra" else ""
        nuove = [nome for h, nome in post["finestre"].items() if h not in pre["finestre"]]
        estranee = [nome for nome in nuove if nome and not _combacia_finestra(nome, attesa_finestra)]
        if estranee:
            return (f"a new window \"{estranee[0][:80]}\" opened after step {n} and it was not the "
                    "expected result: look at it before going on"), prova
        fuoco = post.get("fuoco_handle") or ""
        if pre.get("fuoco_handle") and fuoco and fuoco != pre["fuoco_handle"]:
            nome = post["finestre"].get(fuoco, "")
            if not _combacia_finestra(nome, attesa_finestra):
                return (f"the focus moved to \"{nome[:80]}\" after step {n}: look at the screen "
                        "before going on"), prova
        return None, prova

    def _livello3(self, n: int, atteso, dettaglio: str, bbox) -> str:
        from src.vista.client import occhio_decide_acceso
        cosa = f'{atteso[0]} "{atteso[1]}"' if atteso else "the expected result"
        stato = ("the eyes check is off" if not occhio_decide_acceso()
                 else "the eyes check is not calibrated yet")
        return (f"after step {n} the screen changed in {bbox} but {cosa} was not confirmed"
                f"{dettaglio}; {stato}, so the sequence stops")

    async def esegui(self) -> Dict[str, Any]:
        te = _te()
        self.cursore = _posizione_cursore()
        if self.cursore is None:
            return self._fine(1, "the mouse position cannot be read, so the sequence cannot tell "
                                 "whether the owner is using the PC")
        for n, passo in enumerate(self.passi, 1):
            if self._resto() < MARGINE_AZIONE_S:
                return self._fine(n, f"time limit of {int(TETTO_S)} s reached before step {n}")
            if self.vista is None and not await self._leggi():
                return self._fine(n, f"the screen could not be read before step {n} (Snapshot failed)")
            elemento, ambigua, prova_ris, motivo = await self._risolvi(n, passo)
            if motivo:
                return self._fine(n, motivo)
            motivo = irreversibile(passo, elemento, self.vista or {})
            if motivo:
                singola = chiamata_singola(passo, elemento)
                return self._fine(
                    n, f"step {n} is irreversible ({motivo}), so the sequence stops before it",
                    prossimo=f"Do step {n} alone with {singola}, only if the user asked for it.")
            qn = self.nomi[AZIONI[passo["azione"]]]
            args, errore_loc = te._normalize_windows_point_args(qn, argomenti_azione(passo, elemento))
            if errore_loc:
                return self._fine(n, f"step {n}: {errore_loc}")
            motivo = guardia(qn, self.app, self.sessione)
            if motivo:
                return self._fine(n, f"step {n} refused: {motivo}")
            if _posizione_cursore() != self.cursore:
                return self._fine(n, "the mouse moved since the last step: the owner may be using "
                                     "the PC, so the sequence stops")
            if self._resto() < MARGINE_AZIONE_S:
                return self._fine(n, f"time limit of {int(TETTO_S)} s reached before step {n}")
            prima, schermo = await asyncio.to_thread(_cattura)
            t_azione = _adesso()
            r = await self.mm.call_tool(qn, args)
            te._aggiorna_mappa_pc(qn, self.sessione, r)
            self.cursore = _posizione_cursore()
            self.azioni += 1
            if r.get("exit_code") or r.get("error"):
                errore = str(r.get("error") or r.get("stderr") or r.get("stdout") or "")[:160]
                self._esito(n, passo, elemento, "failed", errore)
                return self._fine(n, f"step {n} failed: {errore}")
            motivo, prova = await self._postcondizione(n, passo, elemento, ambigua, prima, schermo, t_azione)
            prove = "; ".join(p for p in (prova_ris, prova) if p)
            if motivo:
                self._esito(n, passo, elemento, "not confirmed", prove)
                return self._fine(n, motivo)
            self._esito(n, passo, elemento, "ok", prove)
        return self._fine()


async def esegui(a: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
    if not pc_sequenza_attiva():
        return _errore("pc_sequenza is turned off on this PC: use single mcp__windows__* calls.")
    app, passi, errore = leggi_passi(a)
    if errore:
        return _errore(f"pc_sequenza: {errore}")
    mm = _mcp()
    nomi: Dict[str, str] = {}
    for t in (mm.get_all_tools() if mm else []):
        qn = t.get("qualified_name") or ""
        nudo = t.get("name") or qn.rsplit("__", 1)[-1]
        if (t.get("server_id") == "windows" or qn.startswith("mcp__windows__")) and nudo in STRUMENTI_MCP:
            nomi.setdefault(nudo, qn)
    usati = {"Snapshot"} | {AZIONI[p["azione"]] for p in passi}
    if any(p["atteso"] and p["atteso"][0] in _ATTESO_WAITFOR for p in passi):
        usati.add("WaitFor")
    mancano = sorted(n for n in usati if n not in nomi)
    if mancano:
        return _errore("pc_sequenza: the Windows-MCP server is not connected "
                       f"(missing {', '.join(mancano)}). Say the PC control server is offline.")
    spenti = set((ctx or {}).get("disabled_tools") or ())
    bloccati = sorted(nomi[n] for n in usati if nomi[n] in spenti)
    if bloccati:
        return _errore(f"pc_sequenza: {', '.join(bloccati)} is disabled in this chat.")
    sessione = str((ctx or {}).get("session_id") or "")
    return await _Sequenza(mm, nomi, app, passi, sessione).esegui()


class PcSequenzaTool(_Base):
    """pc_sequenza: gira nel ciclo di eventi (le chiamate MCP sono async);
    screenshot e System One vanno in thread."""

    async def execute(self, content: str, ctx: dict) -> dict:
        try:
            return await esegui(_args(content), ctx or {})
        except Exception as e:
            logger.exception("[pc-sequenza] fallito")
            return _errore(f"pc_sequenza: {type(e).__name__}: {str(e)[:160]}")


# Registro: vuoto a leva spenta (letta all'avvio), cosi' TOOL_HANDLERS,
# TOOL_TAGS e gli schemi restano quelli di prima.
PC_SEQUENZA_TOOL_HANDLERS = {NOME: PcSequenzaTool().execute} if pc_sequenza_attiva() else {}
PC_SEQUENZA_TOOL_NAMES = frozenset(PC_SEQUENZA_TOOL_HANDLERS)


def nomi_nel_paniere(*, vista: bool, computer: bool) -> set:
    """pc_sequenza entra nel paniere solo con Vista + Computer e leva accesa."""
    if not (vista and computer and pc_sequenza_attiva()):
        return set()
    return set(PC_SEQUENZA_TOOL_NAMES)


def nomi_da_spegnere(*, vista: bool, computer: bool) -> set:
    """Registrato ma fuori dal modo Computer: spento (vuoto a leva spenta)."""
    return set(PC_SEQUENZA_TOOL_NAMES) - nomi_nel_paniere(vista=vista, computer=computer)
