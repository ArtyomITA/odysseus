"""Stanza 2, punto 6: pc_sequenza (fino a 4 azioni sul desktop in un giro).

Nessun desktop vero: Windows-MCP e' finto (albero dalle fixture reali o
ricostruite di tests/fixtures/albero_ui/), finestra in primo piano, processi,
cursore, schermate e orologio pure. System One e' finto dove serve.
Piano: D:\\vergilius-lab\\chatroom\\stanza2-occhio-decide\\materiale\\PLAN-v1.md
sezione 4, sezioni\\MANO.md punto 6.
"""
import asyncio
import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

import src.tool_execution as te
from src.agent_tools import pc_sequenza as ps
from src.shadowbroker import system_one
from src.vista import schemi

SID = "chat-pcseq"
_FIX = Path(__file__).resolve().parent / "fixtures" / "albero_ui"


def _fixture(nome: str) -> str:
    return (_FIX / nome).read_text(encoding="utf-8")


def _testo(fixture: str) -> str:
    return "\n".join(json.loads(fixture))


def _come_snapshot(testo: str) -> str:
    return json.dumps([testo], ensure_ascii=False)


CALC = _fixture("ricostruito_calcolatrice.txt")
ESPLORA = _fixture("reale_esplora_file_pieno.txt")
BLOCCO = _fixture("ricostruito_blocco_note_salva_con_nome.txt")


def _con_finestra_nuova(snapshot: str, nome: str, handle: str = "99999") -> str:
    """Stesso albero con una finestra in piu' nella tabella Opened Windows."""
    testo = _testo(snapshot)
    riga = f"{nome}        4  Normal         400       200    {handle}\n"
    i = testo.index("\n\n\n    UI Tree:")
    return _come_snapshot(testo[:i] + "\n" + riga.rstrip("\n") + testo[i:])


def _con_valore(snapshot: str, vecchio: str, nuovo: str) -> str:
    return _come_snapshot(_testo(snapshot).replace(f'[value:"{vecchio}"]', f'[value:"{nuovo}"]'))


class _Orologio:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class FakeMCP:
    """Windows-MCP finto: registra ogni chiamata, Snapshot da una coda."""

    NOMI = ("Snapshot", "Screenshot", "Click", "Type", "Shortcut", "WaitFor", "App", "Scroll")

    def __init__(self, snapshots, waitfor=None, orologio=None, costo_s=0.0, esiti=None):
        self.snapshots = list(snapshots)
        self.waitfor = waitfor
        self.orologio = orologio
        self.costo_s = costo_s
        self.esiti = dict(esiti or {})
        self.chiamate = []

    def get_all_tools(self):
        return [{"server_id": "windows", "name": n, "qualified_name": f"mcp__windows__{n}"}
                for n in self.NOMI]

    async def call_tool(self, qualified, args):
        nudo = qualified.rsplit("__", 1)[-1]
        self.chiamate.append((nudo, dict(args)))
        if self.orologio is not None:
            self.orologio.t += self.costo_s
        if nudo == "Snapshot":
            testo = self.snapshots.pop(0) if len(self.snapshots) > 1 else self.snapshots[0]
            return {"stdout": testo, "stderr": "", "exit_code": 0}
        if nudo == "WaitFor":
            if self.waitfor is None:
                return {"stdout": "WaitFor condition satisfied after 0.30s and 2 attempt(s).", "exit_code": 0}
            return self.waitfor(args)
        if nudo in self.esiti:
            return self.esiti[nudo]
        return {"stdout": f"{nudo} done.", "stderr": "", "exit_code": 0}

    def azioni(self):
        return [(n, a) for n, a in self.chiamate if n in ("Click", "Type", "Shortcut")]

    def nomi(self):
        return [n for n, _ in self.chiamate]


def _satisfied(args):
    return {"stdout": f"WaitFor condition '{args['condition']}' satisfied after 0.40s and 2 attempt(s).",
            "exit_code": 0}


def _not_met(args):
    return {"stdout": ("WaitFor: condition NOT met before the timeout. Timed out after "
                       f"{args['timeout']:.2f}s waiting for '{args['condition']}'."), "exit_code": 0,
            "untrusted_content": True}


