"""D6 (11 dic): pc_comando, cinque comandi chiusi sul desktop, e il flag "pc_comandi" dell'harness v7.

Nessun desktop vero: Windows-MCP, finestra in primo piano, percorso di Chrome, orologio e schermo sono finti.
Piano: scratch/ODY/D6-PC-DISEGNO.md della stanza upstream-notte.
"""
import asyncio
import json

import pytest
from PIL import Image, ImageDraw

import src.tool_execution as te
from src import harness_v7 as v7
from src.agent_tools import pc_comando as pc
from src.agent_tools import pc_sequenza as ps
from src.vista import schemi

SID = "chat-pccmd"
CHROME_EXE = "C:/Program Files/Google/Chrome/Application/chrome.exe"
URL = "https://example.com/a?b=1"


class _Orologio:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class FakeMCP:
    """Windows-MCP finto: registra ogni chiamata; `effetto(nudo, args)` cambia la finestra in primo piano."""

    NOMI = ("Snapshot", "Click", "Type", "Shortcut", "App", "WaitFor")

    def __init__(self, effetto=None, esiti=None, nomi=None):
        self.effetto = effetto
        self.esiti = dict(esiti or {})
        self.nomi = tuple(nomi) if nomi is not None else self.NOMI
        self.chiamate = []

    def get_all_tools(self):
        return [{"server_id": "windows", "name": n, "qualified_name": f"mcp__windows__{n}"} for n in self.nomi]

    async def call_tool(self, qualified, args):
        nudo = qualified.rsplit("__", 1)[-1]
        self.chiamate.append((nudo, dict(args)))
        if nudo in self.esiti:
            return self.esiti[nudo]
        if self.effetto:
            self.effetto(nudo, args)
        return {"stdout": f"{nudo} done.", "stderr": "", "exit_code": 0}


@pytest.fixture
def banco(monkeypatch):
    """Leva accesa, Chrome in primo piano, orologio finto che avanza solo con _dormi."""
    monkeypatch.setenv(schemi.LEVA_PC_COMANDI, "1")
    stato = {"pp": ("chrome", "Esempio - Google Chrome"), "msg": f"apri {URL} in chrome", "exe": CHROME_EXE,
             "schermo": False}
    orologio = _Orologio()

    async def _dormi(s):
        orologio.t += max(0.0, s)

    monkeypatch.setattr(pc, "_adesso", orologio)
    monkeypatch.setattr(pc, "_dormi", _dormi)
    monkeypatch.setattr(pc, "_primo_piano", lambda: stato["pp"])
    monkeypatch.setattr(pc, "_richiesta_utente", lambda sessione: stato["msg"])
    monkeypatch.setattr(pc, "_percorso_chrome", lambda: stato["exe"])
    monkeypatch.setattr(ps, "_adesso", orologio)

    def _cattura():  # L2: lo schermo cambia solo se `schermo` e' vero
        im = Image.new("L", ps.DIFF_LATO, 0)
        if stato["schermo"]:
            ImageDraw.Draw(im).rectangle([10, 20, 60, 70], fill=255)
        return im, (1920, 1080)

    monkeypatch.setattr(ps, "_cattura", _cattura)
    te._MAPPA_PC.clear()
    yield stato
    te._MAPPA_PC.clear()


def _esegui(banco, monkeypatch, mcp, comando, valore="", disabled=()):
    monkeypatch.setattr(pc, "_mcp", lambda: mcp)
    a = {"comando": comando}
    if valore:
        a["valore"] = valore
    uscita = asyncio.run(pc.esegui(a, {"session_id": SID, "disabled_tools": set(disabled)}))
    if uscita.get("exit_code"):
        return uscita
    d = json.loads(uscita["output"])
    d["_uscita"] = uscita
    return d


def _cambia(banco, a):
    def f(nudo, args):
        banco["pp"] = a
    return f


# ── leva spenta: il tool non esiste ──────────────────────────────────────


