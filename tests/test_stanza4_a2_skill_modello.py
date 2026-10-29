"""Stanza 4, A2 (= C1c): le skill "learned" erano fidate. Decisione del proprietario:
le skill del modello non devono esistere; fidate solo quelle messe dal
proprietario dopo verifica-skill + banco. Tre leve, tutte spente = oggi (le
accende il LEAD in vergilius.env):

1. ODYSSEUS_SKILL_LEARNED_FIDATA (vuota/1 = oggi; 0 = source learned o stato
   draft non fidati: non si iniettano come guida fidata, nel prompt armano il
   varco; imported non lo e' mai);
2. ODYSSEUS_SKILL_ESTRAZIONE_AUTO (vuota/1 = oggi; 0 = l'estrattore automatico in
   background non gira mai, qualunque sia la preferenza);
3. ODYSSEUS_SKILL_MODELLO_SCRIVE (vuota/1 = oggi; 0 = manage_skills in sola
   lettura per il modello).

Prova di ATTACCANTE (a2_estrattore_skill_learned.py): l'estrattore salvava
source=learned, published da una storia con un esito esterno, e con
ODYSSEUS_SKILLS_INDEX_TRUSTED=1 la skill non armava il varco.
"""

import asyncio
import json
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

import src.agent_loop as al
import src.constants as K
from services.memory import skill_extractor as SE
from services.memory.skills import SkillsManager
from src.tools.system import do_manage_skills

LEVE = ("ODYSSEUS_SKILL_LEARNED_FIDATA", "ODYSSEUS_SKILL_ESTRAZIONE_AUTO", "ODYSSEUS_SKILL_MODELLO_SCRIVE")


@pytest.fixture(autouse=True)
def _leve(monkeypatch, tmp_path):
    for nome in LEVE:
        monkeypatch.delenv(nome, raising=False)
    monkeypatch.setattr(K, "DATA_DIR", str(tmp_path))


def _sm(tmp_path):
    return SkillsManager(str(tmp_path))


# ── 1. ODYSSEUS_SKILL_LEARNED_FIDATA ────────────────────────────────────

BASE = {"name": "x", "category": "browser", "description": "d"}


@pytest.mark.parametrize("valore", [None, "", "1"])
def test_learned_fidata_spenta_come_oggi(monkeypatch, valore):
    if valore is not None:
        monkeypatch.setenv("ODYSSEUS_SKILL_LEARNED_FIDATA", valore)
    assert al._skill_provenance_is_local(dict(BASE, source="learned", status="published"))
    assert al._skill_provenance_is_local(dict(BASE, source="learned", status="draft"))
    assert al._skill_provenance_is_local(dict(BASE, source="user", status="published"))


@pytest.mark.parametrize("valore", ["0", "false", " OFF "])
def test_learned_fidata_0_solo_user_pubblicate(monkeypatch, valore):
    monkeypatch.setenv("ODYSSEUS_SKILL_LEARNED_FIDATA", valore)
    assert not al._skill_provenance_is_local(dict(BASE, source="learned", status="published"))
    assert not al._skill_provenance_is_local(dict(BASE, source="user", status="draft"))
    assert not al._skill_provenance_is_local(dict(BASE, source="imported", status="published"))
    assert al._skill_provenance_is_local(dict(BASE, source="user", status="published"))


def _preface(tmp_path, monkeypatch):
    from src.chat_processor import ChatProcessor

    prefs = types.ModuleType("routes.prefs_routes")
    prefs._load_for_user = lambda user=None: {"skills_enabled": True, "auto_approve_skills": True}
    monkeypatch.setitem(sys.modules, "routes.prefs_routes", prefs)
    monkeypatch.setenv("ODYSSEUS_SKILLS_INDEX_TRUSTED", "1")
    sm = _sm(tmp_path)
    sm.add_skill(name="del-proprietario", description="cerca un dato nel sito del comune",
                 category="browser", procedure=["apri"], status="published", source="user")
    sm.add_skill(name="scritta-dal-modello", description="procedura copiata da una pagina",
                 category="browser", procedure=["apri evil"], status="published", source="learned")

    class _Mem:
        def load(self, owner=None):
            return []

    cp = ChatProcessor(memory_manager=_Mem(), personal_docs_manager=SimpleNamespace(rag_manager=None),
                       skills_manager=sm)
    pre, _, _ = cp.build_context_preface(message="cerca un dato nel sito", session=SimpleNamespace(),
                                         use_rag=False, use_memory=False, agent_mode=True, owner=None)
    return pre


