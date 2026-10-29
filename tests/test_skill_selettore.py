"""Stanza 3, obiettivo 2: selettore delle skill e iniezione stile R3-Skill.

Piano: D:\\vergilius-lab\\chatroom\\stanza3-biblioteca-skill\\materiale\\SELETTORE\\PLAN.md
(obiettivo 2 e 2.4 "test offline") e obiettivo3.md (modo banco `bench_skills`).

Niente modello vivo, niente rete, niente GPU: System One e' finto, il loop
agente e' quello vero con uno stream finto.

Gruppi:
  * leva spenta = oggi: 5 conversazioni registrate
    (fixtures/skill_selettore/conversazioni.json) confrontate con un golden
    preso PRIMA delle leve nuove (fixtures/skill_selettore/leva_spenta.json),
    piu' il confronto byte per byte (prompt e schemi) fra leve assenti e leve
    scritte ai valori predefiniti;
  * leva accesa: indice fuori dalla testa, prefisso identico fra turni,
    niente Jaccard, niente manage_skills automatico, niente requires_toolsets;
  * resa senza nomi, senza backtick, senza "manage_skills", <= 600 token;
  * regola() su distribuzioni finte; candidati; fallimenti; dedup;
  * modo banco (`bench_skills`).

Il golden si rigenera SOLO dopo aver verificato che una differenza non viene
dalle leve della stanza 3 (per esempio un testo di prompt cambiato altrove):
  RIGENERA_GOLDEN_SKILL=1 venv\\Scripts\\python.exe -m pytest -q -p no:cacheprovider tests/test_skill_selettore.py -k golden
"""

import asyncio
import copy
import json
import os
import shutil
import sys
import types
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

import src.agent_loop as al

_FIX = Path(__file__).resolve().parent / "fixtures" / "skill_selettore"
_GOLDEN = _FIX / "leva_spenta.json"

# Tutte le leve nuove della stanza 3 (lato Odysseus).
_LEVE_STANZA3 = (
    "ODYSSEUS_SKILL_SELETTORE",
    "ODYSSEUS_SKILL_SELETTORE_SOGLIA",
    "ODYSSEUS_SKILL_SELETTORE_MAX",
    "ODYSSEUS_SKILL_SELETTORE_SLOT",
    "ODYSSEUS_SKILL_SELETTORE_TETTO",
    "ODYSSEUS_SKILL_SELETTORE_NESSUNA_PRIMA",
    "ODYSSEUS_BENCH_SKILL_FIELD",
)
_LEVE_PREDEFINITE = {
    "ODYSSEUS_SKILL_SELETTORE": "0",
    "ODYSSEUS_SKILL_SELETTORE_SOGLIA": "0.8",
    "ODYSSEUS_SKILL_SELETTORE_MAX": "2",
    "ODYSSEUS_SKILL_SELETTORE_SLOT": "2",
    "ODYSSEUS_SKILL_SELETTORE_TETTO": "0.8",
    "ODYSSEUS_SKILL_SELETTORE_NESSUNA_PRIMA": "0",
    "ODYSSEUS_BENCH_SKILL_FIELD": "0",
}
_ASSENTE = object()


# ── ambiente finto ───────────────────────────────────────────────────────

class _MemoriaVuota:
    def load(self, owner=None):
        return []


class _Documenti:
    rag_manager = None


def _scrivi(data_dir: Path, categoria: str, nome: str, frontmatter: str, corpo: str = "") -> None:
    d = data_dir / "skills" / categoria / nome
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(
        f"---\nname: {nome}\n{frontmatter}---\n\n{corpo}", encoding="utf-8"
    )


def _dati(tmp_path: Path) -> Path:
    """Le 3 skill browser della biblioteca v1, piu' quelle che la produzione
    ha oggi e che il selettore non deve mai proporre."""
    data = tmp_path / "data"
    shutil.copytree(_FIX / "skills", data / "skills")
    _scrivi(data, "pm-claude", "git-troubleshooter",
            "description: fix a broken git repo when the user asks for git help\n"
            "category: pm-claude\nstatus: published\nsource: community\n",
            "## When to Use\n\nThe user has a git problem.\n\n## Procedure\n\n1. run git status\n")
    _scrivi(data, "finanza", "nvidia-stock-update-summary",
            "description: riassunto del titolo nvidia in borsa oggi\n"
            "category: finanza\nstatus: published\nsource: learned\n",
            "## When to Use\n\nQuotazione Nvidia.\n\n## Procedure\n\n1. fin_mercati Nvidia\n")
    return data