def test_leva_spenta_tool_assente(monkeypatch):
    monkeypatch.delenv(schemi.LEVA_PC_COMANDI, raising=False)
    from src.agent_tools import TOOL_HANDLERS, TOOL_TAGS
    from src.tool_schemas import FUNCTION_TOOL_SCHEMAS, function_call_to_tool_block
    assert "pc_comando" not in TOOL_HANDLERS and "pc_comando" not in TOOL_TAGS
    assert all(s["function"]["name"] != "pc_comando" for s in FUNCTION_TOOL_SCHEMAS)
    assert schemi.PC_COMANDO_SCHEMA not in schemi.VISTA_TOOL_SCHEMAS
    assert function_call_to_tool_block("pc_comando", '{"comando": "desktop"}') is None
    assert pc.PC_COMANDO_TOOL_HANDLERS == {}
    assert pc.nomi_nel_paniere(vista=True, computer=True) == set()
    assert pc.nomi_da_spegnere(vista=False, computer=False) == set()
    uscita = asyncio.run(pc.esegui({"comando": "desktop"}, {}))
    assert uscita["exit_code"] == 1 and "turned off" in uscita["error"]


def test_leva_spenta_paniere_del_selettore_invariato(monkeypatch):
    monkeypatch.delenv(schemi.LEVA_PC_COMANDI, raising=False)
    from routes.chat_routes import _forzati_per_selettore
    nomi = _forzati_per_selettore(vista=True, browser=False, computer=True, osint=False,
                                  financial=False, ricerca=False)
    assert "pc_comando" not in nomi


def test_leva_accesa_paniere_solo_con_vista_e_computer(monkeypatch):
    monkeypatch.setenv(schemi.LEVA_PC_COMANDI, "1")
    monkeypatch.setattr(pc, "PC_COMANDO_TOOL_NAMES", frozenset({"pc_comando"}))
    assert pc.nomi_nel_paniere(vista=True, computer=True) == {"pc_comando"}
    assert pc.nomi_nel_paniere(vista=True, computer=False) == set()
    assert pc.nomi_nel_paniere(vista=False, computer=True) == set()
    assert pc.nomi_da_spegnere(vista=True, computer=False) == {"pc_comando"}
    assert pc.nomi_da_spegnere(vista=True, computer=True) == set()
    from routes.chat_routes import _forzati_per_selettore
    assert "pc_comando" in _forzati_per_selettore(vista=True, browser=False, computer=True, osint=False,
                                                  financial=False, ricerca=False)
    assert "pc_comando" not in _forzati_per_selettore(vista=True, browser=True, computer=False, osint=False,
                                                      financial=False, ricerca=False)


def test_schema_chiuso():
    f = schemi.PC_COMANDO_SCHEMA["function"]
    assert f["name"] == "pc_comando"
    assert f["parameters"]["properties"]["comando"]["enum"] == list(pc.COMANDI)
    assert f["parameters"]["required"] == ["comando"]
    assert set(f["parameters"]["properties"]) == {"comando", "valore"}
    assert len(f["description"].split()) < 90
    assert "\u2014" not in f["description"]


def test_non_e_in_tool_capabilities():
    """Fail-high voluto: una scheda a ogni chiamata, mai concedibile dalla chat (la scelta e' di Adrian)."""
    from src.tool_capabilities import TOOL_CAPABILITIES
    assert "pc_comando" not in TOOL_CAPABILITIES


# ── argomenti e URL ──────────────────────────────────────────────────────


def test_argomenti():
    assert pc.leggi_argomenti({"comando": "Nuova finestra"}) == ("nuova_finestra", "", None)
    assert pc.leggi_argomenti({"comando": "desktop"})[2] is None
    assert "must be one of" in pc.leggi_argomenti({"comando": "format_c"})[2]
    assert "must be one of" in pc.leggi_argomenti({})[2]
    assert "only for `url`" in pc.leggi_argomenti({"comando": "desktop", "valore": "x"})[2]
    assert "needs `valore`" in pc.leggi_argomenti({"comando": "url"})[2]
    assert pc.leggi_argomenti({"comando": "url", "valore": URL}) == ("url", URL, None)


@pytest.mark.parametrize("comando,valore", [("desktop", ""), ("chrome", ""), ("url", URL), ("indietro", ""),
                                             ("nuova_finestra", "")])