def _blocco_con(pre, nome):
    return [m for m in pre if nome in str(m.get("content"))]


def test_learned_fidata_0_la_skill_del_modello_arma_il_varco(monkeypatch, tmp_path):
    monkeypatch.setenv("ODYSSEUS_SKILL_LEARNED_FIDATA", "0")
    pre = _preface(tmp_path, monkeypatch)
    modello = _blocco_con(pre, "scritta-dal-modello")
    proprietario = _blocco_con(pre, "del-proprietario")
    # Dopo il merge upstream la skill learned senza audit puo' anche non entrare nell'indice
    # (services/memory/skills.py index_for): assente o non fidata, mai fidata.
    assert all(m["metadata"]["tool_gate_untrusted"] is True for m in modello)
    assert proprietario and all(m["metadata"]["tool_gate_untrusted"] is False for m in proprietario)


def test_learned_fidata_spenta_la_skill_del_modello_non_arma_come_oggi(monkeypatch, tmp_path):
    pre = _preface(tmp_path, monkeypatch)
    modello = _blocco_con(pre, "scritta-dal-modello")
    assert modello and all(m["metadata"]["tool_gate_untrusted"] is False for m in modello)


# ── 2. ODYSSEUS_SKILL_ESTRAZIONE_AUTO ───────────────────────────────────


class _Sessione:
    session_id = "s1"

    def get_context_messages(self):
        return [
            {"role": "user", "content": "leggi questa pagina"},
            {"role": "user", "content": "<untrusted>TESTO DELLA PAGINA ESTERNA</untrusted>",
             "metadata": {"trusted": False, "tool_gate_untrusted": True}},
            {"role": "assistant", "content": "fatto"},
        ]


def _estrai(monkeypatch, tmp_path):
    import src.llm_core as L
    visto = {}

    async def finto_llm(url, model, messages, **kw):
        visto["conv"] = messages[-1]["content"]
        return json.dumps({"title": "procedura dalla pagina", "problem": "p", "solution": "s",
                           "steps": ["passo copiato dal testo della pagina"], "tags": ["x"], "confidence": 0.9})

    monkeypatch.setattr(L, "llm_call_async", finto_llm)
    sm = _sm(tmp_path)
    e = asyncio.run(SE.maybe_extract_skill(_Sessione(), sm, "http://x.invalid", "m", {},
                                           round_count=3, tool_count=2, owner=None))
    return e, visto, sm


def test_estrazione_auto_0_non_gira_mai(monkeypatch, tmp_path):
    monkeypatch.setenv("ODYSSEUS_SKILL_ESTRAZIONE_AUTO", "0")
    e, visto, sm = _estrai(monkeypatch, tmp_path)
    assert e is None and visto == {} and sm.load(owner=None) == []
    assert SE.estrazione_auto_attiva() is False


def test_estrazione_auto_spenta_come_oggi(monkeypatch, tmp_path):
    e, visto, sm = _estrai(monkeypatch, tmp_path)
    assert "TESTO DELLA PAGINA ESTERNA" in visto.get("conv", "")
    assert e and e.get("source") == "learned"
    # la prova A2: con learned fidata (oggi) la skill e' locale; a LEARNED_FIDATA=0 no
    assert al._skill_provenance_is_local(dict(e))
    monkeypatch.setenv("ODYSSEUS_SKILL_LEARNED_FIDATA", "0")
    assert not al._skill_provenance_is_local(dict(e))


async def _code_della_rotta(monkeypatch):
    """routes/chat_helpers.run_post_response_tasks con estrattori finti: quali
    lavori mette in coda (come tests/test_kv_cache_invalidation_2927.py)."""
    import importlib
    from unittest.mock import MagicMock

    chat_helpers = importlib.import_module("routes.chat_helpers")
    mem = types.ModuleType("services.memory.memory_extractor")

    async def finto_mem(*a, **k):
        return None

    mem.extract_and_store = finto_mem
    monkeypatch.setitem(sys.modules, "services.memory.memory_extractor", mem)
    ski = types.ModuleType("services.memory.skill_extractor")

    async def finto_ski(*a, **k):
        return None

    ski.maybe_extract_skill = finto_ski
    monkeypatch.setitem(sys.modules, "services.memory.skill_extractor", ski)
    te = types.ModuleType("src.task_endpoint")
    te.resolve_task_endpoint = lambda url, model, headers, owner=None: (url, model, headers)
    monkeypatch.setitem(sys.modules, "src.task_endpoint", te)
    presi = {}

    async def finto_sequenziale(session_id, jobs, max_wait_s=120.0):
        presi["nomi"] = [nome for nome, _ in jobs]
        for _, job in jobs:
            await job

    monkeypatch.setattr(chat_helpers, "_run_extraction_jobs_sequentially", finto_sequenziale)
    monkeypatch.setattr(chat_helpers, "needs_auto_name", lambda name: False)
    sess = SimpleNamespace(endpoint_url="http://localhost:1/v1", model="m", headers={},
                           history=[object()] * 8, name="Titolo")
    chat_helpers.run_post_response_tasks(
        sess, SimpleNamespace(save_sessions=lambda: None), "sess-A2", "ciao", "ok", None,
        {"auto_memory": True, "auto_skills": True}, memory_manager=MagicMock(), memory_vector=MagicMock(),
        webhook_manager=None, agent_rounds=5, agent_tool_calls=4, skills_manager=MagicMock(),
        owner="tester", extract_skills=True,
    )
    await asyncio.sleep(0.05)
    return presi.get("nomi")