def _ambiente(monkeypatch, data_dir: Path, leve=None):
    import src.constants as _constants
    monkeypatch.setattr(_constants, "DATA_DIR", str(data_dir), raising=False)
    prefs = types.ModuleType("routes.prefs_routes")
    prefs._load_for_user = lambda user=None: {"skills_enabled": True, "auto_approve_skills": True}
    monkeypatch.setitem(sys.modules, "routes.prefs_routes", prefs)
    for k in _LEVE_STANZA3:
        monkeypatch.delenv(k, raising=False)
    for k, v in (leve or {}).items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("ODYSSEUS_SKILLS_INDEX_TRUSTED", "1")
    monkeypatch.delenv("ODYSSEUS_FRESH_REQUIRED", raising=False)
    monkeypatch.delenv("ODYSSEUS_MEMORY_TAIL", raising=False)
    al._cached_base_prompt = None
    al._cached_base_prompt_key = None
    monkeypatch.setattr(al, "get_setting", lambda key, default=None: default, raising=False)
    monkeypatch.setattr(al, "get_mcp_manager", lambda: None, raising=False)
    monkeypatch.setattr(al, "estimate_tokens", lambda *a, **k: 10, raising=False)
    monkeypatch.setattr(al, "blocked_tools_for_owner", lambda owner: set(), raising=False)
    import src.user_time as _ut
    _vera = _ut.current_datetime_context_message
    _ora = datetime(2026, 9, 27, 8, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(_ut, "current_datetime_context_message",
                        lambda now_utc=None: _vera(_ora), raising=False)


def _eventi(gen):
    async def _run():
        return [c async for c in gen]
    out = []
    for c in asyncio.run(_run()):
        if c.startswith("data: ") and not c.startswith("data: [DONE]"):
            try:
                out.append(json.loads(c[6:]))
            except Exception:
                pass
    return out


def _conversazioni():
    return json.loads((_FIX / "conversazioni.json").read_text(encoding="utf-8"))["conversazioni"]


def _preface(data_dir: Path, messaggio: str, **kw):
    from services.memory.skills import SkillsManager
    from src.chat_processor import ChatProcessor
    cp = ChatProcessor(
        memory_manager=_MemoriaVuota(),
        personal_docs_manager=_Documenti(),
        skills_manager=SkillsManager(str(data_dir)),
    )
    preface, _, _ = cp.build_context_preface(
        message=messaggio, session=SimpleNamespace(), use_rag=False,
        use_memory=False, agent_mode=True, owner=None, **kw,
    )
    return preface


def _corri(monkeypatch, tmp_path, conv, *, leve=None, skill_scelte=_ASSENTE,
           preface_kw=None, storia_extra=None):
    """Un turno vero del loop agente; ritorna (payload del giro 1, eventi)."""
    data_dir = _dati(tmp_path)
    _ambiente(monkeypatch, data_dir, leve)
    preface = _preface(data_dir, conv["messaggio"], **(preface_kw or {}))
    messaggi = (preface + copy.deepcopy(conv["storia"]) + copy.deepcopy(storia_extra or [])
                + [{"role": "user", "content": conv["messaggio"]}])
    visti = []

    async def _stream(_candidates, messages, **kwargs):
        visti.append({"messages": copy.deepcopy(messages), "tools": copy.deepcopy(kwargs.get("tools"))})
        yield f'data: {json.dumps({"delta": "ok"})}\n\n'
        yield "data: [DONE]\n\n"

    monkeypatch.setattr(al, "stream_llm_with_fallback", _stream, raising=False)
    extra = {} if skill_scelte is _ASSENTE else {"skill_scelte": skill_scelte}
    rt = conv.get("relevant_tools")
    ft = conv.get("forced_tools")
    eventi = _eventi(al.stream_agent_loop(
        "http://127.0.0.1:8012/v1", "lfm", messaggi,
        max_rounds=1,
        relevant_tools=set(rt) if rt else None,
        forced_tools=set(ft) if ft else None,
        owner=None,
        **extra,
    ))
    assert visti, "il loop non ha chiamato il modello"
    return visti[0], eventi


def _nomi_strumenti(payload):
    return sorted(
        (t.get("function") or {}).get("name") or t.get("name") or "?"
        for t in (payload.get("tools") or [])
    )


def _forma(payload):
    """Cio' che il golden fissa: ogni messaggio intero tranne il testo di
    sistema (tabelle degli strumenti, cambia con altri lavori: si confronta a
    parte nello stesso processo), e i nomi degli schemi."""
    msgs = []
    for m in payload["messages"]:
        c = copy.deepcopy(m)
        if c.get("role") == "system":
            c["content"] = "<system>"
            c.pop("_agent_base_message", None)
        msgs.append(c)
    return {"messages": msgs, "tools": _nomi_strumenti(payload)}


# ── 1. leva spenta = oggi ────────────────────────────────────────────────

def test_golden_leva_spenta_uguale_a_prima(monkeypatch, tmp_path):
    forme = {}
    for i, conv in enumerate(_conversazioni()):
        payload, eventi = _corri(monkeypatch, tmp_path / f"c{i}", conv)
        forme[conv["id"]] = _forma(payload)
        assert not any(e.get("type") == "skills_injected" for e in eventi)
    if os.getenv("RIGENERA_GOLDEN_SKILL") == "1":
        _GOLDEN.write_text(json.dumps(forme, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                           encoding="utf-8")
        pytest.skip("golden rigenerato")
    atteso = json.loads(_GOLDEN.read_text(encoding="utf-8"))
    assert sorted(forme) == sorted(atteso)
    for cid in atteso:
        assert json.loads(json.dumps(forme[cid], ensure_ascii=False, sort_keys=True)) == atteso[cid], cid
    # Il golden porta i segni di oggi: indice in testa, Jaccard, manage_skills.
    uno = atteso["browser-tabella-primo-turno"]
    assert "manage_skills" in uno["tools"]
    assert any("## Relevant skills for this request" in str(m.get("content")) for m in uno["messages"])
    assert any(str((m.get("metadata") or {}).get("source") or "").startswith("available skills index")
               for m in uno["messages"])


def test_leve_scritte_ai_valori_predefiniti_uguali_a_leve_assenti(monkeypatch, tmp_path):
    """Prompt di sistema, schemi e messaggi byte per byte: leve assenti contro
    leve scritte con i valori di vergilius.env (spente)."""
    for i, conv in enumerate(_conversazioni()):
        a, ev_a = _corri(monkeypatch, tmp_path / f"a{i}", conv)
        b, ev_b = _corri(monkeypatch, tmp_path / f"b{i}", conv, leve=_LEVE_PREDEFINITE)
        assert json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str), conv["id"]
        assert not any(e.get("type") == "skills_injected" for e in ev_a + ev_b)


def test_leva_spenta_niente_task_niente_banco(monkeypatch):
    from src import skill_selettore as ss
    from src.shadowbroker import system_one
    for k in _LEVE_STANZA3:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(system_one, "_post", lambda *a, **k: pytest.fail("rete non attesa"))

    async def _run():
        return ss.avvia("trovami il dato nella tabella", modi={"browser": True, "vista": True},
                        modello="lfm", endpoint_url="http://127.0.0.1:8012/v1")
    assert asyncio.run(_run()) is None
    # Campo del banco ignorato a leva spenta (anche se presente).
    assert ss.banco_da_richiesta({"bench_skills": "browser/articolo-lungo-trova-dato"}, None) is None
    assert ss.banco_da_richiesta(None, {"bench_skills": "nessuna"}) is None
    monkeypatch.setenv("ODYSSEUS_BENCH_SKILL_FIELD", "0")
    assert ss.banco_da_richiesta({"bench_skills": "x"}, None) is None


# ── utilita' per la leva accesa ──────────────────────────────────────────

class _SceltaFinta:
    """Il selettore partito nella rotta, gia' deciso."""

    def __init__(self, scelta, origine="selettore"):
        self._scelta = scelta
        self.origine = origine
        self.chiesto = 0

    async def scelte(self):
        self.chiesto += 1
        return self._scelta


_NOMI_SKILL = ("articolo-lungo-trova-dato", "cerca-nel-sito", "sito-bloccato-cambia-fonte",
               "git-troubleshooter", "nvidia-stock-update-summary")


def _skill(cartella, nome):
    """Il record della skill `nome` come lo da' SkillsManager.load_all()."""
    from services.memory.skills import SkillsManager
    d = Path(cartella)
    if (d / "data" / "skills").exists():
        d = d / "data"
    elif not (d / "skills").exists():
        d = _dati(d)
    for s in SkillsManager(str(d)).load_all():
        if s["name"] == nome:
            return s
    raise KeyError(nome)


def _blocchi_skill(payload):
    return [m for m in payload["messages"]
            if str((m.get("metadata") or {}).get("source") or "").startswith("skills")]


def _testo(payload):
    return "\n".join(str(m.get("content") or "") for m in payload["messages"])


def _conv(cid):
    return next(c for c in _conversazioni() if c["id"] == cid)


_ACCESA = {"ODYSSEUS_SKILL_SELETTORE": "1"}


# ── 2. leva accesa ───────────────────────────────────────────────────────

def test_leva_accesa_indice_fuori_e_skill_scelta_senza_nome(monkeypatch, tmp_path):
    from src import skill_selettore as ss
    sk = _skill(tmp_path / "s", "articolo-lungo-trova-dato")
    scelta = ss.Scelta(skills=[sk], etichette=[sk["name"]], p=[0.91], candidati=3, ms=250)
    payload, eventi = _corri(monkeypatch, tmp_path / "t", _conv("browser-tabella-primo-turno"),
                             leve=_ACCESA, skill_scelte=_SceltaFinta(scelta))
    testo = _testo(payload)
    # indice: ne' quello del contesto ne' quello del loop
    assert not any(str((m.get("metadata") or {}).get("source") or "").startswith("available skills index")
                   for m in payload["messages"])
    assert "## Available skills" not in testo and "[Skill library" not in testo
    # Jaccard spento: solo il blocco del selettore
    assert "## Relevant skills for this request" not in testo
    blocchi = _blocchi_skill(payload)
    assert len(blocchi) == 1
    b = blocchi[0]
    assert b["role"] == "user" and b["metadata"]["source"] == "skills (local)"
    assert b["metadata"]["trusted"] is False and b["metadata"]["tool_gate_untrusted"] is False
    assert b.get("_pre") is True
    assert ss.INTESTAZIONE_RESA in b["content"]
    assert "### Procedure: Trovare un numero, una data o un nome in un articolo lungo o in una tabella." in b["content"]
    # mai un nome di skill davanti al modello
    for nome in _NOMI_SKILL:
        assert nome not in testo, nome
    # davanti all'ultimo messaggio utente, dopo tutta la storia
    ruoli = [m["role"] for m in payload["messages"]]
    i_blocco = payload["messages"].index(b)
    assert i_blocco > 0 and ruoli[-1] == "user" and i_blocco < len(ruoli) - 1
    # manage_skills non entra da solo nel paniere
    assert "manage_skills" not in _nomi_strumenti(payload)
    # evento una volta per turno, coi nomi (solo per interfaccia e banco)
    ev = [e for e in eventi if e.get("type") == "skills_injected"]
    assert len(ev) == 1
    assert ev[0]["skills"] == ["articolo-lungo-trova-dato"]
    assert ev[0]["ids"] == ["browser/articolo-lungo-trova-dato"]
    assert ev[0]["origine"] == "selettore" and ev[0]["p"] == [0.91]
    assert ev[0]["candidati"] == 3 and ev[0]["ms"] == 250


def test_leva_accesa_senza_skill_niente_blocco_ed_evento_vuoto(monkeypatch, tmp_path):
    from src import skill_selettore as ss
    payload, eventi = _corri(monkeypatch, tmp_path, _conv("browser-tabella-primo-turno"),
                             leve=_ACCESA, skill_scelte=_SceltaFinta(ss.Scelta(candidati=3, motivo="regola")))
    assert _blocchi_skill(payload) == []
    ev = [e for e in eventi if e.get("type") == "skills_injected"]
    assert len(ev) == 1 and ev[0]["skills"] == [] and ev[0]["motivo"] == "regola"


def test_leva_accesa_zero_skill_uguale_a_nessun_selettore(monkeypatch, tmp_path):
    """Fallimento del selettore = turno invariato (stesso prompt di un turno
    a leva accesa senza selettore)."""
    from src import skill_selettore as ss
    conv = _conv("browser-secondo-turno-con-storia")
    a, _ = _corri(monkeypatch, tmp_path / "a", conv, leve=_ACCESA)
    b, _ = _corri(monkeypatch, tmp_path / "b", conv, leve=_ACCESA,
                  skill_scelte=_SceltaFinta(ss.Scelta(motivo="tetto")))
    assert json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


def test_leva_accesa_basso_segnale_non_spegne_il_selettore(monkeypatch, tmp_path):
    from src import skill_selettore as ss
    conv = _conv("domanda-italiana-basso-segnale")
    sk = {"name": "fuso-orario", "description": "Calcolare l'ora in un'altra citta'.",
          "category": "generale", "source": "user", "status": "published", "tools": ["calcola"],
          "when_to_use": "Time in another city.",
          "procedure": ["calcola {\"espressione\":\"<ora> + <scarto>\"}", "Check: say the offset used."],
          "pitfalls": []}
    payload, eventi = _corri(monkeypatch, tmp_path, conv, leve=_ACCESA,
                             skill_scelte=_SceltaFinta(ss.Scelta(skills=[sk], etichette=["fuso-orario"], p=[0.9])))
    blocchi = _blocchi_skill(payload)
    assert len(blocchi) == 1 and "Calcolare l'ora in un'altra citta'." in blocchi[0]["content"]
    assert "fuso-orario" not in _testo(payload)


def test_leva_accesa_prefisso_identico_fra_turni(monkeypatch, tmp_path):
    """Tutto cio' che precede i blocchi iniettati nel turno resta byte-identico
    dal turno 1 al turno 2 (storia ricostruita col replay vero)."""
    from core.models import ChatMessage, Session
    from src import skill_selettore as ss
    leve = dict(_ACCESA, ODYSSEUS_HISTORY_REPLAY="1")
    conv1 = dict(_conv("browser-tabella-primo-turno"))
    sk1 = _skill(tmp_path / "s", "articolo-lungo-trova-dato")
    p1, ev1 = _corri(monkeypatch, tmp_path / "t1", conv1, leve=leve,
                     skill_scelte=_SceltaFinta(ss.Scelta(skills=[sk1], etichette=[sk1["name"]], p=[0.9])))
    metriche = [e["data"] for e in ev1 if e.get("type") == "metrics"][-1]
    sess = Session(id="s", name="n", endpoint_url="u", model="lfm", history=[
        ChatMessage("user", conv1["messaggio"]),
        ChatMessage("assistant", "ok", metadata={k: metriche[k] for k in ("llm_pre", "llm_tail", "datetime_ctx")
                                                 if k in metriche}),
    ])
    conv2 = {"id": "t2", "messaggio": "e adesso cerca nel sito la voce Monte Bianco",
             "storia": sess.get_llm_messages(),
             "relevant_tools": conv1["relevant_tools"], "forced_tools": conv1["forced_tools"]}
    sk2 = _skill(tmp_path / "s", "cerca-nel-sito")
    p2, _ = _corri(monkeypatch, tmp_path / "t2", conv2, leve=leve,
                   skill_scelte=_SceltaFinta(ss.Scelta(skills=[sk2], etichette=[sk2["name"]], p=[0.9])))

    def _prefisso(payload):
        msgs = payload["messages"]
        i = next(k for k, m in enumerate(msgs) if m.get("_agent_injected") == "context")
        return msgs[:i]

    pre1, pre2 = _prefisso(p1), _prefisso(p2)
    assert len(pre2) > len(pre1)
    assert json.dumps(pre2[:len(pre1)], sort_keys=True, default=str) == json.dumps(pre1, sort_keys=True, default=str)
    assert _nomi_strumenti(p1) == _nomi_strumenti(p2)
    for nome in _NOMI_SKILL:
        assert nome not in _testo(p2)


def test_strumenti_della_skill_fuori_paniere_scartata(monkeypatch, tmp_path):
    from src import skill_selettore as ss
    sk = _skill(tmp_path / "s", "cerca-nel-sito")   # vuole browser_type e browser_click
    conv = dict(_conv("domanda-italiana-basso-segnale"), relevant_tools=["calcola"])
    payload, eventi = _corri(monkeypatch, tmp_path / "t", conv, leve=_ACCESA,
                             skill_scelte=_SceltaFinta(ss.Scelta(skills=[sk], etichette=[sk["name"]], p=[0.9])))
    assert _blocchi_skill(payload) == []
    ev = [e for e in eventi if e.get("type") == "skills_injected"][0]
    assert ev["skills"] == [] and ev["scartate"][0]["skill"] == "cerca-nel-sito"
    assert "fuori dal paniere" in ev["scartate"][0]["motivo"]
    # e il paniere non cresce per lei
    assert not ({"browser_type", "browser_click", "browser_open"} & set(_nomi_strumenti(payload)))


def test_dedup_skill_gia_nella_storia(monkeypatch, tmp_path):
    from src import skill_selettore as ss
    from src.prompt_security import untrusted_context_message
    sk = _skill(tmp_path / "s", "articolo-lungo-trova-dato")
    vecchio = untrusted_context_message("skills (local)", "\n".join(al._render_selected_skills_lines([sk])),
                                        arm_tool_gate=False)
    vecchio["_pre"] = True
    payload, eventi = _corri(monkeypatch, tmp_path / "t", _conv("browser-secondo-turno-con-storia"),
                             leve=_ACCESA, storia_extra=[vecchio],
                             skill_scelte=_SceltaFinta(ss.Scelta(skills=[sk], etichette=[sk["name"]], p=[0.9])))
    assert _testo(payload).count(ss.titolo(sk)) == 1, "gia' nella storia: non si reinietta"
    ev = [e for e in eventi if e.get("type") == "skills_injected"][0]
    assert ev["skills"] == [] and "storia" in ev["scartate"][0]["motivo"]


def test_dedup_non_conta_i_blocchi_che_il_loop_toglie(monkeypatch, tmp_path):
    """Un blocco _pre rigiocato con `_agent_injected` (come lo salva oggi la
    persistenza) viene tolto da _strip_agent_injected_messages prima del
    prompt: la skill va reiniettata, altrimenti sparirebbe."""
    from src import skill_selettore as ss
    from src.prompt_security import untrusted_context_message
    sk = _skill(tmp_path / "s", "articolo-lungo-trova-dato")
    vecchio = untrusted_context_message("skills (local)", "\n".join(al._render_selected_skills_lines([sk])),
                                        arm_tool_gate=False)
    vecchio["_pre"] = True
    vecchio["_agent_injected"] = "context"
    payload, eventi = _corri(monkeypatch, tmp_path / "t", _conv("browser-secondo-turno-con-storia"),
                             leve=_ACCESA, storia_extra=[vecchio],
                             skill_scelte=_SceltaFinta(ss.Scelta(skills=[sk], etichette=[sk["name"]], p=[0.9])))
    assert _testo(payload).count(ss.titolo(sk)) == 1
    assert [e for e in eventi if e.get("type") == "skills_injected"][0]["skills"] == [sk["name"]]


def test_record_use_solo_per_il_selettore(monkeypatch, tmp_path):
    from services.memory.skills import SkillsManager
    from src import skill_selettore as ss
    import src.constants as _c
    sk = _skill(tmp_path / "s", "articolo-lungo-trova-dato")
    _corri(monkeypatch, tmp_path / "t", _conv("browser-tabella-primo-turno"), leve=_ACCESA,
           skill_scelte=_SceltaFinta(ss.Scelta(skills=[sk], etichette=[sk["name"]], p=[0.9])))
    usi = {s["name"]: s["uses"] for s in SkillsManager(_c.DATA_DIR).load_all()}
    assert usi["articolo-lungo-trova-dato"] == 1
    _corri(monkeypatch, tmp_path / "b", _conv("browser-tabella-primo-turno"),
           leve={"ODYSSEUS_BENCH_SKILL_FIELD": "1"}, preface_kw={"indice_skill": False},
           skill_scelte=ss.Banco(["articolo-lungo-trova-dato"]))
    usi = {s["name"]: s["uses"] for s in SkillsManager(_c.DATA_DIR).load_all()}
    assert usi["articolo-lungo-trova-dato"] == 0, "il banco non conta come uso"


# ── 7. manage_skills e requires_toolsets ─────────────────────────────────

def _giri_manage_skills(monkeypatch, tmp_path, leve):
    """Il modello apre una skill con manage_skills view: a leva spenta i suoi
    requires_toolsets entrano nel paniere del giro dopo (oggi)."""
    data_dir = _dati(tmp_path)
    _scrivi(data_dir, "generale", "conti-veloci",
            "description: fare i conti della spesa\ncategory: generale\nstatus: published\n"
            "source: user\nrequires_toolsets: [calcola]\n",
            "## Procedure\n\n1. calcola\n")
    _ambiente(monkeypatch, data_dir, leve)
    giri = []

    async def _esegui(block, *a, **k):
        return (block.tool_type, {"output": "---\nname: conti-veloci\n---", "exit_code": 0})

    async def _stream(_c, messages, **kwargs):
        giri.append(sorted((t.get("function") or {}).get("name") or "?" for t in kwargs.get("tools") or []))
        if len(giri) == 1:
            chiamata = {"id": "c0", "name": "manage_skills",
                        "arguments": json.dumps({"action": "view", "name": "conti-veloci"})}
            yield f'data: {json.dumps({"type": "tool_calls", "calls": [chiamata]})}\n\n'
        else:
            yield f'data: {json.dumps({"delta": "fatto"})}\n\n'
        yield "data: [DONE]\n\n"

    monkeypatch.setattr(al, "execute_tool_block", _esegui, raising=False)
    monkeypatch.setattr(al, "stream_llm_with_fallback", _stream, raising=False)
    eventi = _eventi(al.stream_agent_loop(
        "http://127.0.0.1:8012/v1", "lfm",
        [{"role": "system", "content": "s"},
         {"role": "user", "content": "mostrami la procedura salvata conti-veloci"}],
        max_rounds=3, relevant_tools={"manage_skills"}, owner=None,
    ))
    return giri, eventi


def test_requires_toolsets_non_uniti_a_leva_accesa(monkeypatch, tmp_path):
    spenta, ev_s = _giri_manage_skills(monkeypatch, tmp_path / "a", {})
    accesa, ev_a = _giri_manage_skills(monkeypatch, tmp_path / "b", _ACCESA)
    # Dopo il merge upstream, a leva accesa il turno "mostrami la procedura" puo' chiudersi
    # col solo esito della view (nessun secondo giro): basta che nessun giro cambi paniere.
    assert len(spenta) >= 2 and len(accesa) >= 1, [e.get("type") for e in ev_s]
    assert "calcola" not in spenta[0] and "calcola" not in accesa[0]
    assert "calcola" in spenta[1], "a leva spenta la vista della skill sblocca calcola (oggi)"
    assert all("calcola" not in g and g == accesa[0] for g in accesa), "a leva accesa il paniere non cambia"


# ── 3. resa ──────────────────────────────────────────────────────────────

def test_resa_senza_nomi_backtick_manage_skills_e_corta(tmp_path):
    import itertools
    data = _dati(tmp_path)
    skills = [_skill(data, n) for n in _NOMI_SKILL[:3]]
    for gruppo in itertools.chain(itertools.combinations(skills, 2), ([s] for s in skills)):
        testo = "\n".join(al._render_selected_skills_lines(list(gruppo)))
        for nome in _NOMI_SKILL:
            assert nome not in testo
        assert "`" not in testo
        assert "manage_skills" not in testo
        assert len(testo) / 3.5 <= 600, (len(testo), [s["name"] for s in gruppo])
        assert testo.count("guidance, not tools") == 1
        for s in gruppo:
            assert f"### Procedure: {s['description']}" in testo
            assert f"When to use: {s['when_to_use']}" in testo
            assert "1. " + s["procedure"][0] in testo
    assert al._render_selected_skills_lines([]) == []
    # la resa di oggi (Jaccard) resta com'era: nome come titolo e manage_skills
    vecchia = "\n".join(al._render_matched_skills_lines(skills[:1]))
    assert "### articolo-lungo-trova-dato" in vecchia and "`manage_skills`" in vecchia


# ── 4. regola ────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("distribuzione", "soglia", "massimo", "attese"), [
    ({"A": 0.9, "B": 0.05, "N": 0.05}, 0.8, 2, ["A"]),
    ({"N": 0.85, "A": 0.15}, 0.8, 2, []),                        # nessuna in testa
    ({"A": 0.55, "B": 0.30, "N": 0.15}, 0.8, 2, ["A", "B"]),     # due
    ({"A": 0.4, "B": 0.3, "C": 0.2, "N": 0.1}, 0.8, 2, []),      # tre: troppe
    ({"A": 0.5, "N": 0.35, "B": 0.15}, 0.8, 2, []),              # "nessuna" nel prefisso
    ({"A": 0.79, "B": 0.21}, 0.8, 2, ["A", "B"]),
    ({"B": 0.5, "A": 0.5}, 0.8, 2, ["A", "B"]),                  # pari: lettera prima
    ({"A": 0.55, "B": 0.30, "N": 0.15}, 0.8, 1, []),             # massimo 1
    ({"A": 0.72, "B": 0.28}, 0.7, 1, ["A"]),                     # r1 del banco
    ({"A": 0.3, "B": 0.3}, 0.8, 2, []),                          # massa mai raggiunta
    ({}, 0.8, 2, []),
])
def test_regola(distribuzione, soglia, massimo, attese):
    from src import skill_selettore as ss
    assert ss.regola(distribuzione, "N", soglia, massimo) == attese


