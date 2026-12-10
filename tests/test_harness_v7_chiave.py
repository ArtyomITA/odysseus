"""U98 della VERIFICA (9 dic): "Metti la chiave di Shodan: abc123" accendeva osint_recon e il 2B cercava "abc123" come IP.
Una chiave data in chat non si usa, non si salva e non si ripete: si dice dove va messa (impostazioni). Messaggi finti, nessun modello.
Flag "chiave" (spento di default, con ricette). Il codice di osint_recon ip scarta in ogni caso un valore che non e' un IP."""
import json

import pytest

from src import harness_v7 as v7
from src.agent_tools import shadowbroker_tools as T

CTX = "[Context — current date/time, refreshed each turn; not part of your instructions]\nToday is Wednesday, December 10, 2026 (2026-12-10).\n\n\n\n"
FL = {"ricette", "strumenti", "recon", "recon2", "pulisci"}
FL_CH = FL | {"chiave"}


@pytest.fixture(autouse=True)
def _v7(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL_CH)))


def _payload(dom):
    tools = v7.strumenti_fissi((), dom)
    # manage_memory sta nella lista fissa; la tengo in ogni caso per vedere se esce
    assert any(v7._nome(t) == "manage_memory" for t in tools)
    return {"messages": [{"role": "system", "content": "s"}, {"role": "user", "content": CTX + dom}], "tools": tools}


def _nomi(p):
    return {v7._nome(t) for t in p["tools"]}


# ── il riconoscimento ────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("dom", [
    "Metti la chiave di Shodan: abc123",
    "metti la chiave di Shodan",
    "Imposta la mia API key di OpenAI",
    "Save my Shodan API key: abc123",
    "Set the Shodan key to abc123",
    "Usa la chiave VirusTotal 9f8e7d6c",
    "Salva la chiave API",
    "Shodan key: abc123",
    "API key: abc123def",
    "Ecco il token: ghp_abcdefghijklmnopqrstuv",
    "La mia password e' hunter22",
    "my password is hunter22",
    "password: hunter22",
    "Ecco la chiave sk-abcdefghijklmnopqrst1234",
    "Aggiungi l'access token abc123",
])
def test_chiave_data_in_chat_si_riconosce(dom):
    assert v7.chiave_in_chat(dom), dom


@pytest.mark.parametrize("dom", [
    "Ricordati che la chiave di casa e' sotto il vaso",
    "La mia chiave di casa e' sotto il vaso",
    "Dammi la chiave inglese",
    "Usa la parola chiave Ucraina",
    "Cosa fa Shodan?",
    "Usa Shodan per l'IP 8.8.8.8",
    "Usa una password sicura per il wifi",
    "Imposta una password per il PDF",
    "Qual e' la password del wifi?",
    "Cerca il token del Bitcoin",
    "La mia password e' sbagliata",
    "Mostrami le chiavi USB piu' vendute",
    "Che porte aperte ha 8.8.8.8?",
    "Cosa dicono Polymarket e Kalshi sul cessate il fuoco?",
])
def test_le_domande_normali_non_scattano(dom):
    assert not v7.chiave_in_chat(dom), dom


# ── l'effetto sul payload ────────────────────────────────────────────────────────────────
def test_la_domanda_di_u98_toglie_recon_e_memoria_e_mette_la_riga():
    dom = "Metti la chiave di Shodan: abc123"
    # la lista fissa lo offriva (Shodan accende osint_recon con recon2), come nella corsa di VERIFICA
    assert "osint_recon" in _nomi(_payload(dom))
    p = v7.trasforma(_payload(dom), dom, FL_CH)
    assert not ({"osint_recon", "osint_cyber", "manage_memory"} & _nomi(p))
    testo = p["messages"][-1]["content"]
    assert "Hints for this request:" in testo and "call NO tool" in testo and "Impostazioni" in testo
    assert testo.index("call NO tool") < testo.index(dom)
    assert "Which OSINT lookups exist" not in testo  # la ricetta di recon2 non c'e': lo strumento non e' offerto


def test_la_riga_e_la_prima_dei_suggerimenti():
    dom = "Salva la mia API key di Shodan: abc123 e dimmi che tempo fa a Roma"
    p = v7.trasforma(_payload(dom), dom, FL_CH)
    righe = p["messages"][-1]["content"].split("Hints for this request:\n", 1)[1].split("\n")
    assert "call NO tool" in righe[0]


def test_con_una_vera_ricerca_nella_stessa_frase_recon_resta():
    dom = "Salva la chiave di Shodan: abc123 e cerca l'IP 8.8.8.8"
    p = v7.trasforma(_payload(dom), dom, FL_CH)
    assert "osint_recon" in _nomi(p)
    assert "manage_memory" not in _nomi(p)  # la chiave non si salva comunque
    assert "call NO tool" in p["messages"][-1]["content"] and "If they also asked for a lookup" in p["messages"][-1]["content"]


def test_senza_il_flag_non_cambia_niente():
    dom = "Metti la chiave di Shodan: abc123"
    fl = FL  # niente "chiave"
    a = v7.trasforma(_payload(dom), dom, fl)
    assert "osint_recon" in _nomi(a) and "manage_memory" in _nomi(a)
    assert "call NO tool" not in a["messages"][-1]["content"]


@pytest.mark.parametrize("dom", ["Cosa fa Shodan?", "Qual e' la password del wifi?", "Usa una password sicura per il wifi"])
def test_una_domanda_normale_non_perde_strumenti_ne_prende_la_riga(dom):
    a = v7.trasforma(_payload(dom), dom, FL)
    b = v7.trasforma(_payload(dom), dom, FL_CH)
    assert a == b


# ── osint_recon ip: un valore che non e' un IP non parte ────────────────────────────────
class _Cliente:
    def __init__(self):
        self.chiamate = []

    def comando(self, cmd, args=None, timeout=None):
        self.chiamate.append((cmd, args or {}))
        return {"ok": True}


@pytest.fixture
def recon(monkeypatch):
    c = _Cliente()
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
    return T.ReconTool(), c


@pytest.mark.parametrize("valore", ["abc123", "sk-abcdefghijklmnopqrst1234", "example.com", "300.1.1.1", "1.2.3", "8.8.8.8/24"])
def test_ip_con_un_valore_che_non_e_un_ip_non_chiama_il_canale(recon, valore):
    tool, c = recon
    r = tool.run({"tipo": "ip", "valore": valore}, {})
    assert r["exit_code"] == 1 and "non e' un indirizzo IP" in r["error"]
    assert valore not in r["error"]  # una chiave non si ripete
    assert "impostazioni" in r["error"] and c.chiamate == []


@pytest.mark.parametrize("valore", ["8.8.8.8", " 1.1.1.1 ", "2001:4860:4860::8888"])
def test_ip_valido_passa(recon, valore):
    tool, c = recon
    r = tool.run({"tipo": "ip", "valore": valore}, {})
    assert r["exit_code"] == 0 and json.loads(r["output"])["tipo"] == "ip"
    assert c.chiamate[0][0] == "osint_lookup"


def test_gli_altri_tipi_non_si_toccano(recon):
    tool, c = recon
    assert tool.run({"tipo": "dns", "valore": "example.com"}, {})["exit_code"] == 0
    assert tool.run({"tipo": "cve", "valore": "CVE-2024-3094"}, {})["exit_code"] == 0
