"""Flag "vista" dell'harness v7 (7 dic notte, bus della mappa di ShadowBroker): osint_vista entra in lista solo se la domanda
parla di cio' che l'utente ha sulla mappa, o chiede di inquadrare un'area con un raggio, o di aprire/chiudere la scheda di un
aereo o di una nave. Con lui in lista osint_mappa dichiara anche raggio_km, bounds, seleziona, deseleziona."""
import pytest

from src import harness_v7 as v7

SI = [
    "Cosa sto guardando sulla mappa?", "che zona sto guardando adesso?", "cosa vedo sulla mappa in questo momento",
    "cosa c'è in quest'area?", "cosa succede in questa zona della mappa?", "What am I looking at?",
    "what's on my map right now", "dimmi di questo aereo che ho selezionato", "analizza la nave selezionata",
    "chiudi la scheda", "inquadra Roma con un raggio di 50 km", "centra la mappa su Kiev con raggio 100 km",
    "zoom su Taiwan, raggio 200 km", "raggio di 30 km attorno a Gaza sulla mappa",
    "apri la scheda dell'aereo con icao24 3c6444", "seleziona l'aereo selezionato prima", "seleziona la nave Ever Given",
    "what is the aircraft I clicked?", "close the card",
    "che aereo e' questo?", "che nave è questa?", "che aereo e' quello selezionato?", "what plane is this?",
    "quanti aerei ci sono nella zona che sto guardando?", "quanto vale la nave selezionata, prezzo stimato?",
    "e' in vendita lo yacht selezionato?", "dimmi del jet che ho selezionato", "apri la scheda dell'elicottero con icao24 3c6444",
]
NO = [
    "Cosa sto guardando su Netflix?", "prenota un biglietto per Roma", "qual è il raggio di Giove?",
    "che film sto guardando stasera", "centra la mappa su Roma", "mostrami la mappa dei voli militari",
    "dove si trova Kharkiv?", "compra un modellino di aereo selezionato", "come cambio il raggio in Minecraft?",
    "cosa c'è nel mio schermo del pc", "che tempo fa a Milano?", "chi ha vinto la partita?", "ciao", "mostrami la mappa",
    "chiudi la scheda del browser", "cosa sta succedendo nel mondo?", "dov'è adesso Air Force One?", "quali satelliti passano sopra Kyiv?",
    # "centrale/centrali/centralina" non e' "centra" (REVISORE #540)
    "quante centrali nucleari ci sono entro 100 km da Roma", "mostrami le centrali elettriche nel raggio di 50 km",
    "centrali a carbone entro 30 km da Taranto sulla mappa", "quanti aerei nel raggio di 50 km dalla centrale di Zaporizhzhia?",
]