def test_argomenti_dei_passi_sono_quelli_dello_schema_vero_di_windows_mcp(comando, valore):
    """Lo schema di App e Shortcut catturato dal server vero (src/harness_v7_strumenti.json): nomi, enum, richiesti."""
    from pathlib import Path
    cat = json.loads((Path(pc.__file__).parents[2] / "src" / "harness_v7_strumenti.json").read_text(encoding="utf-8"))
    schemi_vero = {}

    def cerca(x):
        if isinstance(x, dict):
            if isinstance(x.get("name"), str) and x["name"].startswith("mcp__windows__"):
                schemi_vero[x["name"].split("__")[-1]] = x.get("parameters") or {}
            for v in x.values():
                cerca(v)
        elif isinstance(x, list):
            for v in x:
                cerca(v)
    cerca(cat)
    reale = "Shortcut" if comando in ("desktop", "indietro", "nuova_finestra") else "App"
    argomenti = pc._Comando(None, {}, comando, valore, "s")._args_azione("C:/Programmi/Google/Chrome/Application/chrome.exe")
    sch = schemi_vero[reale]
    assert set(argomenti) <= set(sch["properties"]) and set(sch.get("required", [])) <= set(argomenti)
    if "mode" in argomenti:
        assert argomenti["mode"] in sch["properties"]["mode"]["enum"]
    assert pc._STRUMENTO[comando] == reale


@pytest.mark.parametrize("valore", [
    "javascript:alert(1)", "file:///C:/Windows/win.ini", "chrome://settings", "about:blank", "ftp://example.com/a",
    "https://utente:pw@example.com/", "https://example.com/a b", "https:///solo-percorso", "example.com",
    "https://example.com/" + "a" * 2100, "http://",
])
def test_url_rifiutati(valore):
    assert pc.controlla_url(valore, f"apri {valore} in chrome") is not None


def test_url_deve_essere_nel_messaggio_dell_utente():
    assert pc.controlla_url(URL, f"apri {URL} in chrome") is None
    assert "not written" in pc.controlla_url(URL, "apri un sito in chrome")
    assert "last message" in pc.controlla_url(URL, "")
    # un indirizzo letto altrove, solo simile a quello scritto dall'utente
    assert pc.controlla_url("https://example.com/a?b=2", f"apri {URL}") is not None


# ── guardia sulla finestra in primo piano ────────────────────────────────


@pytest.mark.parametrize("processo,titolo", [
    ("windowsterminal", "PowerShell"), ("code", "pc_comando.py - Visual Studio Code"), ("claude", "Claude"),
    ("cmd", "C:\\Windows\\System32\\cmd.exe"), ("explorer", "Program Manager"), ("explorer", ""), ("", ""),
])
def test_indietro_e_nuova_finestra_si_fermano_su_finestre_vietate(processo, titolo):
    for comando in ("indietro", "nuova_finestra"):
        assert pc.controlla_finestra(comando, processo, titolo), (comando, processo)


def test_finestre_ammesse():
    assert pc.controlla_finestra("indietro", "chrome", "Esempio - Google Chrome") is None
    assert pc.controlla_finestra("nuova_finestra", "notepad", "Senza nome - Blocco note") is None
    assert pc.controlla_finestra("indietro", "explorer", "Documenti") is None
    assert pc.controlla_finestra("chrome", "windowsterminal", "x") is None
    assert pc.controlla_finestra("url", "code", "x") is None


def test_desktop_non_si_ripete_sul_desktop():
    assert "already" in pc.controlla_finestra("desktop", "explorer", "Program Manager")
    assert pc.controlla_finestra("desktop", "notepad", "x") is None
    assert pc.controlla_finestra("desktop", "windowsterminal", "x") is None  # win+d non scrive nel terminale


# ── i cinque comandi ─────────────────────────────────────────────────────


def test_desktop_riuscito(banco, monkeypatch):
    mcp = FakeMCP(effetto=_cambia(banco, ("explorer", "Program Manager")))
    d = _esegui(banco, monkeypatch, mcp, "desktop")
    assert d["result"] == "completed" and d["command"] == "desktop"
    assert mcp.chiamate == [("Shortcut", {"shortcut": "win+d"})]
    assert d["steps"][0]["proof"] == "the shell is in front"
    assert "italiano" in d["nota"]


def test_desktop_senza_prova_e_fermo(banco, monkeypatch):
    mcp = FakeMCP()  # il fuoco non si sposta
    d = _esegui(banco, monkeypatch, mcp, "desktop")
    assert d["result"] == "stopped" and "not proven" in d["reason"] and "vista_schermo" in d["next"]
    assert d["steps"][0]["outcome"] == "not confirmed"


def test_desktop_gia_sul_desktop_non_preme_niente(banco, monkeypatch):
    banco["pp"] = ("explorer", "Program Manager")
    mcp = FakeMCP()
    d = _esegui(banco, monkeypatch, mcp, "desktop")
    assert d["result"] == "stopped" and "already" in d["reason"] and mcp.chiamate == []


