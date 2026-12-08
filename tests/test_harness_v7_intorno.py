"""Famiglia 4b "intorno" (D1 MACRO, T38): la domanda vaga di chi e' in emergenza porta osint_intorno, solo col flag."""
import json
from pathlib import Path

import pytest

from src import harness_v7 as v7

BASE = "strumenti,articolo,cerca,cyber,percorso,radio,recon,rischio,sar,satellite,sorveglianza,storico,telecamere,vista"
FRASI = json.loads((Path(__file__).parents[1] / "scripts" / "instrada2" / "frasi.json").read_text(encoding="utf-8"))
CONGELATE = [d["testo"] for d in FRASI if d["fonte"] == "casi-congelate"]


def _nomi(monkeypatch, fl, domanda):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", fl)
    return [v7._nome(t) for t in v7.strumenti_fissi((), domanda)]


SI = ["che succede qui", "Che sta succedendo a Kherson?", "e' sicuro andare a Kherson?", "è sicuro andare a Kherson",
      "c'e' pericolo vicino a me?", "e' sicuro restare qui?", "e' sicuro uscire di casa?", "c'è qualche pericolo qui?", "sono in pericolo?", "com'e' la situazione a Odessa?",
      "ci sono scontri vicino?", "cosa succede intorno a me", "is it safe to go to Kyiv?", "what is happening around me"]
NO = ["e' sicuro investire in bitcoin?", "che succede al mio pc?", "che succede nella serie?", "che succede se premo invio?",
      "cosa sta succedendo in Medio Oriente adesso?", "che succede in Ucraina?", "ciao", "meteo a Roma",
      "e' sicuro questo link?", "e' sicuro uscire con la febbre?", "e' pericoloso guidare con la neve?",
      "is it safe to go swimming after eating?", "cosa succede a Natale?",  # REVISORE #1019
      "e' sicuro andare in Ucraina adesso?", "cosa succede la prossima settimana?", "is it safe to travel in Ukraine?"]


@pytest.mark.parametrize("domanda", SI)
def test_domande_vaghe_portano_intorno(monkeypatch, domanda):
    assert "osint_intorno" in v7.nomi_4b(domanda, fl={"intorno"}), domanda
    assert "osint_intorno" in _nomi(monkeypatch, BASE + ",intorno", domanda)
    assert "osint_intorno" not in _nomi(monkeypatch, BASE, domanda)  # flag spento: lista di oggi


@pytest.mark.parametrize("domanda", NO)
def test_non_sono_domande_di_luogo(domanda):
    assert "osint_intorno" not in v7.nomi_4b(domanda, fl={"intorno"}), domanda


def test_ricetta_solo_col_flag_e_mai_sicuro():
    assert v7.ricette_4b(["osint_intorno"], fl={"intorno"}) == [v7.RICETTA_INTORNO]
    assert v7.ricette_4b(["osint_intorno"], fl=set()) == []
    assert "Never say a place is safe" in v7.RICETTA_INTORNO and "evidenzia" in v7.RICETTA_INTORNO


def test_congelate_col_flag_acceso_non_cambiano(monkeypatch):
    cambiate = [d for d in CONGELATE if _nomi(monkeypatch, BASE, d) != _nomi(monkeypatch, BASE + ",intorno", d)]
    assert cambiate == []