@pytest.fixture
def banco(monkeypatch):
    """Desktop finto: Calcolatrice in primo piano, app fidata, niente mosse del
    proprietario, ogni azione cambia lo schermo (salvo `schermo_fermo`)."""
    for nome in ("ODYSSEUS_PC_IRREVERSIBILI_SCHEDA", "ODYSSEUS_PC_MAPPA_ETA_MAX_S", ps.AREA_MIN_ENV,
                 "ODYSSEUS_RIFLESSI_OCCHIO_DECIDE"):
        monkeypatch.delenv(nome, raising=False)
    monkeypatch.setenv(ps.LEVA_PC_SEQUENZA, "1")
    monkeypatch.setenv("ODYSSEUS_PC_APP_FIDATE", "calculatorapp,explorer,notepad")
    stato = {"primo_piano": ("calculatorapp", "Calcolatrice"), "al_punto": "calculatorapp",
             "cursore": [(640, 360)], "schermo_fermo": False, "mcp": None}
    monkeypatch.setattr(te, "_finestra_in_primo_piano", lambda: stato["primo_piano"])
    monkeypatch.setattr(te, "_processo_al_punto", lambda x, y: stato["al_punto"])
    te._BERSAGLIO_PC[SID] = "Calcolatrice"
    te._MAPPA_PC.clear()

    def _cursore():
        coda = stato["cursore"]
        return coda.pop(0) if len(coda) > 1 else coda[0]

    def _cattura():
        im = Image.new("L", ps.DIFF_LATO, 0)
        mcp = stato["mcp"]
        if not stato["schermo_fermo"] and mcp is not None:
            k = len(mcp.azioni())
            ImageDraw.Draw(im).rectangle([10 + 30 * k, 20, 30 + 30 * k, 40], fill=255)  # 441 px
        return im, (1920, 1080)

    orologio = _Orologio()

    async def _dormi(s):
        orologio.t += max(0.0, s)

    monkeypatch.setattr(ps, "_posizione_cursore", _cursore)
    monkeypatch.setattr(ps, "_cattura", _cattura)
    monkeypatch.setattr(ps, "_adesso", orologio)
    monkeypatch.setattr(ps, "_dormi", _dormi)
    monkeypatch.setattr(ps, "_richiesta_utente", lambda sessione: "fai 7 per 8 nella calcolatrice")
    monkeypatch.setattr(ps, "_endpoint_e_modello", lambda sessione: ("http://127.0.0.1:8012/v1", "lfm-vista"))
    stato["orologio"] = orologio
    yield stato
    te._BERSAGLIO_PC.pop(SID, None)
    te._MAPPA_PC.clear()


def _esegui(banco, monkeypatch, mcp, app, passi):
    banco["mcp"] = mcp
    monkeypatch.setattr(ps, "_mcp", lambda: mcp)
    uscita = asyncio.run(ps.esegui({"app": app, "passi": passi}, {"session_id": SID}))
    if uscita.get("exit_code"):
        return uscita
    d = json.loads(uscita["output"])
    d["_uscita"] = uscita
    return d


def _click(etichetta, atteso=None):
    p = {"azione": "click", "elemento": etichetta}
    if atteso:
        p["atteso"] = atteso
    return p


# ── sequenza riuscita ────────────────────────────────────────────────────


def test_sequenza_riuscita_calcolatrice(banco, monkeypatch):
    mcp = FakeMCP([CALC], waitfor=_satisfied)
    d = _esegui(banco, monkeypatch, mcp, "Calcolatrice", [
        _click("Sette"), _click("Moltiplica per"), _click("otto"),
        _click("Uguale a", {"testo": "56"}),
    ])
    assert d["result"] == "completed", d
    assert [a["loc"] for _, a in mcp.azioni()] == [[50, 400], [290, 400], [130, 400], [290, 550]]
    assert [s["outcome"] for s in d["steps"]] == ["ok"] * 4
    assert d["steps"][0]["proof"].startswith("screen changed in [")
    assert "satisfied" in d["steps"][3]["proof"]
    # Albero fresco prima del primo passo e dopo ogni passo; un solo WaitFor.
    assert mcp.nomi().count("Snapshot") == 5
    wait = [a for n, a in mcp.chiamate if n == "WaitFor"]
    assert wait == [{"condition": "text_exists", "text": "56", "timeout": 3.0}]
    assert set(d["_uscita"]) == {"output", "exit_code"} and d["_uscita"]["exit_code"] == 0
    assert "albero_ui" in d and "albero_ui_note" not in d and "not_run" not in d
    assert d["nota"] == "Riferisci all'utente in italiano."


