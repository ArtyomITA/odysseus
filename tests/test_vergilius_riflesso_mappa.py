"""Fase 1, punto 10: centratura della mappa senza approvazione + riflesso mappa.

Tre contratti:
  * capacita' per AZIONE di `osint_mappa`: solo `centra` (e i suoi sinonimi
    che entrano nello stesso ramo del gestore) scende a sola vista; livelli,
    evidenzia, note, preset, ripristina e ogni input ambiguo restano
    UI_SIDE_EFFECT e quindi ad approvazione dopo un contesto esterno;
  * riconoscimento luogo + intento: solo dizionario POSTI, solo intento mappa
    esplicito;
  * la riga per il modello va in coda al turno, mai nel prefisso.

Nessun servizio acceso: client, magazzino e rete sono finti.
"""

import asyncio
import json
import urllib.error
from collections import namedtuple
from pathlib import Path

import pytest

from src.shadowbroker import riflesso as R
from src.shadowbroker.geo import POSTI
from src.tool_capabilities import (
    POST_EXTERNAL_BLOCKED_EFFECTS,
    ResultIntegrity,
    ToolEffect,
    ToolRunSecurityContext,
    capabilities_for_action,
)

ToolBlock = namedtuple("ToolBlock", ["tool_type", "content"])
ROOT = Path(__file__).resolve().parents[1]


def _gate_armato():
    return ToolRunSecurityContext(external_untrusted_context_seen=True)


# ── capacita' per azione ─────────────────────────────────────────────────

CENTRA = [
    '{"azione": "centra", "luogo": "Kyiv"}',
    '{"azione": "centra", "lat": 15.0, "lng": 42.0, "zoom": 5}',
    '{"azione": "centra", "id": "gdelt:32e4e3"}',
    '  {"azione": " Centra ", "luogo": "Gaza"}  ',
    '{"azione": "CENTRA", "luogo": "mar rosso"}',
    '{"azione": "focus", "luogo": "Taiwan"}',
    '{"azione": "vola", "luogo": "Hormuz"}',
    # json.loads tiene l'ULTIMA chiave doppia, come il gestore
    '{"azione": "livelli", "azione": "centra", "luogo": "Kyiv"}',
]

ALTRE = [
    '{"azione": "livelli", "accendi": ["military_flights"]}',
    '{"azione": "layers", "accendi": "ships"}',
    '{"azione": "mostra_solo", "solo": ["gdelt"]}',
    '{"azione": "evidenzia", "ids": ["gdelt:32e4e3"]}',
    '{"azione": "highlight", "ids": "gdelt:1"}',
    '{"azione": "nota", "lat": 1, "lng": 2, "testo": "x"}',
    '{"azione": "annota", "lat": 1, "lng": 2, "testo": "x"}',
    '{"azione": "note"}',
    '{"azione": "cancella_nota", "id": "z1"}',
    '{"azione": "preset", "preset": "conflitto"}',
    '{"azione": "ripristina"}',
    '{"azione": "teletrasporto"}',
    # doppia chiave: vince l'ultima, che qui e' una scrittura
    '{"azione": "centra", "azione": "livelli", "accendi": ["ships"]}',
]

AMBIGUI = [
    "Kyiv",                                   # testo semplice: il gestore non ha azione
    "centra",                                 # idem, niente JSON
    '{"azione": "centra", "luogo": "Kyiv"',   # JSON rotto -> testo semplice
    '["centra"]',                             # JSON non oggetto
    '{"azione": ["centra"]}',                 # azione non stringa
    '{"azione": 1}',
    '{"azione": null, "luogo": "Kyiv"}',
    "{}",
    '{"action": "centra"}',                   # chiave inglese: il gestore la ignora
    '{"body": {"azione": "centra"}}',
    "",
    None,
    {"azione": "centra"},                     # non stringa: il gestore fallirebbe
]