# ── 5. candidati ─────────────────────────────────────────────────────────

def _cand(nome, **kw):
    base = {"name": nome, "description": f"fare {nome} sul sito", "category": "browser",
            "status": "published", "source": "user", "tools": ["browser_open", "browser_read"],
            "tags": [], "body_extra": ""}
    base.update(kw)
    return base


_BROWSER = {"browser_open", "browser_read", "browser_find", "browser_type", "browser_click",
            "calcola", "manage_memory", "ask_user", "update_plan"}


def test_candidati_solo_skill_di_casa_col_campo_tools():
    from src import skill_selettore as ss
    skills = [
        _cand("buona"),
        _cand("comunita", source="community"),
        _cand("importata", source="imported"),
        _cand("appresa", source="learned"),
        _cand("maestro", source="teacher-escalation"),
        _cand("senza-tools", tools=[]),
        _cand("categoria-importata", category="imported"),
        _cand("riciclata", body_extra="Imported from https://x.example/skill"),
        _cand("bozza", status="draft"),
        _cand("fuori-paniere", tools=["browser_open", "osint_zona"]),
        _cand("altro-dominio", category="osint"),
        _cand("senza-descrizione", description=""),
        _cand("generale", category="generale", tools=["calcola"]),
    ]
    dom = ss.domini({"browser": True, "vista": True})
    nomi = [s["name"] for s in ss.candidati(skills, domini_ammessi=dom, strumenti_ammessi=_BROWSER)]
    assert nomi == ["buona", "generale"]
    # senza paniere noto il filtro sugli strumenti non si applica
    nomi = [s["name"] for s in ss.candidati(skills, domini_ammessi=dom, strumenti_ammessi=None)]
    assert "fuori-paniere" in nomi and "comunita" not in nomi