def test_chrome_riuscito(banco, monkeypatch):
    banco["pp"] = ("explorer", "Program Manager")
    mcp = FakeMCP(effetto=_cambia(banco, ("chrome", "Nuova scheda - Google Chrome")))
    d = _esegui(banco, monkeypatch, mcp, "chrome")
    assert d["result"] == "completed"
    assert mcp.chiamate == [("App", {"mode": "launch", "name": "Google Chrome"})]


def test_chrome_non_parte(banco, monkeypatch):
    banco["pp"] = ("explorer", "Program Manager")
    d = _esegui(banco, monkeypatch, FakeMCP(), "chrome")
    assert d["result"] == "stopped" and "not Chrome" in d["steps"][0]["proof"]


def test_url_riuscito_senza_tasti_e_senza_dire_caricata(banco, monkeypatch):
    banco["pp"] = ("explorer", "Program Manager")
    mcp = FakeMCP(effetto=_cambia(banco, ("chrome", "Example - Google Chrome")))
    d = _esegui(banco, monkeypatch, mcp, "url", URL)
    assert d["result"] == "completed" and d["address"] == URL
    assert mcp.chiamate == [("App", {"mode": "launch_executable", "executable": CHROME_EXE, "args": [URL]})]
    assert all(n not in ("Type", "Shortcut", "Click") for n, _ in mcp.chiamate)  # nessun tasto battuto
    assert "page itself was not checked" in d["steps"][0]["proof"]


def test_url_non_nel_messaggio_dell_utente(banco, monkeypatch):
    banco["msg"] = "apri un sito in chrome"
    mcp = FakeMCP()
    d = _esegui(banco, monkeypatch, mcp, "url", URL)
    assert d["exit_code"] == 1 and "not written" in d["error"] and mcp.chiamate == []


def test_url_javascript_mai(banco, monkeypatch):
    banco["msg"] = "apri javascript:alert(1) in chrome"
    mcp = FakeMCP()
    d = _esegui(banco, monkeypatch, mcp, "url", "javascript:alert(1)")
    assert d["exit_code"] == 1 and mcp.chiamate == []


def test_url_senza_chrome_installato(banco, monkeypatch):
    banco["exe"] = None
    mcp = FakeMCP()
    d = _esegui(banco, monkeypatch, mcp, "url", URL)
    assert d["result"] == "stopped" and "chrome.exe was not found" in d["reason"] and mcp.chiamate == []


def test_indietro_riuscito_col_titolo(banco, monkeypatch):
    mcp = FakeMCP(effetto=_cambia(banco, ("chrome", "Prima - Google Chrome")))
    d = _esegui(banco, monkeypatch, mcp, "indietro")
    assert d["result"] == "completed"
    assert mcp.chiamate == [("Shortcut", {"shortcut": "alt+left"})]
    assert d["steps"][0]["proof"] == "the window in front changed"


def test_nuova_finestra_prova_dallo_schermo(banco, monkeypatch):
    banco["pp"] = ("notepad", "Senza nome - Blocco note")

    def effetto(nudo, args):
        banco["schermo"] = True  # il titolo e' lo stesso, lo schermo cambia

    d = _esegui(banco, monkeypatch, FakeMCP(effetto=effetto), "nuova_finestra")
    assert d["result"] == "completed" and "screen changed" in d["steps"][0]["proof"]


def test_indietro_senza_nessun_cambio_non_dice_riuscito(banco, monkeypatch):
    d = _esegui(banco, monkeypatch, FakeMCP(), "indietro")
    assert d["result"] == "stopped" and d["steps"][0]["outcome"] == "not confirmed"
    assert "no visible change" in d["reason"]


@pytest.mark.parametrize("processo,titolo", [("windowsterminal", "PowerShell"), ("explorer", "Program Manager")])
def test_indietro_su_terminale_o_desktop_non_preme_niente(banco, monkeypatch, processo, titolo):
    banco["pp"] = (processo, titolo)
    mcp = FakeMCP()
    d = _esegui(banco, monkeypatch, mcp, "indietro")
    assert d["result"] == "stopped" and mcp.chiamate == []


# ── guasti ───────────────────────────────────────────────────────────────


