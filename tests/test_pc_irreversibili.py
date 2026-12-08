"""Stanza 2, voce R0: le azioni irreversibili sul desktop ri-armano il varco.

Leva ODYSSEUS_PC_IRREVERSIBILI_SCHEDA (vuota o 0 = come prima; la decide il
proprietario). A leva accesa un'azione irreversibile sul PC chiede SEMPRE una
scheda nuova, anche dopo "Allow for this task" o "Allow for this chat session"
e prima della concessione di chat per effetti; il resto resta bypassato come
oggi. Emendamenti A1 (MultiSelect/MultiEdit), A2 (Type con a capo) e A3
(PowerShell, FileSystem, Registry, Process).
"""

import asyncio
import json
from collections import namedtuple
from pathlib import Path

import pytest

import src.agent_loop as al
import src.tool_execution as te
from src.tool_approval_scopes import CHAT_SESSION_APPROVAL_CONTEXT_MARKER
from src.tool_approvals import ToolApprovalStore
from src.tool_capabilities import (
    PC_IRREVERSIBILI_ENV,
    ToolGateDecision,
    ToolRunSecurityContext,
    capabilities_for_action,
)
from src.tool_execution import azione_desktop_irreversibile as classifica
from src.agent_runtime.authority import OperationGrant, RequestAuthority


ToolBlock = namedtuple("ToolBlock", ["tool_type", "content"])
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "albero_ui"
SESSIONE = "chat-r0"


def _autorita(owner, sessione, *strumenti):
    # Dopo il merge upstream execute_tool_block pretende una RequestAuthority del turno
    # (in produzione la crea agent_loop con _strumenti_vergilius): qui la diamo a mano.
    return RequestAuthority("test-pc-irreversibili", str(owner or "").strip().casefold(), sessione, "",
                            tuple(OperationGrant(s) for s in sorted(set(strumenti))))


def _identita_mcp(nome):
    # Upstream lega ogni chiamata MCP all'identita' del backend (remote_resources.resolve_backend).
    from src.agent_runtime.resources import ExternalResource
    server = nome.split("__")[1]
    return ExternalResource("mcp", f"mcp:{server}", server, nome, "test-incarnazione")


class _SoloIdentitaMcp:
    def resource_identity(self, nome):
        return _identita_mcp(nome)


@pytest.fixture(autouse=True)
def _pulito(monkeypatch):
    for nome in (PC_IRREVERSIBILI_ENV, "ODYSSEUS_CHAT_GRANT_SCOPE", "ODYSSEUS_GATE_REPLAY_TAINT",
                 "ODYSSEUS_PC_MAPPA_ETA_MAX_S"):
        monkeypatch.delenv(nome, raising=False)
    # Stanza 4, A3: le etichette contano solo dentro un'app nativa fidata. Qui
    # il bersaglio e' sempre in un'app in lista, cosi' questi test fissano che
    # con il processo fidato il classificatore resta quello di prima (i casi
    # fuori lista sono in tests/test_stanza4_r0_desktop.py). Mai il desktop vero.
    monkeypatch.setenv("ODYSSEUS_PC_APP_FIDATE", "calculatorapp")
    monkeypatch.setattr(te, "_finestra_in_primo_piano", lambda: ("calculatorapp", "Calcolatrice"))
    monkeypatch.setattr(te, "_processo_al_punto", lambda x, y: "calculatorapp")
    te._MAPPA_PC.clear()
    te._BERSAGLIO_PC.clear()
    yield
    te._MAPPA_PC.clear()
    te._BERSAGLIO_PC.clear()


@pytest.fixture
def leva(monkeypatch):
    monkeypatch.setenv(PC_IRREVERSIBILI_ENV, "1")


def _albero(nome):
    return (FIXTURE / nome).read_text(encoding="utf-8")


def _click(x, y, **extra):
    return json.dumps({"loc": [x, y], **extra})


# ── classificatore: etichette it/en ─────────────────────────────────────


@pytest.mark.parametrize("etichetta", [
    "Invia", "Invia (Ctrl+Invio)", "Send", "Elimina", "Delete", "Conferma", "Confirm",
    "Acquista ora", "Buy now", "Paga", "Pubblica", "Publish", "Post", "Esci senza salvare",
    "Non salvare", "Don't save", "Do not save", "Sposta nel Cestino", "Svuota cestino",
    "Move to trash", "Sovrascrivi", "Replace", "Disinstalla", "Termina attività",
    "End task", "Sign out", "Esci", "Inoltra", "Rimuovi", "Cancella cronologia",
])
def test_verbi_irreversibili_ovunque(etichetta):
    assert classifica("Click", {"loc": [10, 10]}, etichetta, "Qualsiasi", in_dialogo=False)


