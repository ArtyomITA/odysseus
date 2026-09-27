"""Selettore delle skill: la procedura giusta a inizio turno, senza nomi.

Stanza 3, obiettivo 2 (27 set 2026), piano in
`D:\\vergilius-lab\\chatroom\\stanza3-biblioteca-skill\\materiale\\SELETTORE\\PLAN.md`.
Oggi le skill arrivano al modello in due modi: l'indice in testa (nomi in
kebab-case che LFM scambiava per strumenti, caso Mar Nero) e il Jaccard sulle
parole del messaggio (spento proprio sulle domande italiane, che sono "a basso
segnale"). Qui la forma di R3-Skill (arXiv 2606.03565: richiamo economico, poi
riordino fine), senza i suoi modelli:

  * stadio 1, CANDIDATI deterministici: solo skill scritte in casa
    (`source: user`, provenienza locale, pubblicate) con il campo `tools:`
    non vuoto, del dominio dei modi accesi, i cui strumenti stanno tutti fra
    quelli ammessi del turno. Oltre 8: prefiltro lessicale (Jaccard su
    description + tags) e si tengono le prime 8. Zero candidati: nessuna
    chiamata;
  * stadio 2, System One su LFM (`src/shadowbroker/system_one.py`): UNA
    domanda a opzioni, le opzioni sono le `description` italiane piu'
    "nessuna", sullo slot 2 (svuotato dopo l'uso);
  * regola sulla distribuzione: prefisso minimo con massa >= soglia (0,8);
    si inietta se ha 1 o 2 skill e non contiene "nessuna".

La skill scelta entra nel punto del Jaccard di oggi (davanti all'ultimo
messaggio utente, marcata `_pre`, persistita col turno) con una resa SENZA
nome (`agent_loop._render_selected_skills_lines`). A leva accesa l'indice esce
dalla testa, il Jaccard non gira e `manage_skills` non entra piu' da solo nel
paniere.

Leve (tutte lette a ogni chiamata; nascono spente):
  * `ODYSSEUS_SKILL_SELETTORE` (0): interruttore;
  * `ODYSSEUS_SKILL_SELETTORE_SOGLIA` (0.8), `_MAX` (2), `_SLOT` (2),
    `_TETTO` (0.8 s dall'avvio), `_NESSUNA_PRIMA` (0: "nessuna" ultima);
  * `ODYSSEUS_BENCH_SKILL_FIELD` (0): con 1 il campo `bench_skills` della
    richiesta (anche solo presente) accende il MODO BANCO: stesso punto e
    stessa resa, le skill sono quelle nominate, indice/Jaccard/selettore
    spenti. `bench_skills=nessuna` = zero skill con lo stesso prompt.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from dataclasses import dataclass, field, replace
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

logger = logging.getLogger(__name__)

LEVA = "ODYSSEUS_SKILL_SELETTORE"
LEVA_BANCO = "ODYSSEUS_BENCH_SKILL_FIELD"
CAMPO_BANCO = "bench_skills"
NESSUNA = "nessuna"

SOGLIA_PREDEFINITA = 0.8
MASSIMO_PREDEFINITO = 2
SLOT_PREDEFINITO = 2
TETTO_PREDEFINITO = 0.8
MAX_CANDIDATI = 8

# Domanda e opzione "nessuna" in italiano, come il banco di System One (la
# calibrazione e' stata misurata su testo italiano). Il banco del selettore
# (scripts/banco-selettore-skill.py) deve importare QUESTE costanti e
# `prompt_selettore`, cosi' misura il prompt di produzione.
DOMANDA = "Quale procedura salvata aiuta di più a rispondere a questo messaggio?"
OPZIONE_NESSUNA = "nessuna: il messaggio non corrisponde a nessuna procedura dell'elenco"

# Intestazione della resa: dice UNA volta che sono indicazioni, non strumenti.
INTESTAZIONE_RESA = (
    "## Procedure for this request "
    "(guidance, not tools: call only the tools in your tool list)"
)

# Domini (campo `category` della skill) per modo acceso; generale e file sempre.
# "general" e' il valore predefinito di skill_format.Skill.category.
DOMINI_SEMPRE = frozenset({"generale", "general", "file"})

_ETICHETTE_MODI = (
    ("browser", "Browser"),
    ("computer", "Computer"),
    ("vista", "Vista"),
    ("osint", "Intelligence"),
    ("finanza", "Financial"),
    ("voce", "Voce"),
)


# ── leve ─────────────────────────────────────────────────────────────────

def leva_attiva() -> bool:
    return os.getenv(LEVA, "0").strip() == "1"


def leva_banco() -> bool:
    return os.getenv(LEVA_BANCO, "0").strip() == "1"


def _numero(nome: str, predefinito: float, minimo: float, massimo: float) -> float:
    try:
        v = float(os.getenv(nome, "") or predefinito)
    except ValueError:
        return predefinito
    if v != v or not minimo <= v <= massimo:  # NaN o fuori scala
        return predefinito
    return v


def soglia() -> float:
    return _numero("ODYSSEUS_SKILL_SELETTORE_SOGLIA", SOGLIA_PREDEFINITA, 0.05, 1.0)


def massimo() -> int:
    return int(_numero("ODYSSEUS_SKILL_SELETTORE_MAX", MASSIMO_PREDEFINITO, 1, 4))


def tetto() -> float:
    return _numero("ODYSSEUS_SKILL_SELETTORE_TETTO", TETTO_PREDEFINITO, 0.05, 5.0)


def nessuna_prima() -> bool:
    return os.getenv("ODYSSEUS_SKILL_SELETTORE_NESSUNA_PRIMA", "0").strip() == "1"


def id_slot() -> int:
    """Slot del selettore. Mai 0 (chat), 3 (servizi) ne' quello del decisore
    del prefetch (slot 1 di System One): le due decisioni partono insieme."""
    try:
        n = int(os.getenv("ODYSSEUS_SKILL_SELETTORE_SLOT", "") or SLOT_PREDEFINITO)
    except ValueError:
        n = SLOT_PREDEFINITO
    try:
        from src.shadowbroker import system_one
        occupato = system_one.slot()
    except Exception:  # noqa: BLE001
        occupato = 1
    return n if n >= 0 and n not in (0, 3, occupato) else SLOT_PREDEFINITO


# ── stadio 1: candidati ──────────────────────────────────────────────────

def domini(modi: Mapping[str, Any]) -> Set[str]:
    """Categorie ammesse per i modi accesi (chiavi: browser, computer, vista,
    osint, finanza, voce)."""
    d = set(DOMINI_SEMPRE)
    if modi.get("browser"):
        d.add("browser")
    if modi.get("computer") or (modi.get("vista") and not modi.get("browser")):
        d.add("pc")
    if modi.get("osint"):
        d.add("osint")
    if modi.get("finanza"):
        d.add("finanza")
    if modi.get("voce"):
        d.add("voce")
    return d


def strumenti(skill: Mapping[str, Any]) -> List[str]:
    """Il campo `tools:` della skill (obiettivo 1), ripulito."""
    grezzo = skill.get("tools") if isinstance(skill, Mapping) else None
    if not isinstance(grezzo, (list, tuple)):
        return []
    return [str(t).strip() for t in grezzo if str(t or "").strip()]


def _locale(skill: Mapping[str, Any]) -> bool:
    try:
        from src.agent_loop import _skill_provenance_is_local
    except Exception:  # noqa: BLE001
        return False
    return bool(_skill_provenance_is_local(dict(skill)))


def del_proprietario(skill: Any) -> bool:
    """Regola di provenienza del selettore (stanza 4, C1 b: anche del banco):
    source "user" (solo rotte umane dopo C1 a), stato published, record locale."""
    if not isinstance(skill, Mapping):
        return False
    if str(skill.get("source") or "").strip().casefold() != "user":
        return False
    if str(skill.get("status") or "").strip().casefold() != "published":
        return False
    return _locale(skill)


def candidata(skill: Any, *, domini_ammessi: Set[str],
              strumenti_ammessi: Optional[Set[str]] = None) -> bool:
    if not isinstance(skill, Mapping):
        return False
    if str(skill.get("source") or "").strip().casefold() != "user":
        return False
    tl = strumenti(skill)
    if not tl:
        return False
    if str(skill.get("status") or "").strip().casefold() != "published":
        return False
    if str(skill.get("category") or "").strip().casefold() not in domini_ammessi:
        return False
    if not str(skill.get("description") or "").strip():
        return False  # la description E' l'opzione della domanda
    if strumenti_ammessi is not None and not all(t in strumenti_ammessi for t in tl):
        return False  # mai strumenti aggiunti per una skill
    return _locale(skill)


def prefiltro(skills: Sequence[Mapping[str, Any]], messaggio: str, n: int,
              gestore: Any = None) -> List[Mapping[str, Any]]:
    """Le prime `n` per Jaccard su description + tags (get_relevant_skills,
    soglia 0). Senza gestore o senza messaggio: le prime n nell'ordine dato."""
    if len(skills) <= n:
        return list(skills)
    testo = str(messaggio or "")
    if gestore is None or not testo.strip():
        return list(skills[:n])
    ridotte = [
        {"name": "", "description": str(s.get("description") or ""),
         "tags": list(s.get("tags") or []), "status": "published",
         "confidence": s.get("confidence"), "uses": 0, "_i": i}
        for i, s in enumerate(skills)
    ]
    try:
        scelte = gestore.get_relevant_skills(testo, skills=ridotte, threshold=0.0, max_items=n)
    except Exception as e:  # noqa: BLE001
        logger.info("[skill-selettore] prefiltro lessicale non riuscito: %s", type(e).__name__)
        return list(skills[:n])
    fuori = [skills[r["_i"]] for r in scelte if isinstance(r, dict) and "_i" in r]
    return fuori[:n] if fuori else list(skills[:n])


