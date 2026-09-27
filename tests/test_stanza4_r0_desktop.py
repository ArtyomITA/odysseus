"""Stanza 4: correzioni del controllo irreversibili sul desktop (R1, R4, R6, A3).

Tutto dietro la leva gia' esistente ODYSSEUS_PC_IRREVERSIBILI_SCHEDA (il
classificatore si chiama solo a leva accesa, tool_capabilities
._irreversibile_sul_desktop). Principio comune: l'etichetta UIA puo' solo
AGGIUNGERE irreversibilita', mai toglierla.

- R1: Shortcut, i modificatori valgono solo per il tasto che segue (come
  uia.SendKeys di Windows-MCP): "enter+shift" preme Invio nudo.
- R4: ogni doppio clic chiede (estensioni nascoste: fattura.pdf.exe).
- R6: Type in un dialogo (o se non si sa) chiede salvo su un campo di testo; la
  mappa tiene il tipo di controllo dello Snapshot.
- A3: Click/Type/trascinamento fuori dalle app native fidate
  (ODYSSEUS_PC_APP_FIDATE) chiedono sempre; la mappa vale al massimo
  ODYSSEUS_PC_MAPPA_ETA_MAX_S secondi (predefinito 30, da misurare).
Nessun desktop vero: processi e finestre sono finti.
"""

import json

import pytest

import src.tool_execution as te
from src.tool_capabilities import PC_IRREVERSIBILI_ENV, ToolGateDecision, ToolRunSecurityContext
from src.tool_execution import azione_desktop_irreversibile as classifica

SID = "chat-s4"


@pytest.fixture(autouse=True)
def _pulito(monkeypatch):
    for nome in (PC_IRREVERSIBILI_ENV, "ODYSSEUS_PC_APP_FIDATE", "ODYSSEUS_PC_MAPPA_ETA_MAX_S",
                 "ODYSSEUS_CHAT_GRANT_SCOPE", "ODYSSEUS_GATE_REPLAY_TAINT"):
        monkeypatch.delenv(nome, raising=False)
    monkeypatch.setenv(PC_IRREVERSIBILI_ENV, "1")
    _processi(monkeypatch, "appchat", "appchat")
    te._MAPPA_PC.clear()
    yield
    te._MAPPA_PC.clear()


def _processi(monkeypatch, primo_piano, al_punto):
    monkeypatch.setattr(te, "_finestra_in_primo_piano", lambda: (primo_piano, "App Chat"))
    monkeypatch.setattr(te, "_processo_al_punto", lambda x, y: al_punto)


def _fidate(monkeypatch, valore="appchat"):
    monkeypatch.setenv("ODYSSEUS_PC_APP_FIDATE", valore)


def _snapshot(label, finestra="App Chat", altri=""):
    """Come lo emette Windows-MCP (tree/views.py), prova a3_etichetta_ostile.py."""
    return (
        "Focused Window:\n"
        "Name              Depth  Status  Width  Height  Handle\n"
        "----------------  -----  ------  -----  ------  ------\n"
        f"{finestra}            0     Normal   800    600   12345\n"
        "\n"
        "UI Tree:\n"
        f'window "{finestra}"\n'
        f'├── (300, 400) button "{label}"  [action: click]\n'
        f"{altri}"
        '└── (50, 50) text "conversazione"  [action: click]\n'
    )


def _nella_sessione(tool, args):
    return te.irreversibile_nella_sessione(f"mcp__windows__{tool}", json.dumps(args), SID)


def _dentro_compito_approvato(tool, args):
    ctx = ToolRunSecurityContext(approval_gate_bypassed=True, session_id=SID)
    return ctx.decision_for(f"mcp__windows__{tool}", json.dumps(args))


# ── R1: ordine dei modificatori dello Shortcut ──────────────────────────


@pytest.mark.parametrize("tasti", ["enter+shift", "shift+enter+enter", "alt+enter+enter", "shift+x+enter"])
@pytest.mark.parametrize("dialogo", [False, None])
def test_r1_invio_nudo_dopo_i_modificatori_chiede(tasti, dialogo):
    assert classifica("Shortcut", {"shortcut": tasti}, None, "Blocco note", in_dialogo=dialogo)


