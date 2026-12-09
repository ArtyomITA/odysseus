"""Adrian (9 dic 23:50), osint_mappa cancella_nota: la prima cancellazione di una conversazione parte senza scheda, dalla
SECONDA serve la scheda vera del cancello (la stessa di cancella_zone, RD), valida una volta.

Prove senza rete e senza modello: il cancello (`ToolRunSecurityContext.decision_for`), il conto dalla storia della chat,
il registro per chat, e il giro vero `execute_tool_block` con la scheda esatta e un esecutore finto.
"""
import json
from collections import namedtuple

import pytest

import src.tool_capabilities as tc
import src.tool_execution as te
from src.agent_runtime.authority import OperationGrant, RequestAuthority
from src.tool_approvals import ToolApprovalStore
from src.tool_capabilities import (
    ToolRunSecurityContext,
    capabilities_for_action,
    note_cancellate_in,
)

ToolBlock = namedtuple("ToolBlock", ["tool_type", "content"])

OK = {"output": json.dumps({"azione": "cancella_nota", "id": "z1", "esito": {"ok": True}}), "exit_code": 0}


def _c(azione, **extra):
    return json.dumps({"azione": azione, **extra})


def _cn(zona="z1"):
    return _c("cancella_nota", id=zona)


@pytest.fixture(autouse=True)
def _pulito(monkeypatch):
    monkeypatch.delenv("VERGILIUS_INVIO_ESTERNO", raising=False)
    monkeypatch.setattr(tc, "TOOL_APPROVAL_GATE_ENABLED", True)
    tc._NOTE_CANCELLATE_PER_CHAT.clear()
    yield
    tc._NOTE_CANCELLATE_PER_CHAT.clear()


def _cancella(ctx, zona="z1", esito=None):
    """Una cancellazione per come la vede il cancello: decisione e, se parte, esito osservato."""
    d = ctx.decision_for("osint_mappa", _cn(zona))
    if d.allowed:
        ctx.observe_tool_result("osint_mappa", esito or OK, _cn(zona))
    return d


# -- il cancello ----------------------------------------------------------

def test_la_prima_parte_senza_scheda_la_seconda_e_la_terza_la_chiedono():
    ctx = ToolRunSecurityContext(session_id="chat-1")
    assert _cancella(ctx).allowed is True
    seconda = _cancella(ctx, "z2")
    assert seconda.allowed is False and seconda.irreversibile is True
    assert "Nothing was deleted" in seconda.reason
    # la scheda non e' partita da sola: ancora ferma anche alla terza
    terza = _cancella(ctx, "z3")
    assert terza.allowed is False and terza.irreversibile is True


def test_la_scheda_e_quella_vera_come_cancella_zone():
    ctx = ToolRunSecurityContext(session_id="chat-1")
    _cancella(ctx)
    nota = ctx.decision_for("osint_mappa", _cn("z2"))
    zone = ctx.decision_for("osint_segni", _c("cancella_zone"))
    assert (nota.allowed, nota.irreversibile) == (zone.allowed, zone.irreversibile) == (False, True)


def test_cancella_zone_resta_rd_come_prima_anche_alla_prima_volta():
    for ctx in (ToolRunSecurityContext(session_id="c"), ToolRunSecurityContext()):
        d = ctx.decision_for("osint_segni", _c("cancella_zone"))
        assert d.allowed is False and d.irreversibile is True
        d = ctx.decision_for("osint_segni", _c("togli_livello"))
        assert d.allowed is False and d.irreversibile is True


@pytest.mark.parametrize("esito", [
    {"error": "backend spento", "exit_code": 1},
    {"output": "Waiting for an exact user approval.", "approval_required": True},
    {"error": "blocked", "blocked": True, "exit_code": 1},
    {"output": "x", "exit_code": 2},
])
def test_un_esito_non_riuscito_non_conta(esito):
    ctx = ToolRunSecurityContext(session_id="chat-1")
    ctx.observe_tool_result("osint_mappa", esito, _cn())
    assert ctx.note_cancellate == 0
    assert ctx.decision_for("osint_mappa", _cn("z2")).allowed is True


def test_le_altre_azioni_della_mappa_restano_automatiche_dopo_una_cancellazione():
    ctx = ToolRunSecurityContext(session_id="chat-1")
    _cancella(ctx)
    for azione in ("centra", "focus", "vola", "nota", "note", "evidenzia", "preset", "livelli", "ripristina"):
        assert ctx.decision_for("osint_mappa", _c(azione)).allowed is True, azione
    # ...e un altro strumento con "cancella_nota" nel testo non c'entra
    assert ctx.decision_for("osint_zona", _c("cancella_nota")).allowed is True


