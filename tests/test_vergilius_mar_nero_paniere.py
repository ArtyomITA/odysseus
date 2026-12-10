"""Caso Mar Nero (sessione 27241775, 27 set 2026): paniere e instradamento.

Referti in D:\\vergilius-lab\\qa\\mar-nero\\. Qui i punti del pacchetto B:

1. Financial porta anche le letture di Intelligence (voli, navi, zone,
   notizie, coordinate) e il chip non spegne piu' le sorgenti dei voli;
2. il filtro dei profili e' un ELENCO CONSENTITO: search_chats, pipeline,
   le email, i tool dei modelli e gli MCP non passano piu';
3. gli osint_* e fin_* stanno nell'indice semantico, con parole chiave
   italiane e inglesi per voli e navi;
4. regole OSINT libere con la riga sui dati vivi, osint_mappa che "mostra e
   non legge";
5. modo Piano: le letture di ShadowBroker restano, mappa e scritture no;
6. i messaggi iniettati non contano come turni dell'utente.

Niente modello vivo, niente servizi: helper puri e il loop vero con uno
stream finto.
"""

import asyncio
import json
import logging
from pathlib import Path

import pytest

import src.agent_loop as al
from src.prompt_security import untrusted_context_message

_RADICE = Path(__file__).resolve().parent.parent
_CHAT_ROUTES = _RADICE / "routes" / "chat_routes.py"

_INTRUSI_A6 = {
    "search_chats", "manage_skills", "pipeline", "manage_tasks",
    "unsubscribe_email", "send_email", "download_model", "serve_model",
    "search_hf_models", "list_emails", "mcp__windows__PowerShell",
}


class _McpFinto:
    """Manager MCP minimo: due strumenti Windows e uno del browser grezzo."""

    def get_all_tools(self, disabled_map=None):
        return [
            {"server_id": "windows", "name": "PowerShell",
             "qualified_name": "mcp__windows__PowerShell"},
            {"server_id": "windows", "name": "Click",
             "qualified_name": "mcp__windows__Click"},
            {"server_id": "builtin_browser", "name": "browser_navigate",
             "qualified_name": "mcp__builtin_browser__browser_navigate"},
        ]


def _cr():
    from routes import chat_routes
    return chat_routes


# ── 1. Financial porta le letture di Intelligence ────────────────────────

def test_financial_porta_voli_navi_zone_notizie_geocode():
    from src.agent_tools import FINANCE_TOOL_NAMES
    profilo = _cr()._strumenti_del_profilo(True)
    assert set(FINANCE_TOOL_NAMES) <= profilo
    assert {"osint_militare", "osint_zona", "osint_geocode", "osint_notizie"} <= profilo
    # solo letture: niente sorveglianza, SAR, situazione, allerte
    for nome in ("osint_sar", "osint_sorveglianza", "osint_situazione",
                 "osint_allerte", "osint_storico", "osint_rischio"):
        assert nome not in profilo, nome


def test_intelligence_resta_com_era():
    from src.agent_tools import OSINT_TOOL_NAMES
    assert _cr()._strumenti_del_profilo(False) == set(OSINT_TOOL_NAMES)


def test_preset_del_chip_financial_non_spegne_i_voli(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from routes.shadowbroker_routes import setup_shadowbroker_routes
    from src.shadowbroker.schemi import PRESET_MAPPA

    chiamate = []

    class _Cliente:
        def comando(self, nome, args, timeout=None):
            chiamate.append((nome, dict(args)))
            return {"ok": True}

    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: _Cliente())
    app = FastAPI()
    app.include_router(setup_shadowbroker_routes())
    r = TestClient(app).post("/api/shadowbroker/preset", json={"preset": "financial"})
    assert r.status_code == 200 and r.json()["ok"] is True
    assert chiamate == [(
        "set_layers", {"on": PRESET_MAPPA["financial"], "solo": False},
    )]


# ── 2. elenco consentito dei profili ─────────────────────────────────────

def test_elenco_consentito_spegne_gli_intrusi_del_caso_mar_nero():
    forzati, disattivati, spenti = _cr()._paniere_profilo(True, set(), _McpFinto())
    for nome in _INTRUSI_A6:
        assert nome in disattivati, nome
        assert nome not in forzati, nome
    assert spenti <= disattivati
    # Web e browser fuori dal profilo, come prima
    assert {"web_search", "web_fetch", "browser_open"} <= disattivati


