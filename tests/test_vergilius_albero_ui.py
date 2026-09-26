"""Filtro deterministico dell'albero UI di Windows-MCP (piano riflessi, fase 1
punto 2): `vista_tools._compatta_albero`.

Fixture in `tests/fixtures/albero_ui/`, nel formato ESATTO che Odysseus riceve
da Windows-MCP (lista JSON con una stringa):
- `reale_*`: Snapshot registrati in sola lettura il 26 set 2026 sul PC del
  proprietario (limite di produzione 180 elementi), anonimizzati: titoli,
  nomi di cartelle e file, rete e profilo sostituiti da segnaposto;
- `ricostruito_*`: Blocco note con 'Salva con nome' aperto e Calcolatrice, resi
  con lo stesso codice di Windows-MCP (tree/views.py e intestazione di
  _snapshot_helpers), perche' registrarli avrebbe richiesto di aprire app.

"Prima" si misura in due modi:
- produzione: il testo arriva in UNA riga fisica (involucro JSON), quindi il
  vecchio taglio a 120 righe non tagliava nulla e il modello riceveva tutto;
- taglio come era pensato: prime 120 righe del testo decodificato.
Token stimati come negli script di misura: caratteri / 3,6 del campo
`albero_ui` serializzato in JSON (cio' che legge il modello).
"""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import pytest

from src.agent_tools import vista_tools as vt

_DIR = Path(__file__).parent / "fixtures" / "albero_ui"

# (fixture, messaggio dell'utente, argomento `focus` scritto dal modello, bersaglio)
CASI = [
    ("reale_esplora_file_pieno", "scrivi nella barra di ricerca la parola report", "",
     'modifica "Cerca in progetto-lab"'),
    ("reale_esplora_file_pieno", "chiudi la finestra di Esplora file", "", 'pulsante "Chiudi"'),
    ("reale_esplora_file_pieno", "torna alla cartella precedente", "",
     "pulsante della barra dell'app \"Indietro\""),
    ("reale_esplora_file_pieno", "apri la cartella Download", "",
     'elemento albero "Download (elemento aggiunto)"'),
    ("reale_esplora_file_pieno", "crea una nuova cartella qui", "",
     "pulsante della barra dell'app \"Nuovo\""),
    ("reale_esplora_file_pieno", "che ore sono adesso?", "", 'pulsante "Orologio'),
    ("reale_foto", "stampa questa immagine", "", "pulsante della barra dell'app \"Stampa\""),
    ("reale_foto", "fai zoom avanti sulla foto", "", 'pulsante "Zoom avanti"'),
    ("reale_menu_area_notifica", "apri le impostazioni NVIDIA dall'area di notifica", "",
     'pulsante "Impostazioni NVIDIA"'),
    ("reale_chrome_primo_piano", "che ore segna l'orologio di Windows?", "", 'pulsante "Orologio'),
    ("ricostruito_blocco_note_salva_con_nome", "clicca Salva", "", 'pulsante "Salva"'),
    ("ricostruito_blocco_note_salva_con_nome", "apri il menu File", "", 'voce di menu "File"'),
    ("ricostruito_calcolatrice", "chiudi la finestra della Calcolatrice", "",
     'pulsante "Chiudi Calcolatrice"'),
    # Solo l'argomento del modello, in inglese, senza messaggio dell'utente.
    ("ricostruito_blocco_note_salva_con_nome", "", "the save dialog buttons", 'pulsante "Salva"'),
    ("reale_esplora_file_pieno", "", "the search box of the folder", 'modifica "Cerca in progetto-lab"'),
]

_FIXTURE = sorted(p.stem for p in _DIR.glob("*.txt"))
_RE_RIGA_ELEMENTO = re.compile(r'^\(-?\d+,-?\d+\) \S[^"]* "')
_RE_OMESSE = re.compile(r"^… \[\d+ righe omesse: chiedi uno Snapshot mirato se serve\]$")


def _grezzo(nome: str) -> str:
    return (_DIR / f"{nome}.txt").read_text(encoding="utf-8")


def _decodificato(nome: str) -> str:
    return "\n".join(json.loads(_grezzo(nome)))