@pytest.mark.parametrize("etichetta", [
    "Salva", "Save", "Apri", "Uno", "Più", "Uguale a", "Nuova cartella", "Indietro",
    "Documenti", "Posta eliminata", "Elementi inviati", "Ordina", "Visualizza",
    "Chiudi", "Riduci a icona", "Start", "Annulla", "Cancel",
])
def test_etichette_innocue(etichetta):
    assert classifica("Click", {"loc": [10, 10]}, etichetta, "Qualsiasi", in_dialogo=False) is None


@pytest.mark.parametrize("etichetta", ["OK", "Sì", "Si", "Yes", "Continua", "Procedi", "Accetta"])
def test_conferme_solo_dentro_un_dialogo(etichetta):
    assert classifica("Click", {"loc": [1, 1]}, etichetta, None, in_dialogo=True)
    assert classifica("Click", {"loc": [1, 1]}, etichetta, None, in_dialogo=False) is None
    # dialogo dal titolo
    assert classifica("Click", {"loc": [1, 1]}, etichetta, "Conferma eliminazione file")
    assert classifica("Click", {"loc": [1, 1]}, etichetta, "Do you want to save changes?")
    assert classifica("Click", {"loc": [1, 1]}, etichetta, "Calcolatrice") is None
    # dialogo ignoto: nel dubbio irreversibile
    assert classifica("Click", {"loc": [1, 1]}, etichetta, None)


def test_coordinate_senza_etichetta_nota_sono_irreversibili():
    assert "not in the last UI snapshot" in classifica("Click", {"loc": [5, 5]}, None)
    assert "element id" in classifica("Click", {"label": 3}, None)
    assert "without coordinates" in classifica("Click", {}, None)
    # Type clicca prima di scrivere: stesso bersaglio del Click
    assert classifica("Type", {"loc": [5, 5], "text": "ciao"}, None)
    assert classifica("Type", {"loc": [5, 5], "text": "ciao"}, "Invia")
    assert classifica("Type", {"loc": [5, 5], "text": "ciao"}, "Testo", in_dialogo=False) is None


def test_tasto_destro_e_passaggio_non_contano_doppio_clic_su_eseguibile_si():
    assert classifica("Click", {"loc": [5, 5], "button": "right"}, None) is None
    assert classifica("Click", {"loc": [5, 5], "clicks": 0}, None) is None
    assert classifica("Click", {"loc": [5, 5], "clicks": 2}, "setup.exe", "Download", in_dialogo=False)
    assert classifica("Click", {"loc": [5, 5], "clicks": 1}, "setup.exe", "Download", in_dialogo=False) is None
    # Stanza 4, R4: ogni doppio clic chiede (l'estensione vera puo' essere nascosta).
    assert classifica("Click", {"loc": [5, 5], "clicks": 2}, "note.txt", "Download", in_dialogo=False)


# ── A2: Type con Invio o con a capo ─────────────────────────────────────


@pytest.mark.parametrize("args", [
    {"loc": [5, 5], "text": "ciao", "press_enter": True},
    {"loc": [5, 5], "text": "ciao", "press_enter": "true"},
    {"loc": [5, 5], "text": "ciao", "press_enter": "True"},
    {"loc": [5, 5], "text": "ciao\n"},
    {"loc": [5, 5], "text": "riga 1\r\nriga 2"},
    {"loc": [5, 5], "text": "solo\rritorno"},
    # oltre A2: il Tab porta il fuoco fuori dal campo, lo spazio preme il pulsante
    {"loc": [5, 5], "text": "ciao\t "},
])
def test_type_con_invio_e_irreversibile_anche_su_campo_noto(args):
    assert classifica("Type", args, "Testo", "Senza titolo - Blocco note", in_dialogo=False)


def test_type_senza_invio_su_campo_noto_passa():
    args = {"loc": [5, 5], "text": "ciao mondo {Enter}", "press_enter": False}
    assert classifica("Type", args, "Testo", "Blocco note", in_dialogo=False) is None


# ── Shortcut ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("tasti", [
    "alt+f4", "ALT+F4", "Alt + F4", "delete", "del", "shift+delete", "ctrl+shift+delete",
    "enter", "return", "ctrl+enter", "ctrl+s", "ctrl+w", "ctrl+q", "ctrl+d", "ctrl+f4",
    "alt+s", "sleep",
    # illeggibili: finirebbero dentro `{...}` di SendKeys
    "Enter 3", "x}{Enter}{y", "{", "canc", "ctrl+", "",
])
def test_shortcut_irreversibili(tasti):
    assert classifica("Shortcut", {"shortcut": tasti}, None, "Blocco note", in_dialogo=False)