def test_elenco_consentito_tiene_profilo_e_sempre_disponibili():
    # upstream widened tool_index.ALWAYS_AVAILABLE (web, shell): the profile keeps its own always-available set
    ALWAYS_AVAILABLE = _cr()._SEMPRE_NEI_PROFILI
    forzati, disattivati, _ = _cr()._paniere_profilo(True, set(), _McpFinto())
    assert set(ALWAYS_AVAILABLE) <= forzati
    assert not (set(ALWAYS_AVAILABLE) & disattivati)
    assert "manage_memory" in forzati          # sempre disponibile per progetto
    for nome in ("fin_mercati", "osint_zona", "osint_militare", "osint_geocode", "osint_mappa"):
        assert nome in forzati and nome not in disattivati, nome
    # Intelligence: stesso filtro, profilo pieno
    forzati_i, disattivati_i, _ = _cr()._paniere_profilo(False, set(), _McpFinto())
    assert "osint_sar" in forzati_i and "osint_sar" not in disattivati_i
    assert "fin_appalti" in disattivati_i
    assert "mcp__windows__PowerShell" in disattivati_i


def test_elenco_consentito_toglie_e_non_riaccende():
    # Un disattivato del turno (Piano, privilegi, admin) resta spento anche se
    # il profilo lo consentirebbe; e non figura fra gli spenti dal profilo.
    _, disattivati, spenti = _cr()._paniere_profilo(True, {"osint_zona"}, None)
    assert "osint_zona" in disattivati
    assert "osint_zona" not in spenti


def test_builtin_browser_non_finisce_fra_i_disattivati_del_profilo():
    # E' l'interruttore di tutto il browser: nei disattivati il ciclo lo
    # espande negli adattatori e Vista con Browser non li riaccenderebbe.
    _, disattivati, _ = _cr()._paniere_profilo(True, set(), None)
    assert "builtin_browser" not in disattivati


def test_rotta_usa_l_elenco_consentito_e_non_piu_tool_handlers():
    sorgente = _CHAT_ROUTES.read_text(encoding="utf-8")
    assert "_paniere_profilo(financial_mode, disabled_tools, _mm_prof)" in sorgente
    assert "set(TOOL_HANDLERS) - _osint" not in sorgente
    # Vista riaccende solo il proprio mondo MCP spento dal profilo
    assert "_mondo_vista & _spenti_dal_profilo" in sorgente


def test_vergilius_chat_spegne_gli_strumenti_shadowbroker():
    sorgente = _CHAT_ROUTES.read_text(encoding="utf-8")
    i = sorgente.index('== "vergilius-chat":\n            try:\n                from src.agent_tools.shadowbroker_tools')
    assert "disabled_tools.update(SHADOWBROKER_TOOL_HANDLERS)" in sorgente[i:i + 400]


# ── 3. indice semantico ──────────────────────────────────────────────────

def _indice_senza_embedding():
    # Retrieve vero con la sola corsia lessicale (nessuna corsia embedding):
    # prima qui c'era una lambda vuota, e il test del viaggio misurava solo le
    # frasi-chiave, non il ranking (revisione del pacchetto B).
    from src.tool_index import ToolIndex, BUILTIN_TOOL_DESCRIPTIONS, _routing_document
    ti = ToolIndex.__new__(ToolIndex)
    ti._lanes = []
    ti._lexical_docs = {
        nome: _routing_document(nome, desc)
        for nome, desc in BUILTIN_TOOL_DESCRIPTIONS.items()
    }
    return ti


def test_ogni_strumento_shadowbroker_ha_una_voce_nell_indice():
    from src.agent_tools.shadowbroker_tools import SHADOWBROKER_TOOL_HANDLERS
    from src.tool_index import BUILTIN_TOOL_DESCRIPTIONS
    mancanti = set(SHADOWBROKER_TOOL_HANDLERS) - set(BUILTIN_TOOL_DESCRIPTIONS)
    assert not mancanti, sorted(mancanti)
    for nome in SHADOWBROKER_TOOL_HANDLERS:
        testo = BUILTIN_TOOL_DESCRIPTIONS[nome]
        assert "Italian:" in testo, nome
        assert "\u2014" not in testo, nome


def test_parole_chiave_voli_e_navi_in_italiano_e_inglese():
    from src.tool_index import BUILTIN_TOOL_DESCRIPTIONS, _BILINGUAL_ALIASES
    zona = (BUILTIN_TOOL_DESCRIPTIONS["osint_zona"] + " " + _BILINGUAL_ALIASES["osint_zona"]).lower()
    for parola in ("vola", "navi", "naviga", "aerei", "flights", "ships", "flying"):
        assert parola in zona, parola
    militare = (BUILTIN_TOOL_DESCRIPTIONS["osint_militare"] + " "
                + _BILINGUAL_ALIASES["osint_militare"]).lower()
    for parola in ("voli", "navi", "aerei", "flights", "warships"):
        assert parola in militare, parola