def _vecchio_compatta_albero(albero: str, max_righe: int = 120) -> str:
    """Copia della versione precedente (prime max_righe righe), per il confronto."""
    righe = [r.rstrip() for r in (albero or "").splitlines() if r.strip()]
    if len(righe) <= max_righe:
        return "\n".join(righe)
    return "\n".join(righe[:max_righe]) + f"\n… [{len(righe) - max_righe} righe omesse: chiedi uno Snapshot mirato se serve]"


def _token(testo: str) -> int:
    return round(len(json.dumps(testo, ensure_ascii=False)) / 3.6)


def _righe_elemento(testo: str) -> list:
    return [r for r in testo.splitlines() if r.startswith("(")]


def _presente(testo: str, bersaglio: str) -> bool:
    return any(bersaglio in r for r in _righe_elemento(testo))


def _presente_vecchio(testo: str, bersaglio: str) -> bool:
    return any(bersaglio in r for r in testo.splitlines() if re.search(r"\(\d+,\d+\) ", r))


def misura() -> dict:
    """Numeri prima/dopo per il referto."""
    casi = []
    for nome, messaggio, focus, bersaglio in CASI:
        richiesta = " ".join(p for p in (focus, messaggio) if p)
        grezzo = _grezzo(nome)
        dopo = vt._compatta_albero(grezzo, richiesta=richiesta)
        produzione = _vecchio_compatta_albero(grezzo)
        pensato = _vecchio_compatta_albero(_decodificato(nome))
        casi.append({
            "fixture": nome, "richiesta": richiesta, "bersaglio": bersaglio,
            "prima_produzione": bersaglio in "\n".join(json.loads(produzione)),
            "prima_120_righe": _presente_vecchio(pensato, bersaglio),
            "dopo": _presente(dopo, bersaglio),
            "dopo_senza_richiesta": _presente(vt._compatta_albero(grezzo), bersaglio),
        })
    token = {}
    for nome in _FIXTURE:
        grezzo = _grezzo(nome)
        token[nome] = {
            "prima_produzione": _token(_vecchio_compatta_albero(grezzo)),
            "prima_120_righe": _token(_vecchio_compatta_albero(_decodificato(nome))),
            "dopo": _token(vt._compatta_albero(grezzo)),
            "righe_prima": len([r for r in _decodificato(nome).splitlines() if r.strip()]),
            "righe_dopo": len(vt._compatta_albero(grezzo).splitlines()),
        }
    return {"casi": casi, "token": token}


# ── bersaglio presente dopo il filtro ────────────────────────────────────

@pytest.mark.parametrize("nome,messaggio,focus,bersaglio", CASI)
def test_bersaglio_nelle_120_righe(nome, messaggio, focus, bersaglio):
    richiesta = " ".join(p for p in (focus, messaggio) if p)
    uscita = vt._compatta_albero(_grezzo(nome), richiesta=richiesta)
    assert _presente(uscita, bersaglio), f"{bersaglio!r} manca per {richiesta!r}"
    assert len(uscita.splitlines()) <= 121


def test_il_filtro_recupera_cio_che_il_taglio_perdeva():
    m = misura()
    persi_prima = [c for c in m["casi"] if not c["prima_120_righe"]]
    assert all(c["dopo"] for c in m["casi"])
    # Il taglio posizionale perdeva il pulsante Salva, il menu File, la ricerca
    # di Esplora file, i pulsanti della finestra: il filtro li recupera tutti.
    assert len(persi_prima) >= 5


def test_token_in_calo_su_ogni_fixture():
    m = misura()
    for nome, t in m["token"].items():
        assert t["dopo"] < t["prima_produzione"], nome
    grandi = [t for t in m["token"].values() if t["prima_produzione"] > 3000]
    assert grandi, "serve almeno un desktop pieno"
    for t in grandi:
        assert t["dopo"] <= 0.6 * t["prima_produzione"]


# ── senza testo di richiesta ─────────────────────────────────────────────