def test_il_nome_dell_azione_si_legge_come_nel_gestore():
    ctx = ToolRunSecurityContext(session_id="chat-1")
    _cancella(ctx)
    for azione in ("CANCELLA_NOTA", "  Cancella_Nota "):
        d = ctx.decision_for("osint_mappa", json.dumps({"azione": azione, "id": "z2"}))
        assert d.allowed is False and d.irreversibile is True, azione


@pytest.mark.parametrize("ctx_args", [
    {"approval_gate_bypassed": True},
    {"unattended_tools": frozenset({"osint_mappa"})},
    {"external_untrusted_context_seen": True, "approval_gate_bypassed": True},
])
def test_nessun_bypass_toglie_la_scheda_alla_seconda(ctx_args):
    ctx = ToolRunSecurityContext(session_id="chat-1", **ctx_args)
    assert _cancella(ctx).allowed is True            # la prima resta automatica anche col bypass
    assert _cancella(ctx, "z2").allowed is False     # dalla seconda "Allow for this task/chat" non basta
    assert _cancella(ctx, "z3").allowed is False


def test_dopo_testo_non_fidato_la_prima_parte_ancora():
    ctx = ToolRunSecurityContext(session_id="chat-1", external_untrusted_context_seen=True)
    assert ctx.decision_for("osint_mappa", _cn()).allowed is True


def test_il_nome_dello_strumento_e_esatto():
    ctx = ToolRunSecurityContext(session_id="chat-1")
    _cancella(ctx)
    # un nome che non e' osint_mappa non e' coperto dalla regola (e non e' in automatico: segue il cancello di prima)
    assert tc._e_cancella_nota("mcp__x__osint_mappa", _cn()) is False
    assert tc._e_cancella_nota("osint_mappa", _cn()) is True
    assert tc._e_cancella_nota("osint_mappa", "cancella_nota") is False   # testo semplice: il gestore non lo esegue


# -- due conversazioni, la stessa corsa dopo --------------------------------

def test_due_conversazioni_in_parallelo_non_si_contano():
    a = ToolRunSecurityContext(session_id="chat-A")
    b = ToolRunSecurityContext(session_id="chat-B")
    assert _cancella(a).allowed is True
    assert _cancella(b).allowed is True              # la prima di B parte da sola
    assert _cancella(a, "z2").allowed is False
    assert _cancella(b, "z2").allowed is False       # ognuna alla sua seconda


def test_una_conversazione_nuova_riparte_da_zero():
    vecchia = ToolRunSecurityContext(session_id="chat-vecchia")
    _cancella(vecchia)
    assert _cancella(vecchia, "z2").allowed is False
    nuova = ToolRunSecurityContext(session_id="chat-nuova")
    assert _cancella(nuova).allowed is True


def test_senza_chat_nessun_registro_condiviso():
    # session_id vuoto = nessuna chat: due corse senza chat non si contano fra loro
    a = ToolRunSecurityContext()
    _cancella(a)
    assert tc._NOTE_CANCELLATE_PER_CHAT == {}
    assert _cancella(ToolRunSecurityContext()).allowed is True


def test_la_corsa_dopo_nella_stessa_chat_ricorda_senza_storia():
    # storia tagliata in una chat lunga: il registro per chat regge
    prima = ToolRunSecurityContext(session_id="chat-1")
    _cancella(prima)
    dopo = ToolRunSecurityContext(session_id="chat-1")
    assert dopo.note_cancellate == 0
    assert _cancella(dopo, "z2").allowed is False


def test_il_registro_per_chat_non_cresce_senza_fine(monkeypatch):
    monkeypatch.setattr(tc, "_NOTE_CANCELLATE_CHAT_MAX", 3)
    for i in range(5):
        _cancella(ToolRunSecurityContext(session_id=f"chat-{i}"))
    assert list(tc._NOTE_CANCELLATE_PER_CHAT) == ["chat-2", "chat-3", "chat-4"]


# -- il conto dalla storia (regge il riavvio del backend) -------------------

def _chiamata(idc, nome="osint_mappa", args=None):
    a = args if args is not None else _cn()
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": idc, "type": "function", "function": {"name": nome, "arguments": a}}]}


def _esito(idc, testo):
    return {"role": "tool", "tool_call_id": idc, "content": testo}


