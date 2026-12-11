"""Correzione 5 (R4, so2 del banco): "avvisami se un aereo militare decolla da Sigonella" deve CREARE la watch subito con
osint_sorveglianza(azione='aggiungi'). La ricetta vecchia era una procedura a due passi ("elenca first, then aggiungi"):
il 2B si fermava al primo passo ('elenca' o 'avvisi') e la watch non nasceva (so2: base 2029 r150, nuova 2029 r151).
Qui si fissa il testo imperativo: 'aggiungi' prima di tutto, niente secondo passo, niente permesso chiesto.
"""
import src.harness_v7 as v7


def test_ricetta_sorv_imperativa():
    r = v7.RICETTA_SORV
    assert r.startswith("- ") and "osint_sorveglianza" in r  # invarianti di test_harness_v7_4b
    assert "azione='aggiungi'" in r
    assert "CREATE a watch NOW" in r
    assert "do not ask permission" in r
    # 'aggiungi' viene prima: il primo passo della ricetta e' creare, non elencare
    assert r.index("azione='aggiungi'") < r.index("'elenca'")
    assert "first, then" not in r


def test_ricetta_sorv_mantiene_usi_veri():
    r = v7.RICETTA_SORV
    # 'elenca' e 'avvisi' restano descritti, ma solo per il loro uso vero (so1, watch_alerts)
    assert "'elenca' only lists existing watches" in r
    assert "'avvisi' only reads" in r
    assert "'rimuovi' needs the id" in r
    assert "Say what was set" in r
    assert "it does not look back" in r


def test_sorveglianza_famiglia_vive(monkeypatch):
    # la famiglia sorveglianza scatta sempre sulla domanda di so2 (con il flag acceso, come sul banco)
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,sorveglianza,ricette")
    assert v7.nomi_4b("avvisami se un aereo militare decolla da Sigonella") == ["osint_sorveglianza"]