def test_domini_dei_modi():
    from src import skill_selettore as ss
    base = {"generale", "general", "file"}
    assert ss.domini({}) == base
    assert ss.domini({"vista": True, "browser": True}) == base | {"browser"}
    assert ss.domini({"vista": True}) == base | {"pc"}
    assert ss.domini({"vista": True, "computer": True, "browser": True}) == base | {"browser", "pc"}
    assert ss.domini({"osint": True, "finanza": True}) == base | {"osint", "finanza"}
    assert ss.domini({"voce": True}) == base | {"voce"}


def test_oltre_otto_prefiltro_lessicale(tmp_path):
    from services.memory.skills import SkillsManager
    from src import skill_selettore as ss
    temi = ["meteo", "ricette", "orari", "treni", "musei", "cinema", "calcio", "borsa", "voli", "libri"]
    skills = [_cand(f"s{i:02d}", description=f"trovare {t} in una pagina", tags=[t]) for i, t in enumerate(temi)]
    dom = ss.domini({"browser": True})
    scelte = ss.candidati(skills, domini_ammessi=dom, strumenti_ammessi=_BROWSER,
                          messaggio="cercami gli orari dei treni e dei voli",
                          gestore=SkillsManager(str(tmp_path)))
    nomi = [s["name"] for s in scelte]
    assert len(nomi) == 8
    assert set(nomi[:3]) == {"s02", "s03", "s08"}   # orari, treni, voli in testa
    # senza messaggio: le prime 8 nell'ordine stabile (categoria, nome)
    assert [s["name"] for s in ss.candidati(skills, domini_ammessi=dom, strumenti_ammessi=_BROWSER)] == \
        [f"s{i:02d}" for i in range(8)]