ESEGUITO = "### osint_mappa\n" + OK["output"]
IN_ATTESA = "### osint_mappa: APPROVAL REQUIRED\nWaiting for an exact user approval."
NEGATA = "### osint_mappa: BLOCKED\nThe user denied this action."
APPROVATA = "### osint_mappa: APPROVAL REQUIRED\nApproved by the user.\n" + OK["output"]
ERRORE = "### osint_mappa\n**Error:** osint_mappa cancella_nota: backend spento"


def test_la_storia_con_una_cancellazione_vale_uno_e_alla_corsa_dopo_la_seconda_chiede_la_scheda():
    storia = [{"role": "user", "content": "togli la nota"}, _chiamata("c1"), _esito("c1", ESEGUITO),
              {"role": "assistant", "content": "Fatto."}, {"role": "user", "content": "togli anche l'altra"}]
    assert note_cancellate_in(storia) == 1
    # backend appena riavviato: registro vuoto, ma la storia della chat dice una
    ctx = ToolRunSecurityContext(session_id="chat-1")
    ctx.observe_messages(storia)
    assert ctx.note_cancellate == 1
    assert ctx.decision_for("osint_mappa", _cn("z2")).allowed is False


def test_la_storia_senza_cancellazioni_lascia_passare_la_prima():
    storia = [{"role": "user", "content": "ciao"}, _chiamata("n1", args=_c("note")), _esito("n1", "### osint_mappa\n{}"),
              _chiamata("n2", args=_c("centra", lat=1, lon=2)), _esito("n2", "### osint_mappa\n{}")]
    ctx = ToolRunSecurityContext(session_id="chat-1")
    ctx.observe_messages(storia)
    assert ctx.note_cancellate == 0
    assert ctx.decision_for("osint_mappa", _cn()).allowed is True


@pytest.mark.parametrize("testo,atteso", [
    (ESEGUITO, 1), (APPROVATA, 1), (IN_ATTESA, 0), (NEGATA, 0), (ERRORE, 0),
])
def test_dalla_storia_contano_solo_le_cancellazioni_eseguite(testo, atteso):
    assert note_cancellate_in([_chiamata("c1"), _esito("c1", testo)]) == atteso


def test_la_storia_conta_ogni_cancellazione_eseguita():
    storia = [_chiamata("c1"), _esito("c1", ESEGUITO), _chiamata("c2", args=_cn("z2")), _esito("c2", IN_ATTESA),
              _chiamata("c3", args=_cn("z2")), _esito("c3", APPROVATA), _chiamata("c4", args=_cn("z3")),
              _esito("c4", NEGATA)]
    assert note_cancellate_in(storia) == 2


def test_la_storia_abbina_l_esito_alla_sua_chiamata():
    # lo stesso id da un altro strumento, un esito senza chiamata, argomenti gia' dizionario o illeggibili
    storia = [_chiamata("x", nome="osint_zona", args=_cn()), _esito("x", ESEGUITO),
              _esito("orfano", ESEGUITO),
              _chiamata("d", args={"azione": "cancella_nota", "id": "z9"}), _esito("d", ESEGUITO),
              _chiamata("r", args="non json"), _esito("r", ESEGUITO)]
    assert note_cancellate_in(storia) == 1


def test_la_storia_malformata_non_rompe_il_conto():
    storia = [None, "testo", 3, {"role": "assistant", "tool_calls": None}, {"role": "assistant", "tool_calls": [None, 5]},
              {"role": "assistant", "tool_calls": [{"id": "c1", "function": None}]},
              {"role": "tool", "tool_call_id": None, "content": None},
              {"role": "tool", "tool_call_id": "c1", "content": [{"type": "text", "text": ESEGUITO}]}]
    assert note_cancellate_in(storia) == 0
    assert note_cancellate_in(None) == 0
    assert note_cancellate_in([]) == 0


def test_il_conto_dalla_storia_non_scende_mai_sotto_quello_della_corsa():
    ctx = ToolRunSecurityContext(session_id="chat-1")
    _cancella(ctx)
    ctx.observe_messages([{"role": "user", "content": "ciao"}])
    assert ctx.note_cancellate == 1


# -- il giro vero: execute_tool_block, la scheda esatta, una volta ----------

class _Eseguiti:
    def __init__(self):
        self.visti = []

    async def __call__(self, block, **kwargs):
        self.visti.append((block.tool_type, block.content))
        return block.tool_type, dict(OK)


def _autorita(owner, sessione):
    return RequestAuthority("test-nota", owner.casefold(), sessione, "", (OperationGrant("osint_mappa"),))