def test_type_con_valore_del_campo_e_l1(banco, monkeypatch):
    banco["primo_piano"] = ("notepad", "*Senza titolo - Blocco note")
    banco["al_punto"] = "notepad"
    banco["schermo_fermo"] = True  # prova solo da L1: il valore del campo
    te._BERSAGLIO_PC[SID] = "Blocco note"
    dopo = _con_valore(BLOCCO, "*.txt", "spesa.txt")
    mcp = FakeMCP([BLOCCO, dopo])
    d = _esegui(banco, monkeypatch, mcp, "Blocco note", [
        {"azione": "type", "elemento": "Nome file:", "testo": "spesa.txt"},
    ])
    assert d["result"] == "completed", d
    assert mcp.azioni() == [("Type", {"loc": [500, 820], "text": "spesa.txt", "press_enter": False})]
    assert "contains the text" in d["steps"][0]["proof"]


def test_type_valore_diverso_e_schermo_cambiato_stop_l3(banco, monkeypatch):
    banco["primo_piano"] = ("notepad", "*Senza titolo - Blocco note")
    banco["al_punto"] = "notepad"
    te._BERSAGLIO_PC[SID] = "Blocco note"
    mcp = FakeMCP([BLOCCO])  # il valore resta "*.txt"
    d = _esegui(banco, monkeypatch, mcp, "Blocco note", [
        {"azione": "type", "elemento": "Nome file:", "testo": "spesa.txt"},
        _click("Annulla"),
    ])
    assert d["result"] == "stopped" and d["stopped_at"] == 1
    assert "eyes check is off" in d["reason"]
    assert len(mcp.azioni()) == 1


# ── etichetta assente, troppe, ambigue ───────────────────────────────────


def test_etichetta_assente_stop_senza_azioni(banco, monkeypatch):
    mcp = FakeMCP([CALC])
    d = _esegui(banco, monkeypatch, mcp, "Calcolatrice", [_click("Radice cubica"), _click("Sette")])
    assert d["result"] == "stopped" and d["stopped_at"] == 1
    assert "no element labelled" in d["reason"]
    assert mcp.azioni() == [] and mcp.nomi() == ["Snapshot"]
    assert d["not_run"] == [1, 2] and d["steps"] == []


def test_stop_dopo_il_primo_passo_nessuna_chiamata_dopo(banco, monkeypatch):
    mcp = FakeMCP([CALC])
    d = _esegui(banco, monkeypatch, mcp, "Calcolatrice", [_click("Sette"), _click("Radice cubica"),
                                                          _click("Otto")])
    assert d["stopped_at"] == 2
    assert [n for n, _ in mcp.azioni()] == ["Click"]
    assert mcp.nomi() == ["Snapshot", "Click", "Snapshot"]


def test_etichetta_nella_barra_delle_applicazioni_non_conta(banco, monkeypatch):
    # "Start" esiste solo nella barra delle applicazioni, non nella finestra in primo piano.
    mcp = FakeMCP([CALC])
    d = _esegui(banco, monkeypatch, mcp, "Calcolatrice", [_click("Start")])
    assert d["stopped_at"] == 1 and mcp.azioni() == []


def test_troppe_etichette_uguali_stop(banco, monkeypatch):
    banco["primo_piano"] = ("notepad", "*Senza titolo - Blocco note")
    banco["al_punto"] = "notepad"
    te._BERSAGLIO_PC[SID] = "Blocco note"
    chiamate = []
    monkeypatch.setattr(system_one, "decidi", lambda *a, **k: chiamate.append(a))
    mcp = FakeMCP([BLOCCO])
    d = _esegui(banco, monkeypatch, mcp, "Blocco note", [_click("Nome", {"testo": "x"})])
    assert d["stopped_at"] == 1 and "elements are labelled" in d["reason"]
    assert chiamate == [] and mcp.azioni() == []


def _esplora(banco):
    banco["primo_piano"] = ("explorer", "progetto-lab - Esplora file")
    banco["al_punto"] = "explorer"
    te._BERSAGLIO_PC[SID] = "Esplora file"