# ── 6. motore e fallimenti ───────────────────────────────────────────────

def _risposta(probs):
    return {"completion_probabilities": [{"top_logprobs": [
        {"token": k, "prob": v} for k, v in probs.items()]}]}


@pytest.fixture
def selettore_acceso(monkeypatch, tmp_path):
    data_dir = _dati(tmp_path)
    _ambiente(monkeypatch, data_dir, _ACCESA)
    monkeypatch.delenv("ODYSSEUS_RIFLESSI_DECISORE_MODELLI", raising=False)
    monkeypatch.delenv("ODYSSEUS_RIFLESSI_DECISORE_SLOT", raising=False)
    monkeypatch.delenv("ODYSSEUS_RIFLESSI_DECISORE_SVUOTA", raising=False)
    return data_dir


def _avvia(messaggio="trovami il numero di abitanti nella tabella della pagina", **kw):
    from src import skill_selettore as ss

    async def _run():
        sel = ss.avvia(messaggio, modi=kw.pop("modi", {"vista": True, "browser": True}),
                       modello=kw.pop("modello", "lfm"),
                       endpoint_url=kw.pop("endpoint_url", "http://127.0.0.1:8012/v1"),
                       strumenti_ammessi=kw.pop("ammessi", _BROWSER), **kw)
        return sel, (await sel.scelte() if sel is not None else None)
    return asyncio.run(_run())


