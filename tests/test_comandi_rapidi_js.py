"""Esegue sotto pytest le prove dei comandi rapidi (static/js/comandiRapidi.js).

Le prove vere stanno in tests/comandi_rapidi.test.mjs (node:test, pagina finta,
niente DOM): grammatica chiusa, zero falsi positivi, contesto e i due ingressi
(turno vocale annullabile e casella scritta). Questo file serve solo a farle
girare nel lavoro pytest normale.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parent.parent
_HAS_NODE = shutil.which("node") is not None


@pytest.mark.skipif(not _HAS_NODE, reason="node binary not on PATH")
def test_comandi_rapidi_behavior():
    result = subprocess.run(
        ["node", "--test", "tests/comandi_rapidi.test.mjs"],
        cwd=_REPO,
        capture_output=True,
        timeout=30,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        raise AssertionError(
            f"node --test failed:\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
        )
