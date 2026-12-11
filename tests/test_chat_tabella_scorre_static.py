"""VETRINA #2142 p.3 / LEAD #2148: una tabella piu' larga della colonna della chat scorre in orizzontale e lo fa vedere."""
import re
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent


def _css() -> str:
    return (RADICE / "static/css/99-vergilius.css").read_text(encoding="utf-8")


def test_la_tabella_scorre_in_orizzontale_e_sfuma_il_bordo_con_altro_da_vedere():
    base = (RADICE / "static/css/03-agent-chat.css").read_text(encoding="utf-8")
    assert re.search(r"\.msg table \{[^}]*overflow-x:\s*auto", base)  # lo scorrimento c'era gia': l'inline width:100% lo lasciava invisibile
    css = _css()
    blocco = css[css.index(".msg table {", css.index("@keyframes tab-sfuma")):]
    blocco = blocco[:blocco.index("}")]
    assert "animation-timeline: scroll(self inline)" in blocco and "mask-image" in blocco and "scrollbar-width: thin" in blocco
    assert "--tab-sfuma-sx" in blocco and "--tab-sfuma-dx" in blocco


def test_il_foglio_ha_un_numero_di_versione_nuovo_per_il_browser():
    html = (RADICE / "static/index.html").read_text(encoding="utf-8")
    assert "99-vergilius.css?v=20261211tabella" in html