def test_senza_richiesta_prima_la_finestra_in_primo_piano():
    uscita = vt._compatta_albero(_grezzo("reale_esplora_file_pieno"))
    for bersaglio in ('pulsante "Chiudi"', 'modifica "Cerca in progetto-lab"',
                      'modifica "Barra degli indirizzi"', "pulsante della barra dell'app \"Indietro\""):
        assert _presente(uscita, bersaglio), bersaglio
    # Le celle Nome/Tipo/Dimensione ripetute per ogni file cedono il posto.
    assert sum('modifica "Tipo"' in r for r in _righe_elemento(uscita)) <= 3
    uscita = vt._compatta_albero(_grezzo("ricostruito_blocco_note_salva_con_nome"))
    for bersaglio in ('pulsante "Salva"', 'pulsante "Annulla"', 'voce di menu "File"'):
        assert _presente(uscita, bersaglio), bersaglio


def test_la_richiesta_porta_dentro_elementi_di_altre_finestre():
    grezzo = _grezzo("reale_esplora_file_pieno")
    assert not _presente(vt._compatta_albero(grezzo, max_righe=60), 'pulsante "Orologio')
    assert _presente(vt._compatta_albero(grezzo, max_righe=60, richiesta="che ore sono?"),
                     'pulsante "Orologio')


@pytest.mark.parametrize("nome,messaggio,focus,bersaglio", CASI)
def test_bersaglio_anche_con_budget_stretto(nome, messaggio, focus, bersaglio):
    # Un terzo del budget: l'ordinamento per pertinenza deve bastare da solo.
    richiesta = " ".join(p for p in (focus, messaggio) if p)
    assert _presente(vt._compatta_albero(_grezzo(nome), max_righe=40, richiesta=richiesta), bersaglio)


# ── formato ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("nome", _FIXTURE)
def test_formato_righe_invariato(nome):
    uscita = vt._compatta_albero(_grezzo(nome), richiesta="clicca salva")
    righe = uscita.splitlines()
    decodificato = _decodificato(nome)
    assert "Focused Window:" in righe and "Opened Windows:" in righe and "UI Tree:" in righe
    assert not any(c in uscita for c in "│├└")
    for riga in _righe_elemento(uscita):
        assert _RE_RIGA_ELEMENTO.match(riga), riga
        coordinate = riga.split(" ", 1)[0]
        assert coordinate in decodificato, riga
    for riga in righe:
        assert riga.startswith(("(", 'window "')) or righe.index(riga) <= righe.index("UI Tree:") \
            or _RE_OMESSE.match(riga), riga
    # Righe identiche mai due volte.
    elementi = _righe_elemento(uscita)
    assert len(elementi) == len(set(elementi))


@pytest.mark.parametrize("nome", _FIXTURE)
def test_tabelle_delle_finestre_sempre_tenute(nome):
    uscita = vt._compatta_albero(_grezzo(nome), richiesta="report")
    decodificato = _decodificato(nome)
    tabella = decodificato.split("Opened Windows:")[1].split("UI Tree:")[0]
    for riga in tabella.splitlines():
        if riga.strip() and not set(riga.strip()) <= {"-", " "}:
            assert riga.strip() in uscita, riga
    attiva = decodificato.split("Focused Window:")[1].split("Opened Windows:")[0].splitlines()[3]
    assert attiva.strip() in uscita


def test_riga_finale_e_budget():
    uscita = vt._compatta_albero(_grezzo("reale_esplora_file_pieno"), max_righe=120)
    righe = uscita.splitlines()
    assert len(righe) == 121
    assert _RE_OMESSE.match(righe[-1])
    omesse = int(re.search(r"\[(\d+) ", righe[-1]).group(1))
    totali = len(re.findall(r"\(\d+,\d+\) ", _decodificato("reale_esplora_file_pieno")))
    assert omesse == totali - len(_righe_elemento(uscita))
    corto = vt._compatta_albero(_grezzo("ricostruito_calcolatrice"))
    assert not _RE_OMESSE.match(corto.splitlines()[-1])


def test_etichette_su_piu_righe_riunite():
    uscita = vt._compatta_albero(_grezzo("reale_chrome_primo_piano"))
    orologio = [r for r in _righe_elemento(uscita) if 'pulsante "Orologio' in r]
    assert len(orologio) == 1 and orologio[0].endswith("[action: click]")
    assert "‎" not in uscita