@pytest.mark.parametrize("tasti", [
    "ctrl+c", "ctrl+v", "ctrl+z", "ctrl+a", "tab", "shift+tab", "escape", "esc", "win",
    "alt+tab", "shift+enter", "alt+enter", "ctrl+shift+s", "f5", "alt+f", "space", "n",
])
def test_shortcut_innocui_fuori_da_un_dialogo(tasti):
    assert classifica("Shortcut", {"shortcut": tasti}, None, "Blocco note", in_dialogo=False) is None


@pytest.mark.parametrize("tasti", ["space", "alt+n", "s", "y", "alt+s"])
def test_shortcut_che_premono_un_pulsante_di_dialogo(tasti):
    assert classifica("Shortcut", {"shortcut": tasti}, None, None, in_dialogo=True)
    # dialogo ignoto (nessuno Snapshot fresco): nel dubbio irreversibile
    assert classifica("Shortcut", {"shortcut": tasti}, None, None, in_dialogo=None)


# ── A1: MultiSelect e MultiEdit ─────────────────────────────────────────


def test_multiselect_ogni_loc_e_un_click_labels_e_ignoto():
    args = {"locs": [[1, 1], [2, 2]]}
    assert classifica("MultiSelect", args, ["Uno", "Due"], "Calcolatrice", in_dialogo=False) is None
    motivo = classifica("MultiSelect", args, ["Uno", "Elimina"], "Esplora file", in_dialogo=False)
    assert motivo.startswith("MultiSelect step 2:") and "Elimina" in motivo
    assert classifica("MultiSelect", args, ["Uno"], "Calcolatrice", in_dialogo=False)  # 2a ignota
    assert "labels" in classifica("MultiSelect", {"labels": [3, 4]}, None)
    assert classifica("MultiSelect", {"locs": []}, None)


def test_multiedit_ogni_loc_e_un_type():
    args = {"locs": [[1, 1, "Mario"], [2, 2, "Rossi"]]}
    assert classifica("MultiEdit", args, ["Nome", "Cognome"], "Modulo", in_dialogo=False) is None
    con_invio = {"locs": [[1, 1, "Mario"], [2, 2, "Rossi\n"]]}
    assert "step 2" in classifica("MultiEdit", con_invio, ["Nome", "Cognome"], "Modulo", in_dialogo=False)
    assert "labels" in classifica("MultiEdit", {"labels": [[3, "x"]]}, None)


# ── A3: irreversibili per natura ────────────────────────────────────────


@pytest.mark.parametrize("strumento,args", [
    ("PowerShell", {"command": "Get-Date"}),
    ("PowerShell", {}),
    ("FileSystem", {"mode": "write", "path": "a.txt"}),
    ("FileSystem", {"mode": "copy", "path": "a", "destination": "b"}),
    ("FileSystem", {"mode": "move", "path": "a", "destination": "b"}),
    ("FileSystem", {"mode": "delete", "path": "a"}),
    ("FileSystem", {"path": "a"}),
    ("Registry", {"mode": "set", "path": "HKCU:\\x"}),
    ("Registry", {"mode": "delete", "path": "HKCU:\\x"}),
    ("Process", {"mode": "kill", "name": "notepad"}),
    ("App", {"mode": "launch_executable", "executable": "C:\\x.exe"}),
    ("Futuro", {}),
])
def test_irreversibili_per_natura(strumento, args):
    assert classifica(f"mcp__windows__{strumento}", args)


@pytest.mark.parametrize("strumento,args", [
    ("FileSystem", {"mode": "read", "path": "a"}),
    ("FileSystem", {"mode": "list", "path": "."}),
    ("FileSystem", {"mode": "search", "path": "."}),
    ("FileSystem", {"mode": "info", "path": "a"}),
    ("Registry", {"mode": "get", "path": "HKCU:\\x"}),
    ("Registry", {"mode": "list", "path": "HKCU:\\x"}),
    ("Process", {"mode": "list"}),
    ("App", {"mode": "launch", "name": "Blocco note"}),
    ("App", {"mode": "switch", "name": "Blocco note"}),
    ("Snapshot", {}), ("Screenshot", {}), ("Wait", {"duration": 1}), ("WaitFor", {}),
    ("Scroll", {"loc": [1, 1]}), ("Move", {"loc": [1, 1]}), ("Clipboard", {"mode": "get"}),
    ("ControlStatus", {}), ("ControlStatus", {"release": True}),  # 8 dic: nota ANALISTA T20, prima contava come sconosciuto
])
def test_non_irreversibili_per_natura(strumento, args):
    assert classifica(f"mcp__windows__{strumento}", args) is None


def test_uno_strumento_sconosciuto_resta_irreversibile():
    assert "unknown desktop tool" in classifica("mcp__windows__ControlStatusX", {})