def test_ambigua_risolta_da_system_one(banco, monkeypatch):
    _esplora(banco)
    visti = {}

    def _decidi(stato, domanda, opzioni, **k):
        visti.update(stato=stato, domanda=domanda, opzioni=list(opzioni), k=k)
        return system_one.Voto("B", 0.95, 0.99, {"A": 0.02, "B": 0.95, "C": 0.02, "D": 0.01})

    monkeypatch.setattr(system_one, "decidi", _decidi)
    mcp = FakeMCP([ESPLORA], waitfor=_satisfied)
    d = _esegui(banco, monkeypatch, mcp, "Esplora file", [_click("Questo PC", {"finestra": "Questo PC"})])
    assert d["result"] == "completed", d
    assert mcp.azioni() == [("Click", {"loc": [247, 64]})]
    assert d["steps"][0]["proof"].startswith("System One B 0.95")
    # Formato elemento_ui del banco: stato, domanda e opzioni con "nessuno adatto" in coda.
    assert visti["domanda"] == "Quale elemento va cliccato per il passo da fare adesso?"
    assert visti["stato"] == (
        'Finestra in primo piano: "progetto-lab - Esplora file"\n'
        'Richiesta dell\'utente: "fai 7 per 8 nella calcolatrice"\n'
        'Passo da fare adesso: cliccare l\'elemento "Questo PC"; risultato atteso: finestra "Questo PC"'
    )
    assert visti["opzioni"] == [
        '(91,670) elemento albero "Questo PC" in pannello "Host controlli"',
        '(247,64) pulsante di menu combinato "Questo PC"',
        '(326,64) pulsante dividi "Questo PC"',
        "nessuno adatto",
    ]
    assert visti["k"]["modello"] == "lfm-vista"


@pytest.mark.parametrize("voto", [
    None,
    system_one.Voto("A", 0.6, 0.99, {"A": 0.6, "B": 0.2, "C": 0.1, "D": 0.1}),
    system_one.Voto("D", 0.97, 0.99, {"A": 0.01, "B": 0.01, "C": 0.01, "D": 0.97}),
])
def test_ambigua_non_risolta_stop_prima(banco, monkeypatch, voto):
    _esplora(banco)
    monkeypatch.setattr(system_one, "decidi", lambda *a, **k: voto)
    mcp = FakeMCP([ESPLORA], waitfor=_satisfied)
    d = _esegui(banco, monkeypatch, mcp, "Esplora file", [_click("Questo PC", {"finestra": "Questo PC"})])
    assert d["stopped_at"] == 1 and "not sure" in d["reason"]
    assert mcp.azioni() == []


def test_ambigua_senza_atteso_stop_senza_system_one(banco, monkeypatch):
    _esplora(banco)
    chiamate = []
    monkeypatch.setattr(system_one, "decidi", lambda *a, **k: chiamate.append(a))
    mcp = FakeMCP([ESPLORA])
    d = _esegui(banco, monkeypatch, mcp, "Esplora file", [_click("Dettagli")])
    assert d["stopped_at"] == 1 and "add `atteso`" in d["reason"]
    assert chiamate == [] and mcp.azioni() == []


def test_una_sola_ambigua_per_sequenza(banco, monkeypatch):
    _esplora(banco)
    monkeypatch.setattr(system_one, "decidi", lambda *a, **k: system_one.Voto(
        "A", 0.96, 0.99, {"A": 0.96, "B": 0.02, "C": 0.02}))
    mcp = FakeMCP([ESPLORA], waitfor=_satisfied)
    d = _esegui(banco, monkeypatch, mcp, "Esplora file", [
        _click("Questo PC", {"finestra": "Questo PC"}),
        _click("Dettagli", {"elemento": "Nome"}),
    ])
    assert d["stopped_at"] == 2 and "already used" in d["reason"]
    assert len(mcp.azioni()) == 1