def test_il_lessico_porta_zona_e_militare_in_testa():
    ti = _indice_senza_embedding()
    primi = ti._bm25_rank("Che cosa vola adesso sopra il Mar Nero?", 3)
    assert set(primi[:2]) <= {"osint_zona", "osint_militare"}, primi
    primi = ti._bm25_rank("che navi ci sono nel Bosforo?", 3)
    assert "osint_zona" in primi, primi


def test_le_frasi_di_volo_forzano_gli_strumenti_giusti():
    ti = _indice_senza_embedding()
    for domanda in (
        "Che cosa vola adesso sopra il Mar Nero?",
        "what is flying over the Black Sea",
        "ci sono navi militari nel Baltico?",
    ):
        scelti = ti.get_tools_for_query(domanda)
        assert {"osint_zona", "osint_militare", "osint_geocode"} <= scelti, domanda


def _paniere_senza_profilo(domanda):
    """Scelta vera del selettore (corsia lessicale) meno cio' che la rotta
    spegne in un turno senza Intelligence ne' Financial."""
    from src.agent_tools.shadowbroker_tools import SHADOWBROKER_TOOL_HANDLERS
    from src.tool_index import strumenti_shadowbroker_senza_profilo
    scelti = _indice_senza_embedding().get_tools_for_query(domanda)
    return scelti - strumenti_shadowbroker_senza_profilo(domanda, SHADOWBROKER_TOOL_HANDLERS)


@pytest.mark.parametrize("domanda", [
    "trovami voli economici per Londra",
    "ultime notizie su Apple",
    "ristoranti in zona",
    "andiamo al mare questo weekend",
    "prezzo della benzina oggi",
    "che titolo do al documento",
])
def test_una_domanda_generica_senza_profilo_non_porta_shadowbroker(domanda):
    paniere = _paniere_senza_profilo(domanda)
    assert not {n for n in paniere if n.startswith(("osint_", "fin_"))}, paniere


@pytest.mark.parametrize("domanda", [
    "avvisami se l'aereo AF1 si muove",
    "smetti di sorvegliare tutto, cancella le sorveglianze",
    "com'era la situazione ore fa sulla mappa? salva uno snapshot",
    "ricalcola il rischio geopolitico",
    "cosa vola sopra il Mar Nero? sorveglia l'area e mostramelo sulla mappa",
])
def test_senza_profilo_mai_strumenti_che_scrivono_o_muovono_la_mappa(domanda):
    paniere = _paniere_senza_profilo(domanda)
    assert not (paniere & _AZIONI_SB), paniere


def test_senza_profilo_la_frase_dei_voli_porta_solo_le_tre_letture():
    paniere = _paniere_senza_profilo("Che cosa vola adesso sopra il Mar Nero?")
    assert {n for n in paniere if n.startswith(("osint_", "fin_"))} == {
        "osint_zona", "osint_militare", "osint_geocode"}


def test_rotta_e_task_spengono_shadowbroker_senza_profilo():
    sorgente = _CHAT_ROUTES.read_text(encoding="utf-8")
    i = sorgente.index("        elif not osint_mode:\n")
    assert "strumenti_shadowbroker_senza_profilo(" in sorgente[i:i + 1400]
    task = (_RADICE / "src" / "task_scheduler.py").read_text(encoding="utf-8")
    assert "strumenti_shadowbroker_senza_profilo(" in task
    assert "disabled_tools.update(SHADOWBROKER_TOOL_HANDLERS)" in task


def test_il_ripiego_a_parole_chiave_del_ciclo_trova_le_frasi():
    # agent_loop, "Keyword fallback": confronto per sottostringa (T1 del
    # caso Mar Nero: "Keyword fallback selected: []").
    from src.tool_index import ToolIndex
    ql = "che cosa vola adesso sopra il mar nero?"
    scelti = set()
    for parole, strumenti in ToolIndex._KEYWORD_HINTS.items():
        if any(kw in ql for kw in parole):
            scelti.update(strumenti)
    assert {"osint_zona", "osint_militare"} <= scelti


# ── 4. regole e descrizioni ──────────────────────────────────────────────

