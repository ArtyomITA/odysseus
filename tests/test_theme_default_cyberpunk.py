"""Il tema predefinito di Vergilius e' quello di Adrian (cyberpunk neon).

Controllo statico di static/js/theme.js: i cinque colori del preset, il
predefinito, le due scelte 'vergilius' restano, e un utente nuovo (nessun tema
salvato) prende anche lo sfondo synapse del preset.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
THEME_JS = (ROOT / "static/js/theme.js").read_text(encoding="utf-8")


def _preset(name: str) -> str:
    m = re.search(rf"^\s*{re.escape(name)}:\s*(\{{[^\n]*)", THEME_JS, re.MULTILINE)
    assert m, name
    return m.group(1)


def test_cyberpunk_ha_i_colori_di_adrian() -> None:
    assert _preset("cyberpunk").rstrip(",\r ") == (
        "{ bg:'#0a0a0f', fg:'#0ff0fc', panel:'#12101a', border:'#9b30ff', red:'#e040fb' }"
    )


def test_cyberpunk_ha_sfondo_synapse() -> None:
    assert re.search(r"THEME_DEFAULT_PATTERN\s*=\s*\{[^}]*\bcyberpunk:\s*'synapse'", THEME_JS)


def test_predefinito_cyberpunk() -> None:
    assert re.search(r"^const DEFAULT_THEME = 'cyberpunk';", THEME_JS, re.MULTILINE)
    assert THEME_JS.count("const DEFAULT_THEME") == 1


def test_vergilius_restano_scelte() -> None:
    assert re.search(r"^\s*vergilius:\s*\{\s*bg:'#", THEME_JS, re.MULTILINE)
    assert re.search(r"^\s*'vergilius-chiaro':", THEME_JS, re.MULTILINE)
    assert "vergilius:  'none'" in THEME_JS
    assert "'vergilius-chiaro': 'none'" in THEME_JS
    assert "name === 'vergilius' ? 'Vergilius'" in THEME_JS


def test_utente_nuovo_prende_sfondo_del_predefinito() -> None:
    assert "const _initName = saved ? saved.name : DEFAULT_THEME;" in THEME_JS
    assert "THEME_DEFAULT_PATTERN[_initName] || 'none'" in THEME_JS
    # chi ha un tema salvato: il suo bgPattern vince sempre, nessun cambio
    assert "(saved && saved.bgPattern) || THEME_DEFAULT_PATTERN[_initName]" in THEME_JS