def test_ambigua_con_atteso_non_confermato_stop(banco, monkeypatch):
    _esplora(banco)
    monkeypatch.setattr(system_one, "decidi", lambda *a, **k: system_one.Voto(
        "A", 0.96, 0.99, {"A": 0.96, "B": 0.02, "C": 0.02}))
    mcp = FakeMCP([ESPLORA], waitfor=_not_met)
    d = _esegui(banco, monkeypatch, mcp, "Esplora file", [
        _click("Questo PC", {"finestra": "Questo PC"}), _click("Dettagli"),
    ])
    assert d["stopped_at"] == 1 and len(mcp.azioni()) == 1
    assert d["steps"][0]["outcome"] == "not confirmed"


# ── irreversibili ─────────────────────────────────────────────────────────


def test_irreversibile_stop_prima_con_chiamata_singola(banco, monkeypatch):
    mcp = FakeMCP([CALC])
    d = _esegui(banco, monkeypatch, mcp, "Calcolatrice", [_click("Sette"), _click("Cancella")])
    assert d["stopped_at"] == 2 and "irreversible" in d["reason"]
    assert "mcp__windows__Click(loc=[210, 300])" in d["next"]
    assert [a["loc"] for _, a in mcp.azioni()] == [[50, 400]]


@pytest.mark.parametrize("tasti", ["alt+f4", "ctrl+s", "enter", "delete"])
def test_shortcut_irreversibile_stop(banco, monkeypatch, tasti):
    mcp = FakeMCP([CALC])
    d = _esegui(banco, monkeypatch, mcp, "Calcolatrice", [{"azione": "shortcut", "tasti": tasti}])
    assert d["stopped_at"] == 1 and "irreversible" in d["reason"]
    assert "mcp__windows__Shortcut(shortcut=" in d["next"]
    assert mcp.azioni() == []


def test_type_con_a_capo_irreversibile(banco, monkeypatch):
    banco["primo_piano"] = ("notepad", "*Senza titolo - Blocco note")
    banco["al_punto"] = "notepad"
    te._BERSAGLIO_PC[SID] = "Blocco note"
    mcp = FakeMCP([BLOCCO])
    d = _esegui(banco, monkeypatch, mcp, "Blocco note", [
        {"azione": "type", "elemento": "Nome file:", "testo": "spesa.txt\n"}])
    assert d["stopped_at"] == 1 and "line break" in d["reason"]
    assert mcp.azioni() == []


def test_app_non_fidata_ogni_clic_irreversibile(banco, monkeypatch):
    # Stanza 4, A3: fuori dalle app native fidate l'etichetta non prova niente.
    monkeypatch.setenv("ODYSSEUS_PC_APP_FIDATE", "")
    mcp = FakeMCP([CALC])
    d = _esegui(banco, monkeypatch, mcp, "Calcolatrice", [_click("Sette")])
    assert d["stopped_at"] == 1 and "trusted native apps" in d["reason"]
    assert mcp.azioni() == []


def test_processo_sotto_il_punto_diverso_irreversibile(banco, monkeypatch):
    banco["al_punto"] = "teams"
    mcp = FakeMCP([CALC])
    d = _esegui(banco, monkeypatch, mcp, "Calcolatrice", [_click("Sette")])
    assert d["stopped_at"] == 1 and "teams" in d["reason"]
    assert mcp.azioni() == []


# ── finestra, presidio, popup, diff ───────────────────────────────────────


@pytest.mark.parametrize("primo_piano", [
    ("windowsterminal", "PowerShell"),
    ("notepad", "Senza titolo - Blocco note"),
])
def test_finestra_sbagliata_stop(banco, monkeypatch, primo_piano):
    banco["primo_piano"] = primo_piano
    monkeypatch.setenv("ODYSSEUS_PC_APP_FIDATE", "calculatorapp,windowsterminal,notepad")
    mcp = FakeMCP([CALC])
    d = _esegui(banco, monkeypatch, mcp, "Calcolatrice", [{"azione": "shortcut", "tasti": "ctrl+n"}])
    assert d["stopped_at"] == 1 and "refused" in d["reason"]
    assert mcp.azioni() == []


def test_app_della_sequenza_diversa_dal_primo_piano_stop(banco, monkeypatch):
    mcp = FakeMCP([CALC])
    d = _esegui(banco, monkeypatch, mcp, "Blocco note", [{"azione": "shortcut", "tasti": "ctrl+n"}])
    assert d["stopped_at"] == 1 and "not 'Blocco note'" in d["reason"]
    assert mcp.azioni() == []