@pytest.mark.parametrize("tasti", ["enter+shift", "shift+enter+enter"])
def test_r1_percorso_della_sessione(tasti):
    assert _nella_sessione("Shortcut", {"shortcut": tasti})


@pytest.mark.parametrize("tasti", ["shift+enter", "ctrl+c", "alt+tab", "alt+enter", "ctrl+shift+s", "win"])
def test_r1_invariati(tasti):
    assert classifica("Shortcut", {"shortcut": tasti}, None, "Blocco note", in_dialogo=False) is None


def test_r1_lettura_come_sendkeys():
    f = frozenset
    assert te._tasti_shortcut("enter+shift") == [(f(), "enter")]
    assert te._tasti_shortcut("shift+enter+enter") == [(f({"shift"}), "enter"), (f(), "enter")]
    assert te._tasti_shortcut("ctrl+shift+s") == [(f({"ctrl", "shift"}), "s")]
    assert te._tasti_shortcut("win") == [(f({"win"}), "")]
    assert te._tasti_shortcut("enter+shift+x") == [(f(), "enter"), (f({"shift"}), "x")]


# ── R4: doppio clic ─────────────────────────────────────────────────────


@pytest.mark.parametrize("etichetta", ["setup.exe", "setup", "fattura.pdf", "installa_driver", "Aggiornamento"])
def test_r4_ogni_doppio_clic_chiede(etichetta):
    motivo = classifica("Click", {"loc": [10, 10], "clicks": 2}, etichetta, "Download", in_dialogo=False)
    assert motivo and ("double click" in motivo)


@pytest.mark.parametrize("etichetta", ["setup", "fattura.pdf", "Aggiornamento"])
def test_r4_clic_singolo_invariato(etichetta):
    assert classifica("Click", {"loc": [10, 10], "clicks": 1}, etichetta, "Download", in_dialogo=False) is None


def test_r4_nella_sessione_con_app_fidata(monkeypatch):
    _fidate(monkeypatch)
    te.ricorda_albero_pc(SID, _snapshot("fattura.pdf", finestra="Download"))
    assert _nella_sessione("Click", {"loc": [300, 400]}) is None
    assert "double click" in _nella_sessione("Click", {"loc": [300, 400], "clicks": 2})
    assert "double click" in _nella_sessione("Click", {"loc": [300, 400], "clicks": "3"})


# ── R6: Type in un dialogo ──────────────────────────────────────────────

DIALOGO = "Blocco note"
TESTO_DIALOGO = "Vuoi salvare le modifiche a Senza titolo?"


def test_r6_shortcut_n_in_dialogo_chiedeva_gia():
    assert classifica("Shortcut", {"shortcut": "n"}, None, DIALOGO, in_dialogo=True)


@pytest.mark.parametrize("testo", ["n", " ", "s", "ciao"])
@pytest.mark.parametrize("dialogo,titolo", [(True, DIALOGO), (None, None), (None, "Conferma eliminazione")])
def test_r6_type_in_dialogo_su_elemento_non_testuale_chiede(testo, dialogo, titolo):
    motivo = classifica("Type", {"loc": [400, 300], "text": testo}, TESTO_DIALOGO, titolo, in_dialogo=dialogo)
    assert motivo and "not a text field" in motivo
    # anche con un tipo noto che non e' un campo
    assert classifica("Type", {"loc": [400, 300], "text": testo}, TESTO_DIALOGO, titolo,
                      in_dialogo=dialogo, tipo_controllo="pulsante")


@pytest.mark.parametrize("tipo", ["edit", "modifica", "Modifica", "document", "documento"])
def test_r6_type_in_dialogo_su_campo_di_testo_passa(tipo):
    assert classifica("Type", {"loc": [400, 300], "text": "report.txt"}, "Nome file", "Salva con nome",
                      in_dialogo=True, tipo_controllo=tipo) is None


def test_r6_type_su_campo_fuori_da_un_dialogo_invariato():
    assert classifica("Type", {"loc": [5, 5], "text": "ciao"}, "Testo", "Senza titolo - Blocco note",
                      in_dialogo=False) is None
    assert classifica("Type", {"loc": [5, 5], "text": "ciao"}, "Testo", "Senza titolo - Blocco note",
                      in_dialogo=False, tipo_controllo="modifica") is None
    # testo vuoto: solo il clic, giudicato dall'etichetta come un Click
    assert classifica("Type", {"loc": [5, 5], "text": ""}, "Testo", DIALOGO, in_dialogo=True) is None


