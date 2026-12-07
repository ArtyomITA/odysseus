"""T21 (7 dic): due correzioni dai soli due errori di H13d (33/35).
browser2: senza browser_* in lista, il system prompt non li insegna piu' (ra5 cercava browser_open e ripiegava su
App(Chrome) + Click a vuoto). storico2: il passato e' osint_storico, non i feed di adesso (st1).
Il web conta anche mcp__windows__Scrape (ra5 lo usava per scavalcare il limite di 2)."""
from src import harness_p5 as h
from src import harness_v7 as v7

SYS = ("Rules.\n- Use browser_open/read/find/click/type/back for normal browsing; refs must come from the latest tree.\n"
       "- Two worlds. DESKTOP (apps): `vista_schermo` + `mcp__windows__*`. BROWSER: ONLY `browser_open(url)`, "
       "`browser_back()`. Never `mcp__windows__Click` on a web page.\n- Answer briefly.")


def _giro(dom, fl):
    p = {"messages": [{"role": "system", "content": SYS},
                      {"role": "user", "content": f"[Context — current date/time: x]\n\n\n\n{dom}"}],
         "tools": [{"type": "function", "function": {"name": "browser_open"}},
                   {"type": "function", "function": {"name": "osint_web"}}]}
    return v7.trasforma(p, dom, fl)


def test_browser2_toglie_le_righe_dei_browser_tolti():
    dom = "che frequenza ha Radio Deejay a Milano?"
    s = _giro(dom, {"browser", "pulisci", "browser2"})["messages"][0]["content"]
    assert "browser_open" not in s and "browser_back" not in s and "Answer briefly." in s
    # la meta' desktop della riga resta (nota REVISORE #425)
    assert "- Two worlds. DESKTOP (apps): `vista_schermo` + `mcp__windows__*`. Never `mcp__windows__Click` on a web page." in s
    assert "- refs must come from the latest tree." in s
    assert v7.togli_frasi_browser(s, set()) == s  # idempotente
    # senza browser2 resta tutto come prima (H13d e precedenti invariati)
    assert "browser_open" in _giro(dom, {"browser", "pulisci"})["messages"][0]["content"]
    # domanda di navigazione: i browser_* restano in lista e le righe pure
    assert "browser_open" in _giro("apri il sito di Radio Deejay", {"browser", "pulisci", "browser2"})["messages"][0]["content"]


def test_storico2_sostituisce_la_ricetta_solo_col_suo_flag():
    offerti = {"osint_storico"}
    assert v7.ricette_4b(offerti, {"storico"}) == [v7.RICETTA_STORICO]
    assert v7.ricette_4b(offerti, {"storico", "storico2"}) == [v7.RICETTA_STORICO2]
    assert v7.ricette_4b(set(), {"storico", "storico2"}) == []
    assert "osint_storico" in v7.RICETTA_STORICO2 and "not the live feeds" in v7.RICETTA_STORICO2


def test_articolo2_toglie_i_browser_sulle_notizie_senza_indirizzo():
    fl = {"browser", "articolo", "articolo2"}
    nomi = lambda dom, f=fl: [t["function"]["name"] for t in _giro(dom, f)["tools"]]  # noqa: E731
    assert nomi("apri l'articolo sul porto di Odessa") == ["osint_web"]
    assert nomi("open the story about the Suez closure") == ["osint_web"]
    assert "browser_open" in nomi("apri l'articolo sul sito del Guardian")  # sito esplicito: resta
    assert "browser_open" in nomi("apri l'articolo su repubblica.it")  # dominio nudo: resta
    assert "browser_open" in nomi("open the article on bbc.co.uk")
    assert "browser_open" in nomi("apri youtube")  # nessuna notizia: come prima
    assert "browser_open" in nomi("apri l'articolo sul porto di Odessa", {"browser", "articolo"})  # senza articolo2: come prima


def test_scrape_conta_nel_limite_web():
    assert "mcp__windows__Scrape" in h.WEB and h.WEB_MAX == 2


def test_camere2_chiama_anche_fuori_lista():
    dom = "Ci sono telecamere pubbliche vicino al Colosseo a Roma?"
    p = {"messages": [{"role": "system", "content": "x"}, {"role": "user", "content": dom}],
         "tools": [{"type": "function", "function": {"name": "osint_telecamere"}}]}
    ultimo = lambda fl: v7.trasforma(p, dom, fl)["messages"][-1]["content"]  # noqa: E731
    assert v7.RICETTA_CAMERE2 in ultimo({"ricette", "telecamere", "camere2"}) and v7.RICETTA_CAMERE not in ultimo({"ricette", "telecamere", "camere2"})
    assert v7.RICETTA_CAMERE in ultimo({"ricette", "telecamere"})  # senza camere2: come prima
    assert "not Italy" not in v7.RICETTA_CAMERE2