def test_senza_app_dichiarata_stop(banco, monkeypatch):
    te._BERSAGLIO_PC.pop(SID, None)
    mcp = FakeMCP([CALC])
    d = _esegui(banco, monkeypatch, mcp, "Calcolatrice", [_click("Sette")])
    assert d["stopped_at"] == 1 and "no target application" in d["reason"]
    assert mcp.azioni() == []


def test_presidio_cursore_stop(banco, monkeypatch):
    banco["cursore"] = [(640, 360), (641, 360)]
    mcp = FakeMCP([CALC])
    d = _esegui(banco, monkeypatch, mcp, "Calcolatrice", [_click("Sette")])
    assert d["stopped_at"] == 1 and "mouse moved" in d["reason"]
    assert mcp.azioni() == []


def test_presidio_cursore_fra_un_passo_e_l_altro(banco, monkeypatch):
    # partenza, controllo passo 1, dopo il clic (50,400), controllo passo 2: mosso.
    banco["cursore"] = [(640, 360), (640, 360), (50, 400), (700, 500)]
    mcp = FakeMCP([CALC])
    d = _esegui(banco, monkeypatch, mcp, "Calcolatrice", [_click("Sette"), _click("Otto")])
    assert d["stopped_at"] == 2 and "mouse moved" in d["reason"]
    assert len(mcp.azioni()) == 1


def test_cursore_illeggibile_stop(banco, monkeypatch):
    banco["cursore"] = [None]
    mcp = FakeMCP([CALC])
    d = _esegui(banco, monkeypatch, mcp, "Calcolatrice", [_click("Sette")])
    assert d["stopped_at"] == 1 and mcp.chiamate == []


def test_diff_vuoto_stop_mai_riuscito(banco, monkeypatch):
    banco["schermo_fermo"] = True
    mcp = FakeMCP([CALC])
    d = _esegui(banco, monkeypatch, mcp, "Calcolatrice", [_click("Sette"), _click("Otto")])
    assert d["result"] == "stopped" and d["stopped_at"] == 1
    assert "no visible change" in d["reason"]
    assert d["steps"][0]["outcome"] == "not confirmed"
    assert mcp.nomi() == ["Snapshot", "Click"]  # nessuna chiamata dopo lo stop
    assert "albero_ui_note" in d


def test_atteso_non_confermato_e_schermo_cambiato_stop_l3(banco, monkeypatch):
    mcp = FakeMCP([CALC], waitfor=_not_met)
    d = _esegui(banco, monkeypatch, mcp, "Calcolatrice", [_click("Uguale a", {"testo": "56"}), _click("Otto")])
    assert d["stopped_at"] == 1 and "eyes check is off" in d["reason"]
    assert len(mcp.azioni()) == 1


def test_l1_confermato_non_serve_il_diff(banco, monkeypatch):
    banco["schermo_fermo"] = True
    mcp = FakeMCP([CALC], waitfor=_satisfied)
    d = _esegui(banco, monkeypatch, mcp, "Calcolatrice", [_click("Uguale a", {"testo": "56"})])
    assert d["result"] == "completed"


def test_popup_non_atteso_stop(banco, monkeypatch):
    mcp = FakeMCP([CALC, _con_finestra_nuova(CALC, "Errore di Calcolatrice")])
    d = _esegui(banco, monkeypatch, mcp, "Calcolatrice", [_click("Sette"), _click("Otto")])
    assert d["stopped_at"] == 1 and "new window" in d["reason"]
    assert len(mcp.azioni()) == 1


def test_finestra_nuova_attesa_non_ferma(banco, monkeypatch):
    mcp = FakeMCP([CALC, _con_finestra_nuova(CALC, "Cronologia")], waitfor=_satisfied)
    d = _esegui(banco, monkeypatch, mcp, "Calcolatrice", [_click("Apri cronologia", {"finestra": "Cronologia"})])
    assert d["result"] == "completed", d


def test_azione_fallita_stop(banco, monkeypatch):
    mcp = FakeMCP([CALC], esiti={"Click": {"error": "boom", "exit_code": 1}})
    d = _esegui(banco, monkeypatch, mcp, "Calcolatrice", [_click("Sette"), _click("Otto")])
    assert d["stopped_at"] == 1 and "failed" in d["reason"]
    assert mcp.nomi() == ["Snapshot", "Click"]


