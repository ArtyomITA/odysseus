"""osint_cyber: con il feed vero (~100 C2 da 230 caratteri) la risposta sforava il tetto e `tutto` non arrivava mai alle
CVE (7 dic, T7). Ora il codice conta sul feed intero e consegna pochi esempi."""
import json

import pytest

from src.agent_tools import shadowbroker_tools as T


def _c2(n=100):
    famiglie = ["Emotet", "QakBot", "Cobalt Strike"]
    return {"threats": [{"id": f"feodo-{i}", "lat": 1.0, "lng": 2.0, "ip": f"10.0.{i // 250}.{i % 250}", "port": 0,
                         "malware": famiglie[i % 3], "status": "online" if i % 10 == 0 else "offline",
                         "first_seen": "2022-06-04 21:24:53", "last_online": f"2026-03-{(i % 28) + 1:02d}",
                         "country": "US" if i % 4 else "DE", "threat_type": "botnet_c2",
                         "source": "abuse.ch Feodo Tracker"} for i in range(n)],
            "total": n, "timestamp": "2026-12-07T05:00:00"}


KEV = {"threats": [{"id": f"CVE-2026-{i}", "name": f"Vuln {i}", "vendor": "V", "product": "P", "severity": "HIGH",
                    "date": f"2026-12-{(i % 7) + 1:02d}", "due": "2026-12-28", "source": "CISA KEV"} for i in range(40)],
       "stats": {}}
RISCHIO = {"countries": [{"code": c, "risk_score": s, "risk_level": "HIGH", "tags": ["x"]}
                         for c, s in (("IT", 20), ("UA", 94.7), ("YE", 88), ("PS", 90), ("SO", 87), ("FR", 12),
                                      ("SD", 85), ("MM", 80), ("SY", 79), ("AF", 78))]}


class Cliente:
    def http_get(self, path, params=None, timeout=None):
        return {"/api/malware": _c2(), "/api/cyber-threats": KEV, "/api/country-risk": RISCHIO}[path]


@pytest.fixture
def cyber(monkeypatch):
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: Cliente())
    return T.CyberTool()


def _vai(cyber, azione):
    r = cyber.run({"azione": azione}, {})
    assert r["exit_code"] == 0, r
    assert "TAGLIATO" not in r["output"]
    return json.loads(r["output"])


def test_malware_conta_sul_feed_intero_e_da_pochi_esempi(cyber):
    d = _vai(cyber, "malware")["dati"]
    assert d["totale"] == 100 and d["online"] == 10
    assert sum(d["per_paese"].values()) == 100 and d["per_paese"]["US"] == 75
    assert sum(d["per_famiglia"].values()) == 100
    assert len(d["esempi"]) == 10
    assert all(e["status"] == "online" for e in d["esempi"])  # prima i server online
    assert set(d["esempi"][0]) == set(T._CAMPI_C2)  # niente lat/lng/id/first_seen


def test_malware_risposta_corta(cyber):
    assert len(cyber.run({"azione": "c2"}, {})["output"]) < 5000


def test_vulnerabilita_piu_recenti_prima(cyber):
    d = _vai(cyber, "kev")["dati"]
    assert d["totale"] == 40 and len(d["piu_recenti"]) == 10
    date = [v["date"] for v in d["piu_recenti"]]
    assert date == sorted(date, reverse=True)


def test_rischio_paese_i_piu_alti(cyber):
    d = _vai(cyber, "rischio_paese")["dati"]
    assert [p["code"] for p in d["piu_a_rischio"][:3]] == ["UA", "PS", "YE"] and d["totale_paesi"] == 10


def test_tutto_arriva_fino_alle_tre_fonti(cyber):
    d = _vai(cyber, "tutto")
    assert d["malware"]["totale"] == 100 and len(d["malware"]["esempi"]) == 5
    assert d["vulnerabilita"]["totale"] == 40 and len(d["vulnerabilita"]["piu_recenti"]) == 5
    assert len(d["rischio_paese"]["piu_a_rischio"]) == 5
    assert len(cyber.run({"azione": "tutto"}, {})["output"]) < 6000


def test_feed_vuoto_non_rompe(monkeypatch):
    class Vuoto:
        def http_get(self, path, params=None, timeout=None):
            return {"threats": [], "total": 0, "timestamp": None}
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: Vuoto())
    d = json.loads(T.CyberTool().run({"azione": "malware"}, {})["output"])["dati"]
    assert d["totale"] == 0 and d["esempi"] == [] and d["per_paese"] == {}
