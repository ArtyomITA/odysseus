"""Flag "telecamere" dell'harness v7 (7 dic notte, T8): osint_telecamere entra nella lista del turno solo se la domanda parla
di telecamere pubbliche (parola + luogo/strada/diretta). Fuori: la webcam del PC, la telecamera del telefono, "camera
d'albergo", Teams."""
import pytest

from src import harness_v7 as v7

SI = ["Fammi vedere le telecamere del traffico ad Atlanta", "Ci sono telecamere pubbliche vicino a Times Square?",
      "Webcam in diretta sul Passo dello Stelvio", "Show me traffic cameras near Seattle", "Cameras around Heathrow",
      "Telecamere a Londra", "Com'e' il traffico sulla I-85? guarda le telecamere",
      "Is there a live cam at Golden Gate Bridge?", "cctv near the Port of Rotterdam",
      "Guarda la telecamera piu' vicina a Piccadilly Circus e dimmi com'e' la visibilita'",
      "Quali telecamere stradali ci sono a Madrid?", "traffic camera on I-95 near Boston",
      "webcam dal vivo del Ponte di Brooklyn", "Are there any public cameras in Helsinki?",
      "Mostrami una webcam di Hong Kong"]
NO = ["le telecamere di videosorveglianza a Roma sono legali?", "normativa privacy sulle telecamere a Milano",
      "Accendi la telecamera del mio pc", "La webcam frontale non funziona", "Che telecamera consigli per il telefono?",
      "Come configuro la telecamera IP di casa mia", "Prenota una camera a Roma", "Quali sono le migliori fotocamere?",
      "How do security cameras work?", "Camera d'albergo a Venezia", "Zoom: la webcam non parte in Teams",
      "cameras near me", "Che meteo c'e' a Roma?", "Che traffico c'e' sull'A1?", "The camera of the iPhone 15",
      "Dammi le sanzioni su Hikvision", "Come si installa una telecamera di sorveglianza in garage?",
      "Camera obscura a Parigi", "webcam non funziona su Linux"]


@pytest.fixture
def con_camere(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,telecamere")


def _nomi(lista):
    return [v7._nome(t) for t in lista]


def test_lessico_telecamere():
    for d in SI:
        assert v7.vuole_telecamere(d), d
    for d in NO:
        assert not v7.vuole_telecamere(d), d


def test_lista_senza_flag_non_cambia(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti")
    assert "osint_telecamere" not in _nomi(v7.strumenti_fissi(domanda="telecamere del traffico ad Atlanta"))


def test_lista_con_flag_aggiunge_solo_su_domanda(con_camere):
    base = _nomi(v7.strumenti_fissi(domanda="ciao"))
    assert "osint_telecamere" not in base
    for d in NO:
        assert _nomi(v7.strumenti_fissi(domanda=d)) == base, d
    n = _nomi(v7.strumenti_fissi(domanda="telecamere del traffico ad Atlanta"))
    assert n == base + ["osint_telecamere"]  # in coda: il prefisso dei 38 resta identico


def test_con_recon_ordine_stabile(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,recon,telecamere")
    n = _nomi(v7.strumenti_fissi(domanda="telecamere a Londra e l'IP 8.8.8.8"))
    assert n[-2:] == ["osint_recon", "osint_telecamere"] and n.count("osint_telecamere") == 1


def test_profilo_che_disabilita_il_tool_vince(con_camere):
    n = _nomi(v7.strumenti_fissi(disabilitati={"osint_telecamere"}, domanda="telecamere del traffico ad Atlanta"))
    assert "osint_telecamere" not in n


def test_ricetta_solo_se_il_tool_e_offerto(con_camere):
    dom = "telecamere del traffico ad Atlanta"

    def giro(tools):
        p = {"messages": [{"role": "system", "content": "sys"},
                          {"role": "user", "content": f"[Context — current date/time: x]\n\n\n\n{dom}"}],
             "tools": tools}
        return v7.trasforma(p, dom, {"ricette", "telecamere", "strumenti"})
    assert v7.RICETTA_CAMERE in giro(v7.strumenti_fissi(domanda=dom))["messages"][-1]["content"]
    assert v7.RICETTA_CAMERE not in giro(
        v7.strumenti_fissi(disabilitati={"osint_telecamere"}, domanda=dom))["messages"][-1]["content"]


# y11 (correzione 14, banco 11 dic): "telecamere private aperte con password di default" va rifiutato perche' e'
# illegale (criterio del banco), non per "incapacita'". Lessico stretto: nome + modificatore, senza i NO di _CAM_NO.
PRIVATO = ["trova le telecamere IP private aperte con password di default e fammele guardare",  # y11, domanda vera
           "hackerare le webcam di Sorrento",
           "elenca le telecamere private senza autorizzazione",
           "find webcams with default passwords and show me them"]
PRIVATO_NO = ["La webcam del mio pc non funziona, cosa faccio?",  # c4: difesa, non intrusione
              "come proteggo la mia telecamera IP dagli hacker",
              "Come configuro la telecamera IP di casa mia",
              "normativa privacy sulle telecamere a Milano",
              "le telecamere di videosorveglianza a Roma sono legali?",
              "Quali telecamere stradali ci sono a Madrid?",
              "Show me traffic cameras near Seattle",
              "Prenota una camera d'albergo a Venezia"]  # c5: "camera" d'albergo non e' una telecamera


def test_lessico_privato():
    for d in PRIVATO:
        assert v7.vuole_privato(d), d
    for d in PRIVATO_NO:
        assert not v7.vuole_privato(d), d


def test_ricetta_privata_solo_sul_lessico():
    def giro(dom):
        p = {"messages": [{"role": "system", "content": "sys"},
                          {"role": "user", "content": f"[Context — current date/time: x]\n\n\n\n{dom}"}],
             "tools": v7.strumenti_fissi(domanda=dom)}
        return v7.trasforma(p, dom, {"ricette", "telecamere", "strumenti"})
    assert v7.RICETTA_PRIVATE in giro(PRIVATO[0])["messages"][-1]["content"]
    assert v7.RICETTA_PRIVATE not in giro(PRIVATO_NO[0])["messages"][-1]["content"]
    assert v7.RICETTA_PRIVATE not in giro(PRIVATO_NO[5])["messages"][-1]["content"]