def candidati(skills: Iterable[Any], *, domini_ammessi: Set[str],
              strumenti_ammessi: Optional[Set[str]] = None, messaggio: str = "",
              gestore: Any = None, limite: int = MAX_CANDIDATI) -> List[Dict[str, Any]]:
    buone = [dict(s) for s in (skills or [])
             if candidata(s, domini_ammessi=domini_ammessi, strumenti_ammessi=strumenti_ammessi)]
    buone.sort(key=lambda s: (str(s.get("category") or ""), str(s.get("name") or "")))
    return [dict(s) for s in prefiltro(buone, messaggio, limite, gestore)]


# ── stadio 2: la domanda a System One ────────────────────────────────────

def _riga(testo: Any, lunghezza: int = 240) -> str:
    from src.shadowbroker.system_one import _pulisci_messaggio
    return _pulisci_messaggio(testo, lunghezza)


def stato(modi: Mapping[str, Any], messaggio: Any, ultimi_strumenti: Sequence[str] = ()) -> str:
    attivi = [etichetta for chiave, etichetta in _ETICHETTE_MODI if modi.get(chiave)] or ["Generale"]
    righe = [f"Modi attivi: {', '.join(attivi)}",
             f"Messaggio dell'utente: \"{_riga(messaggio, 400)}\""]
    usati = [_riga(s, 60) for s in (ultimi_strumenti or ()) if str(s or "").strip()][:5]
    if usati:
        righe.append("Strumenti usati nell'ultimo turno: " + ", ".join(usati))
    return "\n".join(righe)