def test_regole_osint_libere_hanno_la_riga_sui_dati_vivi():
    from src.shadowbroker.schemi import REGOLE_OSINT_LIBERE
    assert "Live flights, ships and alerts come from the briefings" in REGOLE_OSINT_LIBERE
    for nome in ("`osint_zona`", "`osint_militare`", "`osint_allerte`", "`osint_geocode`"):
        assert nome in REGOLE_OSINT_LIBERE, nome
    assert "`osint_mappa` only shows the map" in REGOLE_OSINT_LIBERE
    assert "\u2014" not in REGOLE_OSINT_LIBERE


def test_regole_financial_libere_nominano_voli_e_navi():
    from src.shadowbroker.schemi import REGOLE_FINANCE_LIBERE
    assert "Flights, ships and military moves in an area" in REGOLE_FINANCE_LIBERE
    for nome in ("`osint_zona`", "`osint_militare`", "`osint_geocode`"):
        assert nome in REGOLE_FINANCE_LIBERE, nome
    assert "\u2014" not in REGOLE_FINANCE_LIBERE


def test_osint_mappa_mostra_e_non_legge():
    from src.shadowbroker.schemi import OSINT_TOOL_SCHEMAS
    desc = next(s["function"]["description"] for s in OSINT_TOOL_SCHEMAS
                if s["function"]["name"] == "osint_mappa")
    assert "ANY request" not in desc
    assert "returns no" in desc and "osint_zona" in desc
    assert "'mostrami sulla mappa'" in desc and "'centra su'" in desc


# ── 5. modo Piano ────────────────────────────────────────────────────────

_LETTURE_SB = {
    "osint_notizie", "osint_militare", "osint_allerte", "osint_zona",
    "osint_dettaglio", "osint_cerca", "osint_web",
    "osint_geocode", "osint_cyber", "osint_radio", "osint_satellite",
    "osint_telecamere", "osint_percorso", "osint_vista", "osint_quadro", "osint_luogo",
    "osint_intorno", "osint_mesh", "fin_mercati", "fin_appalti", "fin_insider", "fin_archivio",
}
_AZIONI_SB = {
    "osint_mappa", "osint_sar", "osint_sorveglianza", "osint_storico",
    "osint_rischio", "osint_situazione", "osint_articolo", "osint_segni",
    "osint_recon",  # LOTTO 1c: tipo 'esposizione' (osint_sweep) e' classe A, quindi fuori dal Piano
}


def test_piano_lascia_le_letture_di_shadowbroker():
    from src.tool_security import PLAN_MODE_READONLY_TOOLS, plan_mode_disabled_tools
    spenti = plan_mode_disabled_tools()
    for nome in _LETTURE_SB:
        assert nome in PLAN_MODE_READONLY_TOOLS, nome
        assert nome not in spenti, nome


def test_piano_blocca_mappa_e_scritture_anche_senza_schemi():
    from src.tool_security import (
        PLAN_MODE_READONLY_TOOLS, _PLAN_MODE_KNOWN_MUTATORS, plan_mode_disabled_tools,
    )
    spenti = plan_mode_disabled_tools()
    for nome in _AZIONI_SB:
        assert nome not in PLAN_MODE_READONLY_TOOLS, nome
        assert nome in spenti, nome
        assert nome in _PLAN_MODE_KNOWN_MUTATORS, nome   # fail closed


def test_ogni_strumento_shadowbroker_e_classificato_per_il_piano():
    from src.agent_tools.shadowbroker_tools import SHADOWBROKER_TOOL_HANDLERS
    assert set(SHADOWBROKER_TOOL_HANDLERS) == _LETTURE_SB | _AZIONI_SB


def test_piano_piu_financial_manda_le_letture_al_modello(monkeypatch):
    """Il loop vero con uno stream finto: Piano acceso e profilo Financial."""
    from src.tool_security import plan_mode_disabled_tools
    monkeypatch.setattr(al, "get_setting", lambda key, default=None: default, raising=False)
    monkeypatch.setattr(al, "get_mcp_manager", lambda: None, raising=False)
    monkeypatch.setattr(al, "estimate_tokens", lambda *a, **k: 10, raising=False)
    monkeypatch.setattr(al, "blocked_tools_for_owner", lambda owner: set(), raising=False)

    catturati = []

    async def _stream_finto(_candidati, messages, **kwargs):
        catturati.append(kwargs.get("tools"))
        yield "data: " + json.dumps({"delta": "piano"}) + "\n\n"
        yield "data: [DONE]\n\n"

    monkeypatch.setattr(al, "stream_llm_with_fallback", _stream_finto, raising=False)
    forzati, disattivati, _ = _cr()._paniere_profilo(True, plan_mode_disabled_tools(), None)

    async def _run():
        gen = al.stream_agent_loop(
            "https://api.openai.com/v1", "gpt-test",
            [{"role": "user", "content": "Che cosa vola adesso sopra il Mar Nero?"}],
            max_rounds=1, relevant_tools={"ask_user"}, owner="admin",
            plan_mode=True, forced_tools=forzati, disabled_tools=disattivati,
        )
        return [c async for c in gen]

    asyncio.run(_run())
    nomi = {t["function"]["name"] for t in (catturati[0] or []) if "function" in t}
    assert {"osint_zona", "osint_militare", "osint_geocode", "fin_mercati"} <= nomi, nomi
    assert "osint_mappa" not in nomi
    assert not (nomi & _INTRUSI_A6)


