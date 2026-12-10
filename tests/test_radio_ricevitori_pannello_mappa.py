"""Adrian 10 dic 01:40: le antenne di `osint_radio ricevitori` compaiono su ShadowBroker, e il pannello si apre da solo.

Il tool lo fa (tests/test_sb_radio3.py); qui si difende il lato pagina, in lettura del sorgente come gli altri test di contratto:
`shadowbroker.js` ascolta anche `osint_radio`, ma apre il pannello solo per l'azione `ricevitori` CON segni sulla mappa
(`mappa.segnati > 0`): un elenco senza segni (mappa spenta, niente coordinate) non ha niente da mostrare.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _corpo():
    js = (ROOT / "static/js/shadowbroker.js").read_text(encoding="utf-8")
    i = js.index("async function _daStrumento(ev)")
    return js[i:js.index("// ── finestra mobile e precarico", i)]


def test_il_pannello_ascolta_osint_mappa_e_osint_radio_e_nessun_altro_strumento():
    c = _corpo()
    assert "strumento !== 'osint_mappa' && strumento !== 'osint_radio'" in c
    assert set(re.findall(r"'(osint_\w+)'", c)) == {"osint_mappa", "osint_radio"}


def test_per_la_radio_serve_l_azione_ricevitori_e_almeno_un_segno_sulla_mappa():
    c = _corpo()
    assert "azione !== 'ricevitori'" in c and "Number(dati.mappa && dati.mappa.segnati) > 0" in c
    assert "if (strumento === 'osint_radio')" in c and "else if (!_AZIONI_VISTA.has(azione)) return;" in c


def test_restano_le_regole_di_sempre_un_errore_non_apre_e_la_preferenza_vale():
    c = _corpo()
    assert c.index("d.codice != null && d.codice !== 0") < c.index("azione !== 'ricevitori'")  # un errore non apre
    assert c.index("azione !== 'ricevitori'") < c.index("if (!automappaAttiva()) return;")
    assert "_apertaInQuestoTurno" in c  # una volta per turno, come per osint_mappa