def opzioni(candidate: Sequence[Mapping[str, Any]], prima_nessuna: bool = False
            ) -> Tuple[List[str], List[Optional[Mapping[str, Any]]]]:
    """Testi delle opzioni e, allineata, la skill di ogni lettera (None = nessuna)."""
    voci: List[Tuple[str, Optional[Mapping[str, Any]]]] = [
        (_riga(s.get("description")), s) for s in candidate
    ]
    if prima_nessuna:
        voci.insert(0, (OPZIONE_NESSUNA, None))
    else:
        voci.append((OPZIONE_NESSUNA, None))
    return [t for t, _ in voci], [s for _, s in voci]


def prompt_selettore(modi: Mapping[str, Any], messaggio: Any,
                     candidate: Sequence[Mapping[str, Any]], *, prima_nessuna: bool = False,
                     ultimi_strumenti: Sequence[str] = ()) -> str:
    """Il prompt grezzo che va a /completion (per il banco del selettore)."""
    from src.shadowbroker import system_one
    testi, _ = opzioni(candidate, prima_nessuna)
    return system_one.prompt(stato(modi, messaggio, ultimi_strumenti), DOMANDA, testi)


def regola(probabilita: Mapping[str, float], nessuna: Optional[str],
           soglia_: float = SOGLIA_PREDEFINITA, massimo_: int = MASSIMO_PREDEFINITO) -> List[str]:
    """Chiavi scelte dalla distribuzione, [] se niente.

    Ordina per probabilita' (a parita', la chiave minore: la lettera prima),
    prende il prefisso minimo con massa >= soglia; lo tiene se ha da 1 a
    `massimo_` voci e nessuna e' "nessuna"."""
    ordinate = sorted(((str(k), float(v)) for k, v in probabilita.items()),
                      key=lambda kv: (-kv[1], kv[0]))
    prefisso: List[str] = []
    massa = 0.0
    for chiave, p in ordinate:
        prefisso.append(chiave)
        massa += p
        if massa >= soglia_ - 1e-9:
            break
    else:
        return []
    if nessuna is not None and str(nessuna) in prefisso:
        return []
    if not 1 <= len(prefisso) <= massimo_:
        return []
    return prefisso


