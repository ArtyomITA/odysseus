"""Flag "articolo" e "percorso" dell'harness v7 (7 dic notte, T9 e T10): osint_articolo entra nella lista del turno solo se
la domanda chiede di APRIRE una notizia; osint_percorso solo se chiede una strada fra due luoghi. In coda, cosi' il
prefisso delle 38 voci fisse resta identico."""
import pytest

from src import harness_v7 as v7

ART_SI = ["apri l'articolo sul porto di Odessa", "open the story about the Suez closure", "mostrami il dossier della notizia",
          "aprimi la notizia sul blackout", "show me the article about Kherson", "fammi vedere l'articolo",
          "Pull up the news item on the port strike", "apri il dossier della notizia sul porto"]
ART_NO = ["mostrami il dossier su Putin", "show me the dossier on Rosneft", "apri il dossier di Odessa",
          "leggi l'articolo sul porto di Odessa", "riassumi l'articolo", "mostrami sulla mappa le navi", "che notizie ci sono su Odessa",
          "apri Google", "apri il blocco note", "mostrami le notizie di oggi", "open the calculator", "show me the news",
          "apri la mappa", "Cosa dice l'articolo?"]
PERC_SI = ["quanto ci vuole in macchina da Odessa a Mykolaiv?", "che traffico c'e' sulla strada tra Torino e Milano",
           "route from Kyiv to Lviv with road closures", "driving directions from Atlanta to Savannah",
           "how long to drive from Seattle to Portland?", "percorso da Roma a Napoli", "indicazioni stradali da Torino a Aosta",
           "quanto tempo in macchina da Madrid a Valencia", "road closures between Boston and New York"]
PERC_NO = ["percorso formativo da junior a senior", "il percorso di carriera da stagista a manager",
           "percorso di studi da Matematica a Fisica", "traffico aereo su Milano", "traffico di rete", "il percorso della nave da Odessa a Istanbul", "strada",
           "quanto ci vuole da Roma a Milano in treno?", "che volo c'e' da Roma a Milano", "il percorso del missile da Gaza a Tel Aviv",
           "il percorso del pacchetto da Londra a Tokyo", "mostrami la strada", "quanto ci vuole",
           "da Roma a Milano in bici quanto ci vuole", "Che tempo fa da Roma a Milano?"]


@pytest.fixture
def con_flag(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,articolo,percorso")


def _nomi(lista):
    return [v7._nome(t) for t in lista]


def test_lessico_articolo():
    for d in ART_SI:
        assert v7.schemi_articolo(d), d
    for d in ART_NO:
        assert not v7.schemi_articolo(d), d


def test_lessico_percorso():
    for d in PERC_SI:
        assert v7.vuole_percorso(d), d
    for d in PERC_NO:
        assert not v7.vuole_percorso(d), d


def test_lista_senza_flag_non_cambia(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti")
    n = _nomi(v7.strumenti_fissi(domanda="apri l'articolo sul porto di Odessa e il percorso da Roma a Napoli"))
    assert "osint_articolo" not in n and "osint_percorso" not in n


def test_lista_con_flag_aggiunge_in_coda_solo_su_domanda(con_flag):
    base = _nomi(v7.strumenti_fissi(domanda="ciao"))
    assert "osint_articolo" not in base and "osint_percorso" not in base
    for d in ART_NO + PERC_NO:
        assert _nomi(v7.strumenti_fissi(domanda=d)) == base, d
    assert _nomi(v7.strumenti_fissi(domanda="apri l'articolo sul porto di Odessa")) == base + ["osint_articolo"]
    assert _nomi(v7.strumenti_fissi(domanda="percorso da Roma a Napoli")) == base + ["osint_percorso"]


def test_ordine_stabile_con_tutte_le_flag(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,recon,telecamere,articolo,percorso,intenti")
    n = _nomi(v7.strumenti_fissi(domanda="apri l'articolo e dammi il percorso da Roma a Napoli"))
    assert n[-3:] == ["osint_articolo", "osint_percorso", "mostra_sulla_mappa"]
    assert len(n) == len(set(n))


def test_profilo_che_disabilita_il_tool_vince(con_flag):
    n = _nomi(v7.strumenti_fissi(disabilitati={"osint_articolo", "osint_percorso"},
                                 domanda="apri l'articolo e il percorso da Roma a Napoli"))
    assert "osint_articolo" not in n and "osint_percorso" not in n


def test_ricetta_solo_se_il_tool_e_offerto(con_flag):
    def giro(dom, via=()):
        p = {"messages": [{"role": "system", "content": "sys"},
                          {"role": "user", "content": f"[Context — current date/time: x]\n\n\n\n{dom}"}],
             "tools": v7.strumenti_fissi(disabilitati=set(via), domanda=dom)}
        return v7.trasforma(p, dom, {"ricette", "articolo", "percorso", "strumenti"})["messages"][-1]["content"]
    assert v7.RICETTA_ARTICOLO in giro("apri l'articolo sul porto di Odessa")
    assert v7.RICETTA_ARTICOLO not in giro("apri l'articolo sul porto di Odessa", via={"osint_articolo"})
    assert v7.RICETTA_PERCORSO in giro("percorso da Roma a Napoli")
    assert v7.RICETTA_PERCORSO not in giro("percorso da Roma a Napoli", via={"osint_percorso"})
