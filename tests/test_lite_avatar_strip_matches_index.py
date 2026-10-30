"""Il profilo Lite toglie i tag Live2D da index.html con un replace esatto (app.py, serve_index).
Se un tag in index.html cambia (es. defer) il replace non combacia piu' e le lib restano caricate in silenzio."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_every_stripped_avatar_tag_exists_in_index():
    app = (ROOT / "app.py").read_text(encoding="utf-8")
    index = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    tags = re.findall(r"'(<script [^']*src=\"/static/[^']*\"></script>)'", app)
    assert len(tags) == 7, tags
    assert [t for t in tags if t not in index] == []