# ── tetti ─────────────────────────────────────────────────────────────────


def test_tetto_passi_nessuna_chiamata(banco, monkeypatch):
    mcp = FakeMCP([CALC])
    uscita = _esegui(banco, monkeypatch, mcp, "Calcolatrice", [_click("Sette")] * 5)
    assert uscita["exit_code"] == 1 and "at most 4 steps" in uscita["error"]
    assert mcp.chiamate == []


def test_tetto_tempo(banco, monkeypatch):
    mcp = FakeMCP([CALC], orologio=banco["orologio"], costo_s=4.0)
    d = _esegui(banco, monkeypatch, mcp, "Calcolatrice",
                [_click("Sette"), _click("Otto"), _click("Nove"), _click("Sei")])
    assert d["result"] == "stopped" and "time limit" in d["reason"]
    assert 1 <= len(mcp.azioni()) < 4
    assert d["seconds"] <= ps.TETTO_S


@pytest.mark.parametrize("passi, frase", [
    ([{"azione": "doppio", "elemento": "Sette"}], "click, type or shortcut"),
    ([{"azione": "click"}], "`elemento` is required"),
    ([{"azione": "type", "elemento": "Nome file:"}], "`testo` is required"),
    ([{"azione": "shortcut"}], "`tasti` is required"),
    ([{"azione": "click", "elemento": "Sette", "atteso": {"testo": "7", "finestra": "x"}}], "exactly one key"),
    ([{"azione": "shortcut", "tasti": "ctrl+n", "atteso": {"valore": "x"}}], "needs an element"),
    ([], "1 to 4 steps"),
])
def test_argomenti_sbagliati_nessuna_chiamata(banco, monkeypatch, passi, frase):
    mcp = FakeMCP([CALC])
    uscita = _esegui(banco, monkeypatch, mcp, "Calcolatrice", passi)
    assert uscita["exit_code"] == 1 and frase in uscita["error"]
    assert mcp.chiamate == []


def test_mappa_r0_scritta_dagli_snapshot(banco, monkeypatch):
    monkeypatch.setenv("ODYSSEUS_PC_IRREVERSIBILI_SCHEDA", "1")
    mcp = FakeMCP([CALC])
    d = _esegui(banco, monkeypatch, mcp, "Calcolatrice", [_click("Sette")])
    assert d["result"] == "completed"
    assert SID in te._MAPPA_PC  # l'albero dopo l'ultimo passo e' la mappa nuova


def test_strumento_disattivato_nella_chat(banco, monkeypatch):
    mcp = FakeMCP([CALC])
    banco["mcp"] = mcp
    monkeypatch.setattr(ps, "_mcp", lambda: mcp)
    uscita = asyncio.run(ps.esegui({"app": "Calcolatrice", "passi": [_click("Sette")]},
                                   {"session_id": SID, "disabled_tools": {"mcp__windows__Click"}}))
    assert uscita["exit_code"] == 1 and "disabled" in uscita["error"]
    assert mcp.chiamate == []


# ── diff pixel ────────────────────────────────────────────────────────────


def test_diff_maschera_cio_che_cambia_fra_i_due_dopo():
    prima = Image.new("L", ps.DIFF_LATO, 0)
    dopo1 = prima.copy()
    ImageDraw.Draw(dopo1).rectangle([100, 100, 130, 130], fill=255)  # "spinner" acceso
    dopo2 = prima.copy()  # spinner spento
    assert ps.diff_pixel(prima, dopo1, dopo2)["cambiato"] is False
    ImageDraw.Draw(dopo1).rectangle([300, 50, 320, 70], fill=200)  # cambio stabile
    ImageDraw.Draw(dopo2).rectangle([300, 50, 320, 70], fill=200)
    d = ps.diff_pixel(prima, dopo1, dopo2, (1920, 1080))
    assert d["cambiato"] is True and d["bbox"] == [1200, 200, 1284, 284]