@pytest.mark.parametrize("contenuto", CENTRA)
def test_centra_e_sola_vista_e_non_chiede_approvazione(contenuto):
    cap = capabilities_for_action("osint_mappa", contenuto)

    assert cap.effects == frozenset(
        {ToolEffect.BROKERED_NETWORK_READ, ToolEffect.UI_VIEW_ONLY}
    )
    assert ToolEffect.UI_SIDE_EFFECT not in cap.effects
    assert not (cap.effects & POST_EXTERNAL_BLOCKED_EFFECTS)
    # l'esito resta un dato esterno: arma il varco per cio' che viene dopo
    assert cap.result_integrity is ResultIntegrity.EXTERNAL_UNTRUSTED
    assert _gate_armato().decision_for("osint_mappa", contenuto).allowed is True


@pytest.mark.parametrize("contenuto", ALTRE + AMBIGUI)
def test_le_altre_azioni_della_mappa_vanno_in_automatico(contenuto):
    """Restano UI_SIDE_EFFECT (cambiano lo stato del cruscotto), ma dal 30 nov 2026 (Adrian) il varco
    lascia passare gli strumenti ShadowBroker senza approvazione."""
    cap = capabilities_for_action("osint_mappa", contenuto)

    assert ToolEffect.UI_SIDE_EFFECT in cap.effects
    assert ToolEffect.UI_VIEW_ONLY not in cap.effects
    assert _gate_armato().decision_for("osint_mappa", contenuto).allowed is True


def test_senza_contesto_esterno_nulla_cambia():
    """Prima di un contesto esterno il varco non si arma: come prima."""
    ctx = ToolRunSecurityContext()
    for contenuto in CENTRA[:1] + ALTRE[:1]:
        assert ctx.decision_for("osint_mappa", contenuto).allowed is True


@pytest.mark.parametrize(
    "strumento,contenuto",
    [
        ("osint_sar", '{"azione": "centra", "area": "kyiv"}'),
        ("osint_sorveglianza", '{"azione": "centra"}'),
        ("osint_zona", '{"azione": "centra"}'),
        ("mcp__qualcuno__osint_mappa", '{"azione": "centra"}'),
        ("ui_control", '{"azione": "centra"}'),
    ],
)
def test_la_deroga_vale_solo_per_gli_strumenti_shadowbroker(strumento, contenuto):
    """Sola vista per osint_mappa, osint_sar e osint_sorveglianza (30 nov 2026); nessun altro la eredita,
    nemmeno per omonimia (mcp__...) o per l'azione "centra" di ui_control."""
    cap = capabilities_for_action(strumento, contenuto)
    assert ToolEffect.UI_VIEW_ONLY not in cap.effects
    if strumento in ("osint_sar", "osint_sorveglianza"):
        assert ToolEffect.UI_SIDE_EFFECT in cap.effects
        assert _gate_armato().decision_for(strumento, contenuto).allowed is True   # automatici dal 30 nov
    if strumento == "ui_control":
        assert ToolEffect.UI_SIDE_EFFECT in cap.effects
        assert _gate_armato().decision_for(strumento, contenuto).allowed is False


class _ClienteRegistra:
    def __init__(self):
        self.chiamate = []
        self.override = 0

    def comando(self, cmd, args=None, timeout=None):
        self.chiamate.append(cmd)
        return {"ok": True}

    def accendi_livelli_server(self, livelli, ttl_s=300.0):
        self.override += 1
        return {"ok": True, "overrides": dict(livelli)}

    def azzera_livelli_server(self):
        self.override += 1
        return {"ok": True}


class _MagazzinoFinto:
    def dettaglio(self, ident):
        if ident == "gdelt:32e4e3":
            return {"id": ident, "lat": 50.0, "lng": 30.0, "name": "evento"}
        return None


