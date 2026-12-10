"""Lo specchio src/harness_v7_strumenti.json e' quello che il modello legge: se src/shadowbroker/schemi.py cambia
la descrizione di uno strumento e il JSON no, il banco (verifica_v7) vede una differenza che in produzione non c'e'
e il modello non sa la regola nuova (successo con osint_allerte e la Protezione Civile, 10 dic)."""
import json
from pathlib import Path

from src import harness_v7
from src.shadowbroker import schemi

# osint_mappa nel JSON e' lo specchio compatto voluto (descrizione e parametri piu' corti di schemi.py)
COMPATTI = {"osint_mappa"}


def _json_per_nome():
    voci = json.loads(Path(harness_v7._FILE_STRUMENTI).read_text(encoding="utf-8"))
    return {v["function"]["name"]: v["function"] for v in voci}


def test_descrizioni_e_parametri_uguali_a_schemi_tranne_i_compatti():
    j = _json_per_nome()
    comuni = 0
    for t in schemi.OSINT_TOOL_SCHEMAS:
        f = t["function"]
        if f["name"] in COMPATTI or f["name"] not in j:
            continue
        comuni += 1
        assert j[f["name"]]["description"] == f["description"], f["name"]
        assert j[f["name"]]["parameters"] == f["parameters"], f["name"]
    assert comuni >= 7


def test_osint_allerte_dice_la_protezione_civile():
    d = _json_per_nome()["osint_allerte"]["description"]
    assert "Protezione Civile" in d and "protezione_civile" in d and "luogo=<comune>" in d