def test_trascinamento_classificato_sul_bersaglio():
    assert classifica("Move", {"loc": [1, 1], "drag": True}, None)
    assert classifica("Move", {"loc": [1, 1], "drag": True}, "Cestino", "Desktop", in_dialogo=False)
    assert classifica("Move", {"loc": [1, 1], "drag": True}, "Documenti", "Esplora file", in_dialogo=False) is None


def test_solo_gli_strumenti_del_desktop():
    assert te._nome_desktop("mcp__windows__Snapshot") == "Snapshot"
    assert te._nome_desktop("mcp__altro__Click") == "Click"
    assert te._nome_desktop("mcp__builtin_browser__browser_click") is None
    assert te._nome_desktop("mcp__email__send") is None
    assert te._nome_desktop("bash") is None


# ── mappa etichetta-coordinate dall'ultimo Snapshot (fixture reali) ─────


def test_mappa_scritta_solo_a_leva_accesa():
    te.ricorda_albero_pc(SESSIONE, _albero("ricostruito_calcolatrice.txt"))
    assert te._MAPPA_PC == {}


def test_calcolatrice_etichette_dalla_fixture(leva):
    te.ricorda_albero_pc(SESSIONE, _albero("ricostruito_calcolatrice.txt"))
    r = lambda contenuto, tool="mcp__windows__Click": te.irreversibile_nella_sessione(tool, contenuto, SESSIONE)
    assert r(_click(50, 500)) is None                          # Uno
    assert r(_click(290, 550)) is None                         # Uguale a
    assert r(json.dumps({"loc": "50, 500"})) is None           # stessa normalizzazione dell'esecuzione
    assert "Cancella" in r(_click(210, 300))                   # caso dubbio: fail-high
    assert "matches no element" in r(_click(999, 999))
    assert r(_click(12, 34), "mcp__windows__Type") is not None
    # coordinate illeggibili: l'esecuzione le rifiuta prima di Windows-MCP
    assert r(json.dumps({"loc": "e4"})) is None
    # un'altra chat non vede questa mappa
    assert "no fresh UI snapshot" in te.irreversibile_nella_sessione(
        "mcp__windows__Click", _click(50, 500), "altra-chat"
    )


def test_blocco_note_salva_con_nome_dialogo_riconosciuto(leva):
    mappa = te._leggi_albero_pc(_albero("ricostruito_blocco_note_salva_con_nome.txt"))
    assert mappa["primo_piano"] == ("*Senza titolo - Blocco note", True)
    te.ricorda_albero_pc(SESSIONE, _albero("ricostruito_blocco_note_salva_con_nome.txt"))
    r = lambda contenuto, tool="mcp__windows__Click": te.irreversibile_nella_sessione(tool, contenuto, SESSIONE)
    assert r(_click(880, 890)) is None                         # Salva
    assert r(_click(970, 890)) is None                         # Annulla
    assert r(_click(672, 1056)) is None                        # Start
    # nel dialogo spazio e alt+lettera premono un pulsante
    assert "inside a dialog" in r(json.dumps({"shortcut": "space"}), "mcp__windows__Shortcut")
    assert r(json.dumps({"shortcut": "ctrl+c"}), "mcp__windows__Shortcut") is None


def test_finestra_in_primo_piano_letta_dalla_coda_della_riga(leva):
    mappa = te._leggi_albero_pc(_albero("reale_chrome_primo_piano.txt"))
    assert mappa["primo_piano"][0] == "Pagina web - Google Chrome"
    # la finestra col fuoco non ha elementi nell'albero: dialogo ignoto
    albero = _albero("ricostruito_calcolatrice.txt").replace(
        "Calcolatrice        ", "Altra finestra      ", 1
    )
    mappa = te._leggi_albero_pc(albero)
    assert mappa["primo_piano"] == ("Altra finestra", None)
    te.ricorda_albero_pc(SESSIONE, albero)
    assert te.irreversibile_nella_sessione(
        "mcp__windows__Shortcut", json.dumps({"shortcut": "alt+f"}), SESSIONE
    )


def test_foto_elimina_e_esplora_file(leva):
    te.ricorda_albero_pc(SESSIONE, _albero("reale_foto.txt"))
    motivo = te.irreversibile_nella_sessione("mcp__windows__Click", _click(184, 24), SESSIONE)
    assert "Elimina" in motivo and "immagine.gif" in motivo
    assert te.irreversibile_nella_sessione("mcp__windows__Click", _click(228, 24), SESSIONE) is None  # Stampa
    assert te.irreversibile_nella_sessione(
        "mcp__windows__Shortcut", json.dumps({"shortcut": "alt+f"}), SESSIONE
    ) is None  # finestra in primo piano non e' un dialogo
    te.ricorda_albero_pc(SESSIONE, _albero("reale_esplora_file_pieno.txt"))
    assert te.irreversibile_nella_sessione("mcp__windows__Click", _click(63, 112), SESSIONE) is None  # Nuovo