def test_passo_fallito(banco, monkeypatch):
    mcp = FakeMCP(esiti={"Shortcut": {"stdout": "", "stderr": "key refused", "exit_code": 1}})
    d = _esegui(banco, monkeypatch, mcp, "indietro")
    assert d["result"] == "stopped" and d["steps"][0]["outcome"] == "failed" and "key refused" in d["reason"]


def test_server_windows_assente(banco, monkeypatch):
    d = _esegui(banco, monkeypatch, FakeMCP(nomi=()), "desktop")
    assert d["exit_code"] == 1 and "not connected" in d["error"]


def test_strumento_spento_nella_chat(banco, monkeypatch):
    mcp = FakeMCP()
    d = _esegui(banco, monkeypatch, mcp, "desktop", disabled={"mcp__windows__Shortcut"})
    assert d["exit_code"] == 1 and "disabled in this chat" in d["error"] and mcp.chiamate == []


def test_comando_inventato(banco, monkeypatch):
    mcp = FakeMCP()
    d = _esegui(banco, monkeypatch, mcp, "formatta_disco")
    assert d["exit_code"] == 1 and mcp.chiamate == []


# ── harness v7: flag "pc_comandi" ────────────────────────────────────────

SI = {
    "desktop": ["mostrami il desktop", "fammi vedere il desktop", "vai sul desktop", "torna al desktop", "show me the desktop",
                "minimizza tutte le finestre", "nascondi le finestre", "minimize all windows", "apri il desktop", "open the desktop"],
    "chrome": ["apri chrome", "aprimi Chrome", "apri Google Chrome", "avvia il Chrome", "open chrome", "lancia google chrome"],
    "url": ["apri https://example.com in chrome", "vai su https://www.iana.org/domains in Chrome",
            "open https://example.org in chrome", "su chrome apri https://example.com/a?b=1",
            "open https://www.bbc.com/news in Chrome", "apri https://www.ansa.it/mappa/ in Chrome"],
    "indietro": ["torna indietro", "vai indietro", "go back", "pagina precedente", "previous page",
                 "torna indietro di una pagina", "back one page"],
    "nuova_finestra": ["apri una nuova finestra", "nuova finestra", "open a new window"],
}
NO = ["apri il blocco note", "apri la calcolatrice", "apri https://example.com", "mostrami la mappa",
      "torna indietro nel tempo di 6 ore sulla mappa", "mostra la notizia sul porto", "vai indietro di due giorni nello storico",
      "apri l'articolo", "mostrami le navi", "go back 3 hours on the map", "ciao", "quanti voli ci sono sopra Roma",
      "apri il desktop remoto di ufficio", "open the desktop environment settings", "chrome e' lento oggi?",
      "che differenza c'e' fra chrome e firefox", "il desktop della mappa", "apri firefox", "mostrami lo schermo",
      "cosa c'e' sullo schermo", "chiudi chrome"]


def _nomi(lista):
    return [v7._nome(t) for t in lista]


