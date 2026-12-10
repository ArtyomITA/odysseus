"""osint_mappa livelli: solo nomi di strato noti vanno a set_layers (VERIFICA #1673, caso h1).

"Nascondi tutto tranne i contratti": il modello passava gli id dei contratti (`appalti:bbf7c2`) come strati e, con
"solo questi", il cruscotto spegneva gli strati veri dell'operatore. Qui il client e' finto e registra i comandi: si
verifica che un nome che non e' uno strato non arrivi a set_layers e che l'esito lo dica.
"""

import json
import os
import re

import pytest

from src.agent_tools import shadowbroker_tools as T


class ClienteFinto:
    def __init__(self, risposte=None):
        self.chiamate = []
        self.override = []
        self._risposte = risposte or {}

    def comando(self, cmd, args=None, timeout=None):
        self.chiamate.append((cmd, args or {}))
        return self._risposte.get(cmd, {"ok": True})

    def accendi_livelli_server(self, livelli, ttl_s=300.0):
        self.override.append((dict(livelli), ttl_s))
        return {"ok": True, "overrides": dict(livelli), "ignored": []}


@pytest.fixture
def mappa(monkeypatch):
    def _fai(cliente):
        monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: cliente)
        return T.MappaTool()
    return _fai


def _dati(esito):
    assert esito.get("exit_code") == 0, esito
    return json.loads(esito["output"])


def _set_layers(c):
    return [a for cmd, a in c.chiamate if cmd == "set_layers"]


# -- solo non-strati: nessun cambio di stato ----------------------------------

@pytest.mark.parametrize("nomi", [
    ["appalti:bbf7c2", "appalti:1a2b3c"],
    ["gdelt:32e4e3"],
    ["contratti"],
    ["tutti i contratti"],
    "appalti:bbf7c2, appalti:99aa",
])
def test_solo_non_strati_nessuna_chiamata_e_nessun_cambio(mappa, nomi):
    c = ClienteFinto()
    r = mappa(c).run({"azione": "livelli", "accendi": nomi}, {})
    assert r["exit_code"] == 1
    assert c.chiamate == [] and c.override == []      # nemmeno get_view_state: la mappa non si tocca
    for parte in ("non e' uno strato", "I contratti non sono strati", "azione='evidenzia'", "NESSUN cambio"):
        assert parte in r["error"]


def test_il_caso_h1_con_solo_questi_esplicito(mappa):
    c = ClienteFinto()
    r = mappa(c).run({"azione": "livelli", "accendi": ["appalti:bbf7c2"], "solo_questi": True}, {})
    assert r["exit_code"] == 1 and _set_layers(c) == []


def test_alias_mostra_solo_con_id(mappa):
    c = ClienteFinto()
    r = mappa(c).run({"azione": "mostra_solo", "solo": ["appalti:bbf7c2"]}, {})
    assert r["exit_code"] == 1 and c.chiamate == []


def test_spegni_solo_non_strati_nessuna_chiamata(mappa):
    c = ClienteFinto()
    r = mappa(c).run({"azione": "livelli", "spegni": ["appalti:bbf7c2"]}, {})
    assert r["exit_code"] == 1 and c.chiamate == []


def test_nomi_scartati_elencati_il_resto_contato(mappa):
    c = ClienteFinto()
    r = mappa(c).run({"azione": "livelli", "accendi": [f"appalti:{i:04x}" for i in range(8)]}, {})
    assert "'appalti:0000'" in r["error"] and "'appalti:0005'" in r["error"]
    assert "'appalti:0006'" not in r["error"] and "e altri 2" in r["error"]   # cosa resta fuori e' detto


# -- nomi misti: i validi passano, gli altri si dicono, "solo questi" non spegne ------------------------

def test_misti_accende_i_validi_e_non_spegne_il_resto(mappa):
    c = ClienteFinto(risposte={"get_view_state": {"layers_on": ["flights", "military", "ships_cargo"]}})
    d = _dati(mappa(c).run({"azione": "livelli", "accendi": ["ships", "appalti:bbf7c2"]}, {}))
    (args,) = _set_layers(c)
    assert args == {"on": ["ships"], "off": [], "solo": False}
    assert d["accesi"] == ["ships"] and d["non_strati"] == ["appalti:bbf7c2"]
    assert "NOT layers" in d["leggi_cosi"] and "evidenzia" in d["leggi_cosi"] and "cancelled" in d["leggi_cosi"]
    assert d["cambio"]["si_spengono"] == []            # il diff dice la stessa cosa del comando