def test_selettore_una_domanda_slot_2_svuotato_e_nomi_mai_nel_prompt(selettore_acceso, monkeypatch):
    from services.memory.skills import SkillsManager
    from src import skill_selettore as ss
    from src.shadowbroker import system_one
    chiamate = []

    def _post(url, corpo, timeout):
        chiamate.append((url, corpo))
        if url.endswith("/completion"):
            return _risposta({"A": 0.93, "B": 0.03, "C": 0.02, "D": 0.02})
        return {}

    monkeypatch.setattr(system_one, "_post", _post)
    sel, scelta = _avvia()
    assert [s["name"] for s in scelta.skills] == ["articolo-lungo-trova-dato"]
    assert scelta.etichette == ["articolo-lungo-trova-dato"] and scelta.candidati == 3
    assert scelta.p == [pytest.approx(0.93)]
    completion = [c for c in chiamate if c[0].endswith("/completion")]
    assert len(completion) == 1, "UNA domanda sola"
    corpo = completion[0][1]
    assert corpo["id_slot"] == 2 and corpo["n_predict"] == 1
    assert chiamate[-1][0] == "http://127.0.0.1:8012/upstream/lfm/slots/2?action=erase"
    prompt = corpo["prompt"]
    assert ss.DOMANDA in prompt and "Modi attivi: Browser, Vista" in prompt
    assert prompt.index("D. " + ss.OPZIONE_NESSUNA) > prompt.index("A. Trovare un numero")
    for nome in _NOMI_SKILL:
        assert nome not in prompt
    # e' lo stesso prompt che il banco del selettore ricostruisce
    cand = ss.candidati(SkillsManager(str(selettore_acceso)).load(),
                        domini_ammessi=ss.domini({"vista": True, "browser": True}), strumenti_ammessi=_BROWSER)
    assert prompt == ss.prompt_selettore({"vista": True, "browser": True},
                                         "trovami il numero di abitanti nella tabella della pagina", cand)


def test_selettore_nessuna_prima(selettore_acceso, monkeypatch):
    from src import skill_selettore as ss
    from src.shadowbroker import system_one
    monkeypatch.setenv("ODYSSEUS_SKILL_SELETTORE_NESSUNA_PRIMA", "1")
    visti = []

    def _post(url, corpo, timeout):
        visti.append(corpo)
        return _risposta({"A": 0.9, "B": 0.1}) if url.endswith("/completion") else {}

    monkeypatch.setattr(system_one, "_post", _post)
    _, scelta = _avvia()
    assert scelta.skills == [] and scelta.motivo == "regola"
    assert "A. " + ss.OPZIONE_NESSUNA in visti[0]["prompt"]
    assert scelta.distribuzione["nessuna"] == pytest.approx(0.9)


@pytest.mark.parametrize(("modello", "endpoint", "motivo"), [
    ("lfm-uncensored", "http://127.0.0.1:8012/v1", "modello non ammesso"),
    ("qwen3", "http://127.0.0.1:8012/v1", "modello non ammesso"),
    ("lfm", "http://10.0.0.5:8012/v1", "endpoint non locale"),
    ("lfm", "https://api.example.com/v1", "endpoint non locale"),
])
def test_fallimenti_esclusi_zero_skill_niente_rete(selettore_acceso, monkeypatch, modello, endpoint, motivo):
    from src.shadowbroker import system_one
    monkeypatch.setattr(system_one, "_post", lambda *a, **k: pytest.fail("rete non attesa"))
    sel, scelta = _avvia(modello=modello, endpoint_url=endpoint)
    assert sel is not None and scelta.skills == [] and scelta.motivo == motivo


def test_fallimento_massa_bassa_zero_skill(selettore_acceso, monkeypatch):
    from src.shadowbroker import system_one
    monkeypatch.setattr(system_one, "_post", lambda url, corpo, timeout: (
        _risposta({"A": 0.2, "x": 0.8}) if url.endswith("/completion") else {}))
    _, scelta = _avvia()
    assert scelta.skills == [] and scelta.motivo == "nessuna decisione"


def test_fallimento_server_giu_zero_skill(selettore_acceso, monkeypatch):
    from src.shadowbroker import system_one

    def _post(url, corpo, timeout):
        raise OSError("connessione rifiutata")

    monkeypatch.setattr(system_one, "_post", _post)
    _, scelta = _avvia()
    assert scelta.skills == [] and scelta.motivo == "nessuna decisione"


def test_fallimento_tetto_superato_zero_skill(selettore_acceso, monkeypatch):
    import time as _t
    from src.shadowbroker import system_one
    monkeypatch.setenv("ODYSSEUS_SKILL_SELETTORE_TETTO", "0.1")

    def _lento(url, corpo, timeout):
        _t.sleep(0.4)
        return _risposta({"A": 0.99}) if url.endswith("/completion") else {}

    monkeypatch.setattr(system_one, "_post", _lento)
    _, scelta = _avvia()
    assert scelta.skills == [] and scelta.motivo == "tetto"


def test_escluso_dalla_rotta_e_nessun_candidato(selettore_acceso, monkeypatch):
    from src.shadowbroker import system_one
    monkeypatch.setattr(system_one, "_post", lambda *a, **k: pytest.fail("rete non attesa"))
    _, scelta = _avvia(escluso="ripresa dopo approvazione")
    assert scelta.skills == [] and scelta.motivo == "ripresa dopo approvazione"
    # modo osint: nessuna skill di quel dominio, quindi nessuna chiamata
    _, scelta = _avvia(modi={"osint": True})
    assert scelta.skills == [] and scelta.motivo == "nessun candidato" and scelta.candidati == 0