@pytest.mark.parametrize("contenuto", CENTRA + ALTRE + [a for a in AMBIGUI if isinstance(a, str)])
def test_parita_col_gestore_vero(monkeypatch, contenuto):
    """Se il varco dice "sola vista", il gestore VERO manda al massimo
    map_focus e non tocca le sorgenti lato server. E' il test che impedisce ai
    due lettori di `azione` di divergere."""
    from src.agent_tools import shadowbroker_tools as T

    cliente = _ClienteRegistra()
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: cliente)
    monkeypatch.setattr("src.shadowbroker.store.get_store", lambda: _MagazzinoFinto())
    monkeypatch.setattr("src.shadowbroker.geo.nome_del_posto", lambda lat, lng: "")

    T.MappaTool().run(T._args(contenuto), {})

    sola_vista = ToolEffect.UI_VIEW_ONLY in capabilities_for_action("osint_mappa", contenuto).effects
    if sola_vista:
        assert set(cliente.chiamate) <= {"map_focus"}
        assert cliente.override == 0
    if set(cliente.chiamate) - {"map_focus"} or cliente.override:
        assert not sola_vista
    if contenuto in CENTRA:
        assert cliente.chiamate == ["map_focus"]


async def test_dispatcher_lascia_passare_centra_e_livelli(monkeypatch):
    """Dal 30 nov 2026 (Adrian) anche livelli passa senza approvazione: ShadowBroker e' in automatico."""
    import src.tool_execution as tool_execution

    eseguiti = []

    async def finta_impl(block, *args, **kwargs):
        eseguiti.append(block.content)
        return block.tool_type, {"output": '{"azione": "centra"}', "exit_code": 0}

    monkeypatch.setattr(tool_execution, "_execute_tool_block_impl", finta_impl)
    ctx = _gate_armato()
    # upstream (18 ott): execute_tool_block admits only what the request authority grants
    from src.agent_runtime.authority import create_request_authority
    autorita = create_request_authority("centra la mappa")

    desc, esito = await tool_execution.execute_tool_block(
        ToolBlock("osint_mappa", CENTRA[0]), security_context=ctx, request_authority=autorita,
    )
    assert eseguiti == [CENTRA[0]]
    assert not esito.get("blocked")

    desc, esito = await tool_execution.execute_tool_block(
        ToolBlock("osint_mappa", ALTRE[0]), security_context=ctx, request_authority=autorita,
    )
    assert not esito.get("blocked")
    assert eseguiti == [CENTRA[0], ALTRE[0]]


def test_approvazione_sigillata_non_si_riusa_su_unaltra_azione():
    """Un'approvazione per `livelli` non copre `centra` ne' viceversa: gli
    effetti fanno parte del sigillo."""
    from src.tool_approvals import ToolApprovalStore

    store = ToolApprovalStore()
    pendente = store.create(
        owner="admin", session_id="s1", origin_run_id="r1",
        tool_name="osint_mappa", content=ALTRE[0], workspace=None,
        external_untrusted_context_seen=True,
        capabilities=capabilities_for_action("osint_mappa", ALTRE[0]),
    )
    assert "ui_side_effect" in pendente.effects
    grant = store.consume(pendente.approval_id, decision="approve",
                          owner="admin", session_id="s1")
    assert grant.matches(owner="admin", session_id="s1", tool_name="osint_mappa",
                         content=ALTRE[0], workspace=None) is True
    assert grant.matches(owner="admin", session_id="s1", tool_name="osint_mappa",
                         content=CENTRA[0], workspace=None) is False


# ── riconoscimento luogo + intento ───────────────────────────────────────

