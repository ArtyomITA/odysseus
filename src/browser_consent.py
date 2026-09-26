"""Vergilius: banner dei cookie SEMPRE rifiutati + stato "blocked" della pagina.

Decisione del proprietario: nel browser del modello i banner dei cookie si
rifiutano sempre e non si accettano mai.

Pezzi:
- ``browser_consent.js``: testa dell'init script di Playwright MCP. Gira in ogni
  pagina e in ogni iframe prima degli script della pagina; guida DuckDuckGo
  autoconsent in opt-out, aggiunge regole nostre (selettori delle CMP diffuse in
  Italia/UE, pulsanti per testo, iframe, shadow root) e una guardia che annulla
  ogni click automatico su "accetta".
- ``vendor/autoconsent/``: autoconsent 16.42.0 di DuckDuckGo, MPL-2.0, file
  originali senza modifiche (``autoconsent.playwright.js``, ``compact-rules.json``,
  ``LICENSE``).
- ``browser_page_state.js``: funzione costante eseguita con ``browser_evaluate``
  dopo ogni caricamento: attende l'esito del banner (tempo limitato) e riconosce
  login e captcha in modo deterministico. Copia l'esito anche nella console
  (livello debug, con un'etichetta unica per chiamata): Playwright MCP chiude
  ogni ``browser_evaluate`` con un'attesa di rete fino a ~6 s, mentre
  ``browser_console_messages`` risponde subito (vedi ``find_mirrored_state``).

Le righe per il modello sono in inglese e corte (``state_lines``).
Leve: ``ODYSSEUS_BROWSER_CONSENT=0`` spegne tutto (in ``builtin_mcp``),
``ODYSSEUS_BROWSER_AUTOCONSENT=0`` lascia solo le regole nostre.
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
from pathlib import Path
from typing import Any, Mapping, Optional

logger = logging.getLogger(__name__)

_HERE = Path(__file__).resolve().parent
SHIM_PATH = _HERE / "browser_consent.js"
PAGE_STATE_PATH = _HERE / "browser_page_state.js"
AUTOCONSENT_DIR = _HERE / "vendor" / "autoconsent"
AUTOCONSENT_BUNDLE = AUTOCONSENT_DIR / "autoconsent.playwright.js"
AUTOCONSENT_RULES = AUTOCONSENT_DIR / "compact-rules.json"
AUTOCONSENT_VERSION = "16.42.0"

# Attesa massima del gestore dopo un caricamento (il banner puo' arrivare in
# ritardo). Lo shim la estende fino a 1800 ms solo se autoconsent sta gia'
# rifiutando. Dopo una lettura senza navigazione basta uno sguardo.
NAV_BUDGET_MS = 1200
READ_BUDGET_MS = 250
# Tetto rigido, lato Python, dell'intero controllo (attesa del banner + login/
# captcha + testo). Il perche': dopo la funzione, `browser_evaluate` di Playwright
# MCP aspetta 500 ms e poi ogni richiesta di rete partita nel frattempo, fino a
# 5 s, poi altri 500 ms (`waitForCompletion`). Su theguardian e sulla demo di
# hCaptcha erano 7 s su 1,1 e 0,6 s di lavoro vero. La copia nella console si
# legge a intervalli brevi e non paga quell'attesa.
STATE_CAP_MS = 2500
MIRROR_FIRST_POLL_MS = 80
MIRROR_POLL_MS = 150
MIRROR_ALL_AFTER_MS = 900

_RULES_PLACEHOLDER = "/*@@RULES@@*/null"
_BUDGET_PLACEHOLDER = "/*@@BUDGET@@*/0"
_TEXT_PLACEHOLDER = "/*@@TEXT@@*/null"
_TEXT_MAX_PLACEHOLDER = "/*@@TEXT_MAX@@*/0"
_TAG_PLACEHOLDER = "/*@@TAG@@*/''"
_TAG_RE = re.compile(r"^vgps-[0-9a-f]{8,32}:$")

_COOKIE_STATES = frozenset({"rejected", "closed", "left_open", "none", "off", "error"})
_BLOCKED_STATES = frozenset({"login", "captcha", "none"})

# Righe lette dal modello: inglesi, corte, una per campo.
_COOKIE_LINES = {
    "rejected": "cookie_banner: rejected",
    "closed": "cookie_banner: closed (nothing accepted)",
    "left_open": "cookie_banner: left_open (no reject option). Never accept it.",
    "none": "cookie_banner: none",
}
# Banner chiuso con la sua X (regole nostre): nessun "accetta" premuto, ma che il
# sito tratti la chiusura come rifiuto non si puo' verificare.
_CLOSED_WITH_X = "cookie_banner: closed with its X (no accept pressed)"
# Perche' il banner e' rimasto aperto (campo `via` dello shim).
_LEFT_OPEN_REASONS = {
    "autoconsent:in_progress": "reject still in progress, nothing accepted",
    "paywall": "rejecting needs a paid subscription",
    "tcf": "consent window still open",
    "reappeared": "still shown after the reject",
    "not_closed": "reject pressed but it stayed",
}
_BLOCKED_LINES = {
    "login": (
        "blocked: login. This page needs a login: do not type any credentials; "
        "tell the user and ask how to continue."
    ),
    "captcha": (
        "blocked: captcha. A human check blocks this page: do not try to get "
        "around it; tell the user and ask how to continue."
    ),
    "none": "blocked: none",
}


def autoconsent_enabled() -> bool:
    """autoconsent attivo: leva non spenta e file vendorizzati presenti."""
    if os.environ.get("ODYSSEUS_BROWSER_AUTOCONSENT", "1").lower() in ("0", "false", "no"):
        return False
    return AUTOCONSENT_BUNDLE.is_file() and AUTOCONSENT_RULES.is_file()


def build_init_script(autoconsent: Optional[bool] = None) -> str:
    """Init script completo: shim nostro + (se attivo) regole e pacchetto autoconsent.

    Il pacchetto viene accodato SENZA modifiche dentro una funzione: il suo
    ``"use strict"`` iniziale resta cosi' una direttiva vera, e parte solo se lo
    shim ha installato ``window.autoconsentSendMessage``.
    """
    shim = SHIM_PATH.read_text(encoding="utf-8")
    use_ac = autoconsent_enabled() if autoconsent is None else bool(autoconsent)
    rules_js = "null"
    bundle = ""
    if use_ac:
        try:
            rules_text = AUTOCONSENT_RULES.read_text(encoding="utf-8")
            json.loads(rules_text)  # regole illeggibili: meglio senza autoconsent che rotto
            bundle = AUTOCONSENT_BUNDLE.read_text(encoding="utf-8")
            # JSON.parse di una stringa e' piu' veloce di un oggetto letterale enorme,
            # e l'init script gira in ogni frame.
            rules_js = "JSON.parse(" + json.dumps(rules_text) + ")"
        except Exception as exc:  # mai bloccare il browser per il consenso
            logger.warning("autoconsent non disponibile, restano le regole nostre: %s", exc)
            use_ac = False
            bundle = ""
    if _RULES_PLACEHOLDER not in shim:
        raise RuntimeError("browser_consent.js: segnaposto delle regole mancante")
    script = shim.replace(_RULES_PLACEHOLDER, rules_js, 1)
    if use_ac and bundle:
        script += (
            "\n/* DuckDuckGo autoconsent " + AUTOCONSENT_VERSION
            + " (MPL-2.0), https://github.com/duckduckgo/autoconsent - file originale */\n"
            + ";if (typeof window.autoconsentSendMessage === 'function') (function () {\n"
            + bundle
            + "\n})();\n"
        )
    return script


_page_state_source: Optional[str] = None


def new_mirror_tag() -> str:
    """Etichetta unica di una chiamata: solo esadecimale, sicura dentro il JS."""
    return "vgps-" + secrets.token_hex(6) + ":"


def page_state_js(
    budget_ms: int,
    text_fn: Optional[str] = None,
    text_max: int = 0,
    tag: Optional[str] = None,
) -> str:
    """Funzione costante per ``browser_evaluate`` con il budget indicato.

    ``text_fn`` (una funzione JS costante, di solito ``_PAGE_TEXT_JS``) fa tornare
    anche il testo leggibile nella stessa chiamata, letto DOPO il rifiuto.
    ``tag`` (da ``new_mirror_tag``) fa copiare l'esito nella console.
    """
    global _page_state_source
    if _page_state_source is None:
        _page_state_source = PAGE_STATE_PATH.read_text(encoding="utf-8").strip()
    budget = max(0, min(int(budget_ms), 1500))
    source = _page_state_source.replace(_BUDGET_PLACEHOLDER, str(budget), 1)
    if text_fn:
        source = source.replace(_TEXT_PLACEHOLDER, "(" + text_fn + ")", 1)
        source = source.replace(_TEXT_MAX_PLACEHOLDER, str(max(0, int(text_max))), 1)
    if tag:
        if not _TAG_RE.match(tag):
            raise ValueError("etichetta della copia in console non valida")
        source = source.replace(_TAG_PLACEHOLDER, "'" + tag + "'", 1)
    return source


def _unwrap(raw: str) -> Any:
    """Toglie la cornice di Playwright MCP ("### Result" + blocco) e decodifica."""
    text = str(raw or "")
    if "### Result" in text:
        text = text.split("### Result", 1)[1]
        text = text.split("\n### ", 1)[0]
    text = text.strip().strip("`").strip()
    if text.startswith("json"):
        text = text[4:].strip()
    value: Any = text
    for _ in range(2):  # stringa JSON dentro una stringa JSON
        if not isinstance(value, str):
            break
        try:
            value = json.loads(value)
        except (json.JSONDecodeError, TypeError, ValueError):
            break
    return value


def parse_page_state(result: Mapping[str, Any]) -> Optional[dict]:
    """Risultato di ``browser_evaluate`` -> stato normalizzato, o None."""
    if not result or result.get("exit_code"):
        return None
    return _normalize_state(_unwrap(str(result.get("stdout") or "")))


def find_mirrored_state(console_text: Any, tag: str) -> Optional[dict]:
    """Copia dell'esito in ``browser_console_messages`` (livello debug), o None.

    Righe di Playwright MCP: ``[DEBUG] <tag>{...json...} @ <url>:<riga>``. Il JSON
    e' su una riga sola (JSON.stringify non lascia a capo nudi); si decodifica il
    primo valore dopo l'etichetta e si ignora la coda `` @ ...``.
    """
    text = str(console_text or "")
    if not tag or tag not in text:
        return None
    # solo "\n": splitlines() spezzerebbe anche su U+2028 e simili, che
    # JSON.stringify lascia nudi dentro il testo della pagina
    for line in text.split("\n"):
        at = line.find(tag)
        if at < 0 or not line.startswith("[DEBUG] "):
            continue
        try:
            value, _end = json.JSONDecoder().raw_decode(line[at + len(tag):])
        except (json.JSONDecodeError, ValueError):
            continue
        state = _normalize_state(value)
        if state is not None:
            return state
    return None


def _normalize_state(value: Any) -> Optional[dict]:
    if not isinstance(value, dict):
        return None
    cookie = str(value.get("cookie") or "")
    if cookie not in _COOKIE_STATES:
        cookie = "error"
    blocked = str(value.get("blocked") or "none")
    if blocked not in _BLOCKED_STATES:
        blocked = "none"
    try:
        ms = int(value.get("ms") or 0)
    except (TypeError, ValueError):
        ms = 0
    text = value.get("text")
    return {
        "text": text if isinstance(text, str) else None,
        "cookie": cookie,
        "via": str(value.get("via") or "")[:80],
        "label": str(value.get("label") or "")[:120],
        "blocked": blocked,
        "why": str(value.get("why") or "")[:20],
        "url": str(value.get("url") or "")[:300],
        "ms": ms,
    }


def is_notable(state: Optional[Mapping[str, Any]]) -> bool:
    """Qualcosa da dire al modello anche dopo un click o una lettura."""
    if not state:
        return False
    return state.get("cookie") in ("rejected", "closed", "left_open") or state.get("blocked") in ("login", "captcha")


def state_lines(state: Optional[Mapping[str, Any]]) -> str:
    """Righe per il modello: ``cookie_banner: ...`` e ``blocked: ...``."""
    if not state or state.get("timeout"):
        # controllo oltre il tetto: non si sa nulla, meglio non dire nulla
        return ""
    lines = []
    cookie = state.get("cookie")
    via = str(state.get("via") or "")
    if cookie == "left_open" and via in _LEFT_OPEN_REASONS:
        lines.append(f"cookie_banner: left_open ({_LEFT_OPEN_REASONS[via]}). Never accept it.")
    elif cookie == "closed" and via.startswith("rules:close"):
        lines.append(_CLOSED_WITH_X)
    elif cookie in _COOKIE_LINES:
        lines.append(_COOKIE_LINES[cookie])
    lines.append(_BLOCKED_LINES.get(str(state.get("blocked") or "none"), _BLOCKED_LINES["none"]))
    return "\n".join(lines)


def log_state(state: Optional[Mapping[str, Any]], where: str) -> None:
    """Una riga di log per ogni esito: quale pulsante, in quanto tempo."""
    if not state:
        return
    logger.info(
        "[browser-consent] %s cookie=%s via=%s label=%r blocked=%s(%s) ms=%s wall_ms=%s url=%s",
        where, state.get("cookie"), state.get("via"), state.get("label"),
        state.get("blocked"), state.get("why"), state.get("ms"), state.get("wall_ms"),
        state.get("url"),
    )