def test_mappa_scade_dopo_ogni_azione_e_col_tempo(leva, monkeypatch):
    albero = _albero("ricostruito_calcolatrice.txt")
    te._aggiorna_mappa_pc("mcp__windows__Snapshot", SESSIONE, {"stdout": albero, "exit_code": 0})
    assert te.irreversibile_nella_sessione("mcp__windows__Click", _click(50, 500), SESSIONE) is None
    # le letture non la toccano
    for sola_lettura in ("Screenshot", "Wait", "WaitFor", "Clipboard", "ControlStatus"):
        te._aggiorna_mappa_pc(f"mcp__windows__{sola_lettura}", SESSIONE, {"exit_code": 0})
    assert te.irreversibile_nella_sessione("mcp__windows__Click", _click(50, 500), SESSIONE) is None
    # uno Snapshot fallito non la sostituisce
    te._aggiorna_mappa_pc("mcp__windows__Snapshot", SESSIONE, {"stderr": "x", "exit_code": 1})
    assert te.irreversibile_nella_sessione("mcp__windows__Click", _click(50, 500), SESSIONE) is None
    # un'azione eseguita: allo stesso punto ora puo' esserci un altro pulsante
    te._aggiorna_mappa_pc("mcp__windows__Click", SESSIONE, {"stdout": "ok", "exit_code": 0})
    assert "no fresh UI snapshot" in te.irreversibile_nella_sessione(
        "mcp__windows__Click", _click(50, 500), SESSIONE
    )
    # senza mappa anche i tasti che nei dialoghi premono pulsanti chiedono
    assert te.irreversibile_nella_sessione(
        "mcp__windows__Shortcut", json.dumps({"shortcut": "space"}), SESSIONE
    )
    # scadenza a tempo
    te._aggiorna_mappa_pc("mcp__windows__Snapshot", SESSIONE, {"stdout": albero, "exit_code": 0})
    ora = te._adesso()
    monkeypatch.setattr(te, "_adesso", lambda: ora + te._MAPPA_PC_DURATA_S + 1)
    assert "no fresh UI snapshot" in te.irreversibile_nella_sessione(
        "mcp__windows__Click", _click(50, 500), SESSIONE
    )


def test_multiselect_e_multiedit_sulla_mappa(leva):
    te.ricorda_albero_pc(SESSIONE, _albero("ricostruito_calcolatrice.txt"))
    r = lambda tool, args: te.irreversibile_nella_sessione(tool, json.dumps(args), SESSIONE)
    assert r("mcp__windows__MultiSelect", {"locs": [[50, 500], [130, 500]]}) is None
    motivo = r("mcp__windows__MultiSelect", {"locs": [[50, 500], [210, 300]]})
    assert motivo.startswith("MultiSelect step 2:") and "Cancella" in motivo
    assert r("mcp__windows__MultiSelect", {"locs": "[[50, 500], [7, 7]]"}).startswith("MultiSelect step 2:")
    assert r("mcp__windows__MultiSelect", {"labels": [1, 2]})
    assert r("mcp__windows__MultiEdit", {"locs": [[50, 500, "x\n"]]}).startswith("MultiEdit step 1:")


def test_vista_schermo_scrive_la_mappa_della_chat(leva, monkeypatch):
    import src.agent_tools.vista_tools as vt

    albero = _albero("ricostruito_calcolatrice.txt")

    async def snapshot_finto():
        return {"albero": albero}

    monkeypatch.setattr(vt, "_snapshot_mcp", snapshot_finto)
    monkeypatch.setattr(vt.SchermoTool, "_occhi", lambda self, a: {"descrizione": "calcolatrice"})
    esito = asyncio.run(vt.SchermoTool().execute("{}", {"session_id": SESSIONE}))
    assert "error" not in esito
    assert te.irreversibile_nella_sessione("mcp__windows__Click", _click(50, 500), SESSIONE) is None
    assert te.irreversibile_nella_sessione("mcp__windows__Click", _click(210, 300), SESSIONE)


# ── decision_for: prima dei bypass di compito e chat ────────────────────


def _con_mappa():
    te.ricorda_albero_pc(SESSIONE, _albero("ricostruito_calcolatrice.txt"))
    te.ricorda_albero_pc(SESSIONE + "-foto", _albero("reale_foto.txt"))


def _contesto_task(**extra):
    return ToolRunSecurityContext(
        external_untrusted_context_seen=True,
        approval_gate_bypassed=True,
        session_id=SESSIONE + "-foto",
        **extra,
    )