@pytest.fixture
def con_flag(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,pc_comandi")
    monkeypatch.setenv(schemi.LEVA_PC_COMANDI, "1")


def test_lessico():
    for comando, frasi in SI.items():
        for f in frasi:
            assert comando in v7.comandi_pc(f), (comando, f)
    for f in NO:
        assert v7.comandi_pc(f) == [], f


def test_flag_non_e_nei_predefiniti():
    assert "pc_comandi" not in v7.PREDEFINITI


def test_flag_o_leva_spenta_la_lista_e_quella_di_prima(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti")
    monkeypatch.setenv(schemi.LEVA_PC_COMANDI, "1")  # leva si', flag no
    base = _nomi(v7.strumenti_fissi(domanda="ciao"))
    for frasi in SI.values():
        for f in frasi:
            assert _nomi(v7.strumenti_fissi(domanda=f)) == base, f
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,pc_comandi")
    monkeypatch.delenv(schemi.LEVA_PC_COMANDI, raising=False)  # flag si', leva no
    for frasi in SI.values():
        for f in frasi:
            assert _nomi(v7.strumenti_fissi(domanda=f)) == base, f


def test_con_flag_e_leva_entra_solo_su_domanda(con_flag):
    base = _nomi(v7.strumenti_fissi(domanda="ciao"))
    assert "pc_comando" not in base
    for f in NO:
        assert "pc_comando" not in _nomi(v7.strumenti_fissi(domanda=f)), f
    for frasi in SI.values():
        for f in frasi:
            n = _nomi(v7.strumenti_fissi(domanda=f))
            assert n.count("pc_comando") == 1, f
            assert [x for x in n if x != "pc_comando"] == base, f  # niente toglie e niente si sposta


def test_ordine_stabile_con_le_altre_flag(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,articolo,percorso,pc_comandi,intenti")
    monkeypatch.setenv(schemi.LEVA_PC_COMANDI, "1")
    n = _nomi(v7.strumenti_fissi(domanda="apri chrome"))
    assert n[-2:] == ["pc_comando", "mostra_sulla_mappa"]
    assert len(n) == len(set(n))


def test_profilo_che_disabilita_il_tool_vince(con_flag):
    n = _nomi(v7.strumenti_fissi(disabilitati={"pc_comando"}, domanda="apri chrome"))
    assert "pc_comando" not in n


def test_lista_fissa_porta_il_tool_con_flag_e_leva(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,lista_fissa,pc_comandi")
    monkeypatch.setenv(schemi.LEVA_PC_COMANDI, "1")
    assert "pc_comando" in _nomi(v7.strumenti_fissi(domanda="ciao"))
    assert "pc_comando" not in _nomi(v7.strumenti_fissi(disabilitati={"pc_comando"}, domanda="ciao"))
    monkeypatch.delenv(schemi.LEVA_PC_COMANDI)
    assert "pc_comando" not in _nomi(v7.strumenti_fissi(domanda="ciao"))


def test_lo_schema_offerto_e_una_copia(con_flag):
    s = [t for t in v7.strumenti_fissi(domanda="apri chrome") if v7._nome(t) == "pc_comando"][0]
    assert s == schemi.PC_COMANDO_SCHEMA and s is not schemi.PC_COMANDO_SCHEMA


def test_ricetta_solo_se_il_tool_e_offerto(con_flag):
    def giro(dom, via=()):
        p = {"messages": [{"role": "system", "content": "sys"},
                          {"role": "user", "content": f"[Context — current date/time: x]\n\n\n\n{dom}"}],
             "tools": v7.strumenti_fissi(disabilitati=set(via), domanda=dom)}
        return v7.trasforma(p, dom, {"ricette", "pc_comandi", "strumenti"})["messages"][-1]["content"]
    assert v7.RICETTA_PC_COMANDI in giro("apri chrome")
    assert v7.RICETTA_PC_COMANDI not in giro("apri chrome", via={"pc_comando"})
    assert v7.RICETTA_PC_COMANDI not in giro("apri il blocco note")


def test_ricetta_dice_il_vero():
    r = v7.RICETTA_PC_COMANDI
    for c in pc.COMANDI:
        assert c in r
    assert "never single mcp__windows__" in r and "'stopped'" in r and "never 'loaded'" in r
    assert "\u2014" not in r
    # VERIFICA #2154: l'indirizzo con Chrome va a pc_comando url (non al browser interno) e "minimizza tutte" e' il desktop
    assert "NOT browser_open" in r and "never say 'in Chrome'" in r and "minimize all windows" in r


def test_url_con_chrome_toglie_browser_open_solo_se_pc_comando_e_offerto(monkeypatch):
    """VERIFICA #2165: 'apri <url> in Chrome' prendeva browser_open (il browser interno) e diceva 'in Chrome'. Con pc_comando url offerto
    browser_open esce; senza leva, senza Chrome nella domanda o con un altro comando resta com'e'."""
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,pc_comandi,browser")

    def nomi(dom):
        p = {"messages": [{"role": "system", "content": "sys"},
                          {"role": "user", "content": f"[Context \u2014 current date/time: x]\n\n\n\n{dom}"}],
             "tools": v7.strumenti_fissi(domanda=dom)}
        return {v7._nome(t) for t in v7.trasforma(p, dom, v7.flag())["tools"]}

    monkeypatch.setenv(schemi.LEVA_PC_COMANDI, "1")
    u = nomi("apri https://www.ansa.it in Chrome")
    assert "pc_comando" in u and "browser_open" not in u
    assert "browser_open" in nomi("apri https://www.ansa.it")        # senza Chrome: pagina nel browser interno, come prima
    assert "pc_comando" not in nomi("apri https://www.ansa.it")
    monkeypatch.delenv(schemi.LEVA_PC_COMANDI)
    s = nomi("apri https://www.ansa.it in Chrome")                    # leva spenta: niente cambia
    assert "pc_comando" not in s and "browser_open" in s
