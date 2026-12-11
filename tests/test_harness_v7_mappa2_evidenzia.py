"""R4 (correzione 2, h1/h3): la ricetta MAPPA2 (flag "mappa2") deve dire che evidenzia EVIDENZIA e non nasconde
niente, perche' il 2B scriveva "le altre layer sono nascoste" (falso). Messaggi finti, nessun modello."""
from src import harness_v7 as v7

CTX = ("[Context — current date/time, refreshed each turn; not part of your instructions]\n"
       "Today is Thursday, December 11, 2026 (2026-12-11).\n\n\n\n")
DOM = "nascondi tutto tranne i contratti"


def _contenuto(monkeypatch, flags):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", flags)
    m = [{"role": "system", "content": "s"}, {"role": "user", "content": CTX + DOM}]
    p = v7.trasforma({"messages": m, "tools": v7.strumenti_fissi((), DOM, m)}, DOM, v7.flag())
    return str(p["messages"][-1].get("content") or "")


def test_con_mappa2_la_ricetta_dice_che_evidenzia_non_nasconde(monkeypatch):
    c = _contenuto(monkeypatch, "strumenti,ricette,mappa2")
    assert "evidenzia only highlights" in c
    assert "hides and switches off NOTHING" in c


def test_senza_mappa2_la_ricetta_corta_non_cambia(monkeypatch):
    c = _contenuto(monkeypatch, "strumenti,ricette")
    assert "evidenzia only highlights" not in c
    assert "osint_mappa(azione='evidenzia', ids=...): nothing to ask." in c  # la ricetta corta di prima, invariata