DEVONO_SCATTARE = [
    ("mostrami il Mar Rosso", "mar rosso"),
    ("Mostrami il mar rosso sulla mappa", "mar rosso"),
    ("centra la mappa su Kyiv", "kyiv"),
    ("zoom su Gaza", "gaza"),
    ("dov'è Taiwan?", "taiwan"),
    ("dove si trova lo stretto di Hormuz", "stretto di hormuz"),
    ("fammi vedere l'Ucraina sulla mappa", "ucraina"),
    ("apri la mappa sull'Iran", "iran"),
    ("portami sulla mappa del Libano", "libano"),
    ("fammi vedere Gaza", "gaza"),
    ("mostrami dov'è il Sudan", "sudan"),
    ("centra su Mosca", "mosca"),
    ("cosa succede in Siria? mostramela sulla mappa", "siria"),
    ("show me the Red Sea on the map", "red sea"),
    ("where is Kharkiv", "kharkiv"),
    ("zooma sulla Crimea", "crimea"),
    ("sulla cartina, dov'è lo Yemen?", "yemen"),
    ("Dov'e' Baghdad", "baghdad"),
    ("mostraci il Golfo Persico", "golfo persico"),
    ("metti sulla mappa la Corea del Nord", "corea del nord"),
    ("centrami Odessa", "odessa"),
    ("Mostra il Mar Rosso", "mar rosso"),
    ("dove si trova il Mali?", "mali"),
    ("dov’è Beirut", "beirut"),
]

NON_DEVONO_SCATTARE = [
    "che tempo fa a Gaza",
    "la mappa del tesoro",
    "cosa succede in Ucraina?",
    "mostrami le notizie su Gaza",
    "fammi una mappa concettuale su Roma",
    "che centra la Russia con questo?",
    "dov'è successo l'attacco in Ucraina?",
    "ho una call su Zoom con il team di Londra",
    "mostrami il grafico delle azioni",
    "apri google maps su Roma",
    "non aprire la mappa su Gaza",
    "mostrami una mosca",
    "mostrami i mali della società",
    "centra la mappa",
    "la mostra di Roma è bellissima",
    "riassumi le notizie su Israele e Iran",
    "dimmi il prezzo del petrolio nel Golfo Persico",
    "mostrami la situazione in Libia",
    "questo non centra niente con Kyiv",
    "mostrami qualcosa di romantico",
    "come arrivo a Roma? mostrami il percorso sulla mappa",
    "mind map about China",
    "mostrami la roadmap per l'Europa",
    "Mostra di Roma aperta fino a domenica",
    "mostrami Tokyo sulla mappa",            # non e' nel dizionario: niente geocoder
    "/mappa Kyiv",
    "sulla mappa " + "Gaza " * 100,           # testo lungo incollato
]


@pytest.mark.parametrize("frase,chiave", DEVONO_SCATTARE)
def test_luogo_e_intento_scattano(frase, chiave):
    trovato = R.riconosci(frase)
    assert trovato is not None, frase
    assert trovato[0] == chiave
    assert trovato[1] == POSTI[chiave]


@pytest.mark.parametrize("frase", NON_DEVONO_SCATTARE)
def test_senza_intento_o_senza_luogo_noto_non_scatta(frase):
    assert R.riconosci(frase) is None, frase


def test_riconoscere_non_usa_la_rete(monkeypatch):
    def vietato(*a, **k):
        raise AssertionError("il riconoscimento non deve toccare la rete")

    monkeypatch.setattr("urllib.request.urlopen", vietato)
    monkeypatch.setattr("src.shadowbroker.client.get_client", vietato)
    assert R.riconosci("mostrami il Mar Rosso")[0] == "mar rosso"
    assert R.riconosci("mostrami Tokyo sulla mappa") is None


def test_nome_leggibile():
    assert R.nome_leggibile("stretto di hormuz") == "Stretto di Hormuz"
    assert R.nome_leggibile("corea del nord") == "Corea del Nord"
    assert R.nome_leggibile("mar rosso") == "Mar Rosso"


# ── riga di contesto in coda ─────────────────────────────────────────────

def _turno():
    return [
        {"role": "system", "content": "SYSTEM PREFIX"},
        {"role": "user", "content": "ciao"},
        {"role": "assistant", "content": "ciao!"},
        {"role": "user", "content": "context: date"},
        {"role": "user", "content": "mostrami il Mar Rosso"},
    ]