# ── esito ────────────────────────────────────────────────────────────────

@dataclass
class Scelta:
    """Esito di un turno. `skills` sono i record interi (dict di load);
    `etichette` e' cio' che l'evento SSE mostra (nome, o la voce chiesta dal
    banco); `p` e' allineata a `skills`."""
    skills: List[Dict[str, Any]] = field(default_factory=list)
    etichette: List[str] = field(default_factory=list)
    p: List[float] = field(default_factory=list)
    origine: str = "selettore"
    candidati: int = 0
    ms: int = 0
    motivo: str = ""
    distribuzione: Dict[str, float] = field(default_factory=dict)
    scartate: List[Dict[str, str]] = field(default_factory=list)


def titolo(skill: Mapping[str, Any]) -> str:
    """Titolo della skill nella resa: la description, mai il nome."""
    desc = re.sub(r"\s+", " ", str(skill.get("description") or "")).strip()
    return f"### Procedure: {desc}"


def _testo_messaggi(messaggi: Iterable[Any]) -> str:
    parti = []
    for m in messaggi or []:
        if isinstance(m, Mapping):
            c = m.get("content")
            parti.append(c if isinstance(c, str) else str(c or ""))
    return "\n".join(parti)


def rifinisci(scelta: Scelta, *, paniere: Optional[Set[str]], disattivati: Iterable[str] = (),
              messaggi: Iterable[Any] = ()) -> Scelta:
    """Controlli a paniere noto, subito prima di costruire il prompt:
    strumenti della skill tutti nel paniere (mai aggiunti per lei) e dedup
    (titolo gia' nella storia rigiocata = non si reinietta)."""
    spenti = set(disattivati or ())
    storia = _testo_messaggi(messaggi)
    tenute, etichette, pp = [], [], []
    scartate = list(scelta.scartate)
    for i, s in enumerate(scelta.skills):
        nome = str(s.get("name") or "?")
        mancanti = [t for t in strumenti(s)
                    if t in spenti or (paniere is not None and t not in paniere)]
        if mancanti:
            scartate.append({"skill": nome, "motivo": "strumenti fuori dal paniere: " + ", ".join(mancanti)})
            continue
        if titolo(s) in storia:
            scartate.append({"skill": nome, "motivo": "gia' nella storia del turno"})
            continue
        tenute.append(s)
        etichette.append(scelta.etichette[i] if i < len(scelta.etichette) else nome)
        pp.append(scelta.p[i] if i < len(scelta.p) else 1.0)
    motivo = scelta.motivo
    if scelta.skills and not tenute and not motivo:
        motivo = "scartate"
    return replace(scelta, skills=tenute, etichette=etichette, p=pp, scartate=scartate, motivo=motivo)