def test_testo_semplice_e_involucro_json_danno_lo_stesso_risultato():
    nome = "reale_foto"
    assert vt._compatta_albero(_grezzo(nome), richiesta="stampa") == \
        vt._compatta_albero(_decodificato(nome), richiesta="stampa")


def test_formato_sconosciuto_ripiega_sul_taglio_semplice():
    testo = "\n".join(f"riga {i}" for i in range(200))
    uscita = vt._compatta_albero(testo)
    assert uscita.splitlines()[:120] == [f"riga {i}" for i in range(120)]
    assert _RE_OMESSE.match(uscita.splitlines()[-1])
    assert vt._compatta_albero("") == ""
    errore = '["Error capturing desktop state: boom. Please try again."]'
    assert vt._compatta_albero(errore) == "Error capturing desktop state: boom. Please try again."


def test_bersaglio_dichiarato_premia_la_sua_finestra(monkeypatch):
    import types
    finto = types.ModuleType("src.tool_execution")
    finto._BERSAGLIO_PC = {"s1": "Blocco note"}
    finto._ALIAS_FINESTRE = {"blocco note": ("notepad",)}
    monkeypatch.setitem(__import__("sys").modules, "src.tool_execution", finto)
    assert vt._bersaglio_dichiarato("s1") == "Blocco note"
    assert vt._bersaglio_dichiarato("altra") == ""
    assert vt._finestra_combacia("Blocco note", "*Senza titolo - Blocco note")


# ── richiesta corrente: argomento + ultimo messaggio dell'utente ─────────

def _sessione_finta(monkeypatch, messaggi):
    import core.models as cm

    class _Sessione:
        history = [cm.ChatMessage(ruolo, testo) for ruolo, testo in messaggi]

    class _Gestore:
        sessions = {"s1": _Sessione()}

    monkeypatch.setattr(cm, "_SESSION_MANAGER_INSTANCE", _Gestore())


def test_richiesta_corrente_unisce_argomento_e_messaggio(monkeypatch):
    _sessione_finta(monkeypatch, [("user", "apri il Blocco note"), ("assistant", "fatto"),
                                  ("user", "clicca Salva")])
    richiesta = vt._richiesta_corrente({"focus": "the save dialog"}, {"session_id": "s1"})
    assert "the save dialog" in richiesta and "clicca Salva" in richiesta
    assert "apri il Blocco note" not in richiesta
    assert vt._richiesta_corrente({}, {"session_id": "sconosciuta"}) == ""
    assert vt._richiesta_corrente({"_testo": "search box"}, None) == "search box"


def test_vista_schermo_passa_la_richiesta_al_filtro(monkeypatch):
    _sessione_finta(monkeypatch, [("user", "che ore sono?")])
    grezzo = _grezzo("reale_esplora_file_pieno")

    async def _snapshot_finto():
        return {"albero": grezzo}

    visto = {}
    originale = vt._compatta_albero

    def _spia(albero, **kw):
        visto.update(kw)
        return originale(albero, **kw)

    monkeypatch.setattr(vt, "_snapshot_mcp", _snapshot_finto)
    monkeypatch.setattr(vt, "_compatta_albero", _spia)
    monkeypatch.setattr(vt.SchermoTool, "_occhi", lambda self, a: {"descrizione": "desktop"})
    esito = asyncio.run(vt.SchermoTool().execute('{"focus": "taskbar"}', {"session_id": "s1"}))
    dati = json.loads(esito["output"])
    assert visto["richiesta"] == "taskbar che ore sono?"
    assert _presente(dati["albero_ui"], 'pulsante "Orologio')
    assert dati["come_usare_albero"].startswith("Each line '(x,y) type")


if __name__ == "__main__":
    risultato = misura()
    for c in risultato["casi"]:
        print(f"{c['fixture']:<40} {c['richiesta'][:48]:<48} prod={c['prima_produzione']!s:<5} "
              f"120r={c['prima_120_righe']!s:<5} dopo={c['dopo']!s:<5} senza_rich={c['dopo_senza_richiesta']}")
    for nome, t in risultato["token"].items():
        print(f"{nome:<40} token prod={t['prima_produzione']:>5} 120r={t['prima_120_righe']:>5} "
              f"dopo={t['dopo']:>5}  righe {t['righe_prima']}->{t['righe_dopo']}")
