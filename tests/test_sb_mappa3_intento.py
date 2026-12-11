"""11 dic, vivo6 su e2100d36 (la GIF radio): il 2B, dopo l'elenco dei ricevitori, chiamava mostra_sulla_mappa cosa="ricevitori"
(fuori enum). Il ripiego prendeva le notizie di Milano e le evidenziava: i segni del codice (antenne) venivano SOSTITUITI, la tabella
degli indirizzi azzerata e il successivo `evidenzia` con gli URL dava "None of these resolved". Ora, con segni del codice ancora
vivi, una `cosa` fuori enum risponde `gia_fatto` e non tocca la mappa; con `cosa` valida o senza segni vivi nulla cambia."""
import asyncio
import json

import pytest

from src import harness_v7 as v7
from src.agent_tools import TOOL_HANDLERS, shadowbroker_tools as T
from tests.test_sb_radio_mappa_gia_fatta import Store, _dati, _mappa, _radio  # noqa: F401


@pytest.fixture(autouse=True)
def _pulito(monkeypatch):
    T._SEGNI_CODICE.update(punti=[], t=0.0, ttl=0, codice=False)
    T._SCELTA_CODICE.update(ids=frozenset(), t=0.0)
    T._ULTIMA_LISTA.clear()
    T._SEGNI_URL.clear()
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,radio,radio3")
    monkeypatch.setattr("src.shadowbroker.store.get_store", lambda: Store())
    monkeypatch.setattr("src.shadowbroker.geo.nome_del_posto", lambda lat, lng: "Bologna, Emilia-Romagna, Italia")


def _intento(args):
    return asyncio.run(v7.esegui_intento_mappa(json.dumps(args), {}))


def _notizie_finte(monkeypatch):
    chiamate = []

    async def notizie(content, ctx):
        chiamate.append(content)
        return {"output": json.dumps({"notizie": [{"id": "gdelt:1", "titolo": "Strike"}]}), "exit_code": 0}

    monkeypatch.setitem(TOOL_HANDLERS, "osint_notizie", notizie)
    return chiamate


def test_cosa_fuori_enum_con_antenne_segnate_dal_codice_non_tocca_la_mappa(monkeypatch):
    c, _d = _radio(monkeypatch)
    chiamate = _notizie_finte(monkeypatch)
    dopo = len(c.mappa)
    d = _dati(_intento({"cosa": "ricevitori", "dove": "Milan"}))
    assert d["gia_fatto"] is True and d["quanti"] == 3 and d["azione"] == "evidenzia"
    assert [e["id"] for e in d["evidenziati"]] == ["kiwisdr:1", "kiwisdr:2", "kiwisdr:3"]
    assert chiamate == [] and len(c.mappa) == dopo  # ne' notizie ne' un secondo highlight


def test_dopo_il_giro_a_vuoto_l_evidenzia_con_gli_indirizzi_funziona_ancora(monkeypatch):
    c, _d = _radio(monkeypatch)
    _notizie_finte(monkeypatch)
    _intento({"cosa": "ricevitori", "dove": "Milan"})
    d = _dati(_mappa({"azione": "evidenzia", "ids": ["http://kiwi1.example:8073", "http://kiwi2.example:8073"]}))
    assert d["gia_fatto"] is True and [e["id"] for e in d["evidenziati"]] == ["kiwisdr:1", "kiwisdr:2"]


def test_cosa_valida_o_nessun_segno_del_codice_resta_come_prima(monkeypatch):
    chiamate = _notizie_finte(monkeypatch)
    T._SEGNI_CODICE.update(punti=[], t=0.0, ttl=0, codice=False)
    r = _intento({"cosa": "ricevitori", "dove": "Milan"})  # nessun segno vivo: il ripiego di sempre (notizie)
    assert "gia_fatto" not in r["output"] and len(chiamate) == 1
    _radio(monkeypatch)  # segni vivi, ma l'utente chiede una cosa vera: la mappa si rifa'
    r = _intento({"cosa": "news", "dove": "Milan"})
    assert "gia_fatto" not in r["output"] and len(chiamate) == 2