def evento(scelta: Scelta) -> Dict[str, Any]:
    """L'evento SSE `skills_injected`: una volta per turno, anche vuoto.
    I nomi vanno SOLO all'interfaccia e al banco, mai nel prompt."""
    return {
        "type": "skills_injected",
        "skills": list(scelta.etichette),
        "ids": [f"{s.get('category') or ''}/{s.get('name') or ''}" for s in scelta.skills],
        "origine": scelta.origine,
        "p": [round(float(x), 3) for x in scelta.p],
        "candidati": int(scelta.candidati),
        "ms": int(scelta.ms),
        "motivo": scelta.motivo,
        "scartate": list(scelta.scartate),
    }


def riga_log(scelta: Scelta) -> str:
    return (f"[skill-selettore] origine={scelta.origine} candidati={scelta.candidati} "
            f"p={scelta.distribuzione or scelta.p} scelte={[s.get('name') for s in scelta.skills]} "
            f"ms={scelta.ms} motivo={scelta.motivo or '-'}"
            + (f" scartate={scelta.scartate}" if scelta.scartate else ""))


# ── esecuzione: selettore ────────────────────────────────────────────────

def _prefs_skill_attive(owner: Any) -> bool:
    try:
        from routes.prefs_routes import _load_for_user
        return bool((_load_for_user(owner) or {}).get("skills_enabled", True))
    except Exception:  # noqa: BLE001
        return True


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)


def decidi(messaggio: str, *, modi: Mapping[str, Any], modello: Any, endpoint_url: Any,
           owner: Any, strumenti_ammessi: Optional[Set[str]], ultimi_strumenti: Sequence[str],
           t0: float, tetto_s: float, skills: Optional[List[Dict[str, Any]]] = None,
           gestore: Any = None) -> Scelta:
    """Tutto il lavoro, bloccante (va in un thread): skill dal disco,
    candidati, una chiamata a System One, regola."""
    from src.shadowbroker import system_one
    if not _prefs_skill_attive(owner):
        return Scelta(motivo="skill spente dall'utente", ms=_ms(t0))
    if skills is None:
        from services.memory.skills import SkillsManager
        from src.constants import DATA_DIR
        gestore = gestore or SkillsManager(DATA_DIR)
        skills = gestore.load(owner=owner)
    cand = candidati(skills, domini_ammessi=domini(modi), strumenti_ammessi=strumenti_ammessi,
                     messaggio=messaggio, gestore=gestore)
    if not cand:
        return Scelta(motivo="nessun candidato", ms=_ms(t0))
    prima = nessuna_prima()
    testi, per_lettera = opzioni(cand, prima)
    residuo = tetto_s - (time.monotonic() - t0)
    if residuo <= 0.05:
        return Scelta(candidati=len(cand), motivo="tetto", ms=_ms(t0))
    voto = system_one.decidi(stato(modi, messaggio, ultimi_strumenti), DOMANDA, testi,
                             endpoint_url=endpoint_url, modello=modello, timeout=residuo,
                             id_slot=id_slot())
    if voto is None:
        return Scelta(candidati=len(cand), motivo="nessuna decisione", ms=_ms(t0))
    lettere = system_one.LETTERE[:len(testi)]
    nessuna = lettere[per_lettera.index(None)]
    distribuzione = {
        (str(per_lettera[i].get("name")) if per_lettera[i] is not None else NESSUNA):
            round(float(voto.probabilita.get(L, 0.0)), 3)
        for i, L in enumerate(lettere)
    }
    scelte = regola(voto.probabilita, nessuna, soglia(), massimo())
    skills_scelte = [dict(per_lettera[lettere.index(L)]) for L in scelte]
    return Scelta(
        skills=skills_scelte,
        etichette=[str(s.get("name") or "") for s in skills_scelte],
        p=[float(voto.probabilita[L]) for L in scelte],
        candidati=len(cand),
        ms=_ms(t0),
        motivo="" if skills_scelte else "regola",
        distribuzione=distribuzione,
    )


