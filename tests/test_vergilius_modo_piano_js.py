"""Modo Piano nel browser dopo il caso Mar Nero (27 set 2026).

- il pulsante del piano usa solo il piano del turno e della chat correnti;
- gli errori d'invio delle approvazioni si spiegano in italiano, riconosciuti
  da codice di stato e campi, mai da una parola del testo;
- il modo Piano acceso si vede anche mentre si scrive.

Le funzioni pure di static/js/planMode.js girano sotto node; il resto e'
controllato sul sorgente (chat.js importa troppi moduli del browser).
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest


_REPO = Path(__file__).resolve().parents[1]
_MODULE = (_REPO / "static" / "js" / "planMode.js").as_uri()


def _node(script: str):
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    result = subprocess.run(
        ["node", "--input-type=module"],
        input=script,
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=_REPO,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_piano_del_turno_solo_se_il_turno_ha_prodotto_dei_passi():
    casi = {
        # T2 del caso Mar Nero: solo pensiero, nessun testo visibile
        "solo_pensiero": "<think time=\"2.9\">The tools I have are: search_chats ...</think>",
        # pensiero rimasto aperto (stream finito a meta')
        "pensiero_aperto": "<think>- [ ] step one\n- [ ] step two",
        # riga di attesa dell'approvazione salvata dal server
        "riga_attesa": "<think>x</think>In attesa della tua approvazione per `search_chats`: scegli nel riquadro qui sotto.",
        "prosa": "Non ho strumenti adatti per i voli: serve il profilo Intelligence.",
        "checklist": "<think>ragiono</think>Ecco il piano:\n- [ ] geocode Black Sea\n- [ ] osint_militare\n",
        "una_casella": "- [ ] solo un passo",
        "elenco_numerato": "Piano proposto:\n1. cerco il luogo\n2. leggo i voli\n",
        "un_solo_punto": "Nota:\n- una cosa sola",
    }
    esito = _node(f"""
      import {{ pianoDelTurno }} from {json.dumps(_MODULE)};
      const casi = {json.dumps(casi)};
      const out = {{}};
      for (const [k, v] of Object.entries(casi)) out[k] = pianoDelTurno(v);
      console.log(JSON.stringify(out));
    """)
    assert esito["solo_pensiero"] == ""
    assert esito["pensiero_aperto"] == ""
    assert esito["riga_attesa"] == ""
    assert esito["prosa"] == ""
    assert esito["checklist"] == "- [ ] geocode Black Sea\n- [ ] osint_militare"
    assert esito["una_casella"] == "- [ ] solo un passo"
    assert esito["elenco_numerato"].startswith("Piano proposto:")
    assert "2. leggo i voli" in esito["elenco_numerato"]
    assert esito["un_solo_punto"] == ""


def test_errori_d_invio_riconosciuti_da_stato_e_campi_non_da_parole():
    esito = _node(f"""
      import {{ erroreInvioChat, leggiCorpoErrore, CODICE_MODELLO_SENZA_STRUMENTI }} from {json.dumps(_MODULE)};
      const corpo = (d) => JSON.stringify({{ detail: d }});
      console.log(JSON.stringify({{
        piano409: erroreInvioChat({{ stato: 409, approvazione: true, piano: true,
          corpo: corpo('Tool approvals cannot be consumed while plan mode is active.') }}),
        scaduta409: erroreInvioChat({{ stato: 409, approvazione: true, piano: false,
          corpo: corpo('This tool approval is invalid, expired, or belongs to another thread.') }}),
        nonConsumata409: erroreInvioChat({{ stato: 409, approvazione: true, piano: false,
          corpo: corpo('This tool approval could not be consumed.') }}),
        decisione400: erroreInvioChat({{ stato: 400, approvazione: true,
          corpo: corpo('Invalid tool approval decision.') }}),
        conParole: erroreInvioChat({{ stato: 400, approvazione: false,
          corpo: corpo('auto tool choice is not available on this tool endpoint') }}),
        codiceInCima: erroreInvioChat({{ stato: 400,
          corpo: JSON.stringify({{ error_code: CODICE_MODELLO_SENZA_STRUMENTI, detail: 'x' }}) }}),
        codiceInDetail: erroreInvioChat({{ stato: 400,
          corpo: JSON.stringify({{ detail: {{ error_code: CODICE_MODELLO_SENZA_STRUMENTI, message: 'no tools' }} }}) }}),
        testoSemplice: erroreInvioChat({{ stato: 500, corpo: 'Internal Server Error' }}),
        vuoto: erroreInvioChat({{ stato: 502, corpo: '' }}),
        validazione: leggiCorpoErrore(JSON.stringify({{ detail: [{{ msg: 'field required' }}, {{ msg: 'bad value' }}] }})),
        annidato: leggiCorpoErrore(JSON.stringify({{ error: {{ message: 'model missing' }} }})),
      }}));
    """)

    piano = esito["piano409"]
    assert piano["passaAChat"] is False
    assert piano["rimettiScheda"] is True
    assert "modo Piano" in piano["testo"]
    assert "{" not in piano["testo"] and "detail" not in piano["testo"]

    for chiave in ("scaduta409", "nonConsumata409", "decisione400"):
        caso = esito[chiave]
        # il difetto latente: "tool" nel testo passava l'interfaccia in Chat
        assert caso["passaAChat"] is False, chiave
        assert caso["rimettiScheda"] is False, chiave
        assert caso["testo"].startswith("Scelta non applicata"), chiave
        assert "{" not in caso["testo"], chiave

    assert esito["conParole"] == {
        "testo": "Errore 400: auto tool choice is not available on this tool endpoint",
        "passaAChat": False,
        "rimettiScheda": False,
    }
    assert esito["codiceInCima"]["passaAChat"] is True
    assert esito["codiceInDetail"]["passaAChat"] is True
    assert esito["testoSemplice"]["testo"] == "Errore 500: Internal Server Error"
    assert esito["vuoto"]["testo"] == "Errore 502"
    assert esito["validazione"]["dettaglio"] == "field required; bad value"
    assert esito["annidato"]["dettaglio"] == "model missing"


def test_modulo_piano_resta_puro_e_senza_trattino_lungo():
    sorgente = (_REPO / "static" / "js" / "planMode.js").read_text(encoding="utf-8")
    assert "import " not in sorgente
    assert "localStorage." not in sorgente
    assert "document." not in sorgente
    assert chr(0x2014) not in sorgente


def test_chat_js_pulsante_del_piano_e_approvazioni_col_piano():
    chat = (_REPO / "static" / "js" / "chat.js").read_text(encoding="utf-8")

    assert "import { estraiPiano, pianoDelTurno, erroreInvioChat } from './planMode.js';" in chat
    assert "planMode.js?v=" not in chat

    # A5: niente piano letto dal localStorage, niente piano di un'altra chat
    assert "_getStoredPlan" not in chat
    assert "try { localStorage.removeItem(PLAN_STORAGE_KEY); } catch (_) {}" in chat
    assert "if (sessionModule.getCurrentSessionId() !== sessionId) return;" in chat
    assert "_pendingApprovedPlan = { plan: piano, sessionId };" in chat
    assert "_pianoDaEseguire.sessionId === streamSessionId" in chat
    assert "!isPlanMode && !approvalForSend" in chat
    assert "(_turnoInPiano && !_turnoAttendeApprovazione) ? pianoDelTurno(accumulated) : ''" in chat
    assert "_attachPlanActions(footerTarget, _pianoTurno, streamSessionId);" in chat
    assert "_endToggles" not in chat
    assert "Esegui il piano" in chat
    assert "Non approva le azioni in attesa." in chat
    assert "Execute the approved plan." not in chat

    # A4 e difetto latente: niente riconoscimento per parola nel testo
    assert "errText.includes('tool')" not in chat
    assert "errText.includes('auto')" not in chat
    assert "doesn't support agent tools" not in chat
    assert "approvazione: !!approvalForSend," in chat
    assert "piano: _turnoInPiano," in chat

    # la scelta su un'approvazione col Piano acceso si ferma prima dell'invio,
    # in cattura su window (prima di chatStream.js), e non si risponde da sola
    assert "window.addEventListener('odysseus:tool-approval', (event) => {" in chat
    blocco = chat[chat.index("window.addEventListener('odysseus:tool-approval'"):]
    blocco = blocco[: blocco.index("}, true);") + len("}, true);")]
    assert "if (!detail.approval_id || !_pianoAcceso()) return;" in blocco
    assert "event.stopImmediatePropagation();" in blocco
    # l'avviso non si attiva con i tasti 1-3 come un riquadro di approvazione
    assert "card.dataset.askUserKind = 'tool_approval';" in chat
    assert "_turnoAttendeApprovazione = true;" in chat

    # UX: la bolla dell'utente dice che e' partita col Piano
    assert "_pill.className = 'plan-turn-pill';" in chat


def test_modo_piano_visibile_mentre_si_scrive():
    app = (_REPO / "static" / "app.js").read_text(encoding="utf-8")
    index = (_REPO / "static" / "index.html").read_text(encoding="utf-8")
    # upstream split style.css into static/css/*.css (18 ott): the cascade is their concatenation
    css = "\n".join(p.read_text(encoding="utf-8") for p in sorted((_REPO / "static" / "css").glob("*.css")))

    assert "planStatus.classList.toggle('plan-mode-status-autohide', hidePicker);" not in app
    assert "planStatus.classList.remove('plan-mode-status-autohide');" in app
    assert "Modo Piano acceso: Vergilius propone un piano e non esegue azioni. Tab per spegnerlo." in app
    assert "'Plan mode on'" not in app
    assert '<span class="plan-mode-status-label">Modo Piano</span>' in index
    assert 'aria-label="Spegni il modo Piano"' in index
    assert "body.plan-mode-active .chat-input-bar textarea#message," in css
    assert "body.plan-mode-active .chat-input-bar .ghost-text-overlay {" in css
    assert ".msg-user .plan-turn-pill {" in css
