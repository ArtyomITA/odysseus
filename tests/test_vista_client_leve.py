"""Leve del client Holo nate spente (fuori scope stanza 2, 27 set 2026)."""
import base64
import io
import json

from PIL import Image

from src.vista import client as vc


def _immagine():
    return Image.new("RGBA", (40, 30), (10, 200, 30, 255))


def test_b64_png_by_default(monkeypatch):
    monkeypatch.delenv("ODYSSEUS_VISTA_JPEG_QUALITY", raising=False)
    url = vc.VistaClient._b64(_immagine())
    assert url.startswith("data:image/png;base64,")
    assert base64.b64decode(url.split(",", 1)[1])[:8] == b"\x89PNG\r\n\x1a\n"


def test_b64_jpeg_when_lever_set(monkeypatch):
    monkeypatch.setenv("ODYSSEUS_VISTA_JPEG_QUALITY", "90")
    url = vc.VistaClient._b64(_immagine())
    assert url.startswith("data:image/jpeg;base64,")
    dati = base64.b64decode(url.split(",", 1)[1])
    assert dati[:3] == b"\xff\xd8\xff"
    assert Image.open(io.BytesIO(dati)).size == (40, 30)


def test_b64_ignores_invalid_quality(monkeypatch):
    for valore in ("0", "101", "alta", "-5"):
        monkeypatch.setenv("ODYSSEUS_VISTA_JPEG_QUALITY", valore)
        assert vc.VistaClient._b64(_immagine()).startswith("data:image/png;base64,")


def test_id_slot_only_when_lever_set(monkeypatch):
    corpi = []

    class _Risposta:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({"choices": [{"message": {"content": "ok"}}], "timings": {}}).encode()

    def _urlopen(req, timeout=None):
        corpi.append(json.loads(req.data.decode()))
        return _Risposta()

    monkeypatch.setattr(vc.urllib.request, "urlopen", _urlopen)
    cliente = vc.VistaClient()
    monkeypatch.delenv("ODYSSEUS_VISTA_ID_SLOT", raising=False)
    cliente._chiama([_immagine()], "Describe.", 5, 0.0)
    monkeypatch.setenv("ODYSSEUS_VISTA_ID_SLOT", "0")
    cliente._chiama([_immagine()], "Describe.", 5, 0.0)
    assert "id_slot" not in corpi[0]
    assert corpi[1]["id_slot"] == 0