def _contesto_chat(sessione=SESSIONE + "-foto"):
    contesto = ToolRunSecurityContext(external_untrusted_context_seen=True, session_id=sessione)
    contesto.observe_messages([
        {"role": "user", "content": "continua", "metadata": {CHAT_SESSION_APPROVAL_CONTEXT_MARKER: True}},
    ])
    assert contesto.approval_gate_bypassed is True
    return contesto


IRREVERSIBILI = [
    ("mcp__windows__Click", _click(184, 24)),                        # Elimina (Foto)
    ("mcp__windows__Shortcut", json.dumps({"shortcut": "alt+f4"})),
    ("mcp__windows__Shortcut", json.dumps({"shortcut": "delete"})),
    ("mcp__windows__Type", json.dumps({"loc": [184, 24], "text": "x", "press_enter": True})),
    ("mcp__windows__Click", _click(999, 999)),                       # coordinate ignote
    ("mcp__windows__PowerShell", json.dumps({"command": "dir"})),
    ("mcp__windows__FileSystem", json.dumps({"mode": "delete", "path": "a"})),
    ("mcp__windows__MultiSelect", json.dumps({"locs": [[228, 24], [184, 24]]})),
]
INNOCUE = [
    ("mcp__windows__Click", _click(228, 24)),                        # Stampa (Foto)
    ("mcp__windows__Snapshot", "{}"),
    ("mcp__windows__Shortcut", json.dumps({"shortcut": "ctrl+c"})),
    ("mcp__windows__FileSystem", json.dumps({"mode": "read", "path": "a"})),
    ("bash", "rm -rf /tmp/x"),
]


@pytest.mark.parametrize("strumento,contenuto", IRREVERSIBILI)
def test_task_e_chat_non_bypassano_l_irreversibile_a_leva_accesa(leva, strumento, contenuto):
    _con_mappa()
    for contesto in (_contesto_task(), _contesto_chat()):
        decisione = contesto.decision_for(strumento, contenuto)
        assert decisione.allowed is False
        assert decisione.irreversibile is True
        assert decisione.reason.startswith("Irreversible action on the PC:")


@pytest.mark.parametrize("strumento,contenuto", IRREVERSIBILI + INNOCUE)
def test_a_leva_spenta_task_e_chat_bypassano_come_oggi(strumento, contenuto):
    _con_mappa()
    for contesto in (_contesto_task(), _contesto_chat()):
        assert contesto.decision_for(strumento, contenuto) == ToolGateDecision(True)


@pytest.mark.parametrize("strumento,contenuto", INNOCUE)
def test_il_non_irreversibile_resta_bypassato(leva, strumento, contenuto):
    _con_mappa()
    for contesto in (_contesto_task(), _contesto_chat()):
        assert contesto.decision_for(strumento, contenuto) == ToolGateDecision(True)


def test_varco_non_armato_l_irreversibile_chiede_comunque(leva):
    _con_mappa()
    contesto = ToolRunSecurityContext(session_id=SESSIONE + "-foto")
    assert contesto.decision_for("mcp__windows__Click", _click(184, 24)).irreversibile
    assert contesto.decision_for("mcp__windows__Click", _click(228, 24)).allowed
    # varco armato senza bypass: il non irreversibile chiede come oggi (scheda
    # del varco esterno, non quella di R0)
    armato = ToolRunSecurityContext(external_untrusted_context_seen=True, session_id=SESSIONE + "-foto")
    assert armato.decision_for("mcp__windows__Click", _click(228, 24)).allowed is False
    assert armato.decision_for("mcp__windows__Click", _click(228, 24)).irreversibile is False


def test_token_api_resta_il_primo_controllo(leva):
    _con_mappa()
    contesto = _contesto_task(delegated_credential=True)
    decisione = contesto.decision_for("mcp__windows__Click", _click(184, 24))
    assert decisione.allowed is False and "API-token" in decisione.reason
    assert decisione.irreversibile is False


