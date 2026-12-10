"""Flag "sar3" (VERIFICA U68-U71, U85, U86; LEAD #1341 a): il verbo della domanda radar decide quali azioni di osint_sar il modello puo'
chiamare (enum dello schema offerto) e quale riga lo guida. Spento, schema e ricette sono quelli di prima. Messaggi finti, nessun modello."""
import copy

import pytest

from src import harness_v7 as v7
from src.shadowbroker.schemi import OSINT_TOOL_SCHEMAS

CTX = "[Context — current date/time, refreshed each turn; not part of your instructions]\nToday is Wednesday, December 10, 2026 (2026-12-10).\n\n\n\n"
FL = {"ricette", "sar", "sar3"}
SAR = next(s for s in OSINT_TOOL_SCHEMAS if v7._nome(s) == "osint_sar")
TUTTE = SAR["function"]["parameters"]["properties"]["azione"]["enum"]


def _payload(dom):
    return {"messages": [{"role": "system", "content": "s"}, {"role": "user", "content": CTX + dom}],
            "tools": [copy.deepcopy(SAR)]}


def _enum(p):
    return p["tools"][0]["function"]["parameters"]["properties"]["azione"]["enum"]


def _testo(p):
    return " ".join(str(m.get("content")) for m in p["messages"])


@pytest.mark.parametrize("dom,azioni", [
    ("Tieni d'occhio col radar il porto di Odessa", {"aree", "aggiungi_area", "sorveglia"}),  # U68
    ("Smetti di guardare Odessa col radar", {"aree", "rimuovi_area"}),  # U69
    ("Avvisami se compare un'anomalia radar vicino a Kherson", {"aree", "aggiungi_area", "sorveglia"}),  # U70
    ("Portami sull'area radar di Odessa", {"aree", "centra"}),  # U71
    ("Il radar copre il porto di Odessa, o e' fuori orbita?", {"aree", "copertura", "scene"}),  # U85
    ("Che zone radar stai sorvegliando?", {"aree"}),  # U86 (prima del verbo "sorveglia")
    ("Keep an eye on Odessa with the radar", {"aree", "aggiungi_area", "sorveglia"}),
    ("Stop watching Odessa on the radar", {"aree", "rimuovi_area"}),
    ("Which radar areas are you watching?", {"aree"}),
    ("Does the SAR radar cover Odessa?", {"aree", "copertura", "scene"}),
    ("Take me to the SAR area of Odessa", {"aree", "centra"}),
])
def test_il_verbo_restringe_le_azioni(dom, azioni):
    p = v7.trasforma(_payload(dom), dom, FL)
    assert set(_enum(p)) == azioni, (dom, _enum(p))
    assert [a for a in TUTTE if a in azioni] == _enum(p)  # stesso ordine dello schema


@pytest.mark.parametrize("dom", [
    "Cosa vede il radar satellitare vicino a Odessa?",
    "Anomalie SAR a Kherson",
    "Il radar satellitare funziona?",
    "E vicino a Odessa ce ne sono?",
])
def test_senza_verbo_lo_schema_resta_intero(dom):
    p = v7.trasforma(_payload(dom), dom, FL)
    assert _enum(p) == TUTTE and not any(riga in _testo(p) for _rx, _az, riga in v7._SAR3)


@pytest.mark.parametrize("dom", [  # REVISORE #1367: il verbo e' un sostantivo o un participio, la domanda e' di LETTURA e 'anomalie' deve restare
    "Ci sono anomalie radar nell'ultimo monitoraggio di Kherson?",
    "Ci sono allerte e anomalie radar a Kherson?",
    "Ci sono avvisi di anomalie radar a Kherson?",
    "Anomalie SAR nel watch list di Kherson",
    "Anomalie radar a Gaza: edifici cancellati?",
    "Quali anomalie radar a Gaza hanno eliminato i palazzi?",
    "Is there an alert on the radar for Kherson?",
    "Quali anomalie radar sono state cancellate a Kherson?",  # REVISORE #1371: il participio plurale in -te non e' un imperativo
    "Quali anomalie radar sono state eliminate a Kherson?",
    "Quali anomalie radar sono state monitorate a Kherson?",
    "Ci sono anomalie radar sorvegliate o avvisate a Kherson?",
])
def test_un_sostantivo_non_e_un_verbo_e_le_anomalie_restano(dom):
    p = v7.trasforma(_payload(dom), dom, FL)
    assert _enum(p) == TUTTE and not any(riga in _testo(p) for _rx, _az, riga in v7._SAR3), (dom, _enum(p))


@pytest.mark.parametrize("dom,azioni", [  # le forme verbali di prima restano, con le nuove desinenze
    ("Monitora Kherson col radar", {"aree", "aggiungi_area", "sorveglia"}),
    ("Puoi sorvegliare Kherson col radar?", {"aree", "aggiungi_area", "sorveglia"}),
    ("Allertami se il radar vede qualcosa a Kherson", {"aree", "aggiungi_area", "sorveglia"}),
    ("Alert me if the radar sees anything near Kherson", {"aree", "aggiungi_area", "sorveglia"}),
    ("Please watch Kherson with the radar", {"aree", "aggiungi_area", "sorveglia"}),
    ("Cancella la zona radar di Odessa", {"aree", "rimuovi_area"}),
    ("Elimina l'area radar di Odessa", {"aree", "rimuovi_area"}),
])
def test_le_forme_verbali_restano(dom, azioni):
    assert set(_enum(v7.trasforma(_payload(dom), dom, FL))) == azioni


def test_anomalie_resta_se_la_domanda_le_chiede_anche():  # D3: due cose in una frase
    dom = "Mostrami le anomalie radar di Odessa e dimmi se il radar copre l'area"
    assert set(_enum(v7.trasforma(_payload(dom), dom, FL))) == {"aree", "copertura", "scene", "anomalie"}


def test_la_sorveglianza_non_porta_anomalie():
    dom = "Avvisami se compare un'anomalia radar vicino a Kherson"
    assert "anomalie" not in _enum(v7.trasforma(_payload(dom), dom, FL))


def test_la_riga_guida_il_verbo_e_dice_che_zero_anomalie_non_e_copertura():
    dom = "Il radar copre il porto di Odessa, o e' fuori orbita?"
    t = _testo(v7.trasforma(_payload(dom), dom, FL))
    assert "Never say covered, not covered or out of orbit from a list of anomalies, zero included" in t
    dom = "Smetti di guardare Odessa col radar"
    assert "rimuovi_area" in _testo(v7.trasforma(_payload(dom), dom, FL))


def test_flag_spento_non_cambia_nulla():
    dom = "Tieni d'occhio col radar il porto di Odessa"
    p = v7.trasforma(_payload(dom), dom, FL - {"sar3"})
    assert _enum(p) == TUTTE and not any(riga in _testo(p) for _rx, _az, riga in v7._SAR3)


def test_senza_osint_sar_non_aggiunge_la_riga():
    dom = "Tieni d'occhio col radar il porto di Odessa"
    p = _payload(dom)
    p["tools"] = []
    assert not any(riga in _testo(v7.trasforma(p, dom, FL)) for _rx, _az, riga in v7._SAR3)


def test_idempotente_ai_giri_dopo_il_primo():
    dom = "Il radar copre il porto di Odessa, o e' fuori orbita?"
    p1 = v7.trasforma(_payload(dom), dom, FL)
    p2 = v7.trasforma(p1, dom, FL)
    assert _enum(p2) == _enum(p1) and _testo(p2) == _testo(p1)
