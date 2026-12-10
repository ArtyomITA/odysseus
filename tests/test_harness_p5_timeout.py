"""LEAD #1336 (1), VERIFICA RA12/RA13: una chiamata uguale finita in timeout non si rifa' nello stesso turno (30 s persi a domanda)."""
from src import harness_p5 as p5
from src.agent_tools import shadowbroker_tools as sbt


def test_e_scaduta_riconosce_il_taglio_del_canale():
    assert p5.e_scaduta({"error": "ShadowBroker 'radio_networks_near': Command radio_networks_near timed out after 30s", "exit_code": 1})
    assert p5.e_scaduta({"error": "Read TIMED OUT"})


def test_e_scaduta_non_scatta_sugli_altri_errori_ne_sui_risultati():
    assert not p5.e_scaduta({"error": "ShadowBroker HTTP 500: boom", "exit_code": 1})
    assert not p5.e_scaduta({"ok": True, "righe": ["timed out e' una parola nei dati"]})
    assert not p5.e_scaduta("timed out")
    assert not p5.e_scaduta(None)


def test_la_frase_per_il_modello_dice_di_non_ripetere():
    assert "Do not call it again" in p5.SCADUTA_GIA and "did not answer in time" in p5.SCADUTA_GIA


def test_non_raggiungibile_distingue_comando_scaduto_da_servizio_spento():
    scaduto = sbt._non_raggiungibile(RuntimeError("Command radio_networks_near timed out after 30s"))
    assert "timed out" in scaduto["error"] and "do not repeat" in scaduto["error"]
    assert "backend" not in scaduto["error"]  # prima diceva "vanno avviati backend e cruscotto": falso, SB era acceso
    assert p5.e_scaduta(scaduto)
    class ShadowBrokerNonRaggiungibile(RuntimeError):
        pass
    spento = sbt._non_raggiungibile(ShadowBrokerNonRaggiungibile("ShadowBroker non risponde su http://127.0.0.1:8000: timed out"))
    assert "backend" in spento["error"] and "cruscotto" in spento["error"]