def _scheda(contenuto, *, sessione="chat-1", owner="alice", decisione="approve"):
    store = ToolApprovalStore()
    pending = store.create(
        owner=owner, session_id=sessione, origin_run_id="run-1", tool_name="osint_mappa", content=contenuto,
        workspace=None, external_untrusted_context_seen=True,
        capabilities=capabilities_for_action("osint_mappa", contenuto))
    return store.consume(pending.approval_id, decision=decisione, owner=owner, session_id=sessione)


async def _esegui(ctx, contenuto, *, scheda=None, sessione="chat-1"):
    return await te.execute_tool_block(
        ToolBlock("osint_mappa", contenuto), session_id=sessione, owner="alice", workspace=None, security_context=ctx,
        exact_approval=scheda, request_authority=_autorita("alice", sessione))


@pytest.mark.asyncio
async def test_giro_vero_prima_libera_seconda_ferma_poi_la_scheda_vale_una_volta(monkeypatch):
    eseguiti = _Eseguiti()
    monkeypatch.setattr(te, "_execute_tool_block_impl", eseguiti)
    ctx = ToolRunSecurityContext(session_id="chat-1")

    _, e1 = await _esegui(ctx, _cn("z1"))
    assert e1["exit_code"] == 0 and len(eseguiti.visti) == 1

    # la seconda si ferma al cancello e l'esecutore non viene toccato: la scheda e' obbligatoria
    _, e2 = await _esegui(ctx, _cn("z2"))
    assert e2.get("blocked") is True and len(eseguiti.visti) == 1

    # con la scheda esatta sul testo giusto (corsa ripresa, contesto armato come per ogni scheda) parte
    ripresa = ToolRunSecurityContext(session_id="chat-1", external_untrusted_context_seen=True)
    scheda = _scheda(_cn("z2"))
    _, e2b = await _esegui(ripresa, _cn("z2"), scheda=scheda)
    assert e2b["exit_code"] == 0 and len(eseguiti.visti) == 2
    # la scheda e' valida una volta
    _, e2c = await _esegui(ripresa, _cn("z2"), scheda=scheda)
    assert e2c.get("blocked") is True and len(eseguiti.visti) == 2
    # la terza chiede una scheda nuova, anche dopo "approva per questa chat"
    _, e3 = await _esegui(ripresa, _cn("z3"))
    assert e3.get("blocked") is True and len(eseguiti.visti) == 2


@pytest.mark.asyncio
async def test_giro_vero_la_scheda_di_un_altro_testo_non_cancella_un_altra_nota(monkeypatch):
    eseguiti = _Eseguiti()
    monkeypatch.setattr(te, "_execute_tool_block_impl", eseguiti)
    ripresa = ToolRunSecurityContext(session_id="chat-1", external_untrusted_context_seen=True)
    _, esito = await _esegui(ripresa, _cn("z-altra"), scheda=_scheda(_cn("z2")))
    assert esito.get("blocked") is True and esito["policy"] == "exact_tool_approval"
    assert eseguiti.visti == []


@pytest.mark.asyncio
async def test_giro_vero_la_scheda_rifiutata_non_cancella_niente(monkeypatch):
    eseguiti = _Eseguiti()
    monkeypatch.setattr(te, "_execute_tool_block_impl", eseguiti)
    # "Deny": il negozio non restituisce nessun permesso, e la seconda cancellazione resta ferma
    assert _scheda(_cn("z2"), decisione="deny") is None
    ctx = ToolRunSecurityContext(session_id="chat-1")
    await _esegui(ctx, _cn("z1"))
    _, esito = await _esegui(ctx, _cn("z2"))
    assert esito.get("blocked") is True
    assert [v[1] for v in eseguiti.visti] == [_cn("z1")]


@pytest.mark.asyncio
async def test_giro_vero_una_conversazione_nuova_riparte_da_zero(monkeypatch):
    eseguiti = _Eseguiti()
    monkeypatch.setattr(te, "_execute_tool_block_impl", eseguiti)
    a = ToolRunSecurityContext(session_id="chat-A")
    await _esegui(a, _cn("z1"), sessione="chat-A")
    _, fermo = await _esegui(a, _cn("z2"), sessione="chat-A")
    assert fermo.get("blocked") is True
    b = ToolRunSecurityContext(session_id="chat-B")
    _, libero = await _esegui(b, _cn("z1"), sessione="chat-B")
    assert libero["exit_code"] == 0
    assert len(eseguiti.visti) == 2
