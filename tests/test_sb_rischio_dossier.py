"""U88 (VERIFICA T27 chunk 3), M9 lotto 2: il dossier di una regione senza segnali non e' "rischio medio-basso" e i grappoli
herding di altri posti non sono della regione. Client finto, niente rete."""
import copy
import json

from src.agent_tools import shadowbroker_tools as T


class Finto:
    def __init__(self, risposte):
        self.risposte = risposte

    def comando(self, nome, args=None, timeout=None):
        return copy.deepcopy(self.risposte[nome])


def _dossier(regione, rischio=0.15, segnali=(), grappoli=()):
    return {"region": regione, "current_risk": rischio,
            "domain_risks": {"financial": rischio, "unrest": rischio, "conflict": rischio},
            "recent_signals": list(segnali), "contagion_risk": 0.0, "herding_clusters": list(grappoli),
            "interpretation": "Baseline risk - no strong costly-signal cluster detected.", "scenarios": []}


GRAPPOLI = [{"cluster_id": 0, "size": 2, "members": ["32.43,53.69", "global"], "mean_risk": 0.2873, "regions": ["32.43,53.69"]},
            {"cluster_id": 1, "size": 2, "members": ["46.23,2.21", "sudan"], "mean_risk": 0.2873, "regions": ["46.23,2.21"]}]


def _leggi(monkeypatch, regione, dossier, flag="strumenti,rischio,rischio2"):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", flag)
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: Finto({"gt_dossier": dossier}))
    r = T.RischioTool().run({"azione": "dossier", "regione": regione}, {})
    assert r.get("exit_code") == 0, r
    return json.loads(r["output"])


def test_senza_segnali_il_numero_e_il_valore_di_partenza_e_i_grappoli_non_sono_suoi(monkeypatch):
    d = _leggi(monkeypatch, "Sudan", _dossier("sudan", grappoli=GRAPPOLI[:1]))
    assert "NO data on this region" in d["leggi_cosi"] and "never call it low, medium-low or moderate" in d["leggi_cosi"]
    assert "osint_rischio azione='classifica'" in d["leggi_cosi"]
    assert d["dossier"]["herding_clusters"][0]["della_regione"] is False
    assert d["dossier"]["herding_clusters"][0]["members"] == ["32.43,53.69", "global"]  # il dato resta intero
    assert "not of this region" in d["leggi_cosi"]


def test_un_grappolo_che_contiene_la_regione_e_suo(monkeypatch):
    d = _leggi(monkeypatch, "sudan", _dossier("sudan", grappoli=GRAPPOLI))
    assert [x["della_regione"] for x in d["dossier"]["herding_clusters"]] == [False, True]


def test_con_segnali_il_numero_non_e_piu_un_valore_di_partenza(monkeypatch):
    segnale = {"timestamp": 1.0, "domain": "conflict", "signals": ["x"], "strength": 0.6, "posterior": 0.31, "source": "gdelt"}
    doss = _dossier("35.86,104.19", 0.31, segnali=[segnale])
    doss["domain_risks"]["conflict"] = 0.4
    d = _leggi(monkeypatch, "35.86,104.19", doss)
    assert "leggi_cosi" not in d  # niente grappoli e dati veri: nessuna frase in piu'


def test_senza_il_flag_il_dossier_resta_quello_di_prima(monkeypatch):
    d = _leggi(monkeypatch, "sudan", _dossier("sudan", grappoli=GRAPPOLI), flag="strumenti,rischio")
    assert "leggi_cosi" not in d and "della_regione" not in d["dossier"]["herding_clusters"][0]


def test_motore_spento_e_dossier_non_dict_passano_come_prima(monkeypatch):
    d = _leggi(monkeypatch, "sudan", {"enabled": False, "region": "sudan", "interpretation": "disabled"})
    assert "leggi_cosi" not in d and d["dossier"]["enabled"] is False