def test_riga_in_coda_all_ultimo_messaggio_utente_mai_nel_prefisso():
    messaggi = _turno()
    originali = [dict(m) for m in messaggi]
    ultimo = messaggi[-1]
    riga = R.riga_contesto("mar rosso")

    assert R.aggiungi_riga_in_coda(messaggi, riga) is True

    assert len(messaggi) == len(originali)                   # nessun messaggio nuovo
    assert messaggi[0] == originali[0]                       # system intatto
    assert messaggi[:-1] == originali[:-1]
    assert messaggi[-1]["content"] == "mostrami il Mar Rosso\n\n" + riga
    assert messaggi[-1]["content"].endswith(riga)            # in CODA
    assert ultimo["content"] == "mostrami il Mar Rosso"      # dizionario originale non toccato


def test_riga_in_coda_con_contenuto_multimodale():
    messaggi = [{"role": "user", "content": [{"type": "text", "text": "mostrami Gaza"},
                                             {"type": "image_url", "image_url": {"url": "x"}}]}]
    assert R.aggiungi_riga_in_coda(messaggi, "RIGA") is True
    assert messaggi[0]["content"][-1] == {"type": "text", "text": "\n\nRIGA"}
    assert len(messaggi[0]["content"]) == 3


def test_riga_senza_messaggio_utente():
    messaggi = [{"role": "system", "content": "x"}]
    assert R.aggiungi_riga_in_coda(messaggi, "RIGA") is False
    assert messaggi == [{"role": "system", "content": "x"}]


def test_riga_inglese_corta_e_invisibile_alle_euristiche_del_loop():
    """La riga sta nel messaggio utente che il loop analizza a sottostringa:
    niente maiuscole (entita' pretese dal controllo di ancoraggio), niente
    parole che accendono gli strumenti di gestione o il ritentativo."""
    from src import agent_loop as L

    riga = R.riga_contesto("stretto di hormuz")
    assert riga == "[map already centered on stretto di hormuz by the app; no need to center it.]"
    assert riga == riga.lower() and chr(0x2014) not in riga
    assert len(riga.split()) <= 20
    assert L._grounding_entities(riga) == []
    assert L._detect_admin_intent([{"role": "user", "content": riga}]) is False
    assert not L._RETRY_CONTINUATION_RE.search(riga)
    assert not L._is_explicit_continuation(riga)


# ── avvio, leva, profilo, silenzio ───────────────────────────────────────

class _ClienteRapido:
    def __init__(self, errore=None):
        self.chiamate = []
        self.errore = errore

    def comando_rapido(self, cmd, args=None, timeout=None):
        self.chiamate.append((cmd, dict(args or {}), timeout))
        if self.errore is not None:
            raise self.errore
        return {"ok": True}


@pytest.fixture
def ambiente(monkeypatch):
    monkeypatch.delenv(R.LEVA, raising=False)
    monkeypatch.delenv("ODYSSEUS_STARTUP_PROFILE", raising=False)

    def _fai(cliente):
        monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: cliente)
        return cliente
    return _fai


def test_avvio_centra_annuncia_e_prepara_la_riga(ambiente):
    cliente = ambiente(_ClienteRapido())

    async def turno():
        r = R.avvia("mostrami il Mar Rosso")
        assert r is not None
        return r, await r.esito(attesa=5)

    r, evento = asyncio.run(turno())
    assert evento == {"type": "map_reflex", "luogo": "Mar Rosso", "lat": 15.0, "lng": 42.0}
    assert cliente.chiamate == [("map_focus", {"lat": 15.0, "lng": 42.0, "zoom": 6.0}, R.TETTO_S)]
    assert r.riuscito is True
    messaggi = [{"role": "system", "content": "S"}, {"role": "user", "content": "mostrami il Mar Rosso"}]
    assert r.aggiungi_in_coda(messaggi) is True
    assert messaggi[-1]["content"].endswith(R.riga_contesto("mar rosso"))


