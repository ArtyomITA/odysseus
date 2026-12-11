"""pc_comando: cinque comandi chiusi sul desktop (D6, "controllo del PC a ricette").

Piano: D:\\assistenteeee\\ricerche\\upstream\\PIANO-FUNZIONI-OSINT.md (riga 331, S9
di FABLE-VERIFICA.md) e scratch\\ODY\\D6-PC-DISEGNO.md. Il modello sceglie SOLO il
comando (una parola di un elenco chiuso, piu' l'indirizzo per `url`): i passi li
scrive questa tabella, non lui, e l'esito dice cosa e' stato fatto e cosa NO e'
stato provato. Un giro del 2B invece di tre o quattro chiamate mcp__windows__*.

  desktop         win+d. Controllo: in primo piano c'e' la shell (explorer).
  chrome          App launch "Google Chrome". Controllo: Chrome in primo piano.
  url             chrome.exe con l'indirizzo come UNICO argomento (App
                  launch_executable, argv separato): nessun tasto battuto, quindi
                  niente testo che finisce nel campo sbagliato e niente Invio.
                  Solo http/https, al massimo 2048 caratteri, niente `utente:pw@`,
                  e l'indirizzo deve comparire LETTERALMENTE nell'ultimo messaggio
                  dell'utente (un testo letto altrove non puo' mandare il browser
                  su un sito). Controllo: Chrome in primo piano; la pagina caricata
                  NON e' provata e l'esito lo dice.
  indietro        alt+left nella finestra in primo piano (mai terminali/editor/shell).
  nuova_finestra  ctrl+n nella finestra in primo piano (stesse regole).
  (guardare lo schermo resta vista_schermo: senza scheda, e' sola lettura)

Sicurezza: NON registrato in TOOL_CAPABILITIES (fail-high come pc_sequenza e i
mcp__windows__*): una scheda a ogni chiamata, mai concedibile dalla chat. Quella
scheda e' la scelta del proprietario (vedi D6-PC-DISEGNO.md, opzioni).
Leva ODYSSEUS_RIFLESSI_PC_COMANDI (vuota o 0 = spenta): il tool non esiste (ne'
handler, ne' schema, ne' TOOL_TAGS). Si legge all'avvio. In piu' il flag v7
`pc_comandi` decide quando il modello lo vede (src/harness_v7.py).

Il testo che legge il modello e' in inglese.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

from src.agent_tools.shadowbroker_tools import _Base, _args, _consegna, _errore
from src.vista.schemi import LEVA_PC_COMANDI, pc_comandi_attiva  # noqa: F401

logger = logging.getLogger(__name__)

NOME = "pc_comando"
COMANDI = ("desktop", "chrome", "url", "indietro", "nuova_finestra")
APP_CHROME = "Google Chrome"
MAX_URL = 2048
# Attesa massima del controllo L1 (finestra in primo piano) per comando.
ATTESA_S = {"desktop": 3.0, "chrome": 6.0, "url": 6.0, "indietro": 1.5, "nuova_finestra": 1.5}
SONDA_S = 0.25

# Il passo (inglese, per il modello e per la scheda) di ogni comando: e' la tabella
# del codice, mai testo del modello.
PASSO = {
    "desktop": "press win+d: every window is minimised and the desktop is shown",
    "chrome": f"launch the app '{APP_CHROME}' from the Start menu",
    "url": "launch chrome.exe with the address as its only argument (no keys are typed)",
    "indietro": "press alt+left in the window in front",
    "nuova_finestra": "press ctrl+n in the window in front",
}
_STRUMENTO = {"desktop": "Shortcut", "chrome": "App", "url": "App",
              "indietro": "Shortcut", "nuova_finestra": "Shortcut"}
_TASTI = {"desktop": "win+d", "indietro": "alt+left", "nuova_finestra": "ctrl+n"}

_BROWSER = frozenset({"chrome", "msedge", "firefox", "brave", "opera"})
_RE_URL = re.compile(r"https?://[^\s\"'<>\\^`{}|]+", re.I)

# Punti di aggancio per i test (niente desktop vero).
_adesso = time.monotonic
_dormi = asyncio.sleep


def _te():
    from src import tool_execution
    return tool_execution


def _ps():
    from src.agent_tools import pc_sequenza
    return pc_sequenza


def _mcp():
    from src.tool_utils import get_mcp_manager
    return get_mcp_manager()


def _primo_piano() -> Tuple[str, str]:
    """(processo senza estensione in minuscolo, titolo) della finestra col fuoco."""
    return _te()._finestra_in_primo_piano()


def _richiesta_utente(sessione: str) -> str:
    return _ps()._richiesta_utente(sessione)


def _percorso_chrome() -> Optional[str]:
    """chrome.exe nei tre posti di installazione noti (nessuna scansione di dischi)."""
    for var in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData"):
        base = os.environ.get(var)
        if base:
            p = os.path.join(base, "Google", "Chrome", "Application", "chrome.exe")
            if os.path.isfile(p):
                return p
    return None


# ── i controlli prima di toccare il PC ───────────────────────────────────

def leggi_argomenti(a: Dict[str, Any]) -> Tuple[str, str, Optional[str]]:
    """(comando, valore, errore in inglese per il modello)."""
    comando = str(a.get("comando") or "").strip().lower().replace(" ", "_").replace("-", "_")
    if comando not in COMANDI:
        return "", "", f"`comando` must be one of: {', '.join(COMANDI)}."
    valore = str(a.get("valore") or "").strip()
    if comando != "url" and valore:
        return comando, "", f"`valore` is only for `url`: `{comando}` takes no value."
    if comando == "url" and not valore:
        return comando, "", "`url` needs `valore`: the full http(s) address the user wrote."
    return comando, valore, None


def controlla_url(valore: str, ultimo_messaggio: str) -> Optional[str]:
    """None se l'indirizzo puo' partire, altrimenti il motivo (inglese)."""
    if len(valore) > MAX_URL:
        return f"the address is longer than {MAX_URL} characters."
    if not _RE_URL.fullmatch(valore):
        return "only a plain http or https address without spaces is accepted."
    try:
        p = urlsplit(valore)
        ok = bool(p.hostname) and p.username is None and p.password is None
    except ValueError:
        ok = False
    if not ok:
        return "the address has no host, or it carries a user name or password."
    if not ultimo_messaggio:
        return "the last message of the user cannot be read, so the address cannot be checked against it."
    if valore not in ultimo_messaggio:
        return ("the address is not written, as it is, in the last message of the user: ask the user "
                "for it instead of using one read elsewhere.")
    return None


def controlla_finestra(comando: str, processo: str, titolo: str) -> Optional[str]:
    """Prima del tasto: il motivo per fermarsi, o None. chrome e url non hanno condizioni."""
    if comando in ("chrome", "url"):
        return None
    if not processo and not titolo:
        return "the window in front cannot be read, so no key is sent."
    desktop_gia = processo == "explorer" and (titolo or "").strip().lower() == "program manager"
    if comando == "desktop":
        if desktop_gia:
            return "the desktop is already shown: win+d again would bring the windows back."
        return None
    shell = processo == "explorer" and (titolo or "").strip().lower() in ("", "program manager")
    if shell:
        return "no app is in front (the desktop or the taskbar has the focus): there is nothing to act on."
    if processo in _te()._FINESTRE_VIETATE and processo not in _BROWSER:
        return (f"the window in front belongs to '{processo}', a terminal, editor or tool of the user: "
                "keys are never sent there.")
    return None


# ── la chiamata ──────────────────────────────────────────────────────────

class _Comando:
    def __init__(self, mm, nomi: Dict[str, str], comando: str, valore: str, sessione: str) -> None:
        self.mm = mm
        self.nomi = nomi
        self.comando = comando
        self.valore = valore
        self.sessione = sessione
        self.inizio = _adesso()
        self.passi: List[Dict[str, Any]] = []

    def _fine(self, motivo: str = "", prossimo: str = "") -> Dict[str, Any]:
        riuscito = bool(self.passi) and self.passi[-1]["outcome"] == "ok" and not motivo
        d: Dict[str, Any] = {"result": "completed" if riuscito else "stopped",
                             "command": self.comando, "steps": self.passi}
        if self.valore:
            d["address"] = self.valore
        if not riuscito:
            d["reason"] = motivo or "the effect is not proven"
            d["next"] = prossimo or ("Look with vista_schermo and tell the user what you see, "
                                     "without saying the command worked.")
        d["seconds"] = round(_adesso() - self.inizio, 1)
        d["nota"] = "Riferisci all'utente in italiano."
        logger.info("[pc-comando] comando=%s esito=%s motivo=%s secondi=%s", self.comando,
                    d["result"], (motivo or "")[:160], d["seconds"])
        # Niente `untrusted_content`: vedi pc_sequenza._fine (il varco si arma da solo).
        return _consegna(d)

    def _passo(self, esito: str, prova: str = "") -> None:
        voce: Dict[str, Any] = {"step": 1, "what": PASSO[self.comando], "outcome": esito}
        if prova:
            voce["proof"] = prova
        self.passi.append(voce)

    async def _aspetta(self, pred, timeout: float) -> Tuple[bool, Tuple[str, str]]:
        fine = _adesso() + timeout
        while True:
            p = _primo_piano()
            if pred(p):
                return True, p
            if _adesso() >= fine:
                return False, p
            await _dormi(SONDA_S)

    def _args_azione(self, percorso: Optional[str]) -> Dict[str, Any]:
        if self.comando == "chrome":
            return {"mode": "launch", "name": APP_CHROME}
        if self.comando == "url":
            return {"mode": "launch_executable", "executable": percorso, "args": [self.valore]}
        return {"shortcut": _TASTI[self.comando]}

    async def esegui(self) -> Dict[str, Any]:
        te = _te()
        antes = _primo_piano()
        motivo = controlla_finestra(self.comando, *antes)
        if motivo:
            return self._fine(motivo, "Tell the user why; do not try the keys by another route.")
        percorso = None
        if self.comando == "url":
            percorso = _percorso_chrome()
            if not percorso:
                return self._fine("chrome.exe was not found in its usual folders.",
                                  "Offer `chrome` and tell the user the address could not be opened.")
        prima = schermo = None
        if self.comando in ("indietro", "nuova_finestra"):
            try:  # per il controllo L2, solo se il titolo non cambia
                prima, schermo = await asyncio.to_thread(_ps()._cattura)
            except Exception:
                prima = None
        qn = self.nomi[_STRUMENTO[self.comando]]
        t_azione = _adesso()
        r = await self.mm.call_tool(qn, self._args_azione(percorso))
        te._aggiorna_mappa_pc(qn, self.sessione, r)  # ogni azione sul desktop fa scadere la mappa R0
        if r.get("exit_code") or r.get("error"):
            errore = str(r.get("error") or r.get("stderr") or r.get("stdout") or "")[:160]
            self._passo("failed", errore)
            return self._fine(f"the step failed: {errore}")
        attesa = ATTESA_S[self.comando]
        if self.comando == "desktop":
            ok, p = await self._aspetta(lambda p: p[0] == "explorer", attesa)
            prova = "the shell is in front" if ok else f"the window in front is '{p[0]}', not the shell"
        elif self.comando in ("chrome", "url"):
            ok, p = await self._aspetta(lambda p: p[0] == "chrome", attesa)
            prova = ("Chrome is in front" + ("; the page itself was not checked" if self.comando == "url" else "")
                     if ok else f"the window in front is '{p[0]}', not Chrome")
        else:
            ok, p = await self._aspetta(lambda p: p != antes, attesa)
            prova = "the window in front changed" if ok else ""
            if not ok and prima is not None:
                ok, prova = await self._prova_schermo(prima, schermo, t_azione)
            elif not ok:
                prova = "the screen could not be compared"
        if not ok:
            self._passo("not confirmed", prova)
            return self._fine(f"the command was sent but its effect is not proven ({prova or 'no visible change'})")
        self._passo("ok", prova)
        return self._fine()

    async def _prova_schermo(self, prima, schermo, t_azione: float) -> Tuple[bool, str]:
        """L2 come pc_sequenza: due 'dopo' a +300 e +900 ms, cambio stabile fuori dalla barra."""
        ps = _ps()
        try:
            attesa = t_azione + ps.RITARDO_DOPO1_S - _adesso()
            if attesa > 0:
                await _dormi(attesa)
            dopo1, _ = await asyncio.to_thread(ps._cattura)
            await _dormi(ps.RITARDO_DOPO2_S - ps.RITARDO_DOPO1_S)
            dopo2, _ = await asyncio.to_thread(ps._cattura)
            d = ps.diff_pixel(prima, dopo1, dopo2, schermo)
        except Exception:
            return False, "the screen could not be compared"
        if d["cambiato"]:
            return True, f"screen changed in {d['bbox']}"
        return False, "no visible change on the screen"


def _nomi_windows(mm, voluti) -> Dict[str, str]:
    nomi: Dict[str, str] = {}
    for t in (mm.get_all_tools() if mm else []):
        qn = t.get("qualified_name") or ""
        nudo = t.get("name") or qn.rsplit("__", 1)[-1]
        if (t.get("server_id") == "windows" or qn.startswith("mcp__windows__")) and nudo in voluti:
            nomi.setdefault(nudo, qn)
    return nomi


async def esegui(a: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
    if not pc_comandi_attiva():
        return _errore("pc_comando is turned off on this PC: use single mcp__windows__* calls.")
    comando, valore, errore = leggi_argomenti(a)
    if errore:
        return _errore(f"pc_comando: {errore}")
    sessione = str((ctx or {}).get("session_id") or "")
    if comando == "url":
        motivo = controlla_url(valore, _richiesta_utente(sessione))
        if motivo:
            return _errore(f"pc_comando: {motivo}")
    mm = _mcp()
    nudo = _STRUMENTO[comando]
    nomi = _nomi_windows(mm, {nudo})
    if nudo not in nomi:
        return _errore("pc_comando: the Windows-MCP server is not connected "
                       f"(missing {nudo}). Say the PC control server is offline.")
    if nomi[nudo] in set((ctx or {}).get("disabled_tools") or ()):
        return _errore(f"pc_comando: {nomi[nudo]} is disabled in this chat.")
    return await _Comando(mm, nomi, comando, valore, sessione).esegui()


class PcComandoTool(_Base):
    """pc_comando: gira nel ciclo di eventi (le chiamate MCP sono async)."""

    async def execute(self, content: str, ctx: dict) -> dict:
        try:
            return await esegui(_args(content), ctx or {})
        except Exception as e:
            logger.exception("[pc-comando] fallito")
            return _errore(f"pc_comando: {type(e).__name__}: {str(e)[:160]}")


# Registro: vuoto a leva spenta (letta all'avvio), cosi' TOOL_HANDLERS,
# TOOL_TAGS e gli schemi restano quelli di prima.
PC_COMANDO_TOOL_HANDLERS = {NOME: PcComandoTool().execute} if pc_comandi_attiva() else {}
PC_COMANDO_TOOL_NAMES = frozenset(PC_COMANDO_TOOL_HANDLERS)


def nomi_nel_paniere(*, vista: bool, computer: bool) -> set:
    """pc_comando entra nel paniere solo con Vista + Computer e leva accesa."""
    if not (vista and computer and pc_comandi_attiva()):
        return set()
    return set(PC_COMANDO_TOOL_NAMES)


def nomi_da_spegnere(*, vista: bool, computer: bool) -> set:
    """Registrato ma fuori dal modo Computer: spento (vuoto a leva spenta)."""
    return set(PC_COMANDO_TOOL_NAMES) - nomi_nel_paniere(vista=vista, computer=computer)