def test_diff_esclude_la_barra_e_rispetta_l_area_minima(monkeypatch):
    prima = Image.new("L", ps.DIFF_LATO, 0)
    dopo = prima.copy()
    ImageDraw.Draw(dopo).rectangle([0, 262, 479, 269], fill=255)  # barra delle applicazioni
    assert ps.diff_pixel(prima, dopo, dopo)["cambiato"] is False
    piccolo = prima.copy()
    ImageDraw.Draw(piccolo).rectangle([10, 10, 13, 13], fill=255)  # 16 px < 25
    assert ps.diff_pixel(prima, piccolo, piccolo)["cambiato"] is False
    monkeypatch.setenv(ps.AREA_MIN_ENV, "0.01")  # 12 px
    assert ps.diff_pixel(prima, piccolo, piccolo)["cambiato"] is True


# ── leva, registro, paniere ───────────────────────────────────────────────


def test_leva_spenta_tool_assente(monkeypatch):
    monkeypatch.delenv(ps.LEVA_PC_SEQUENZA, raising=False)
    from src.agent_tools import TOOL_HANDLERS, TOOL_TAGS
    from src.tool_schemas import FUNCTION_TOOL_SCHEMAS, function_call_to_tool_block
    assert "pc_sequenza" not in TOOL_HANDLERS and "pc_sequenza" not in TOOL_TAGS
    assert all(s["function"]["name"] != "pc_sequenza" for s in FUNCTION_TOOL_SCHEMAS)
    assert schemi.PC_SEQUENZA_SCHEMA not in schemi.VISTA_TOOL_SCHEMAS
    assert function_call_to_tool_block("pc_sequenza", '{"app": "x", "passi": []}') is None
    assert ps.PC_SEQUENZA_TOOL_HANDLERS == {}
    assert ps.nomi_nel_paniere(vista=True, computer=True) == set()
    assert ps.nomi_da_spegnere(vista=False, computer=False) == set()
    uscita = asyncio.run(ps.esegui({"app": "Calcolatrice", "passi": [_click("Sette")]}, {}))
    assert uscita["exit_code"] == 1 and "turned off" in uscita["error"]


def test_leva_spenta_paniere_del_selettore_invariato(monkeypatch):
    monkeypatch.delenv(ps.LEVA_PC_SEQUENZA, raising=False)
    from routes.chat_routes import _forzati_per_selettore
    nomi = _forzati_per_selettore(vista=True, browser=False, computer=True, osint=False,
                                  financial=False, ricerca=False)
    assert "pc_sequenza" not in nomi


def test_leva_accesa_paniere_solo_con_vista_e_computer(monkeypatch):
    monkeypatch.setenv(ps.LEVA_PC_SEQUENZA, "1")
    monkeypatch.setattr(ps, "PC_SEQUENZA_TOOL_NAMES", frozenset({"pc_sequenza"}))
    assert ps.nomi_nel_paniere(vista=True, computer=True) == {"pc_sequenza"}
    assert ps.nomi_nel_paniere(vista=True, computer=False) == set()
    assert ps.nomi_nel_paniere(vista=False, computer=True) == set()
    assert ps.nomi_da_spegnere(vista=True, computer=False) == {"pc_sequenza"}
    assert ps.nomi_da_spegnere(vista=True, computer=True) == set()
    from routes.chat_routes import _forzati_per_selettore
    assert "pc_sequenza" in _forzati_per_selettore(vista=True, browser=False, computer=True, osint=False,
                                                   financial=False, ricerca=False)
    assert "pc_sequenza" not in _forzati_per_selettore(vista=True, browser=True, computer=False, osint=False,
                                                       financial=False, ricerca=False)


def test_schema_e_regola():
    f = schemi.PC_SEQUENZA_SCHEMA["function"]
    assert f["name"] == "pc_sequenza"
    assert f["parameters"]["properties"]["passi"]["maxItems"] == ps.MAX_PASSI
    assert len(f["description"].split()) < 85  # sotto i 110 token
    assert "\u2014" not in f["description"] and "\u2014" not in schemi.REGOLA_PC_SEQUENZA
    for regole in (schemi.REGOLE_VISTA_LITE, schemi.REGOLE_VISTA_PIENA):
        nuove = schemi.regole_con_pc_sequenza(regole)
        assert nuove.startswith(regole.split("\n", 1)[0])
        assert nuove.rstrip().endswith(regole.rstrip().rsplit("\n", 1)[1])
        assert schemi.REGOLA_PC_SEQUENZA in nuove and len(nuove) > len(regole)