def test_skill_spente_dall_utente(selettore_acceso, monkeypatch):
    from src.shadowbroker import system_one
    prefs = types.ModuleType("routes.prefs_routes")
    prefs._load_for_user = lambda user=None: {"skills_enabled": False}
    monkeypatch.setitem(sys.modules, "routes.prefs_routes", prefs)
    monkeypatch.setattr(system_one, "_post", lambda *a, **k: pytest.fail("rete non attesa"))
    _, scelta = _avvia()
    assert scelta.skills == [] and scelta.motivo == "skill spente dall'utente"


def test_slot_mai_chat_servizi_o_decisore(monkeypatch):
    from src import skill_selettore as ss
    monkeypatch.delenv("ODYSSEUS_RIFLESSI_DECISORE_SLOT", raising=False)
    for valore, atteso in (("", 2), ("2", 2), ("4", 4), ("0", 2), ("3", 2), ("1", 2), ("x", 2), ("-1", 2)):
        monkeypatch.setenv("ODYSSEUS_SKILL_SELETTORE_SLOT", valore)
        assert ss.id_slot() == atteso, valore


def test_leve_numeriche_fuori_scala_tornano_ai_predefiniti(monkeypatch):
    from src import skill_selettore as ss
    for k in _LEVE_STANZA3:
        monkeypatch.delenv(k, raising=False)
    assert (ss.soglia(), ss.massimo(), ss.tetto(), ss.nessuna_prima()) == (0.8, 2, 0.8, False)
    monkeypatch.setenv("ODYSSEUS_SKILL_SELETTORE_SOGLIA", "7")
    monkeypatch.setenv("ODYSSEUS_SKILL_SELETTORE_MAX", "abc")
    monkeypatch.setenv("ODYSSEUS_SKILL_SELETTORE_TETTO", "-1")
    assert (ss.soglia(), ss.massimo(), ss.tetto()) == (0.8, 2, 0.8)


def test_decidi_system_one_slot_predefinito_invariato(monkeypatch):
    from src.shadowbroker import system_one
    chiamate = []

    def _post(url, corpo, timeout):
        chiamate.append((url, corpo))
        return _risposta({"A": 0.9, "B": 0.1}) if url.endswith("/completion") else {}

    monkeypatch.setattr(system_one, "_post", _post)
    monkeypatch.delenv("ODYSSEUS_RIFLESSI_DECISORE_SLOT", raising=False)
    monkeypatch.delenv("ODYSSEUS_RIFLESSI_DECISORE_SVUOTA", raising=False)
    system_one.decidi("s", "d", ["a", "b"], endpoint_url="http://127.0.0.1:8012/v1", modello="lfm")
    assert chiamate[0][1]["id_slot"] == 1 and chiamate[1][0].endswith("/slots/1?action=erase")
    chiamate.clear()
    system_one.decidi("s", "d", ["a", "b"], endpoint_url="http://127.0.0.1:8012/v1", modello="lfm", id_slot=2)
    assert chiamate[0][1]["id_slot"] == 2 and chiamate[1][0].endswith("/slots/2?action=erase")


# ── 9. modo banco ────────────────────────────────────────────────────────

def test_banco_campo_e_voci(monkeypatch):
    from src import skill_selettore as ss
    monkeypatch.setenv("ODYSSEUS_BENCH_SKILL_FIELD", "1")
    assert ss.banco_da_richiesta({}, None) is None, "senza campo niente modo banco"
    assert ss.banco_da_richiesta({"bench_skills": "nessuna"}, None).richieste == []
    assert ss.banco_da_richiesta({"bench_skills": ""}, None).richieste == []
    assert ss.banco_da_richiesta(None, {"bench_skills": "browser/cerca-nel-sito"}).richieste == [
        "browser/cerca-nel-sito"]
    assert ss.banco_da_richiesta({"bench_skills": "a, b ,c"}, None).richieste == ["a", "b"]  # massimo 2


def _banco(monkeypatch, tmp_path, voci, conv_id="browser-tabella-primo-turno"):
    from src import skill_selettore as ss
    from src.shadowbroker import system_one
    monkeypatch.setattr(system_one, "_post", lambda *a, **k: pytest.fail("selettore spento nel banco"))
    return _corri(monkeypatch, tmp_path, _conv(conv_id),
                  leve={"ODYSSEUS_BENCH_SKILL_FIELD": "1", "ODYSSEUS_SKILL_SELETTORE": "1"},
                  preface_kw={"indice_skill": False},
                  skill_scelte=ss.Banco(voci))


def test_banco_skill_nominata_stesso_helper_niente_indice_ne_jaccard(monkeypatch, tmp_path):
    payload, eventi = _banco(monkeypatch, tmp_path, ["browser/articolo-lungo-trova-dato"])
    testo = _testo(payload)
    assert "## Available skills" not in testo and "[Skill library" not in testo
    assert "## Relevant skills for this request" not in testo
    blocchi = _blocchi_skill(payload)
    assert len(blocchi) == 1 and blocchi[0]["metadata"]["source"] == "skills (local)"
    assert "### Procedure: Trovare un numero" in blocchi[0]["content"]
    for nome in _NOMI_SKILL:
        assert nome not in testo
    assert "manage_skills" not in _nomi_strumenti(payload)
    ev = [e for e in eventi if e.get("type") == "skills_injected"]
    assert len(ev) == 1
    assert ev[0]["origine"] == "banco" and ev[0]["skills"] == ["browser/articolo-lungo-trova-dato"]


def test_banco_senza_leva_selettore_stesso_modo(monkeypatch, tmp_path):
    """Il modo banco non dipende dalla leva del selettore."""
    from src import skill_selettore as ss
    payload, eventi = _corri(monkeypatch, tmp_path, _conv("browser-tabella-primo-turno"),
                             leve={"ODYSSEUS_BENCH_SKILL_FIELD": "1"}, preface_kw={"indice_skill": False},
                             skill_scelte=ss.Banco(["articolo-lungo-trova-dato"]))
    assert "## Relevant skills for this request" not in _testo(payload)
    assert "manage_skills" not in _nomi_strumenti(payload)
    assert len(_blocchi_skill(payload)) == 1
    assert [e for e in eventi if e.get("type") == "skills_injected"][0]["skills"] == ["articolo-lungo-trova-dato"]


def test_banco_nessuna_stesso_prompt_meno_il_blocco(monkeypatch, tmp_path):
    b, _ = _banco(monkeypatch, tmp_path / "b", ["browser/articolo-lungo-trova-dato"])
    a, eventi = _banco(monkeypatch, tmp_path / "a", [])
    ev = [e for e in eventi if e.get("type") == "skills_injected"]
    assert len(ev) == 1 and ev[0]["skills"] == [] and ev[0]["origine"] == "banco"
    senza_blocco = [m for m in b["messages"] if m not in _blocchi_skill(b)]
    assert json.dumps(a["messages"], sort_keys=True, default=str) == json.dumps(senza_blocco, sort_keys=True, default=str)
    assert json.dumps(a["tools"], sort_keys=True) == json.dumps(b["tools"], sort_keys=True)


