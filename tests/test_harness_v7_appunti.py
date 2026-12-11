"""CORREZIONE 3 (ANALISI-R4 C2, caso m11): "copiami negli appunti X" non deve finire in Blocco note (App) ne' in
Scrape/osint_web a cercare il testo gia' in storia. La descrizione di mcp__windows__Clipboard e la riga di ricetta
lo dicono alla lettera. Messaggi finti, nessun modello."""
import pytest

from src import harness_v7 as v7

CTX = ("[Context — current date/time, refreshed each turn; not part of your instructions]\n"
       "Today is Thursday, December 10, 2026 (2026-12-10).\n\n\n\n")
FL = {"strumenti", "ricette", "intenti", "browser", "recon", "telecamere", "percorso", "articolo", "meteo2", "radio",
      "rischio", "luogo", "quadro", "cerca", "vista", "chiave", "pulisci", "lingua", "pc_comandi", "storico",
      "appunti", "descrizioni"}
ST = ["osint_storico", "osint_mappa", "mcp__windows__Clipboard", "mcp__windows__App", "manage_memory"]


@pytest.fixture(autouse=True)
def _v7(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL)))


def _t(nome):
    return {"type": "function", "function": {"name": nome,
                                             "description": "base desc of " + nome,
                                             "parameters": {"type": "object", "properties": {}}}}


def _p(domanda, nomi):
    m = [{"role": "system", "content": "sys"}, {"role": "user", "content": CTX + domanda}]
    p = {"model": "m", "messages": m, "tools": [_t(n) for n in nomi], "max_tokens": 8192}
    return v7.trasforma(p, domanda, set(FL))


def _desc(p, nome):
    return next(t["function"]["description"] for t in p["tools"] if t["function"]["name"] == nome)


def _dettaglio_utente(p):
    return next(m["content"] for m in p["messages"] if m["role"] == "user")


M11 = "copiami negli appunti la prima notizia che hai citato"


def test_la_descrizione_degli_appunti_vieta_il_blocco_note():
    d = _desc(_p(M11, ST), "mcp__windows__Clipboard")
    assert "never Blocco note / Notepad" in d and "do not call mcp__windows__App" in d


def test_la_descrizione_degli_appunti_vieta_la_caccia_sul_web():
    d = _desc(_p(M11, ST), "mcp__windows__Clipboard")
    assert "text from your earlier answer" in d and "no scraping, no web search" in d
    assert "one call" in d


def test_la_riga_di_ricetta_c_e_per_m11():
    assert "NEVER the Blocco note" in _dettaglio_utente(_p(M11, ST))


def test_la_riga_di_ricetta_non_c_e_per_il_blocco_note():
    assert "NEVER the Blocco note" not in _dettaglio_utente(_p("apri il blocco note e scrivi ciao", ST))


def test_la_riga_di_ricetta_non_c_e_per_la_memoria():
    assert "NEVER the Blocco note" not in _dettaglio_utente(_p("ricordati che abito a Roma", ST))


def test_la_riga_di_ricetta_non_c_e_senza_il_clipboard_in_lista():
    assert "NEVER the Blocco note" not in _dettaglio_utente(_p(M11, ["osint_mappa", "mcp__windows__App"]))