@pytest.fixture
def con_vista(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,vista,cerca,sar")


def _nomi(lista):
    return [v7._nome(t) for t in lista]


def _mappa(lista):
    return next(t for t in lista if v7._nome(t) == "osint_mappa")


@pytest.mark.parametrize("domanda", SI)
def test_lessico_si(domanda, con_vista):
    assert "osint_vista" in v7.nomi_4b(domanda), domanda


@pytest.mark.parametrize("domanda", NO)
def test_lessico_no(domanda, con_vista):
    assert "osint_vista" not in v7.nomi_4b(domanda), domanda


def test_senza_il_flag_non_cambia_niente(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,cerca")
    base = v7.strumenti_fissi(domanda="ciao")
    for d in SI:
        lista = v7.strumenti_fissi(domanda=d)
        assert "osint_vista" not in _nomi(lista)
        assert _mappa(lista) == _mappa(base)  # la mappa standard della lista fissa non ha il bus


def test_con_vista_la_mappa_dichiara_il_bus_e_la_lista_fissa_resta_intatta(con_vista):
    base = _mappa(v7.strumenti_fissi(domanda="ciao"))
    assert "seleziona" not in base["function"]["parameters"]["properties"]["azione"]["enum"]
    lista = v7.strumenti_fissi(domanda="Cosa sto guardando sulla mappa?")
    assert _nomi(lista)[-1] == "osint_vista" and len(lista) == 39
    pr = _mappa(lista)["function"]["parameters"]["properties"]
    assert {"seleziona", "deseleziona"} <= set(pr["azione"]["enum"]) and {"raggio_km", "bounds", "query"} <= set(pr)
    # una seconda chiamata parte di nuovo dalla lista fissa pulita (nessuna copia sporca)
    assert "seleziona" not in _mappa(v7.strumenti_fissi(domanda="ciao"))["function"]["parameters"]["properties"]["azione"]["enum"]


def test_con_bus_mappa_e_idempotente_e_non_tocca_le_altre_liste(con_vista):
    lista = v7.strumenti_fissi(domanda="Cosa sto guardando sulla mappa?")
    assert v7.con_bus_mappa(lista) == lista
    senza = v7.strumenti_fissi(domanda="ciao")
    assert v7.con_bus_mappa(senza) is senza


def test_vista_ha_la_precedenza_ma_al_massimo_due(con_vista):
    d = "cosa sto guardando sulla mappa? dov'è adesso Air Force One? e il radar satellitare sul porto di Odessa?"
    voluti = v7.nomi_4b(d)
    assert len(voluti) == 2 and voluti[0] == "osint_vista"


def test_profilo_che_disabilita_osint_vista_vince(con_vista):
    lista = v7.strumenti_fissi(disabilitati={"osint_vista"}, domanda="Cosa sto guardando sulla mappa?")
    assert "osint_vista" not in _nomi(lista)
    assert "seleziona" not in _mappa(lista)["function"]["parameters"]["properties"]["azione"]["enum"]


def test_ricetta_solo_con_lo_strumento(con_vista):
    def giro(dom):
        p = {"messages": [{"role": "system", "content": "sys"},
                          {"role": "user", "content": f"[Context — current date/time: x]\n\n\n\n{dom}"}],
             "tools": v7.strumenti_fissi(domanda=dom)}
        return v7.trasforma(p, dom, {"ricette", "strumenti", "vista"})["messages"][-1]["content"]
    assert v7.RICETTA_VISTA in giro("Cosa sto guardando sulla mappa?")
    assert v7.RICETTA_VISTA not in giro("com'è il tempo a Roma?")


def _tools_dopo(dom, flag):
    p = {"messages": [{"role": "system", "content": "sys"},
                      {"role": "user", "content": "[Context — current date/time: x]\n\n\n\n" + dom}],
         "tools": [{"type": "function", "function": {"name": "browser_open", "parameters": {}}}] + v7.strumenti_fissi(domanda=dom)}
    return _nomi(v7.trasforma(p, dom, flag)["tools"])


def test_apri_la_scheda_toglie_i_browser_un_indirizzo_li_tiene(con_vista):
    fl = {"browser", "vista"}
    assert "browser_open" not in _tools_dopo("apri la scheda dell'aereo con icao24 3c6444", fl)
    assert "browser_open" not in _tools_dopo("open the card of the aircraft I selected", fl)
    assert "browser_open" in _tools_dopo("apri la pagina https://www.adsbexchange.com e dimmi cosa sto guardando sulla mappa", fl)
    assert "browser_open" in _tools_dopo("apri il sito del Louvre", fl)
    assert "browser_open" in _tools_dopo("apri la scheda del browser", fl)
    assert "browser_open" in _tools_dopo("apri la scheda dell'aereo con icao24 3c6444", {"browser"})  # senza "vista" come prima


def test_domanda_sulla_mappa_toglie_vista_schermo_e_windows_ma_non_con_parole_di_pc(con_vista):
    """Dal vivo (8 dic, vi6/vi7) "chiudi la scheda dell'aereo" faceva chiamare vista_schermo, una scheda da approvare."""
    fl = {"vista"}
    for d in ("chiudi la scheda dell'aereo", "apri la scheda dell'aereo con icao24 3c6444", "cosa sto guardando sulla mappa?",
              "what am I looking at on my map right now?", "inquadra Roma sulla mappa con un raggio di 50 km"):
        dopo = _tools_dopo(d, fl)
        assert not [n for n in dopo if n.startswith(("vista_", "mcp__windows__"))], d
        assert "osint_vista" in dopo and "osint_mappa" in dopo, d
    # con una parola di PC, o senza il flag, o fuori dalla vista: restano
    assert "vista_schermo" in _tools_dopo("chiudi la scheda dell'aereo che vedo sul mio schermo", fl)
    assert "mcp__windows__App" in _tools_dopo("cosa sto guardando sulla mappa nella finestra di Chrome?", fl)
    assert "vista_schermo" in _tools_dopo("chiudi la scheda dell'aereo", set())
    assert "vista_schermo" in _tools_dopo("cosa c'è nel mio schermo del pc", fl)
    assert "vista_schermo" in _tools_dopo("che film sto guardando stasera?", fl)


def test_inquadra_con_un_raggio_toglie_l_intento_mostra_sulla_mappa(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,vista,intenti")
    assert "mostra_sulla_mappa" not in _nomi(v7.strumenti_fissi(domanda="frame the area within 200 km of Taiwan on the map"))
    assert "mostra_sulla_mappa" not in _nomi(v7.strumenti_fissi(domanda="inquadra Roma sulla mappa con un raggio di 50 km"))
    assert "mostra_sulla_mappa" in _nomi(v7.strumenti_fissi(domanda="cosa sto guardando sulla mappa?"))
    assert "mostra_sulla_mappa" in _nomi(v7.strumenti_fissi(domanda="mostrami le navi nel Mar Nero sulla mappa"))
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,intenti")  # senza "vista": come prima
    assert "mostra_sulla_mappa" in _nomi(v7.strumenti_fissi(domanda="inquadra Roma sulla mappa con un raggio di 50 km"))


def test_domanda_sui_pin_toglie_pc_e_browser_cosi_niente_scheda_muta(monkeypatch):
    """U41/U43/U60 (VERIFICA #998, LEAD #1000): "Quali pin ho messo sulla mappa?" faceva guardare lo schermo e la scheda
    "Allow this task to continue?" lasciava muto chi chiedeva una lettura. Con i segni la domanda e' sulla mappa."""
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,segni,instrada2,browser")
    fl = {"segni", "instrada2", "browser"}
    for d in ("Quali pin ho messo sulla mappa?", "Che gruppi di segnaposto ho creato?", "Togli il pin su Odessa"):
        dopo = _tools_dopo(d, fl)
        assert "osint_segni" in dopo, d
        assert not [n for n in dopo if n.startswith(("vista_", "mcp__windows__", "browser_"))], d
    # con una parola di PC, un indirizzo web, o senza il flag "segni": come prima
    assert "vista_schermo" in _tools_dopo("Quali pin ho messo sulla mappa nella finestra di Chrome?", fl)
    assert "browser_open" in _tools_dopo("Segna sulla mappa https://example.org/porti", fl)
    assert "vista_schermo" in _tools_dopo("Quali pin ho messo sulla mappa?", {"browser"})
    assert "vista_schermo" in _tools_dopo("che film sto guardando stasera?", fl)


def test_salva_lo_stato_toglie_pc_e_browser_e_la_ricetta_dice_cattura(monkeypatch):
    """Dal vivo (8 dic, Q18 di VERIFICA) "Salva lo stato della mappa adesso" arrivava con 37 strumenti, fra cui vista_*,
    mcp__windows__* e browser_*, e il modello chiamava osint_mappa(nota) due volte invece di osint_storico(cattura)."""
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,vista,storico,browser")
    fl = {"vista", "storico", "browser"}
    for d in ("Salva lo stato della mappa adesso", "salva lo stato attuale", "com'era la situazione 3 ore fa?"):
        dopo = _tools_dopo(d, fl)
        assert "osint_storico" in dopo, d
        assert not [n for n in dopo if n.startswith(("vista_", "mcp__windows__", "browser_"))], d
    # con una parola di PC, un indirizzo web, senza "vista", o fuori dallo storico: come prima
    assert "vista_schermo" in _tools_dopo("com'era la situazione 3 ore fa sul mio schermo?", fl)
    assert "browser_open" in _tools_dopo("salva lo stato della mappa e apri https://www.adsbexchange.com", fl)
    assert "vista_schermo" in _tools_dopo("salva lo stato della mappa adesso", {"storico", "browser"})
    assert "vista_schermo" in _tools_dopo("che film sto guardando stasera?", fl)
    r = v7.ricette_4b({"osint_storico"}, fl)
    assert len(r) == 1 and r[0].startswith(v7.RICETTA_STORICO) and "osint_storico(azione='cattura'), never osint_mappa" in r[0]
    assert v7.ricette_4b({"osint_storico"}, {"storico"}) == [v7.RICETTA_STORICO]  # senza "vista" la ricetta non cambia
    assert v7.ricette_4b({"osint_storico"}, fl | {"storico2"})[0].startswith(v7.RICETTA_STORICO2)


# ── vi3 di R4 (11 dic 2026, QWEN-C, correzione 6): oggetto selezionato in mano => offri anche osint_cerca ──────────────
# vista_leggibile (shadowbroker_tools) scrive "To identify the selected item call osint_cerca with query=...". Se osint_cerca
# non e' nella lista del turno, il 2B puo' emettere solo nomi offerti e cade su osint_allerte x4, poi markup in chiaro (vi3).


def test_oggetto_selezionato_offre_anche_cerca(con_vista):
    for d in ("dimmi di piu' su questo aereo che ho selezionato", "analizza la nave selezionata", "che aereo e' questo?",
              "what plane is this?", "what is the aircraft I clicked?"):
        assert v7.nomi_4b(d) == ["osint_vista", "osint_cerca"], d
    assert _nomi(v7.strumenti_fissi(domanda="dimmi di piu' su questo aereo che ho selezionato"))[-2:] == ["osint_vista", "osint_cerca"]


def test_cerca_compagno_senza_oggetto_o_senza_flag(con_vista, monkeypatch):
    # domanda di sola zona (nessun oggetto in mano): la lista resta quella di prima
    assert v7.nomi_4b("Cosa sto guardando sulla mappa?") == ["osint_vista"]
    assert v7.nomi_4b("inquadra Roma con un raggio di 50 km") == ["osint_vista"]
    # flag "cerca" spento: il compagno non entra (nessuno schema offerto senza il suo flag)
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,vista,sar")
    assert v7.nomi_4b("dimmi di piu' su questo aereo che ho selezionato") == ["osint_vista"]


def test_cerca_compagno_non_occupa_un_terzo_posto(con_vista):
    # cerca gia' voluto dalla domanda sua: niente duplicati, il tetto MAX_4B regge
    assert v7.nomi_4b("dov'è questo aereo che ho selezionato") == ["osint_vista", "osint_cerca"]
    d = "cosa sto guardando sulla mappa? dov'è adesso Air Force One? e il radar satellitare sul porto di Odessa?"
    assert v7.nomi_4b(d) == ["osint_vista", "osint_cerca"]


def test_profilo_che_disabilita_cerca_vince_sul_compagno(con_vista):
    lista = _nomi(v7.strumenti_fissi(disabilitati={"osint_cerca"},
                                     domanda="dimmi di piu' su questo aereo che ho selezionato"))
    assert "osint_cerca" not in lista and "osint_vista" in lista