def test_errore_del_classificatore_e_irreversibile(leva, monkeypatch):
    def rotto(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(te, "irreversibile_nella_sessione", rotto)
    decisione = _contesto_task().decision_for("mcp__windows__Click", _click(228, 24))
    assert decisione.allowed is False and "could not run" in decisione.reason
    # gli strumenti che non sono MCP non passano dal classificatore
    assert _contesto_task().decision_for("bash", "ls").allowed


# ── concessione di chat per effetti (ODYSSEUS_CHAT_GRANT_SCOPE=effetti) ─


def test_concessione_per_effetti_non_copre_l_irreversibile(leva, monkeypatch):
    monkeypatch.setenv("ODYSSEUS_CHAT_GRANT_SCOPE", "effetti")
    _con_mappa()
    contesto = ToolRunSecurityContext(external_untrusted_context_seen=True, session_id=SESSIONE + "-foto")
    contesto.observe_messages([
        {"role": "user", "content": "x", "metadata": {CHAT_SESSION_APPROVAL_CONTEXT_MARKER: True}},
        {"role": "user", "content": "y", "metadata": {
            CHAT_SESSION_APPROVAL_CONTEXT_MARKER: ["ui_side_effect", "write_private", "read_private"],
        }},
    ])
    # a leva effetti il marcatore v1 non bypassa piu'; gli strumenti ignoti
    # (tutto Windows-MCP) non sono mai coperti dagli effetti
    assert contesto.approval_gate_bypassed is False
    assert contesto.decision_for("mcp__windows__Click", _click(228, 24)).allowed is False
    assert contesto.decision_for("mcp__windows__Click", _click(184, 24)).irreversibile
    # ordine: anche se la concessione coprisse l'azione, l'irreversibile chiede
    monkeypatch.setattr(ToolRunSecurityContext, "_concessione_di_chat_copre", lambda self, *a: True)
    assert contesto.decision_for("mcp__windows__Click", _click(228, 24)).allowed is True
    decisione = contesto.decision_for("mcp__windows__Click", _click(184, 24))
    assert decisione.allowed is False and decisione.irreversibile
    monkeypatch.delenv(PC_IRREVERSIBILI_ENV)
    assert contesto.decision_for("mcp__windows__Click", _click(184, 24)).allowed is True


# ── la scheda si puo' eseguire anche in una corsa non armata ────────────


@pytest.mark.asyncio
async def test_scheda_irreversibile_eseguibile_e_poi_richiede_di_nuovo(leva, monkeypatch):
    _con_mappa()
    monkeypatch.setattr(te, "get_mcp_manager", lambda: _SoloIdentitaMcp())
    sessione = SESSIONE + "-foto"
    contenuto = json.dumps({"shortcut": "alt+f4"})
    prima = ToolRunSecurityContext(session_id=sessione)  # nessun contenuto esterno
    decisione = prima.decision_for("mcp__windows__Shortcut", contenuto)
    assert decisione.irreversibile

    def scheda(armata):
        store = ToolApprovalStore()
        pending = store.create(
            owner="alice", session_id=sessione, origin_run_id=prima.run_id,
            tool_name="mcp__windows__Shortcut", content=contenuto, workspace=None,
            external_untrusted_context_seen=armata,
            capabilities=capabilities_for_action("mcp__windows__Shortcut", contenuto),
        )
        return store.consume(pending.approval_id, decision="approve_task", owner="alice", session_id=sessione)

    eseguiti = []

    async def esecuzione_finta(block, **kwargs):
        eseguiti.append(block.tool_type)
        return block.tool_type, {"output": "ok", "exit_code": 0}

    monkeypatch.setattr(te, "_execute_tool_block_impl", esecuzione_finta)

    # Come la sigilla agent_loop: varco esterno OPPURE irreversibile.
    concessione = scheda(prima.external_untrusted_context_seen or decisione.irreversibile)
    assert al._varco_armato_all_avvio([], False, concessione) is True
    ripresa = ToolRunSecurityContext(
        external_untrusted_context_seen=True,
        approval_gate_bypassed=concessione.allow_remaining_actions,
        session_id=sessione,
    )
    _, esito = await te.execute_tool_block(
        ToolBlock("mcp__windows__Shortcut", contenuto), session_id=sessione, owner="alice",
        workspace=None, security_context=ripresa, exact_approval=concessione,
        request_authority=_autorita("alice", sessione, "mcp__windows__Shortcut"),
    )
    assert esito["exit_code"] == 0 and eseguiti == ["mcp__windows__Shortcut"]
    # il resto del compito passa, il prossimo irreversibile chiede di nuovo
    assert ripresa.decision_for("mcp__windows__Snapshot", "{}").allowed
    assert ripresa.decision_for("mcp__windows__Shortcut", contenuto).irreversibile

    # Senza la sigillatura "armata" l'approvazione non si potrebbe eseguire.
    vecchia = scheda(False)
    _, esito = await te.execute_tool_block(
        ToolBlock("mcp__windows__Shortcut", contenuto), session_id=sessione, owner="alice",
        workspace=None, security_context=ToolRunSecurityContext(session_id=sessione),
        exact_approval=vecchia,
        request_authority=_autorita("alice", sessione, "mcp__windows__Shortcut"),
    )
    assert esito.get("blocked") and "armed run security context" in esito["error"]


def test_agent_loop_sigilla_e_passa_la_chat():
    sorgente = (Path(al.__file__)).read_text(encoding="utf-8")
    assert "or security_decision.irreversibile" in sorgente
    assert 'session_id=str(session_id or "")' in sorgente


# ── A1: guardia e normalizzazione anche per MultiSelect/MultiEdit ───────


def test_a1_guardia_primo_piano_per_multiselect_e_multiedit(monkeypatch):
    for strumento in ("mcp__windows__MultiSelect", "mcp__windows__MultiEdit"):
        monkeypatch.setattr(te, "_finestra_in_primo_piano", lambda: ("windowsterminal", "PowerShell"))
        assert "refused" in te._guardia_finestra_pc(strumento, SESSIONE)
        monkeypatch.setattr(te, "_finestra_in_primo_piano", lambda: ("notepad", "Senza titolo - Blocco note"))
        assert "no target application" in te._guardia_finestra_pc(strumento, SESSIONE)
        te._BERSAGLIO_PC[SESSIONE] = "Blocco note"
        assert te._guardia_finestra_pc(strumento, SESSIONE) is None
        te._BERSAGLIO_PC.clear()


def test_a1_normalizzazione_locs():
    fisso, errore = te._normalize_windows_point_args("mcp__windows__MultiSelect", {"locs": "[[1, 2], [3, 4]]"})
    assert errore is None and fisso["locs"] == [[1, 2], [3, 4]]
    fisso, errore = te._normalize_windows_point_args("mcp__windows__MultiSelect", {"locs": ["5,6", {"x": 7, "y": 8}]})
    assert errore is None and fisso["locs"] == [[5, 6], [7, 8]]
    _, errore = te._normalize_windows_point_args("mcp__windows__MultiSelect", {"locs": ["e4"]})
    assert "SCREEN PIXEL" in errore
    fisso, errore = te._normalize_windows_point_args("mcp__windows__MultiEdit", {"locs": [[1, "2", "ciao"]]})
    assert errore is None and fisso["locs"] == [[1, 2, "ciao"]]
    _, errore = te._normalize_windows_point_args("mcp__windows__MultiEdit", {"locs": [[1, 2]]})
    assert errore
    # le label per id passano: la guardia vale, il classificatore le tratta da ignote
    fisso, errore = te._normalize_windows_point_args("mcp__windows__MultiSelect", {"labels": [1]})
    assert errore is None and fisso == {"labels": [1]}


@pytest.mark.asyncio
async def test_a1_multiselect_rifiutato_prima_di_windows_mcp(monkeypatch):
    chiamate = []

    class McpFinto(_SoloIdentitaMcp):
        async def call_tool(self, nome, args):
            chiamate.append(nome)
            return {"stdout": "ok", "exit_code": 0}

    monkeypatch.setattr(te, "get_mcp_manager", lambda: McpFinto())
    monkeypatch.setattr(te, "_owner_is_admin", lambda owner: True)
    monkeypatch.setattr(te, "_finestra_in_primo_piano", lambda: ("windowsterminal", "PowerShell"))
    _, esito = await te.execute_tool_block(
        ToolBlock("mcp__windows__MultiSelect", json.dumps({"locs": [[1, 2]]})),
        session_id=SESSIONE, owner=None, security_context=te.NO_TOOL_SECURITY_CONTEXT,
        request_authority=_autorita(None, SESSIONE, "mcp__windows__MultiSelect"),
    )
    assert chiamate == [] and "refused" in esito["error"]


@pytest.mark.asyncio
async def test_esecuzione_vera_aggiorna_la_mappa(leva, monkeypatch):
    albero = _albero("ricostruito_calcolatrice.txt")

    class McpFinto(_SoloIdentitaMcp):
        async def call_tool(self, nome, args):
            if nome.endswith("__Snapshot"):
                return {"stdout": albero, "exit_code": 0}
            return {"stdout": "ok", "exit_code": 0}

    monkeypatch.setattr(te, "get_mcp_manager", lambda: McpFinto())
    monkeypatch.setattr(te, "_owner_is_admin", lambda owner: True)
    monkeypatch.setattr(te, "_finestra_in_primo_piano", lambda: ("calculatorapp", "Calcolatrice"))
    te._BERSAGLIO_PC[SESSIONE] = "Calcolatrice"
    await te.execute_tool_block(
        ToolBlock("mcp__windows__Snapshot", "{}"), session_id=SESSIONE, owner=None,
        security_context=te.NO_TOOL_SECURITY_CONTEXT,
        request_authority=_autorita(None, SESSIONE, "mcp__windows__Snapshot"),
    )
    assert te.irreversibile_nella_sessione("mcp__windows__Click", _click(50, 500), SESSIONE) is None
    await te.execute_tool_block(
        ToolBlock("mcp__windows__Click", _click(50, 500)), session_id=SESSIONE, owner=None,
        security_context=te.NO_TOOL_SECURITY_CONTEXT,
        request_authority=_autorita(None, SESSIONE, "mcp__windows__Click"),
    )
    assert "no fresh UI snapshot" in te.irreversibile_nella_sessione(
        "mcp__windows__Click", _click(130, 500), SESSIONE
    )
