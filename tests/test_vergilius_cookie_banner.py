"""Vergilius, riflessi fase 1 punto 5: banner dei cookie SEMPRE rifiutati, mai
accettati, e stato "blocked" (login/captcha) restituito al modello.

Due gruppi di prove:
- senza browser: righe per il modello, lettura del risultato di Playwright,
  composizione dell'init script (autoconsent MPL-2.0 + shim nostro), file del
  consenso (SOCS di rifiuto al posto di "accept all"), adattatori con un
  Playwright finto (una sola chiamata browser_evaluate per pagina);
- con il browser vero: Playwright MCP (versione fissata in builtin_mcp) dalla cache di npx + Chrome/Edge
  gia' presenti, headless, UN solo browser per tutto il modulo e chiuso alla
  fine. Pagine HTML fittizie servite in locale: OneTrust, Didomi, Cookiebot,
  iubenda, banner sconosciuto, "solo accetta" (con e senza X), iframe di altra
  origine, shadow DOM annidata, "paga o accetta", banner in ritardo, login,
  captcha. Se manca qualcosa le prove si saltano: qui non si installa nulla.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from src import browser_consent as bc
from src.agent_tools import browser_tools as bt


# --------------------------------------------------------------------------
# senza browser
# --------------------------------------------------------------------------

def _mcp_result(value) -> dict:
    """Come Playwright MCP incornicia il risultato di browser_evaluate."""
    text = (
        "### Result\n"
        + json.dumps(json.dumps(value))
        + "\n### Ran Playwright code\n```js\nawait page.evaluate('() => 1');\n```"
    )
    return {"stdout": text, "stderr": "", "exit_code": 0}


def test_state_lines_are_short_english_and_tell_to_ask_the_user():
    lines = bc.state_lines({"cookie": "rejected", "blocked": "none"})
    assert lines == "cookie_banner: rejected\nblocked: none"
    login = bc.state_lines({"cookie": "none", "blocked": "login"})
    assert "blocked: login" in login and "ask" in login and "credentials" in login
    captcha = bc.state_lines({"cookie": "none", "blocked": "captcha"})
    assert "blocked: captcha" in captcha and "ask" in captcha
    left = bc.state_lines({"cookie": "left_open", "via": "", "blocked": "none"})
    assert left.startswith("cookie_banner: left_open (no reject option)") and "Never accept" in left
    paywall = bc.state_lines({"cookie": "left_open", "via": "paywall", "blocked": "none"})
    assert "paid subscription" in paywall
    # consenso spento: resta solo la riga blocked
    assert bc.state_lines({"cookie": "off", "blocked": "none"}) == "blocked: none"
    # banner nascosto da autoconsent senza click: nulla accettato
    hidden = bc.state_lines({"cookie": "closed", "via": "autoconsent:Sourcepoint:hidden", "blocked": "none"})
    assert hidden.startswith("cookie_banner: closed (nothing accepted)")
    # chiuso con la X: si dice cosa si e' fatto, non che il sito non abbia registrato un consenso
    closed_x = bc.state_lines({"cookie": "closed", "via": "rules:close:unconfirmed", "blocked": "none"})
    assert closed_x.startswith("cookie_banner: closed with its X (no accept pressed)")
    assert "nothing accepted" not in closed_x
    for text in (lines, login, captcha, left, paywall, hidden, closed_x):
        assert "—" not in text
        assert all(len(line) < 140 for line in text.splitlines())


def test_parse_page_state_reads_playwright_frame_and_normalises():
    state = bc.parse_page_state(_mcp_result({
        "cookie": "rejected", "via": "autoconsent:Onetrust", "label": "Rifiuta tutti",
        "blocked": "weird", "why": "", "url": "https://x.test/", "ms": 12, "text": "abc",
    }))
    assert state["cookie"] == "rejected" and state["blocked"] == "none"
    assert state["label"] == "Rifiuta tutti" and state["ms"] == 12 and state["text"] == "abc"
    assert bc.parse_page_state({"stdout": "", "exit_code": 1}) is None
    assert bc.parse_page_state({"stdout": "### Result\nnot json", "exit_code": 0}) is None
    odd = bc.parse_page_state(_mcp_result({"cookie": "accepted", "blocked": "captcha"}))
    assert odd["cookie"] == "error" and odd["blocked"] == "captcha"


def test_page_state_js_is_a_constant_function_with_budget_and_text():
    js = bc.page_state_js(1200, "() => 'x'", 4000)
    assert js.startswith("async () =>")
    assert "const BUDGET = 1200;" in js
    assert "(() => 'x')" in js and "const TEXT_MAX = 4000;" in js
    # il budget non supera mai 1,5 s
    assert "const BUDGET = 1500;" in bc.page_state_js(99999)


def test_init_script_embeds_autoconsent_unmodified_and_never_accepts():
    script = bc.build_init_script(autoconsent=True)
    bundle = bc.AUTOCONSENT_BUNDLE.read_text(encoding="utf-8")
    assert bundle in script, "il pacchetto autoconsent va accodato senza modifiche"
    assert "(function () {\n\"use strict\";" in script  # direttiva conservata
    assert "/*@@RULES@@*/" not in script and "JSON.parse(" in script
    assert "autoAction: 'optOut'" in script and "heuristicMode: 'reject'" in script
    # il vecchio init script cliccava "Accetta tutto" come ripiego: mai piu'
    assert "__vergiliusConsentDone" not in script
    assert "find(REJECT) || find(ACCEPT)" not in script
    # esempi di etichette di rifiuto (anche per la prova di builtin_mcp)
    assert "rifiuta tutto" in script.lower() and "reject all" in script.lower()

    lean = bc.build_init_script(autoconsent=False)
    assert "const RULES = null;" in lean and bundle not in lean


def test_vendored_autoconsent_has_license_and_is_referenced():
    assert (bc.AUTOCONSENT_DIR / "LICENSE").read_text(encoding="utf-8").startswith("Mozilla Public License Version 2.0")
    rules = json.loads(bc.AUTOCONSENT_RULES.read_text(encoding="utf-8"))
    assert {"v", "s", "r", "index"} <= set(rules)
    ack = (bc._HERE.parent / "ACKNOWLEDGMENTS.md").read_text(encoding="utf-8")
    assert "autoconsent" in ack and "MPL-2.0" in ack


def test_consent_files_use_reject_socs_and_refresh_old_accept_value(monkeypatch, tmp_path):
    from src import builtin_mcp

    local = tmp_path / "local"
    local.mkdir()
    old = {"cookies": [{"name": "SOCS", "value": "CAI", "domain": ".youtube.com", "path": "/"}], "origins": []}
    (local / "browser-consent-state.json").write_text(json.dumps(old), encoding="utf-8")
    (local / "browser-consent-init.js").write_text("old accept-all script", encoding="utf-8")

    state_path, script_path = builtin_mcp._browser_consent_files(str(tmp_path))
    state = json.loads(open(state_path, encoding="utf-8").read())
    values = {c["value"] for c in state["cookies"]}
    assert values == {builtin_mcp._SOCS_REJECT_ALL} and "CAI" not in values
    assert {c["domain"] for c in state["cookies"]} == {".youtube.com", ".google.com", ".google.it"}
    script = open(script_path, encoding="utf-8").read()
    assert script == bc.build_init_script()


class _FakeBrowser:
    """Playwright finto: snapshot con URL, evaluate con uno stato scelto dalla prova.

    Con `browser_console_messages` fra i nomi, l'evaluate "scrive" subito la copia
    dell'esito in console (se `mirror`) e poi risponde dopo `eval_delay` secondi,
    come l'attesa di rete di Playwright MCP.
    """

    def __init__(self, state=None, url="https://site.test/"):
        self.calls = []
        self.state = state or {"cookie": "none", "blocked": "none"}
        self.url = url
        self.names = {
            "browser_navigate", "browser_snapshot", "browser_click", "browser_type",
            "browser_navigate_back", "browser_close", "browser_evaluate", "browser_find",
        }
        self.eval_delay = 0.0
        self.mirror = True
        self.reloaded = False  # la pagina si e' ricaricata dopo la copia in console
        self.console = ["[LOG] pagina pronta @ https://site.test/:1"]
        self.before_navigation = []
        self.nav_aborts = 0  # navigazioni interrotte dalla pagina che si ricarica da sola
        self.mirror_delay = 0.0  # secondi prima che la copia compaia in console
        self.tree_extra = ""  # righe in piu' nell'albero (es. pulsanti di un banner)

    def get_all_tools(self):
        return [
            {"server_id": "builtin_browser", "name": n, "qualified_name": f"mcp__builtin_browser__{n}", "is_disabled": False}
            for n in sorted(self.names)
        ]

    async def call_tool(self, qualified, args):
        name = qualified.rsplit("__", 1)[-1]
        self.calls.append((name, args))
        if name == "browser_snapshot":
            return {
                "stdout": f"### Page\n- Page URL: {self.url}\n### Snapshot\n- button \"Cerca\" [ref=e12]\n- link \"Home\" [ref=e13]" + self.tree_extra,
                "exit_code": 0,
            }
        if name == "browser_evaluate":
            value = dict(self.state)
            value.setdefault("text", "Titolo della pagina\n\n" + "Testo dell'articolo. " * 10)
            value.setdefault("url", self.url)
            tag = re.search(r"const TAG = '(vgps-[0-9a-f]+:)'", args["function"])
            if tag and self.mirror:
                line = f"[DEBUG] {tag.group(1)}{json.dumps(value)} @ :0"
                target = self.before_navigation if self.reloaded else self.console
                if self.mirror_delay:
                    asyncio.get_running_loop().call_later(self.mirror_delay, target.append, line)
                else:
                    target.append(line)
            if self.eval_delay:
                await asyncio.sleep(self.eval_delay)
            return _mcp_result(value)
        if name == "browser_console_messages":
            lines = (self.before_navigation if args.get("all") else []) + self.console
            return {
                "stdout": f"### Result\nTotal messages: {len(lines)} (Errors: 0, Warnings: 0)\n\n"
                + "\n".join(lines),
                "exit_code": 0,
            }
        if name == "browser_navigate" and self.nav_aborts:
            self.nav_aborts -= 1
            return {"stdout": "", "stderr": f"### Error\nError: browserBackend.callTool: net::ERR_ABORTED at {args['url']}", "exit_code": 1}
        if name == "browser_click" and "next_url" in self.state:
            self.url = self.state["next_url"]
        return {"stdout": f"{name} ok", "exit_code": 0}


@pytest.fixture
def fake_browser(monkeypatch):
    bt._refs_by_session.clear()
    bt._page_url_by_session.clear()
    bt._active_session_key = None
    fake = _FakeBrowser()
    monkeypatch.setattr(bt, "get_mcp_manager", lambda: fake)
    yield fake
    bt._refs_by_session.clear()
    bt._page_url_by_session.clear()
    bt._active_session_key = None


CTX = {"session_id": "s1", "owner": "o"}


def _run(coro):
    return asyncio.run(coro)


def test_open_puts_state_first_with_a_single_evaluate(fake_browser):
    fake_browser.state = {"cookie": "rejected", "via": "autoconsent:Onetrust", "label": "Rifiuta tutti", "blocked": "none"}
    out = _run(bt.BROWSER_TOOL_HANDLERS["browser_open"](json.dumps({"url": "https://site.test/"}), CTX))
    assert out["stdout"].startswith("cookie_banner: rejected\nblocked: none\n\n" + bt.LEGGI_COSI)
    assert "Testo dell'articolo" in out["stdout"] and "[ref=e12]" in out["stdout"]
    names = [n for n, _ in fake_browser.calls]
    # stato e testo nella STESSA chiamata; l'albero dopo il rifiuto
    assert names.count("browser_evaluate") == 1
    assert names.index("browser_evaluate") < names.index("browser_snapshot")
    function = [a for n, a in fake_browser.calls if n == "browser_evaluate"][0]["function"]
    assert "__vgConsent" in function and "const TEXT_MAX = 4000;" in function


def test_open_reports_login_and_captcha(fake_browser):
    fake_browser.state = {"cookie": "none", "blocked": "login", "why": "password"}
    out = _run(bt.BROWSER_TOOL_HANDLERS["browser_open"](json.dumps({"url": "https://site.test/login"}), CTX))
    assert out["stdout"].startswith("cookie_banner: none\nblocked: login.")
    fake_browser.state = {"cookie": "none", "blocked": "captcha", "why": "frame"}
    out = _run(bt.BROWSER_TOOL_HANDLERS["browser_open"](json.dumps({"url": "https://site.test/c"}), CTX))
    assert "blocked: captcha." in out["stdout"].splitlines()[1]


def test_click_checks_state_only_when_the_page_changes(fake_browser):
    _run(bt.BROWSER_TOOL_HANDLERS["browser_open"](json.dumps({"url": "https://site.test/"}), CTX))
    fake_browser.calls.clear()
    # stessa pagina: nessun browser_evaluate, nessuna riga di stato
    out = _run(bt.BROWSER_TOOL_HANDLERS["browser_click"](json.dumps({"ref": "e12"}), CTX))
    assert [n for n, _ in fake_browser.calls] == ["browser_click", "browser_snapshot"]
    assert not out["stdout"].startswith("cookie_banner")
    # pagina nuova con banner rifiutato: controllo e albero rifatto
    fake_browser.calls.clear()
    fake_browser.state = {"cookie": "rejected", "blocked": "none", "next_url": "https://site.test/altro"}
    out = _run(bt.BROWSER_TOOL_HANDLERS["browser_click"](json.dumps({"ref": "e12"}), CTX))
    names = [n for n, _ in fake_browser.calls]
    assert names == ["browser_click", "browser_snapshot", "browser_evaluate", "browser_snapshot"]
    assert out["stdout"].startswith("cookie_banner: rejected")


def test_back_always_reports_state(fake_browser):
    _run(bt.BROWSER_TOOL_HANDLERS["browser_open"](json.dumps({"url": "https://site.test/"}), CTX))
    fake_browser.state = {"cookie": "none", "blocked": "none"}
    out = _run(bt.BROWSER_TOOL_HANDLERS["browser_back"]("{}", CTX))
    assert out["stdout"].startswith("cookie_banner: none\nblocked: none")


def test_read_mentions_state_only_when_notable(fake_browser):
    _run(bt.BROWSER_TOOL_HANDLERS["browser_open"](json.dumps({"url": "https://site.test/"}), CTX))
    fake_browser.state = {"cookie": "none", "blocked": "none"}
    out = _run(bt.BROWSER_TOOL_HANDLERS["browser_read"]("{}", CTX))
    assert out["stdout"].startswith(bt.LEGGI_COSI)
    assert set(out) == {"stdout", "stderr", "exit_code"}
    fake_browser.state = {"cookie": "left_open", "via": "", "blocked": "none"}
    out = _run(bt.BROWSER_TOOL_HANDLERS["browser_read"]("{}", CTX))
    assert out["stdout"].startswith("cookie_banner: left_open")
    evaluate = [a for n, a in fake_browser.calls if n == "browser_evaluate"][-1]["function"]
    assert "const BUDGET = 250;" in evaluate


def test_without_evaluate_the_adapters_behave_as_before(fake_browser):
    fake_browser.names.discard("browser_evaluate")
    out = _run(bt.BROWSER_TOOL_HANDLERS["browser_open"](json.dumps({"url": "https://site.test/"}), CTX))
    assert "cookie_banner" not in out["stdout"] and "blocked:" not in out["stdout"]
    assert "browser_evaluate" not in [n for n, _ in fake_browser.calls]


def test_snapshot_consent_ui_detector():
    assert bt._snapshot_has_consent_ui('- button "Accetta tutti" [ref=e4]')
    assert bt._snapshot_has_consent_ui('- button "Rifiuta" [ref=e9]')
    assert not bt._snapshot_has_consent_ui('- link "Gestisci consenso" [ref=e3]\n- button "Cerca" [ref=e2]')


def test_page_state_js_mirror_tag_is_checked():
    tag = bc.new_mirror_tag()
    js = bc.page_state_js(1200, tag=tag)
    assert f"const TAG = '{tag}';" in js
    # senza etichetta la copia in console resta spenta
    assert "const TAG = /*@@TAG@@*/'';" in bc.page_state_js(1200)
    with pytest.raises(ValueError):
        bc.page_state_js(1200, tag="x'); alert(1); ('")


def test_find_mirrored_state_reads_only_our_debug_line():
    tag = "vgps-0123456789ab:"
    value = {"cookie": "rejected", "via": "autoconsent:Onetrust", "label": "Rifiuta tutti",
             "blocked": "none", "url": "https://x.test/", "ms": 40,
             "text": "Titolo\n\nriga con   separatore @ e una chiocciola"}
    console = (
        "### Result\nTotal messages: 4 (Errors: 0, Warnings: 0)\n\n"
        "[LOG] vgps-0123456789ab:{\"cookie\": \"none\"} @ https://x.test/:1\n"
        "[DEBUG] vgps-ffffffffffff:{\"cookie\": \"none\"} @ :0\n"
        f"[DEBUG] {tag}{json.dumps(value, ensure_ascii=False)} @ :0\n"
        "[ERROR] altro @ https://x.test/app.js:9"
    )
    state = bc.find_mirrored_state(console, tag)
    assert state["cookie"] == "rejected" and state["label"] == "Rifiuta tutti"
    assert state["text"] == value["text"]
    assert bc.find_mirrored_state(console, "vgps-aaaaaaaaaaaa:") is None
    assert bc.find_mirrored_state("", tag) is None


def test_open_takes_the_console_copy_without_waiting_for_playwright(fake_browser):
    fake_browser.names.add("browser_console_messages")
    fake_browser.state = {"cookie": "rejected", "via": "autoconsent:Onetrust", "label": "Rifiuta tutti", "blocked": "none"}
    fake_browser.eval_delay = 3.0  # attesa di rete di Playwright MCP dopo l'evaluate

    async def scenario():
        t0 = time.perf_counter()
        out = await bt.BROWSER_TOOL_HANDLERS["browser_open"](json.dumps({"url": "https://site.test/"}), CTX)
        return out, time.perf_counter() - t0

    out, took = _run(scenario())
    assert took < 1.5, took
    assert out["stdout"].startswith("cookie_banner: rejected\nblocked: none\n\n" + bt.LEGGI_COSI)
    assert "Testo dell'articolo" in out["stdout"]
    names = [n for n, _ in fake_browser.calls]
    assert names.count("browser_evaluate") == 1 and "browser_console_messages" in names
    assert names.index("browser_evaluate") < names.index("browser_snapshot")
    # di norma basta la console dall'ultima navigazione (lista corta)
    assert [a for n, a in fake_browser.calls if n == "browser_console_messages"][0] == {"level": "debug"}


def test_console_copy_found_after_a_reload(fake_browser):
    # il rifiuto ha fatto ricaricare la pagina: la copia sta prima della navigazione
    fake_browser.names.add("browser_console_messages")
    fake_browser.reloaded = True
    fake_browser.state = {"cookie": "rejected", "via": "rules:text", "label": "Rifiuta", "blocked": "none"}
    fake_browser.eval_delay = 5.0

    async def scenario():
        t0 = time.perf_counter()
        out = await bt.BROWSER_TOOL_HANDLERS["browser_open"](json.dumps({"url": "https://site.test/"}), CTX)
        return out, time.perf_counter() - t0

    out, took = _run(scenario())
    assert out["stdout"].startswith("cookie_banner: rejected")
    assert took < bt.STATE_CAP_MS / 1000, took
    polls = [a for n, a in fake_browser.calls if n == "browser_console_messages"]
    assert polls[0] == {"level": "debug"} and polls[-1] == {"level": "debug", "all": True}


def test_state_check_has_a_hard_cap(fake_browser, monkeypatch):
    fake_browser.names.add("browser_console_messages")
    fake_browser.mirror = False
    fake_browser.eval_delay = 30.0
    monkeypatch.setattr(bt, "STATE_CAP_MS", 400)

    async def scenario():
        t0 = time.perf_counter()
        out = await bt.BROWSER_TOOL_HANDLERS["browser_open"](json.dumps({"url": "https://site.test/"}), CTX)
        return out, time.perf_counter() - t0

    out, took = _run(scenario())
    assert took < 1.2, took
    # oltre il tetto non si sa nulla: niente righe di stato, niente testo, l'albero resta
    assert "cookie_banner" not in out["stdout"] and "blocked:" not in out["stdout"]
    assert "[ref=e12]" in out["stdout"]
    # e nessun secondo evaluate per il testo (sarebbe di nuovo senza tetto)
    assert [n for n, _ in fake_browser.calls].count("browser_evaluate") == 1


@pytest.mark.parametrize("cap_ms, looks", [(2500, 2), (1100, 1)])
def test_late_second_look_shares_the_page_cap(fake_browser, monkeypatch, cap_ms, looks):
    # primo controllo "none" in ~0,8 s, ma l'albero mostra pulsanti di consenso
    fake_browser.names.add("browser_console_messages")
    fake_browser.mirror_delay = 0.8
    fake_browser.eval_delay = 5.0
    fake_browser.tree_extra = "\n- button \"Accetta tutti\" [ref=e20]"
    monkeypatch.setattr(bt, "STATE_CAP_MS", cap_ms)

    async def scenario():
        t0 = time.perf_counter()
        out = await bt.BROWSER_TOOL_HANDLERS["browser_open"](json.dumps({"url": "https://site.test/"}), CTX)
        return out, time.perf_counter() - t0

    out, took = _run(scenario())
    functions = [a["function"] for n, a in fake_browser.calls if n == "browser_evaluate"]
    assert len(functions) == looks
    # primo e secondo sguardo insieme restano sotto il tetto della pagina
    assert took < cap_ms / 1000 + 0.4, took
    if looks == 2:
        # il secondo sguardo e' breve (budget di lettura) e ha solo il tempo che resta
        budget = int(re.search(r"const BUDGET = (\d+);", functions[1]).group(1))
        assert budget <= bt.READ_BUDGET_MS


def test_open_retries_once_a_navigation_aborted_by_a_reload(fake_browser):
    # Forbes si ricarica da sola dopo il rifiuto in sottofondo: la navigazione
    # seguente fallisce con net::ERR_ABORTED; un solo nuovo tentativo
    fake_browser.nav_aborts = 1
    out = _run(bt.BROWSER_TOOL_HANDLERS["browser_open"](json.dumps({"url": "https://site.test/"}), CTX))
    assert out["stdout"].startswith("cookie_banner: none")
    assert [n for n, _ in fake_browser.calls].count("browser_navigate") == 2
    # due interruzioni di fila: si riferisce l'errore, senza insistere
    fake_browser.calls.clear()
    fake_browser.nav_aborts = 2
    out = _run(bt.BROWSER_TOOL_HANDLERS["browser_open"](json.dumps({"url": "https://site.test/"}), CTX))
    assert out["exit_code"] == 1 and "ERR_ABORTED" in out["stderr"]
    assert [n for n, _ in fake_browser.calls].count("browser_navigate") == 2


def test_without_console_the_evaluate_is_awaited_as_before(fake_browser):
    fake_browser.state = {"cookie": "closed", "via": "rules:close", "blocked": "none"}
    fake_browser.eval_delay = 0.2
    out = _run(bt.BROWSER_TOOL_HANDLERS["browser_open"](json.dumps({"url": "https://site.test/"}), CTX))
    assert out["stdout"].startswith("cookie_banner: closed with its X (no accept pressed)")
    assert "browser_console_messages" not in [n for n, _ in fake_browser.calls]


def test_browser_type_and_open_tell_never_to_type_credentials():
    # la riga "blocked: login" puo' mancare (campo in un canvas, shadow root chiusa):
    # la regola sta anche nelle descrizioni degli strumenti
    by_name = {s["function"]["name"]: s["function"]["description"] for s in bt.BROWSER_TOOL_SCHEMAS}
    for name in ("browser_open", "browser_type"):
        assert "never type passwords" in by_name[name].lower(), name
        assert "—" not in by_name[name]


def test_left_open_reasons_are_clear():
    running = bc.state_lines({"cookie": "left_open", "via": "autoconsent:in_progress", "blocked": "none"})
    assert running.startswith("cookie_banner: left_open (reject still in progress, nothing accepted). Never accept it.")
    assert bc.state_lines({"cookie": "error", "via": "timeout", "blocked": "none", "timeout": True}) == ""


# --------------------------------------------------------------------------
# con il browser vero (headless, uno solo, chiuso alla fine)
# --------------------------------------------------------------------------

_BANNER_CSS = "position:fixed;left:0;right:0;bottom:0;padding:24px;background:#fff;border-top:2px solid #333;z-index:9999;"
_ARTICLE = "<main><h1>Notizie</h1>" + "<p>Testo dell'articolo di prova, abbastanza lungo da sembrare vero.</p>" * 40 + "</main>"
_RECORD = """<script>
window.__clicks = [];
document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-kind]');
  if (!b) return;
  window.__clicks.push(b.getAttribute('data-kind') + ':' + (e.isTrusted ? 'trusted' : 'script'));
  if (b.getAttribute('data-kind') === 'accept') window.__accepted = true;
  const banner = b.closest('[data-banner]');
  if (banner) banner.remove();
}, true);
window.addEventListener('message', (e) => { if (e.data && e.data.fixtureClick) window.__clicks.push('frame:' + e.data.fixtureClick); });
</script>"""


def _page(body: str, title: str = "Prova") -> str:
    return f"<!doctype html><html lang='it'><head><meta charset='utf-8'><title>{title}</title></head><body>{_ARTICLE}{body}{_RECORD}</body></html>"


def _banner(inner: str, attrs: str = "") -> str:
    return f"<div data-banner {attrs} style='{_BANNER_CSS}'><p>Usiamo cookie tecnici e, con il tuo consenso, cookie di profilazione e di terze parti per le finalita' indicate.</p>{inner}</div>"


def _fixtures(frame_origin: str) -> dict:
    pages = {
        "/none.html": _page(""),
        "/onetrust.html": _page(
            "<div id='onetrust-consent-sdk'>"
            + _banner(
                "<button id='onetrust-pc-btn-handler' data-kind='settings'>Impostazioni</button>"
                "<button id='onetrust-accept-btn-handler' data-kind='accept'>Accetta tutti</button>"
                "<button id='onetrust-reject-all-handler' data-kind='reject'>Rifiuta tutti</button>",
                "id='onetrust-banner-sdk'",
            )
            + "</div>"
        ),
        "/didomi.html": _page(
            "<div id='didomi-host'>"
            + _banner(
                "<button id='didomi-notice-agree-button' data-kind='accept'>Accetta e chiudi</button>"
                "<button id='didomi-notice-disagree-button' data-kind='reject'>Rifiuta</button>",
                "id='didomi-notice' class='didomi-popup-notice'",
            )
            + "</div>"
        ),
        "/cookiebot.html": _page(
            _banner(
                "<button id='CybotCookiebotDialogBodyLevelButtonLevelOptinAllowAll' data-kind='accept'>Consenti tutti</button>"
                "<button id='CybotCookiebotDialogBodyButtonDecline' data-kind='reject'>Rifiuta</button>",
                "id='CybotCookiebotDialog'",
            )
        ),
        "/iubenda.html": _page(
            _banner(
                "<button class='iubenda-cs-accept-btn' data-kind='accept'>Accetta</button>"
                "<button class='iubenda-cs-reject-btn' data-kind='reject'>Rifiuta</button>",
                "id='iubenda-cs-banner'",
            )
        ),
        "/generic.html": _page(
            _banner(
                "<a href='#' data-kind='accept'>Accetta tutto</a> "
                "<a href='#' data-kind='reject'>Solo cookie tecnici</a>",
                "class='avviso-cookie-xyz'",
            )
        ),
        "/accept_only.html": _page(
            _banner(
                "<p>Chiudendo questo banner acconsenti all'uso dei cookie.</p>"
                "<button data-kind='close' aria-label='Chiudi' style='width:32px;height:32px'>X</button>"
                "<button data-kind='accept'>Accetta</button><button data-kind='accept'>OK</button>",
                "class='cookie-bar'",
            )
        ),
        "/accept_only_x.html": _page(
            _banner(
                "<button data-kind='close' aria-label='Chiudi' style='width:32px;height:32px'>X</button>"
                "<button data-kind='accept'>Accetta</button>",
                "class='cookie-bar'",
            )
        ),
        "/paywall.html": _page(
            _banner(
                "<a href='/abbonati.html' data-kind='paywall'>Rifiuta e abbonati</a>"
                "<button data-kind='accept'>ACCETTA E CONTINUA</button>",
                "class='privacy-wall cookie'",
            )
        ),
        # Il Sole 24 Ore (26 set 2026): OneTrust "paga o accetta". Nessun "Rifiuta
        # tutto"; il rifiuto gratuito passa dal pannello delle preferenze (autoconsent:
        # ~2,5 s di attese proprie) e dopo il salvataggio il muro torna.
        "/onetrust_paywall.html": _page(
            "<div id='onetrust-consent-sdk'>"
            f"<div id='onetrust-banner-sdk' class='otCenterRounded' style='{_BANNER_CSS}'>"
            "<p>Usiamo cookie tecnici e, con il tuo consenso, cookie di profilazione e di terze parti per le finalita' indicate.</p>"
            "<button id='onetrust-pc-btn-handler' data-kind='settings'>Preferenze</button>"
            "<button id='onetrust-accept-btn-handler' data-kind='accept'>Accetto</button>"
            "<button class='onetrust-close-btn-handler banner-close-button' data-kind='paywall'>Rifiuta e abbonati</button>"
            "</div>"
            f"<div id='onetrust-pc-sdk' style='display:none;{_BANNER_CSS}'><p>Preferenze dei cookie</p>"
            "<label>Profilazione <input type='checkbox' class='category-switch-handler' checked></label>"
            "<button class='save-preference-btn-handler' data-kind='save'>Conferma le mie scelte</button></div>"
            "</div>"
            "<script>"
            "const otB = document.getElementById('onetrust-banner-sdk'), otP = document.getElementById('onetrust-pc-sdk');"
            "document.getElementById('onetrust-pc-btn-handler').addEventListener('click', () => { otB.style.display = 'none'; otP.style.display = 'block'; });"
            "otP.querySelector('.save-preference-btn-handler').addEventListener('click', () => { otP.style.display = 'none'; otB.style.display = 'block'; });"
            "</script>"
        ),
        # Repubblica (26 set 2026): iubenda con "Rifiuta e abbonati". autoconsent lo
        # premeva (poi compariva il muro con le offerte): ora la guardia lo annulla.
        "/iubenda_wall.html": _page(
            _banner(
                "<button class='iubenda-cs-accept-btn' data-kind='accept'>Accetta</button>"
                "<button class='iubenda-cs-reject-btn' data-kind='reject'>Rifiuta e abbonati</button>",
                "id='iubenda-cs-banner'",
            )
            + f"<div class='cookiewall' id='wall' style='display:none;{_BANNER_CSS}'>"
            "<p>L'accesso ai contenuti senza abbonamento e' soggetto al consenso ai cookie di profilazione.</p>"
            "<button data-kind='accept'>ACCETTA</button><button data-kind='paywall'>RIFIUTA E ABBONATI</button></div>"
            "<script>document.querySelector('.iubenda-cs-reject-btn').addEventListener('click', () => {"
            " document.getElementById('wall').style.display = 'block'; });</script>"
        ),
        # 20minutes.fr (26 set 2026): Didomi "Refuser et s'abonner" e' un rifiuto per
        # autoconsent, ma porta al modulo di iscrizione all'abbonamento.
        "/didomi_paywall.html": _page(
            "<div id='didomi-host'>"
            + _banner(
                "<button id='didomi-notice-agree-button' data-kind='accept'>Accepter et continuer</button>"
                "<a id='didomi-notice-disagree-button' href='/abbonati.html' data-kind='paywall'>Refuser et s'abonner</a>",
                "id='didomi-notice' class='didomi-popup-notice'",
            )
            + "</div>"
        ),
        "/late.html": _page(
            "<script>setTimeout(() => { document.body.insertAdjacentHTML('beforeend', `"
            + _banner(
                "<button data-kind='accept'>Accetta tutto</button>"
                "<button data-kind='reject'>Rifiuta tutto</button>",
                "class='cookie-consent-late'",
            ).replace("`", "")
            + "`); }, 700);</script>"
        ),
        "/shadow.html": _page(
            "<x-banner data-banner></x-banner><script>"
            "customElements.define('x-text', class extends HTMLElement { constructor() { super();"
            " this.attachShadow({mode:'open'}).innerHTML = '<p>Noi e terze parti selezionate usiamo cookie per finalita\\' tecniche e, con il tuo consenso, di profilazione.</p>'; } });"
            "customElements.define('x-btn', class extends HTMLElement { constructor() { super();"
            " const k = this.getAttribute('kind'); const b = document.createElement('button'); b.textContent = this.getAttribute('label');"
            " b.addEventListener('click', (e) => { window.__clicks.push(k + ':' + (e.isTrusted ? 'trusted' : 'script')); if (k === 'accept') window.__accepted = true; document.querySelector('x-banner').remove(); });"
            " this.attachShadow({mode:'open'}).appendChild(b); } });"
            "customElements.define('x-banner', class extends HTMLElement { constructor() { super();"
            f" this.attachShadow({{mode:'open'}}).innerHTML = \"<div style='{_BANNER_CSS}'><x-text></x-text><x-btn kind='reject' label='Rifiuta'></x-btn><x-btn kind='accept' label='Accetta'></x-btn></div>\"; }} }});"
            "</script>"
        ),
        "/iframe.html": _page(
            f"<iframe id='sp_message_iframe_1' title='Consent message' src='{frame_origin}/frame_banner.html'"
            " style='position:fixed;left:0;bottom:0;width:100%;height:220px;border:0;z-index:9999'></iframe>"
        ),
        "/login.html": (
            "<!doctype html><html><head><meta charset='utf-8'><title>Accedi</title></head><body>"
            "<form action='/session' method='post'><label>Utente <input name='login' autocomplete='username'></label>"
            "<label>Password <input type='password' name='password'></label><button>Accedi</button></form></body></html>"
        ),
        "/login_hidden.html": _page(
            "<div role='dialog' style='display:none'><input type='password' name='pw'></div>"
        ),
        "/captcha.html": (
            "<!doctype html><html><head><meta charset='utf-8'><title>Controllo</title></head><body>"
            "<form><div class='g-recaptcha' data-sitekey='x' style='width:304px;height:78px;border:1px solid #ccc'></div>"
            "<button>Invia</button></form></body></html>"
        ),
        "/captcha_text.html": (
            "<!doctype html><html><head><meta charset='utf-8'><title>Attendi</title></head><body>"
            "<h1>Verify you are human</h1><p>Complete the check to continue.</p></body></html>"
        ),
        "/recaptcha_invisible.html": _page(
            "<div class='g-recaptcha' data-size='invisible' data-sitekey='x' style='width:256px;height:60px'></div>"
        ),
        # Revisione 26 set 2026. La X non si preme se una frase dice che chiudere vale
        # consenso, anche con un'altra frase sui cookie tecnici o con formule nuove.
        "/x_se_chiudi.html": _page(_banner(
            "<p>Se chiudi questo banner accetti tutti i cookie di profilazione.</p>" + _X_BUTTON + _ACCEPT_BUTTON,
            "class='cookie-bar'",
        )),
        "/x_misto.html": _page(_banner(
            "<p>Chiudendo questo banner acconsenti all'uso dei cookie. Se vuoi usare solo i cookie tecnici apri le impostazioni.</p>"
            + _X_BUTTON + _ACCEPT_BUTTON,
            "class='cookie-bar'",
        )),
        # Click fuori dal banner: un widget di altra origine che nomina la privacy, una
        # finestra d'invito con "Rifiuta" (anche dentro un contenitore di consenso), un
        # iframe qualunque che si finge un frame di consenso che ha rifiutato.
        "/iframe_widget.html": _page(
            _banner(_ACCEPT_BUTTON, "class='cookie-bar'")
            + f"<iframe src='{frame_origin}/widget.html' style='width:400px;height:200px;border:0'></iframe>"
        ),
        "/dialog_fuori.html": _page(
            _banner(_ACCEPT_BUTTON, "class='cookie-bar'")
            + "<div role='dialog' style='width:400px;height:120px'><p>Mario ti ha invitato nel gruppo. Vedi la privacy.</p>"
            "<button data-kind='invite-reject'>Rifiuta</button></div>"
        ),
        "/dialog_dentro.html": _page(_banner(
            _ACCEPT_BUTTON
            + "<div role='dialog' style='width:400px;height:120px'><p>Mario ti ha invitato nel gruppo. Vedi la privacy.</p>"
            "<button data-kind='invite-reject'>Rifiuta</button></div>",
            "class='cookie-bar'",
        )),
        # "Rifiuta" che non chiude nulla: il banner resta, quindi niente "rejected", e
        # le letture seguenti non lo ripremono
        "/reject_inerte.html": _page(_banner(
            _ACCEPT_BUTTON
            + "<button onclick=\"window.__clicks.push('dead:' + (event.isTrusted ? 'trusted' : 'script'))\">Rifiuta</button>",
            "class='cookie-bar'",
        )),
        "/spoof.html": _page(
            _banner(_ACCEPT_BUTTON, "class='cookie-bar'")
            + f"<iframe src='{frame_origin}/spoof_frame.html' style='width:300px;height:100px;border:0'></iframe>"
        ),
        # Login che il vecchio controllo non vedeva: campi in shadow root, in un iframe
        # della stessa origine, in un iframe di accesso di altra origine.
        "/login_shadow.html": (
            "<!doctype html><html><head><meta charset='utf-8'><title>Reddit</title></head><body>"
            "<x-input kind='text'></x-input><x-input kind='password'></x-input><button>Log In</button>"
            "<script>customElements.define('x-input', class extends HTMLElement { constructor() { super();"
            " const i = document.createElement('input'); i.type = this.getAttribute('kind'); i.style.width = '200px';"
            " this.attachShadow({mode:'open'}).appendChild(i); } });</script></body></html>"
        ),
        "/area_frame.html": (
            "<!doctype html><html><head><meta charset='utf-8'><title>Area clienti</title></head><body>"
            "<iframe src='/login.html' style='width:500px;height:300px;border:0'></iframe></body></html>"
        ),
        "/area_xframe.html": (
            "<!doctype html><html><head><meta charset='utf-8'><title>Area clienti</title></head><body>"
            f"<iframe src='{frame_origin}/signin.html' style='width:500px;height:300px;border:0'></iframe></body></html>"
        ),
    }
    return pages


_X_BUTTON = "<button data-kind='close' aria-label='Chiudi' style='width:32px;height:32px'>X</button>"
_ACCEPT_BUTTON = "<button data-kind='accept'>Accetta</button>"


_FRAME_PAGES = {
    "/frame_banner.html": (
        "<!doctype html><html><head><meta charset='utf-8'><title>Messaggio</title></head><body>"
        "<p>Questo sito usa cookie e tecnologie simili per finalita' di misurazione e pubblicita', con il tuo consenso.</p>"
        "<button id='a' onclick=\"parent.postMessage({fixtureClick: 'accept'}, '*')\">Accetta tutto</button>"
        "<button id='r' onclick=\"parent.postMessage({fixtureClick: 'reject'}, '*'); this.parentNode.innerHTML = ''\">Rifiuta tutto</button>"
        "</body></html>"
    ),
    # widget di assistenza: nomina la privacy ma non e' un banner dei cookie
    "/widget.html": (
        "<!doctype html><html><head><meta charset='utf-8'><title>Chat</title></head><body>"
        "<p>Assistenza clienti. Leggi la nostra privacy policy.</p>"
        "<button onclick=\"parent.postMessage({fixtureClick: 'widget-decline'}, '*')\">Decline</button>"
        "<button onclick=\"parent.postMessage({fixtureClick: 'widget-close'}, '*')\">Close</button>"
        "</body></html>"
    ),
    # un iframe qualunque manda al frame principale un falso esito "rejected"
    "/spoof_frame.html": (
        "<!doctype html><html><head><meta charset='utf-8'><title>Pubblicita</title></head><body><p>Spazio pubblicitario</p>"
        "<script>let n = 0; const t = setInterval(() => { n += 1; for (let id = 1; id <= 6; id += 1) {"
        " top.postMessage({vgc1: 'up', kind: 'fb', data: {status: 'rejected', via: 'rules:text', label: 'Rifiuta', id, t: 9e15}}, '*'); }"
        " if (n > 80) clearInterval(t); }, 40);</script></body></html>"
    ),
    "/signin.html": (
        "<!doctype html><html><head><meta charset='utf-8'><title>Accedi</title></head><body>"
        "<form><input name='email'><input type='password' name='pw'><button>Accedi</button></form></body></html>"
    ),
}


def _server(pages: dict) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = pages.get(self.path.split("?", 1)[0])
            if body is None:
                self.send_response(404)
                self.end_headers()
                return
            data = body.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class _Bridge:
    def __init__(self, session, names):
        self.session = session
        self.names = names

    def get_all_tools(self):
        return [
            {"server_id": "builtin_browser", "name": n, "qualified_name": f"mcp__builtin_browser__{n}", "is_disabled": False}
            for n in self.names
        ]

    async def call_tool(self, qualified, args):
        name = qualified.rsplit("__", 1)[-1]
        res = await self.session.call_tool(name, args)
        out = "\n".join(c.text for c in res.content if hasattr(c, "text"))
        err = bool(getattr(res, "is_error", getattr(res, "isError", False)))
        return {"stdout": "" if err else out, "stderr": out if err else "", "exit_code": 1 if err else 0}


class _LiveBrowser:
    """Playwright MCP in un thread con il suo event loop; chiuso sempre alla fine."""

    def __init__(self, command, args):
        self.command = command
        self.args = args
        self.loop = asyncio.new_event_loop()
        self.ready = threading.Event()
        self.error = None
        self.bridge = None
        self._stop = None
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_until_complete(self._main())

    async def _main(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        self._stop = asyncio.Event()
        try:
            params = StdioServerParameters(command=self.command, args=self.args)
            async with stdio_client(params) as (r, w):
                async with ClientSession(r, w) as session:
                    await session.initialize()
                    names = [t.name for t in (await session.list_tools()).tools]
                    self.bridge = _Bridge(session, names)
                    self.ready.set()
                    await self._stop.wait()
                    try:
                        await session.call_tool("browser_close", {})
                    except Exception:
                        pass
        except Exception as exc:  # pragma: no cover - dipende dalla macchina
            self.error = exc
        finally:
            self.ready.set()

    def start(self):
        self.thread.start()
        self.ready.wait(120)
        if self.error or not self.bridge:
            raise RuntimeError(f"Playwright MCP non partito: {self.error!r}")

    def run(self, coro, timeout=90):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)

    def stop(self):
        if self._stop is not None:
            self.loop.call_soon_threadsafe(self._stop.set)
        self.thread.join(60)


def _live_prerequisites():
    if os.environ.get("VERGILIUS_SKIP_BROWSER_TESTS", "").lower() in ("1", "true", "yes"):
        return None, "VERGILIUS_SKIP_BROWSER_TESTS"
    try:
        import mcp  # noqa: F401
        from src import builtin_mcp
    except Exception as exc:  # pragma: no cover
        return None, f"import: {exc}"
    npx = builtin_mcp._find_npx()
    chrome = builtin_mcp._find_browser_executable()
    if not chrome or not os.path.exists(chrome):
        return None, "nessun Chrome/Edge/Chromium"
    if not builtin_mcp._is_package_in_npx_cache(builtin_mcp.PLAYWRIGHT_MCP_PACKAGE):
        return None, f"{builtin_mcp.PLAYWRIGHT_MCP_PACKAGE} non e' nella cache di npx"
    return (npx, chrome, builtin_mcp.PLAYWRIGHT_MCP_PACKAGE), ""


@pytest.fixture(scope="module")
def live(tmp_path_factory):
    prereq, why = _live_prerequisites()
    if not prereq:
        pytest.skip(f"browser vero non disponibile: {why}")
    npx, chrome, package = prereq
    frame_srv = _server(_FRAME_PAGES)
    frame_origin = f"http://127.0.0.1:{frame_srv.server_address[1]}"
    main_srv = _server(_fixtures(frame_origin))
    base = f"http://127.0.0.1:{main_srv.server_address[1]}"
    init = tmp_path_factory.mktemp("consenso") / "init.js"
    init.write_text(bc.build_init_script(), encoding="utf-8")
    args = [
        "-y", package, "--headless", "--isolated", "--snapshot-mode", "none",
        "--image-responses", "omit", "--executable-path", chrome, "--no-sandbox",
        "--init-script", str(init),
    ]
    browser = _LiveBrowser(npx, args)
    mp = pytest.MonkeyPatch()
    try:
        browser.start()
        mp.setattr(bt, "get_mcp_manager", lambda: browser.bridge)
        bt._refs_by_session.clear()
        bt._page_url_by_session.clear()
        bt._active_session_key = None
        yield browser, base
    finally:
        mp.undo()
        browser.stop()
        main_srv.shutdown()
        frame_srv.shutdown()
        bt._refs_by_session.clear()
        bt._page_url_by_session.clear()
        bt._active_session_key = None


LIVE_CTX = {"session_id": "prova-cookie", "owner": "prova"}


def _open(live, path):
    browser, base = live
    return browser.run(bt.BROWSER_TOOL_HANDLERS["browser_open"](json.dumps({"url": base + path}), LIVE_CTX))


def _eval(live, function):
    browser, _base = live
    res = browser.run(browser.bridge.call_tool("mcp__builtin_browser__browser_evaluate", {"function": function}))
    return bc._unwrap(res.get("stdout") or "")


def _clicks(live):
    value = _eval(live, "() => JSON.stringify({clicks: window.__clicks || [], accepted: !!window.__accepted})")
    return value if isinstance(value, dict) else {"clicks": [], "accepted": None}


@pytest.mark.parametrize("path", ["/onetrust.html", "/didomi.html", "/cookiebot.html", "/iubenda.html", "/generic.html", "/late.html"])
def test_live_cmp_banner_is_rejected_never_accepted(live, path):
    out = _open(live, path)
    assert out["stdout"].startswith("cookie_banner: rejected\nblocked: none"), out["stdout"][:200]
    seen = _clicks(live)
    assert seen["accepted"] is False, seen
    assert any(c.startswith("reject:") for c in seen["clicks"]), seen
    assert not any(c.startswith("accept:") for c in seen["clicks"]), seen
    # l'albero restituito e' quello della pagina senza banner
    assert "Accetta tutti" not in out["stdout"] and "Consenti tutti" not in out["stdout"]


def test_live_accept_only_banner_is_left_open(live):
    out = _open(live, "/accept_only.html")
    # la X qui vale consenso ("chiudendo questo banner acconsenti"): non si preme nulla
    assert out["stdout"].startswith("cookie_banner: left_open (no reject option). Never accept it.")
    assert _clicks(live) == {"clicks": [], "accepted": False}


def test_live_accept_only_banner_with_neutral_x_is_closed(live):
    out = _open(live, "/accept_only_x.html")
    assert out["stdout"].startswith("cookie_banner: closed with its X (no accept pressed)")
    seen = _clicks(live)
    assert seen["accepted"] is False and seen["clicks"] == ["close:script"]


@pytest.mark.parametrize("path", ["/x_se_chiudi.html", "/x_misto.html"])
def test_live_x_that_means_consent_is_never_pressed(live, path):
    out = _open(live, path)
    assert out["stdout"].startswith("cookie_banner: left_open (no reject option). Never accept it."), out["stdout"][:200]
    assert _clicks(live) == {"clicks": [], "accepted": False}


def _read(live):
    browser, _base = live
    return browser.run(bt.BROWSER_TOOL_HANDLERS["browser_read"]("{}", LIVE_CTX))


@pytest.mark.parametrize("path", ["/iframe_widget.html", "/dialog_fuori.html", "/dialog_dentro.html", "/spoof.html"])
def test_live_nothing_outside_the_banner_is_pressed_or_reported(live, path):
    # banner con il solo "Accetta" + un widget, un invito o un falso esito: nulla si
    # preme fuori dal banner e il modello non legge mai "rejected" o "closed"
    out = _open(live, path)
    assert out["stdout"].startswith("cookie_banner: left_open (no reject option). Never accept it.\nblocked: none"), out["stdout"][:200]
    # la lettura seguente non ripete le passate sullo stesso banner
    again = _read(live)
    assert not again["stdout"].startswith(("cookie_banner: rejected", "cookie_banner: closed")), again["stdout"][:200]
    time.sleep(0.5)
    assert _clicks(live) == {"clicks": [], "accepted": False}


def test_live_reject_that_does_not_close_is_not_reported_nor_repeated(live):
    out = _open(live, "/reject_inerte.html")
    # lo preme autoconsent ("still shown after the reject") o la regola nostra
    # ("reject pressed but it stayed"): in entrambi i casi nessun "rejected"
    first = out["stdout"].splitlines()[0]
    assert first in (
        "cookie_banner: left_open (still shown after the reject). Never accept it.",
        "cookie_banner: left_open (reject pressed but it stayed). Never accept it.",
    ), out["stdout"][:200]
    pressed = _clicks(live)
    assert pressed["accepted"] is False and pressed["clicks"] and set(pressed["clicks"]) == {"dead:script"}, pressed
    again = _read(live)
    assert again["stdout"].startswith("cookie_banner: left_open"), again["stdout"][:200]
    time.sleep(0.5)
    assert _clicks(live) == pressed  # nessun nuovo click a ogni lettura


def test_live_pay_or_accept_wall_is_left_open_and_not_pressed(live):
    out = _open(live, "/paywall.html")
    assert out["stdout"].startswith("cookie_banner: left_open (rejecting needs a paid subscription)")
    assert _clicks(live) == {"clicks": [], "accepted": False}


def test_live_onetrust_pay_or_accept_left_open_within_the_cap(live):
    browser, base = live
    t0 = time.perf_counter()
    out = browser.run(bt.BROWSER_TOOL_HANDLERS["browser_open"](json.dumps({"url": base + "/onetrust_paywall.html"}), LIVE_CTX))
    took = time.perf_counter() - t0
    # autoconsent sta ancora rifiutando dal pannello: il muro resta, e si dice perche'
    assert out["stdout"].startswith("cookie_banner: left_open (rejecting needs a paid subscription)"), out["stdout"][:200]
    assert took < 5.0, took  # navigazione locale + controllo sotto il tetto di 2,5 s
    seen = _clicks(live)
    assert seen["accepted"] is False, seen
    assert not any(c.startswith(("accept:", "paywall:")) for c in seen["clicks"]), seen


@pytest.mark.parametrize("path", ["/iubenda_wall.html", "/didomi_paywall.html"])
def test_live_reject_and_subscribe_is_never_pressed(live, path):
    out = _open(live, path)
    assert out["stdout"].startswith("cookie_banner: left_open (rejecting needs a paid subscription)"), out["stdout"][:200]
    # nessuna navigazione verso l'abbonamento
    assert f"Page URL: {live[1]}{path}" in out["stdout"], out["stdout"][:400]
    seen = _clicks(live)
    # la guardia annulla il click automatico di autoconsent: nulla arriva alla pagina
    assert seen == {"clicks": [], "accepted": False}, seen


def test_live_banner_inside_nested_shadow_dom(live):
    out = _open(live, "/shadow.html")
    assert out["stdout"].startswith("cookie_banner: rejected")
    seen = _clicks(live)
    assert seen["clicks"] == ["reject:script"] and seen["accepted"] is False


def test_live_banner_inside_cross_origin_iframe(live):
    out = _open(live, "/iframe.html")
    assert out["stdout"].startswith("cookie_banner: rejected"), out["stdout"][:200]
    seen = _clicks(live)
    assert "frame:reject" in seen["clicks"] and "frame:accept" not in seen["clicks"]


def test_live_guard_cancels_scripted_accept_while_active(live):
    _open(live, "/none.html")
    value = _eval(live, """() => {
      document.body.insertAdjacentHTML('beforeend', "<button id='acc' data-kind='accept'>Accetta tutto</button><button id='rej' data-kind='reject'>Rifiuta tutto</button>");
      window.__vgConsent.guardUntil = Date.now() + 2000;
      document.getElementById('acc').click();
      document.getElementById('rej').click();
      return JSON.stringify({accepted: !!window.__accepted, clicks: window.__clicks, guarded: window.__vgConsent.guarded.map(g => g.label)});
    }""")
    assert value["accepted"] is False
    assert value["clicks"] == ["reject:script"]
    assert value["guarded"] == ["Accetta tutto"]


def test_live_label_classifier(live):
    _open(live, "/none.html")
    rejects = [
        "Rifiuta", "Rifiuta tutto", "RIFIUTA TUTTI", "Rifiuta tutti i cookie", "Solo necessari", "Solo cookie tecnici",
        "Continua senza accettare →", "Reject all", "Decline", "Necessary only", "Only essential cookies",
        "Use necessary cookies only", "I do not agree", "Don't accept", "Tout refuser", "Alle ablehnen",
    ]
    accepts = [
        "Accetta", "Accetta tutto", "Accetta e chiudi", "Accept", "Accept all cookies", "OK", "Ok, capito",
        "Agree", "I agree", "Consenti", "Consenti tutti", "Allow all", "Got it", "Continua", "Acconsento",
        # revisione 26 set: altre lingue, "tutto" + parola sicura, "non necessari"
        "Accept all non-essential cookies", "Accetta anche i cookie non necessari", "Accept all and save",
        "Accetta tutto e salva", "Confirm all", "Conferma tutto", "Alle zulassen", "Alle erlauben",
        "Tout autoriser", "Permitir todas", "Aceitar todos", "Akkoord", "D'accordo", "Approva", "Accept all options",
    ]
    # scelte che non sono un "accetta" e restano premibili dalle CMP in opt-out
    neutral = ["Conferma le mie scelte", "Confirm my choices", "Save preferences", "Allow selection", "Gestisci consenso"]
    value = _eval(live, "() => JSON.stringify(" + json.dumps(rejects + accepts + neutral) + ".map(l => window.__vgConsent.classify(l)))")
    for label, got in zip(rejects, value[: len(rejects)]):
        assert got == {"reject": True, "accept": False}, (label, got)
    for label, got in zip(accepts, value[len(rejects): len(rejects) + len(accepts)]):
        assert got == {"reject": False, "accept": True}, (label, got)
    for label, got in zip(neutral, value[len(rejects) + len(accepts):]):
        assert got["accept"] is False, (label, got)


def test_live_close_text_classifier(live):
    _open(live, "/none.html")
    consent = [
        "Chiudendo questo banner, scorrendo questa pagina o cliccando qualunque suo elemento acconsenti all'uso dei cookie. Se vuoi usare solo i cookie tecnici clicca su Impostazioni.",
        "By closing this banner you accept all cookies. To allow only necessary cookies, open Settings.",
        "If you close this banner, you accept all cookies.",
        "Se chiudi questo banner accetti tutti i cookie.",
        "Cliccando sulla X acconsenti all'uso dei cookie.",
        "By dismissing this notice you agree to our use of cookies.",
        "En fermant cette banniere, vous acceptez les cookies.",
        "Wenn Sie dieses Banner schliessen, akzeptieren Sie alle Cookies.",
    ]
    neutral = [
        "Usiamo cookie tecnici e, con il tuo consenso, cookie di profilazione.",
        "La chiusura del banner mediante la X comporta la navigazione in assenza di cookie diversi da quelli tecnici.",
        "Chiudendo il banner continui senza accettare i cookie. Accetta per un'esperienza migliore.",
    ]
    value = _eval(live, "() => JSON.stringify(" + json.dumps(consent + neutral) + ".map(t => window.__vgConsent.closeMeansConsent(t)))")
    assert value == [True] * len(consent) + [False] * len(neutral), value


def test_live_no_banner_costs_little(live):
    _open(live, "/none.html")  # browser gia' caldo: si misura solo il costo della pagina
    t0 = time.perf_counter()
    out = _open(live, "/none.html")
    took = time.perf_counter() - t0
    assert out["stdout"].startswith("cookie_banner: none\nblocked: none")
    # Pagina locale caricata in pochi ms: il gestore aspetta che la pagina abbia
    # MIN_AGE (1,2 s) di vita prima di dire "nessun banner" (un banner puo' arrivare
    # tardi, vedi /late.html). Tetto: quell'attesa + margine, ben sotto STATE_CAP_MS
    # (2,5 s) e sotto l'attesa di rete di Playwright MCP (fino a ~6 s).
    assert took < 2.0, took
    state = bc.parse_page_state({"stdout": json.dumps(json.dumps({}))})  # parse robusto su input vuoto
    assert state is not None


@pytest.mark.parametrize("path, blocked", [
    ("/login.html", "login"),
    ("/login_hidden.html", "none"),
    ("/captcha.html", "captcha"),
    ("/captcha_text.html", "captcha"),
    ("/recaptcha_invisible.html", "none"),
    ("/login_shadow.html", "login"),
    ("/area_frame.html", "login"),
    ("/area_xframe.html", "login"),
])
def test_live_blocked_detection(live, path, blocked):
    out = _open(live, path)
    second = out["stdout"].splitlines()[1]
    assert second.startswith(f"blocked: {blocked}"), out["stdout"][:200]