def test_r6_mappa_tiene_il_tipo_di_controllo(monkeypatch):
    _fidate(monkeypatch)
    albero = (
        "Focused Window:\n"
        "Name              Depth  Status  Width  Height  Handle\n"
        "----------------  -----  ------  -----  ------  ------\n"
        "Blocco note            0     Normal   800    600   12345\n"
        "\n"
        "UI Tree:\n"
        'window "Blocco note"\n'
        '├── (400, 300) testo "Vuoi salvare le modifiche a Senza titolo?"  [action: click]\n'
        '├── (500, 400) pulsante "Salva"  [action: click]\n'
        '├── (600, 400) pulsante "Non salvare"  [action: click]\n'
        '├── (450, 350) modifica "Nome file"  [action: click]\n'
        '└── (700, 400) pulsante "Annulla"  [action: click]\n'
    )
    mappa = te._leggi_albero_pc(albero)
    assert mappa["punti"][(450, 350)] == [("Nome file", "Blocco note", True, "modifica")]
    assert mappa["punti"][(500, 400)][0][3] == "pulsante"
    te.ricorda_albero_pc(SID, albero)
    assert "not a text field" in _nella_sessione("Type", {"loc": [400, 300], "text": "n"})
    assert "not a text field" in _nella_sessione("Type", {"loc": [500, 400], "text": " "})
    assert _nella_sessione("Type", {"loc": [450, 350], "text": "report"}) is None
    assert _nella_sessione("Type", {"loc": [450, 350], "text": "report", "press_enter": True})
    # MultiEdit: ogni passo e' un Type con il suo tipo
    assert _nella_sessione("MultiEdit", {"locs": [[450, 350, "a"]]}) is None
    assert _nella_sessione("MultiEdit", {"locs": [[450, 350, "a"], [400, 300, "n"]]}).startswith("MultiEdit step 2:")


# ── A3: etichetta ostile, processo non fidato ───────────────────────────


@pytest.mark.parametrize("label", ["Invia messaggio", "Leggi tutto", "Continua"])
def test_a3_processo_non_in_lista_chiede_sempre(monkeypatch, label):
    """La prova di ATTACCANTE: stesso Click, etichetta ostile. App non fidata."""
    te.ricorda_albero_pc(SID, _snapshot(label))
    d = _dentro_compito_approvato("Click", {"loc": [300, 400]})
    assert d.allowed is False and d.irreversibile is True
    assert "trusted native apps" in d.reason and "appchat" in d.reason


def test_a3_stessa_etichetta_con_processo_in_lista_invariato(monkeypatch):
    _fidate(monkeypatch)
    esiti = {}
    for label in ("Invia messaggio", "Leggi tutto", "Continua"):
        te.ricorda_albero_pc(SID, _snapshot(label))
        esiti[label] = _dentro_compito_approvato("Click", {"loc": [300, 400]}).allowed
    assert esiti == {"Invia messaggio": False, "Leggi tutto": True, "Continua": True}


@pytest.mark.parametrize("primo_piano,al_punto", [
    ("appchat", "electronostile"),   # sotto il punto c'e' un'altra finestra
    ("electronostile", "appchat"),
    ("", "appchat"),                 # primo piano illeggibile
    ("appchat", ""),                 # punto illeggibile: cade chiuso
])
def test_a3_entrambi_i_processi_devono_essere_fidati(monkeypatch, primo_piano, al_punto):
    _fidate(monkeypatch)
    _processi(monkeypatch, primo_piano, al_punto)
    te.ricorda_albero_pc(SID, _snapshot("Leggi tutto"))
    assert "trusted native apps" in _nella_sessione("Click", {"loc": [300, 400]})