def test_misti_anche_se_solo_questi_e_esplicito(mappa):
    c = ClienteFinto()
    mappa(c).run({"azione": "livelli", "accendi": ["ships", "gdelt:abc"], "solo_questi": True}, {})
    assert _set_layers(c)[0]["solo"] is False


def test_accendi_non_strati_e_spegni_valido_spegne_solo_quello(mappa):
    c = ClienteFinto()
    d = _dati(mappa(c).run({"azione": "livelli", "accendi": ["appalti:1"], "spegni": ["military_flights"]}, {}))
    assert _set_layers(c) == [{"on": [], "off": ["military_flights"], "solo": False}]
    assert d["non_strati"] == ["appalti:1"]


def test_spegni_misto_non_annulla_solo_questi_degli_accesi(mappa):
    """Lo scarto e' fra gli spegni: il 'solo questi' degli accesi validi resta com'e', e il testo non dice 'cancelled'."""
    c = ClienteFinto()
    d = _dati(mappa(c).run({"azione": "livelli", "accendi": ["ships"], "spegni": ["appalti:1"],
                            "solo_questi": True}, {}))
    assert _set_layers(c)[0]["solo"] is True and d["non_strati"] == ["appalti:1"]
    assert "cancelled" not in d["leggi_cosi"]


# -- nomi validi: come prima ----------------------------------------------------------------------

def test_validi_invariati(mappa):
    c = ClienteFinto()
    d = _dati(mappa(c).run({"azione": "livelli", "accendi": ["military_flights", "gdelt"]}, {}))
    assert _set_layers(c) == [{"on": ["military_flights", "gdelt"], "off": [], "solo": True}]
    assert "non_strati" not in d and "NOT layers" not in d["leggi_cosi"]


def test_chiavi_delle_caselle_e_maiuscole_passano(mappa):
    c = ClienteFinto()
    mappa(c).run({"azione": "livelli", "accendi": ["Military", " SHIPS ", "ships"]}, {})
    assert _set_layers(c)[0]["on"] == ["military", "ships"]      # minuscolo, senza doppioni


def test_stringa_con_virgole_di_nomi_validi(mappa):
    c = ClienteFinto()
    mappa(c).run({"azione": "livelli", "accendi": "ships, gdelt"}, {})
    assert _set_layers(c)[0]["on"] == ["ships", "gdelt"]


def test_senza_nomi_errore_come_prima(mappa):
    r = mappa(ClienteFinto()).run({"azione": "livelli"}, {})
    assert "indica quali accendere o spegnere" in r["error"]


# -- il vocabolario non si allontana dal cruscotto -------------------------------------------------

def test_i_nomi_dello_schema_dei_server_e_dei_preset_sono_noti():
    from src.shadowbroker.schemi import OSINT_TOOL_SCHEMAS, PRESET_MAPPA
    descr = next(t["function"]["description"] for t in OSINT_TOOL_SCHEMAS if t["function"]["name"] == "osint_mappa")
    elenco = descr.split("Layer names:")[1].split(".\n")[0]
    schema = {n.strip(" .\n") for n in elenco.split(",") if n.strip(" .\n")}
    assert len(schema) >= 15
    nomi = set(T._LIVELLI_SERVER) | {n for v in PRESET_MAPPA.values() for n in v} | T._LIVELLI_SEMPRE | schema
    mancanti = sorted(n for n in nomi if n not in T._STRATI_NOTI)
    assert mancanti == []


_TS = os.environ.get("SB_AGENT_LAYER_MAP", "D:/assistenteeee/shadowbroker/frontend/src/lib/agentLayerMap.ts")


@pytest.mark.skipif(not os.path.isfile(_TS), reason="agentLayerMap.ts di ShadowBroker non presente su questo computer")
def test_ogni_nome_di_agentLayerMap_e_noto():
    testo = open(_TS, encoding="utf-8").read()
    blocco = testo.split("const MAP", 1)[1].split("};", 1)[0]
    nomi = set()
    for chiave, valori in re.findall(r"^\s*(\w+):\s*\[([^\]]*)\]", blocco, re.M):
        nomi.add(chiave)
        nomi |= set(re.findall(r"'([^']+)'", valori))
    assert len(nomi) > 40                              # il parser ha letto davvero la tabella
    mancanti = sorted(n for n in nomi if n not in T._STRATI_NOTI)
    assert mancanti == [], f"strati nuovi in agentLayerMap.ts da aggiungere a _STRATI_NOTI: {mancanti}"
    sempre = set(re.findall(r"'([^']+)'", testo.split("AGENT_LAYER_ALWAYS", 1)[1]))
    assert sempre <= T._STRATI_NOTI