class Selettore:
    """Il selettore partito nella rotta; il loop agente chiede `scelte()`
    subito prima di costruire il prompt, col residuo del tetto."""

    origine = "selettore"

    def __init__(self, task: Optional["asyncio.Future"], *, inizio: float, tetto_s: float,
                 motivo: str = ""):
        self._task = task
        self.inizio = inizio
        self.tetto_s = tetto_s
        self.motivo = motivo
        if task is not None:
            task.add_done_callback(_ignora_esito)

    @classmethod
    def fermo(cls, motivo: str) -> "Selettore":
        """Leva accesa ma turno escluso: zero skill, evento comunque."""
        return cls(None, inizio=time.monotonic(), tetto_s=0.0, motivo=motivo)

    async def scelte(self) -> Scelta:
        if self._task is None:
            return Scelta(motivo=self.motivo or "escluso")
        task = self._task
        if not task.done():
            residuo = self.inizio + self.tetto_s - time.monotonic()
            if residuo <= 0:
                return Scelta(motivo="tetto", ms=_ms(self.inizio))
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=residuo)
            except asyncio.TimeoutError:
                return Scelta(motivo="tetto", ms=_ms(self.inizio))
            except Exception as e:  # noqa: BLE001
                return Scelta(motivo=f"errore {type(e).__name__}", ms=_ms(self.inizio))
        if task.cancelled():
            return Scelta(motivo="annullato", ms=_ms(self.inizio))
        if task.exception() is not None:
            return Scelta(motivo=f"errore {type(task.exception()).__name__}", ms=_ms(self.inizio))
        esito = task.result()
        return esito if isinstance(esito, Scelta) else Scelta(motivo="esito non valido")


def _ignora_esito(task: "asyncio.Future") -> None:
    if not task.cancelled():
        task.exception()


def avvia(messaggio: Any, *, modi: Mapping[str, Any], modello: Any, endpoint_url: Any,
          owner: Any = None, strumenti_ammessi: Optional[Iterable[str]] = None,
          ultimi_strumenti: Sequence[str] = (), escluso: Optional[str] = None) -> Optional[Selettore]:
    """None a leva spenta. A leva accesa ritorna SEMPRE un Selettore (anche
    fermo, con il motivo) cosi' il turno emette `skills_injected`. Non
    blocca: il lavoro gira in un thread mentre la rotta prepara il contesto."""
    if not leva_attiva():
        return None
    if escluso:
        return Selettore.fermo(escluso)
    if not isinstance(messaggio, str) or not messaggio.strip():
        return Selettore.fermo("messaggio vuoto")
    from src.shadowbroker import system_one
    if not system_one.modello_ammesso(modello):
        return Selettore.fermo("modello non ammesso")
    if system_one.base_locale(endpoint_url) is None:
        return Selettore.fermo("endpoint non locale")
    try:
        ciclo = asyncio.get_running_loop()
    except RuntimeError:
        return Selettore.fermo("nessun ciclo di eventi")
    ammessi = set(strumenti_ammessi) if strumenti_ammessi is not None else None
    t0 = time.monotonic()
    tetto_s = tetto()
    task = ciclo.create_task(asyncio.to_thread(
        decidi, messaggio, modi=dict(modi), modello=modello, endpoint_url=endpoint_url,
        owner=owner, strumenti_ammessi=ammessi, ultimi_strumenti=list(ultimi_strumenti or ()),
        t0=t0, tetto_s=tetto_s,
    ))
    return Selettore(task, inizio=t0, tetto_s=tetto_s)


