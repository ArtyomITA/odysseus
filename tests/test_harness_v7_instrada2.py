"""Flag instrada2 (T30, S1 di FABLE-VERIFICA): ordini secchi, classificatore di famiglie su CPU, regex come cintura.
Prova 5.5.1: zero cambi di lista sulle 59 domande congelate del banco, sotto 5 ms, stessi n-grammi di scikit-learn.
I numeri di convalida incrociata stanno in scripts/instrada2/cv.py (servono scikit-learn, non qui)."""
import json
import time
from pathlib import Path

import pytest

from src import harness_v7 as v7

CODA = ("articolo,cerca,cyber,percorso,radio,recon,rischio,sar,satellite,sorveglianza,storico,telecamere,vista")
BASE = "strumenti," + CODA
FRASI = json.loads((Path(__file__).parents[1] / "scripts" / "instrada2" / "frasi.json").read_text(encoding="utf-8"))
CONGELATE = [d["testo"] for d in FRASI if d["fonte"] == "casi-congelate"]


def _nomi(monkeypatch, fl, domanda):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", fl)
    return [v7._nome(t) for t in v7.strumenti_fissi((), domanda)]


def test_59_congelate_non_cambiano(monkeypatch):
    assert len(CONGELATE) == 59
    cambiate = [d for d in CONGELATE if _nomi(monkeypatch, BASE, d) != _nomi(monkeypatch, BASE + ",instrada2", d)]
    assert cambiate == []


@pytest.mark.parametrize("domanda,atteso", [
    ("Qualcuno mi ha rubato la mail?", "osint_recon"),
    ("ci sono webcam a Bologna?", "osint_telecamere"),
    ("quali satelliti passano stanotte su Kyiv?", "osint_satellite"),
    ("avvisami se quella nave lascia il porto", "osint_sorveglianza"),
])
def test_frasi_comuni(monkeypatch, domanda, atteso):
    assert atteso in _nomi(monkeypatch, BASE + ",instrada2", domanda)


@pytest.mark.parametrize("domanda", ["apri Chrome", "torna indietro", "nuova finestra", "la seconda", "grazie mille"])
def test_ordini_e_chiacchiere_senza_coda(monkeypatch, domanda):
    assert _nomi(monkeypatch, BASE + ",instrada2", domanda) == _nomi(monkeypatch, BASE, domanda)


@pytest.mark.parametrize("domanda,via", [("fammi il punto", "segni"), ("Il punto della giornata", "segni"),
                                         ("Buongiorno", "quadro"), ("Buongiorno, mi aiuti con una cosa?", "quadro"),
                                         ("ciao, come stai?", "quadro")])
def test_falsi_positivi_probe_finale(domanda, via):  # ODY #973
    assert via not in v7.famiglie_instrada2(domanda)


def test_flag_spento_e_famiglie_senza_schema(monkeypatch):
    d = "Qualcuno mi ha rubato la mail?"
    assert "osint_recon" not in _nomi(monkeypatch, "strumenti,instrada2", d)  # recon spento: non entra
    assert v7.famiglie_instrada2("collegami alla rete mesh") == ["mesh"]
    assert not any("mesh" in n for n in _nomi(monkeypatch, BASE + ",instrada2", "collegami alla rete mesh"))


def test_ngrammi_come_sklearn():
    sk = pytest.importorskip("sklearn.feature_extraction.text")
    t = "dov'è la nave a Odessa? x"
    an = sk.TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5)).build_analyzer()
    assert v7._ngrammi_i2(t) == an(t)


def test_sotto_5_ms():
    v7.famiglie_instrada2("riscaldamento")  # carica i pesi
    t0 = time.perf_counter()
    for d in CONGELATE:
        v7.famiglie_instrada2(d)
    assert (time.perf_counter() - t0) / len(CONGELATE) < 0.005
    t0 = time.perf_counter()
    v7.famiglie_instrada2("x" * 1_000_000)  # testo enorme: tagliato prima degli n-grammi
    assert time.perf_counter() - t0 < 0.05
