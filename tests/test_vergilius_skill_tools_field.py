"""Stanza 3, obiettivo 1: campo `tools:` nel formato delle skill.

Il selettore delle skill (src/skill_selettore.py) propone solo skill che
dichiarano gli strumenti che citano. Prima di questo campo una chiave di
frontmatter sconosciuta si perdeva al primo salvataggio (`to_markdown`).
Una skill SENZA `tools` deve restare byte per byte com'era.
"""

from pathlib import Path

from services.memory.skill_format import Skill
from services.memory.skills import SkillsManager

_CON_TOOLS = """---
name: cerca-nel-sito
description: "Usare la casella di ricerca interna di un sito aperto per trovare una pagina o una voce."
version: 1.0.0
category: browser
tags: [cerca, sito]
tools: [browser_open, browser_find, browser_type]
status: published
confidence: 0.8
source: user
owner: admin
---

## When to Use
The user wants something inside one site.

## Procedure
1. browser_open {"url":"<site home URL>"}
2. Check: the answer names the result read on the page.
"""

_SENZA_TOOLS = """---
name: vecchia-skill
description: una skill di prima
version: 1.0.0
category: general
tags: [a, b]
requires_toolsets: [grep]
status: published
confidence: 0.8
source: learned
owner: admin
created: "2026-09-01T10:00:00Z"
---

## When to Use

Quando serve.

## Procedure

1. fai questo
2. poi quello

## Pitfalls

- attenzione
"""


def test_round_trip_conserva_tools():
    sk = Skill.from_markdown(_CON_TOOLS)
    assert sk.tools == ["browser_open", "browser_find", "browser_type"]
    md = sk.to_markdown()
    assert "tools: [browser_open, browser_find, browser_type]\n" in md
    # nel frontmatter sta dopo i campi di lista di oggi, prima di status
    assert md.index("tools:") < md.index("status:")
    di_nuovo = Skill.from_markdown(md)
    assert di_nuovo.tools == sk.tools
    assert di_nuovo.to_markdown() == md
    assert sk.to_dict()["tools"] == ["browser_open", "browser_find", "browser_type"]


def test_senza_tools_to_markdown_byte_identico():
    sk = Skill.from_markdown(_SENZA_TOOLS)
    assert sk.tools == []
    md = sk.to_markdown()
    assert "tools" not in md.split("---")[1].replace("requires_toolsets", "")
    # Uguale a cio' che produceva il formato di prima: stesso testo che si
    # ottiene togliendo il campo dal dataclass (to_frontmatter senza tools).
    fm = sk.to_frontmatter()
    assert "tools" not in fm
    # Il file e' gia' nella forma canonica di to_markdown: rileggerlo e
    # riscriverlo non cambia un byte (nessuna riga `tools:` aggiunta).
    assert md == _SENZA_TOOLS
    assert sk.to_dict()["tools"] == []


def _scrivi(root: Path, cat: str, nome: str, testo: str) -> None:
    d = root / "skills" / cat / nome
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(testo, encoding="utf-8")


def test_load_all_espone_tools(tmp_path):
    _scrivi(tmp_path, "browser", "cerca-nel-sito", _CON_TOOLS)
    _scrivi(tmp_path, "general", "vecchia-skill", _SENZA_TOOLS)
    per_nome = {s["name"]: s for s in SkillsManager(str(tmp_path)).load_all()}
    assert per_nome["cerca-nel-sito"]["tools"] == ["browser_open", "browser_find", "browser_type"]
    assert per_nome["vecchia-skill"]["tools"] == []


def test_update_skill_scrive_tools(tmp_path):
    _scrivi(tmp_path, "general", "vecchia-skill", _SENZA_TOOLS)
    sm = SkillsManager(str(tmp_path))
    assert sm.update_skill("vecchia-skill", {"tools": ["read_file", "grep"]}, owner="admin") is True
    testo = (tmp_path / "skills" / "general" / "vecchia-skill" / "SKILL.md").read_text(encoding="utf-8")
    assert "tools: [read_file, grep]\n" in testo
    assert {s["name"]: s for s in sm.load_all()}["vecchia-skill"]["tools"] == ["read_file", "grep"]
    # un aggiornamento che non tocca tools lo conserva
    assert sm.update_skill("vecchia-skill", {"description": "nuova"}, owner="admin") is True
    assert {s["name"]: s for s in sm.load_all()}["vecchia-skill"]["tools"] == ["read_file", "grep"]
    # e si puo' svuotare: la riga sparisce
    assert sm.update_skill("vecchia-skill", {"tools": []}, owner="admin") is True
    testo = (tmp_path / "skills" / "general" / "vecchia-skill" / "SKILL.md").read_text(encoding="utf-8")
    assert "\ntools:" not in testo