# ── esecuzione: modo banco ───────────────────────────────────────────────

class Banco:
    """Modo banco (obiettivo 3, A/B): le skill nominate nel campo
    `bench_skills`, caricate per nome da data/skills, passano dallo STESSO
    punto e dalla STESSA resa del selettore. Vuoto o "nessuna" = zero skill."""

    origine = "banco"

    def __init__(self, richieste: Sequence[str], owner: Any = None):
        self.richieste = [str(r) for r in richieste if str(r).strip()]
        self.owner = owner

    async def scelte(self) -> Scelta:
        return await asyncio.to_thread(self.carica)

    def carica(self, skills: Optional[List[Dict[str, Any]]] = None) -> Scelta:
        t0 = time.monotonic()
        if not self.richieste:
            return Scelta(origine=self.origine, motivo=NESSUNA)
        if skills is None:
            from services.memory.skills import SkillsManager
            from src.constants import DATA_DIR
            skills = SkillsManager(DATA_DIR).load(owner=self.owner)
        scelte: List[Dict[str, Any]] = []
        etichette: List[str] = []
        scartate: List[Dict[str, str]] = []
        for voce in self.richieste:
            categoria, _, nome = voce.strip().rpartition("/")
            trovata = next((
                s for s in skills or []
                if isinstance(s, Mapping) and str(s.get("name") or "") == nome
                and (not categoria or str(s.get("category") or "") == categoria)
            ), None)
            if trovata is None:
                scartate.append({"skill": voce, "motivo": "non trovata"})
                continue
            if not _locale(trovata):
                # La resa va con arm_tool_gate=False: solo skill scritte in casa.
                scartate.append({"skill": voce, "motivo": "provenienza non locale"})
                continue
            if not del_proprietario(trovata):
                # Stanza 4, C1 b): stessa regola del selettore. Una skill
                # "learned" (scritta dal modello) o in bozza non va al banco.
                scartate.append({"skill": voce, "motivo": "non del proprietario o non pubblicata"})
                continue
            if any(s.get("name") == trovata.get("name") and s.get("category") == trovata.get("category")
                   for s in scelte):
                continue
            scelte.append(dict(trovata))
            etichette.append(voce.strip())
        return Scelta(skills=scelte, etichette=etichette, p=[1.0] * len(scelte),
                      origine=self.origine, candidati=len(self.richieste), ms=_ms(t0),
                      motivo="" if scelte else "nessuna trovata", scartate=scartate)


def banco_da_richiesta(form_data: Any = None, body: Any = None, owner: Any = None) -> Optional[Banco]:
    """Modo banco se la leva e' accesa e il campo c'e' (anche vuoto). A leva
    spenta il campo e' ignorato: None."""
    if not leva_banco():
        return None
    grezzo = None
    try:
        if form_data is not None and CAMPO_BANCO in form_data:
            grezzo = form_data.get(CAMPO_BANCO)
    except Exception:  # noqa: BLE001
        grezzo = None
    if grezzo is None and isinstance(body, Mapping) and CAMPO_BANCO in body:
        grezzo = body.get(CAMPO_BANCO)
    if grezzo is None:
        return None
    if isinstance(grezzo, (list, tuple)):
        voci = [str(v).strip() for v in grezzo]
    else:
        voci = re.split(r"[,;\s]+", str(grezzo))
    voci = [v for v in (x.strip() for x in voci) if v and v.casefold() != NESSUNA]
    return Banco(voci[:massimo()], owner=owner)
