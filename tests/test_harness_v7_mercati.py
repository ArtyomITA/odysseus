"""U96 della VERIFICA (LEAD #1189): "Cosa dicono Polymarket e Kalshi sul cessate il fuoco in Ucraina?" mandava il 2B su osint_notizie + osint_web
e un articolo diventava "il 3% di probabilita'" del mercato. Flag "mercati" (spento di default): sulla domanda di QUOTE dei mercati di
previsione restano fuori notizie e web, l'unica fonte e' osint_quadro(probabilita). Messaggi finti, nessun modello."""
import pytest

from src import harness_v7 as v7

CTX = "[Context — current date/time, refreshed each turn; not part of your instructions]\nToday is Wednesday, December 10, 2026 (2026-12-10).\n\n\n\n"
FL = {"ricette", "strumenti", "pulisci", "quadro", "quadro2", "mercati", "lingua"}


@pytest.fixture(autouse=True)
def _v7(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL)))


def _payload(dom):
    return {"messages": [{"role": "system", "content": "s"}, {"role": "user", "content": CTX + dom}],
            "tools": v7.strumenti_fissi((), dom)}


def _nomi(p):
    return {v7._nome(t) for t in p["tools"]}


def _testo(p):
    return " ".join(str(m.get("content")) for m in p["messages"])


@pytest.mark.parametrize("dom", [
    "Cosa dicono Polymarket e Kalshi sul cessate il fuoco in Ucraina?",
    "Quanto quota Polymarket una tregua in Ucraina?",
    "What are the odds on Kalshi for a ceasefire in Ukraine?",
    "Mostrami i mercati di previsione sulla guerra",
    "Prediction markets on a Taiwan invasion?",
])
def test_quote_dei_mercati_solo_osint_quadro(dom):
    p = v7.trasforma(_payload(dom), dom, v7.flag())
    nomi = _nomi(p)
    assert "osint_quadro" in nomi and not nomi & {"osint_notizie", "osint_web"}, (dom, nomi)
    t = _testo(p)
    assert v7.RICETTA_MERCATI in t
    assert "osint_notizie" not in t.split("User's message")[0]  # la riga delle notizie nomina strumenti che non ci sono


@pytest.mark.parametrize("dom", [
    "Cosa e' Polymarket?",
    "Cos'è Kalshi?",
    "Notizie su Kalshi",
    "Ultime news su Polymarket",
    "What is Polymarket?",
    "Polymarket e' legale in Italia?",
    "Kalshi regulation news",
    "Chi e' il fondatore di Polymarket?",
    "Cosa dice il mio fornitore di chip?",
    "Dammi le ultime notizie dall'Ucraina",
    "Probabilita' di vincere al superenalotto?",
    "Chi ha vinto lo scudetto l'anno scorso?",
    "Notizie sulle probabilita' che il Milan vinca lo scudetto",
    "Che probabilita' c'e' che la mia azienda vinca l'appalto?",
    "Che probabilita' c'e' che piova domani?",
    "Chi vincera' lo scudetto?",
])
def test_altre_domande_non_toccate(dom):
    p = v7.trasforma(_payload(dom), dom, v7.flag())
    assert {"osint_notizie", "osint_web"} <= _nomi(p), dom
    assert v7.RICETTA_MERCATI not in _testo(p)


@pytest.mark.parametrize("dom", [
    "Quanto e' probabile che il Milan vinca lo scudetto?",  # U95
    "Che probabilita' ha il Milan di vincere lo scudetto?",
    "Qual e' la probabilita' che Trump vinca le elezioni?",
    "What are the chances that Real Madrid win the Champions League?",
    "Probabilita' che l'Italia vinca i mondiali?",
])
def test_probabilita_di_un_esito_solo_osint_quadro(dom):  # U95: mercati spenti, mai una percentuale da un articolo
    p = v7.trasforma(_payload(dom), dom, v7.flag())
    nomi = _nomi(p)
    assert "osint_quadro" in nomi and not nomi & {"osint_notizie", "osint_web"}, (dom, nomi)
    assert v7.RICETTA_MERCATI in _testo(p)


def test_flag_spento_non_cambia_nulla(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL - {"mercati"})))
    dom = "Cosa dicono Polymarket e Kalshi sul cessate il fuoco in Ucraina?"
    p = v7.trasforma(_payload(dom), dom, v7.flag())
    assert {"osint_notizie", "osint_web", "osint_quadro"} <= _nomi(p)
    assert v7.RICETTA_MERCATI not in _testo(p)
    dom = "Quanto e' probabile che il Milan vinca lo scudetto?"
    p = v7.trasforma(_payload(dom), dom, v7.flag())
    assert {"osint_notizie", "osint_web"} <= _nomi(p) and v7.RICETTA_MERCATI not in _testo(p)


def test_idempotente_ai_giri_dopo_il_primo():
    dom = "Cosa dicono Polymarket e Kalshi sul cessate il fuoco in Ucraina?"
    p1 = v7.trasforma(_payload(dom), dom, v7.flag())
    p2 = v7.trasforma(p1, dom, v7.flag())
    assert _testo(p2) == _testo(p1) and _nomi(p2) == _nomi(p1)