# ── 6. messaggi iniettati e turni dell'utente ────────────────────────────

def _preambolo():
    return [
        untrusted_context_message(
            "available skills index (local)", "[Skill library: ...]", arm_tool_gate=False,
        ),
        {"role": "user", "content": "UNTRUSTED SOURCE DATA\n...rigiocato senza metadata"},
        {"role": "user", "content": "[Context \u2014 current date/time, refreshed each turn]\n..."},
        {"role": "user", "content": "memoria in coda", "_pre": True},
        {"role": "user", "content": "[ERROR] You wrote \"chiamero'\" but called no tool.\n"
                                    "(Automated message: do not respond conversationally.)"},
        {"role": "user", "content": "[state] Round 3 done. (Automated.)"},
    ]


def test_i_messaggi_iniettati_non_contano_come_turni():
    msgs = _preambolo() + [{"role": "user", "content": "Che cosa vola sopra il Mar Nero?"}]
    assert al._user_turn_count(msgs) == 1
    msgs = [{"role": "user", "content": "prima domanda"},
            {"role": "assistant", "content": "risposta"}] + msgs
    assert al._user_turn_count(msgs) == 2


def test_un_messaggio_vero_fra_parentesi_resta_un_turno():
    assert not al._messaggio_utente_iniettato({"role": "user", "content": "[bozza] ciao"})
    assert not al._messaggio_utente_iniettato({"role": "assistant", "content": "[ERROR] x"})


def test_la_query_delle_continuazioni_ignora_i_blocchi_iniettati():
    msgs = [{"role": "user", "content": "Apri YouTube nel browser"},
            {"role": "assistant", "content": "Vuoi che continui?"}]
    msgs += _preambolo() + [{"role": "user", "content": "Si', fallo."}]
    query = al._recent_context_for_retrieval(msgs)
    assert "UNTRUSTED" not in query and "current date/time" not in query
    assert "Automated" not in query and "memoria in coda" not in query
    assert "Apri YouTube" in query


def test_primo_turno_con_contesto_iniettato_non_e_conversazione_esistente(monkeypatch, caplog):
    """Log vero e percorso diretto: il primo messaggio non e' "existing
    conversation", e con contesto iniettato non prende il percorso diretto
    da 128 token (come prima, quando quel contesto contava come turno)."""
    import src.tool_index as ti
    monkeypatch.setattr(al, "get_setting", lambda key, default=None: default, raising=False)
    monkeypatch.setattr(al, "get_mcp_manager", lambda: None, raising=False)
    monkeypatch.setattr(al, "estimate_tokens", lambda *a, **k: 10, raising=False)
    monkeypatch.setattr(al, "blocked_tools_for_owner", lambda owner: set(), raising=False)
    monkeypatch.setattr(al, "_is_casual_low_signal", lambda latest: True)

    def _senza_indice():
        raise RuntimeError("niente recupero vettoriale nel test")

    monkeypatch.setattr(ti, "get_tool_index", _senza_indice, raising=False)

    async def _stream_finto(_candidati, messages, **kwargs):
        yield "data: " + json.dumps({"delta": "ciao"}) + "\n\n"
        yield "data: [DONE]\n\n"

    monkeypatch.setattr(al, "stream_llm_with_fallback", _stream_finto, raising=False)

    async def _run(messaggi):
        gen = al.stream_agent_loop(
            "https://api.openai.com/v1", "gpt-test", messaggi,
            max_rounds=1, relevant_tools=None, owner="admin",
        )
        return [c async for c in gen]

    caplog.set_level(logging.INFO, logger="src.agent_loop")
    asyncio.run(_run(_preambolo()[:1] + [{"role": "user", "content": "hello"}]))
    testo = caplog.text
    assert "keeping contextual path" not in testo
    assert "direct low-signal reply path" not in testo

    caplog.clear()
    asyncio.run(_run([{"role": "user", "content": "hello"}]))
    assert "direct low-signal reply path" in caplog.text