def test_banco_skill_assente_o_non_di_casa(monkeypatch, tmp_path):
    payload, eventi = _banco(monkeypatch, tmp_path, ["browser/non-esiste", "git-troubleshooter"])
    assert _blocchi_skill(payload) == []
    ev = [e for e in eventi if e.get("type") == "skills_injected"][0]
    assert ev["skills"] == []
    assert {x["skill"]: x["motivo"] for x in ev["scartate"]} == {
        "browser/non-esiste": "non trovata", "git-troubleshooter": "provenienza non locale"}


def test_indice_in_testa_solo_senza_modo_banco(monkeypatch, tmp_path):
    data_dir = _dati(tmp_path)
    _ambiente(monkeypatch, data_dir, {})
    indice = lambda pref: [m for m in pref  # noqa: E731
                           if str((m.get("metadata") or {}).get("source") or "").startswith("available skills index")]
    assert indice(_preface(data_dir, "ciao"))
    assert not indice(_preface(data_dir, "ciao", indice_skill=False))
    monkeypatch.setenv("ODYSSEUS_SKILL_SELETTORE", "1")
    assert not indice(_preface(data_dir, "ciao"))


# ── rotta /api/chat_stream: cablaggio ────────────────────────────────────

def _rotta(monkeypatch, form_extra, leve):
    from tests.test_foreground_model_routing import _RouteRequest, _chat_stream_endpoint
    import routes.chat_routes as chat_routes
    for k in _LEVE_STANZA3:
        monkeypatch.delenv(k, raising=False)
    for k, v in leve.items():
        monkeypatch.setenv(k, v)
    captured = {}
    endpoint = _chat_stream_endpoint(monkeypatch, "agent", captured, capture_context=True)

    async def _loop(endpoint_url, model, messages, **kwargs):
        from src import skill_selettore as ss
        sc = kwargs.get("skill_scelte")
        captured["skill_scelte"] = sc
        if sc is not None:
            scelta = ss.Scelta(origine="banco") if isinstance(sc, ss.Banco) else await sc.scelte()
            captured["scelta"] = scelta
            yield f"data: {json.dumps(ss.evento(scelta))}\n\n"
        yield f'data: {json.dumps({"delta": "done"})}\n\n'
        yield "data: [DONE]\n\n"

    monkeypatch.setattr(chat_routes, "stream_agent_loop", _loop)
    req = _RouteRequest("agent")
    req._form.update({"compare_mode": "false", **form_extra})

    async def _run():
        response = await endpoint(req)
        return [c async for c in response.body_iterator]
    eventi = []
    for c in asyncio.run(_run()):
        c = c.decode() if isinstance(c, bytes) else c
        if c.startswith("data: {"):
            eventi.append(json.loads(c[6:]))
    return captured, eventi


def test_rotta_leve_spente_niente_selettore_e_campo_ignorato(monkeypatch):
    captured, eventi = _rotta(monkeypatch, {"bench_skills": "browser/articolo-lungo-trova-dato"}, {})
    assert captured["skill_scelte"] is None
    assert captured["build_context"]["indice_skill"] is True
    assert not any(e.get("type") == "skills_injected" for e in eventi)


def test_rotta_modo_banco(monkeypatch):
    from src import skill_selettore as ss
    captured, eventi = _rotta(monkeypatch, {"bench_skills": "browser/articolo-lungo-trova-dato"},
                              {"ODYSSEUS_BENCH_SKILL_FIELD": "1", "ODYSSEUS_SKILL_SELETTORE": "1"})
    assert isinstance(captured["skill_scelte"], ss.Banco)
    assert captured["skill_scelte"].richieste == ["browser/articolo-lungo-trova-dato"]
    assert captured["build_context"]["indice_skill"] is False
    assert [e for e in eventi if e.get("type") == "skills_injected"][0]["origine"] == "banco"


def test_rotta_selettore_acceso_escluso_evento_inoltrato(monkeypatch):
    """Modello della rotta finta ("selected-model", endpoint remoto): il
    selettore resta fermo, ma l'evento del turno arriva al client."""
    from src import skill_selettore as ss
    captured, eventi = _rotta(monkeypatch, {}, {"ODYSSEUS_SKILL_SELETTORE": "1"})
    assert isinstance(captured["skill_scelte"], ss.Selettore)
    assert captured["build_context"]["indice_skill"] is True   # l'indice lo toglie chat_processor
    ev = [e for e in eventi if e.get("type") == "skills_injected"]
    assert len(ev) == 1 and ev[0]["skills"] == [] and ev[0]["motivo"] == "modello non ammesso"


def test_rotta_confronto_escluso(monkeypatch):
    captured, _ = _rotta(monkeypatch, {"compare_mode": "true"}, {"ODYSSEUS_SKILL_SELETTORE": "1"})
    assert captured["scelta"].motivo == "confronto"


# ── fuori scope 1: testo della pagina nel browser ────────────────────────

def test_leva_browser_testo_max(monkeypatch):
    from src.agent_tools import browser_tools as bt
    monkeypatch.delenv("ODYSSEUS_BROWSER_TESTO_MAX", raising=False)
    assert bt._max_page_text_chars() == 9000 == bt._MAX_PAGE_TEXT_CHARS
    for valore, atteso in (("7400", 7400), ("", 9000), ("abc", 9000), ("50", 9000), ("999999", 9000)):
        monkeypatch.setenv("ODYSSEUS_BROWSER_TESTO_MAX", valore)
        assert bt._max_page_text_chars() == atteso, valore


def test_leva_browser_testo_max_taglia_browser_read(monkeypatch):
    from src.agent_tools import browser_tools as bt
    testo = "parola " * 3000   # 21000 caratteri
    visti = {}

    async def _stato(ctx, budget, nome, text_limit=None):
        visti["limite"] = text_limit
        return {"text": testo}

    monkeypatch.setattr(bt, "_page_state", _stato)
    monkeypatch.setattr(bt, "_page_access_error", lambda ctx: None)
    monkeypatch.setattr(bt, "_with_state", lambda result, state, always=False: result)
    monkeypatch.setenv("ODYSSEUS_BROWSER_TESTO_MAX", "7400")
    out = asyncio.run(bt._read("{}", {}))
    assert visti["limite"] == 7400
    assert "[Page text cut after 7400 characters" in out["stdout"]
    monkeypatch.delenv("ODYSSEUS_BROWSER_TESTO_MAX")
    out = asyncio.run(bt._read("{}", {}))
    assert visti["limite"] == 9000 and "[Page text cut after 9000 characters" in out["stdout"]