def test_shadowbroker_giu_nessun_evento_nessuna_riga(ambiente):
    ambiente(_ClienteRapido(errore=urllib.error.URLError("connection refused")))

    async def turno():
        r = R.avvia("centra la mappa su Kyiv")
        return r, await r.esito(attesa=5)

    r, evento = asyncio.run(turno())
    assert evento is None
    assert r.riuscito is False
    messaggi = [{"role": "user", "content": "centra la mappa su Kyiv"}]
    assert r.aggiungi_in_coda(messaggi) is False
    assert messaggi == [{"role": "user", "content": "centra la mappa su Kyiv"}]


@pytest.mark.parametrize(
    "variabile,valore,disabilitati",
    [
        (R.LEVA, "0", None),
        ("ODYSSEUS_STARTUP_PROFILE", "vergilius-chat", None),
        ("ODYSSEUS_STARTUP_PROFILE", "Vergilius-Chat", None),
        (None, None, ["osint_mappa"]),
    ],
)
def test_leva_profilo_e_strumento_spento_fermano_il_riflesso(ambiente, monkeypatch,
                                                             variabile, valore, disabilitati):
    cliente = ambiente(_ClienteRapido())
    if variabile:
        monkeypatch.setenv(variabile, valore)

    async def turno():
        return R.avvia("mostrami il Mar Rosso", disabilitati=disabilitati)

    assert asyncio.run(turno()) is None
    assert cliente.chiamate == []


def test_leva_predefinita_accesa(ambiente, monkeypatch):
    monkeypatch.setenv("ODYSSEUS_STARTUP_PROFILE", "full")
    assert R.leva_attiva() is True
    assert R.profilo_con_shadowbroker() is True
    monkeypatch.setenv(R.LEVA, "1")
    assert R.leva_attiva() is True


def test_nessun_riflesso_senza_intento(ambiente):
    cliente = ambiente(_ClienteRapido())

    async def turno():
        return R.avvia("che tempo fa a Gaza")

    assert asyncio.run(turno()) is None
    assert cliente.chiamate == []


def test_comando_rapido_un_solo_tentativo_senza_attese(monkeypatch):
    from src.shadowbroker import client as C

    tentativi = []

    def urlopen_giu(req, timeout=None):
        tentativi.append((req.full_url, timeout))
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(C.urllib.request, "urlopen", urlopen_giu)
    monkeypatch.setattr(C.time, "sleep", lambda s: pytest.fail("nessuna attesa fra tentativi"))
    c = C.ShadowBrokerClient("http://127.0.0.1:8000")
    c._ultima_chiamata = 0.0
    with pytest.raises(urllib.error.URLError):
        c.comando_rapido("map_focus", {"lat": 1, "lng": 2}, timeout=2.0)
    assert tentativi == [("http://127.0.0.1:8000/api/ai/channel/command", 2.0)]
    with pytest.raises(ValueError):
        c.comando_rapido("get_telemetry")


# ── aggancio (lettura del sorgente, come gli altri test di contratto) ────

def test_aggancio_rotta_e_browser():
    rotta = (ROOT / "routes/chat_routes.py").read_text(encoding="utf-8")
    avvio = rotta.index("_riflesso.avvia(")
    # parte PRIMA della preparazione del contesto del percorso in streaming
    assert avvio < rotta.index("ctx = await build_chat_context", avvio)
    assert "not tool_approval_continuation" in rotta[avvio - 1500:avvio]
    assert "not is_delegated_credential(request)" in rotta[avvio - 1500:avvio]
    assert "_riflesso_mappa.aggiungi_in_coda(messages)" in rotta
    assert "await _riflesso_mappa.esito(" in rotta

    chat = (ROOT / "static/js/chat.js").read_text(encoding="utf-8")
    ramo = chat.index("json.type === 'map_reflex'")
    corpo = chat[ramo:ramo + 1500]
    assert "if (_isBg) continue;" in corpo
    assert "'vergilius:strumento-esito'" in corpo
    assert "tool: 'osint_mappa'" in corpo
    assert "azione: 'centra'" in corpo
    assert "codice: 0" in corpo