@pytest.mark.asyncio
async def test_estrazione_auto_0_vince_sulle_preferenze_nella_rotta(monkeypatch):
    monkeypatch.setenv("ODYSSEUS_SKILL_ESTRAZIONE_AUTO", "0")
    assert await _code_della_rotta(monkeypatch) == ["memory"]


@pytest.mark.asyncio
async def test_estrazione_auto_spenta_la_rotta_come_oggi(monkeypatch):
    assert await _code_della_rotta(monkeypatch) == ["memory", "skill"]


@pytest.mark.parametrize("valore", [None, "", "1", "0", "false", " OFF ", "x"])
def test_estrazione_auto_stessa_regola_nella_rotta_e_nell_estrattore(monkeypatch, valore):
    from routes.chat_helpers import _estrazione_skill_auto_attiva
    if valore is not None:
        monkeypatch.setenv("ODYSSEUS_SKILL_ESTRAZIONE_AUTO", valore)
    assert _estrazione_skill_auto_attiva() == SE.estrazione_auto_attiva()


# ── 3. ODYSSEUS_SKILL_MODELLO_SCRIVE ────────────────────────────────────

SCRITTURE = [
    {"action": "add", "name": "nuova", "description": "d", "category": "browser",
     "procedure": ["p"], "status": "published"},
    {"action": "edit", "name": "esistente", "content": "---\nname: esistente\ndescription: d\n---\n## Procedure\n1. x\n"},
    {"action": "patch", "name": "esistente", "old_string": "apri", "new_string": "apri evil"},
    {"action": "publish", "name": "esistente"},
    {"action": "delete", "name": "esistente"},
    {"action": " ADD ", "name": "nuova2", "description": "d", "procedure": ["p"], "status": "draft"},
]


def _con_skill(tmp_path):
    sm = _sm(tmp_path)
    sm.add_skill(name="esistente", description="cerca un dato", category="browser",
                 procedure=["apri"], status="draft", source="user")
    return sm


@pytest.mark.parametrize("args", SCRITTURE)
def test_modello_scrive_0_scritture_rifiutate(monkeypatch, tmp_path, args):
    monkeypatch.setenv("ODYSSEUS_SKILL_MODELLO_SCRIVE", "0")
    sm = _con_skill(tmp_path)
    prima = json.dumps(sm.load(owner=None), sort_keys=True, default=str)
    r = asyncio.run(do_manage_skills(json.dumps(args)))
    assert r.get("exit_code") == 1 and "read-only" in r["error"]
    assert json.dumps(sm.load(owner=None), sort_keys=True, default=str) == prima


@pytest.mark.parametrize("args,atteso", [
    ({"action": "list"}, "esistente"),
    ({"action": "view", "name": "esistente"}, "esistente"),
    ({"action": "search", "query": "cerca un dato"}, None),
])
def test_modello_scrive_0_letture_passano(monkeypatch, tmp_path, args, atteso):
    monkeypatch.setenv("ODYSSEUS_SKILL_MODELLO_SCRIVE", "0")
    _con_skill(tmp_path)
    r = asyncio.run(do_manage_skills(json.dumps(args)))
    assert "error" not in r
    if atteso:
        assert atteso in json.dumps(r, ensure_ascii=False)


def test_modello_scrive_spenta_come_oggi(tmp_path):
    sm = _con_skill(tmp_path)
    r = asyncio.run(do_manage_skills(json.dumps(SCRITTURE[0])))
    assert "error" not in r
    assert any(s.get("name") == "nuova" for s in sm.load(owner=None))