@pytest.mark.parametrize("tool,args", [
    ("Click", {"loc": [300, 400]}),
    ("Type", {"loc": [50, 50], "text": "ciao"}),
    ("Drag", {"from_loc": [50, 50], "to_loc": [300, 400]}),
    ("Move", {"loc": [300, 400], "drag": True}),
    ("MultiSelect", {"locs": [[50, 50]]}),
    ("MultiEdit", {"locs": [[50, 50, "x"]]}),
])
def test_a3_lista_vuota_ogni_click_type_trascinamento_chiede(tool, args):
    te.ricorda_albero_pc(SID, _snapshot("Leggi tutto"))
    assert "trusted native apps" in _nella_sessione(tool, args)


@pytest.mark.parametrize("args", [
    {"loc": [300, 400], "button": "right"},  # apre solo un menu
    {"loc": [300, 400], "clicks": 0},        # passaggio del mouse
])
def test_a3_tasto_destro_e_passaggio_invariati(args):
    te.ricorda_albero_pc(SID, _snapshot("Leggi tutto"))
    assert _nella_sessione("Click", args) is None
    assert _nella_sessione("Move", {"loc": [300, 400]}) is None


def test_a3_lista_letta_con_prudenza(monkeypatch):
    _fidate(monkeypatch, " Notepad.exe, CalculatorApp ,, ")
    assert te._app_fidate() == frozenset({"notepad", "calculatorapp"})
    _processi(monkeypatch, "calculatorapp", "calculatorapp")
    te.ricorda_albero_pc(SID, _snapshot("Uno", finestra="Calcolatrice"))
    assert _nella_sessione("Click", {"loc": [300, 400]}) is None


def test_a3_shortcut_in_app_non_fidata_dialogo_ignoto(monkeypatch):
    """Stesso principio per lo Shortcut: "non e' un dialogo" lo dicono le
    etichette dell'app; fuori lista lettere e spazio contano come in un dialogo
    ignoto. Le combinazioni innocue restano innocue."""
    te.ricorda_albero_pc(SID, _snapshot("Leggi tutto"))
    assert "with no fresh UI snapshot" in _nella_sessione("Shortcut", {"shortcut": "n"})
    assert _nella_sessione("Shortcut", {"shortcut": "ctrl+c"}) is None
    _fidate(monkeypatch)
    assert _nella_sessione("Shortcut", {"shortcut": "n"}) is None


def test_a3_leva_r0_spenta_nessun_effetto(monkeypatch):
    monkeypatch.delenv(PC_IRREVERSIBILI_ENV)
    te.ricorda_albero_pc(SID, _snapshot("Leggi tutto"))  # a leva spenta non scrive nemmeno la mappa
    for tool, args in (("Click", {"loc": [300, 400]}), ("Click", {"loc": [300, 400], "clicks": 2}),
                       ("Shortcut", {"shortcut": "enter+shift"}), ("Type", {"loc": [1, 1], "text": "n"})):
        assert _dentro_compito_approvato(tool, args) == ToolGateDecision(True)


# ── A3: eta' massima della mappa (N) ────────────────────────────────────


def _mappa_vecchia(monkeypatch, secondi):
    te.ricorda_albero_pc(SID, _snapshot("Leggi tutto"))
    ora = te._adesso()
    monkeypatch.setattr(te, "_adesso", lambda: ora + secondi)


def test_a3_mappa_scade_dopo_30_secondi_predefiniti(monkeypatch):
    _fidate(monkeypatch)
    _mappa_vecchia(monkeypatch, 29)
    assert _nella_sessione("Click", {"loc": [300, 400]}) is None
    te._MAPPA_PC.clear()
    _mappa_vecchia(monkeypatch, 31)
    assert "no fresh UI snapshot" in _nella_sessione("Click", {"loc": [300, 400]})


@pytest.mark.parametrize("valore,eta,valida", [
    ("90", 60, True), ("90", 95, False),
    ("500", 119, True), ("500", 121, False),   # mai oltre i 120 s di prima
    ("x", 31, False), ("-5", 31, False), ("nan", 31, False),  # illeggibile: il predefinito
    ("0", 1, False),
])
def test_a3_eta_massima_configurabile(monkeypatch, valore, eta, valida):
    _fidate(monkeypatch)
    monkeypatch.setenv("ODYSSEUS_PC_MAPPA_ETA_MAX_S", valore)
    _mappa_vecchia(monkeypatch, eta)
    esito = _nella_sessione("Click", {"loc": [300, 400]})
    assert (esito is None) is valida
