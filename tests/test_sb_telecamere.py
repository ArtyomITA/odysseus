"""osint_telecamere (7 dic notte, T8): elenco delle telecamere pubbliche vicine a un luogo e, con `domanda`, UN fotogramma
guardato dagli occhi. Il backend e gli occhi sono finti: qui si prova la logica del tool."""
import io
import json

import pytest

from src.agent_tools import shadowbroker_tools as T


def _cam(i, snap="image", fonte="Georgia DOT"):
    return {"id": f"GDOT-{i}", "name": f"ATL-{i}: Capitol Ave", "source": fonte, "lat": 33.7, "lng": -84.3,
            "distance_km": 0.1 * i, "media_type": "image" if snap == "image" else "video", "snapshot": snap}


class Cliente:
    base = "http://127.0.0.1:8000"

    def __init__(self, cameras, matched=None, errore=None):
        self.cameras, self.matched, self.errore, self.chiamate = cameras, matched, errore, []

    def comando(self, cmd, args=None, timeout=None):
        self.chiamate.append((cmd, args, timeout))
        if self.errore:
            raise RuntimeError(self.errore)
        return {"cameras": self.cameras, "count": len(self.cameras),
                "matched": len(self.cameras) if self.matched is None else self.matched}


class Occhi:
    def __init__(self, attiva=True):
        self.attiva, self.visti = attiva, []

    def avvia(self, attendi=True):
        return {}

    def domanda(self, im, domanda, max_tokens=120):
        self.visti.append((im.size, domanda))
        return {"risposta": "Light traffic, dry road.", "secondi": 1.0}


def _png():
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (450, 253), (10, 20, 30)).save(b, "PNG")
    return b.getvalue()


@pytest.fixture
def mondo(monkeypatch):
    def fai(cameras, occhi=None, **kw):
        c = Cliente(cameras, **kw)
        o = occhi or Occhi()
        scaricati = []
        monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
        monkeypatch.setattr("src.vista.client.get_vista", lambda: o)
        monkeypatch.setattr(T, "_scarica_fotogramma", lambda base, ident: scaricati.append(ident) or _png())
        return c, o, scaricati
    return fai


def _esegui(a):
    r = T.CamereTool().run(a, {})
    return r, (json.loads(r["output"]) if "output" in r else None)


def test_elenco_senza_domanda_non_guarda(mondo):
    c, o, scaricati = mondo([_cam(1), _cam(2)], matched=141)
    r, d = _esegui({"luogo": "33.749,-84.388"})
    assert r["exit_code"] == 0 and d["trovate"] == 141 and len(d["telecamere"]) == 2
    assert d["telecamere"][0] == {"id": "GDOT-1", "nome": "ATL-1: Capitol Ave", "fonte": "Georgia DOT",
                                  "distanza_km": 0.1, "fotogramma": "image"}
    assert "guardata" not in d and not scaricati and not o.visti


def test_raggio_e_numero_hanno_un_tetto(mondo):
    c, _, _ = mondo([_cam(1)])
    _esegui({"luogo": "33.7,-84.3", "raggio_km": 200, "quante": 99, "filtro": "I-85"})
    cmd, args, timeout = c.chiamate[0]
    assert cmd == "find_cameras" and args["radius_km"] == 50 and args["limit"] == 10 and args["query"] == "I-85"
    assert timeout >= 30


def test_con_domanda_guarda_il_primo_fotogramma_vero(mondo):
    c, o, scaricati = mondo([_cam(1, snap="clip", fonte="TfL"), _cam(2)])
    _, d = _esegui({"luogo": "33.7,-84.3", "domanda": "How is the traffic?"})
    assert scaricati == ["GDOT-2"]  # la prima e' un video: niente fotogramma
    assert d["guardata"]["risposta"] == "Light traffic, dry road." and "licence plates" in d["guardata"]["avviso"]
    assert o.visti == [((450, 253), "How is the traffic?")]


def test_id_voluto(mondo):
    _, _, scaricati = mondo([_cam(1), _cam(2), _cam(3)])
    _, d = _esegui({"luogo": "33.7,-84.3", "id": "GDOT-3"})
    assert scaricati == ["GDOT-3"] and d["guardata"]["id"] == "GDOT-3"


def test_solo_dirette_lo_dice(mondo):
    _, _, scaricati = mondo([{**_cam(1, snap="clip", fonte="TfL"), "media_type": "hls"}])
    _, d = _esegui({"luogo": "51.5,-0.1", "domanda": "Is it raining?"})
    assert not scaricati and "only live streams" in d["guardata"]["errore"]


def test_clip_in_un_file_guarda_un_fotogramma(mondo, monkeypatch):
    """ASPI (T33): solo clip mp4 vicine. Clip dal proxy, fotogramma con ffmpeg, POI gli occhi."""
    passi = []
    monkeypatch.setattr(T, "_scarica_clip", lambda base, ident: passi.append(("clip", ident)) or b"MP4")
    monkeypatch.setattr(T, "_fotogramma_da_clip", lambda dati: passi.append(("ffmpeg", dati)) or _png())
    occhi = Occhi()
    occhi.avvia = lambda attendi=True: passi.append(("gpu",)) or {}
    _, _, scaricati = mondo([{**_cam(1, snap="clip", fonte="TfL"), "media_type": "hls"},
                             _cam(2, snap="clip", fonte="ASPI")], occhi=occhi)
    _, d = _esegui({"luogo": "44.4,11.3", "domanda": "C'e' coda?"})
    assert passi == [("clip", "GDOT-2"), ("ffmpeg", b"MP4"), ("gpu",)] and not scaricati
    assert d["guardata"]["id"] == "GDOT-2" and d["guardata"]["risposta"] == "Light traffic, dry road."


def test_clip_rotta_e_un_errore_leggibile(mondo, monkeypatch):
    monkeypatch.setattr(T, "_scarica_clip", lambda base, ident: b"non e' un video")
    _, o, _ = mondo([_cam(1, snap="clip", fonte="ASPI")])
    _, d = _esegui({"luogo": "44.4,11.3", "domanda": "traffic?"})
    assert "could not look at the frame" in d["guardata"]["errore"] and not o.visti


def test_ffmpeg_vero_prende_il_fotogramma_a_meta(tmp_path):
    import os
    import subprocess
    ff = os.path.join(T._FFMPEG_DIR, "ffmpeg")
    try:
        subprocess.run([ff, "-version"], capture_output=True, timeout=5, check=True)
    except Exception:
        pytest.skip("ffmpeg non installato")
    clip = tmp_path / "c.mp4"  # 2 s: rosso nel primo secondo, blu nel secondo
    subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=320x180:d=0.9", "-f", "lavfi", "-i",
                    "color=c=blue:s=320x180:d=1.1", "-filter_complex", "[0][1]concat=n=2:v=1", "-pix_fmt", "yuv420p",
                    str(clip)], check=True, timeout=30)
    from PIL import Image
    im = Image.open(io.BytesIO(T._fotogramma_da_clip(clip.read_bytes()))).convert("RGB")
    r, g, b = im.getpixel((160, 90))
    assert im.size == (320, 180) and b > 200 and r < 60  # meta' clip = blu
    with pytest.raises(ValueError, match="could not take a frame"):
        T._fotogramma_da_clip(b"garbage" * 100)


def test_clip_troppo_grande_rifiutata(monkeypatch):
    class Risposta(io.BytesIO):
        def __exit__(self, *a):
            return False
    monkeypatch.setattr("urllib.request.urlopen", lambda url, timeout=None: Risposta(b"0" * (T._MAX_CLIP + 10)))
    with pytest.raises(ValueError, match="over 8 MB"):
        T._scarica_clip("http://127.0.0.1:8000", "ASPI-1")


def test_nessuna_telecamera_non_inventa(mondo):
    mondo([])
    r, d = _esegui({"luogo": "41.9,12.5", "domanda": "traffic?"})
    assert d["telecamere"] == [] and "do not invent" in d["nota"] and "guardata" not in d


def test_le_telecamere_ALPR_non_arrivano_al_modello(mondo):
    mondo([{**_cam(1), "id": "ALPR-1"}, _cam(2)])
    _, d = _esegui({"luogo": "33.7,-84.3"})
    assert [x["id"] for x in d["telecamere"]] == ["GDOT-2"]


def test_occhi_spenti_restano_i_dati(mondo):
    _, _, scaricati = mondo([_cam(1)], occhi=Occhi(attiva=False))
    _, d = _esegui({"luogo": "33.7,-84.3", "domanda": "traffic?"})
    assert d["telecamere"] and "eyes are off" in d["guardata"]["errore"] and not scaricati


def test_immagine_non_vista_lo_dice_il_risultato(mondo, monkeypatch):
    """U28: l'elenco, le sole dirette, gli occhi spenti, la clip rotta non sono un fotogramma guardato: nota esplicita."""
    mondo([_cam(1), _cam(2)])
    _, d = _esegui({"luogo": "33.7,-84.3"})
    assert "Image not seen" in d["nota"] and "Do not describe traffic" in d["nota"] and "guardata" not in d
    assert "offer to look" in d["nota"] and "names, sources, distances" in d["nota"]  # D3: dice cosa l'elenco contiene
    mondo([{**_cam(1, snap="clip", fonte="TfL"), "media_type": "hls"}])
    _, d = _esegui({"luogo": "51.5,-0.1", "domanda": "Is it raining?"})
    # REVISORE #1036 a): guardare e' stato tentato e non si poteva: richiamare non serve, il modello lo dice
    assert "Image not seen" in d["nota"] and "will not help" in d["nota"] and "offer to look" not in d["nota"]
    mondo([_cam(1)], occhi=Occhi(attiva=False))
    _, d = _esegui({"luogo": "33.7,-84.3", "domanda": "traffic?"})
    assert "Image not seen" in d["nota"] and "will not help" in d["nota"]
    monkeypatch.setattr(T, "_scarica_clip", lambda base, ident: b"non e' un video")
    mondo([_cam(1, snap="clip", fonte="ASPI")])
    _, d = _esegui({"luogo": "44.4,11.3", "domanda": "traffic?"})
    assert "Image not seen" in d["nota"] and "will not help" in d["nota"]


def test_fotogramma_guardato_niente_nota_di_non_visto(mondo):
    mondo([_cam(1)])
    _, d = _esegui({"luogo": "33.7,-84.3", "domanda": "How is the traffic?"})
    assert d["guardata"]["risposta"] and "nota" not in d


def test_backend_in_errore_e_un_errore_leggibile(mondo):
    mondo([], errore="command timed out after 30s")
    r, d = _esegui({"luogo": "33.7,-84.3"})
    assert r["exit_code"] == 1 and "timed out" in r["error"] and d is None


def test_senza_luogo_chiede_il_luogo(mondo):
    mondo([_cam(1)])
    r, _ = _esegui({})
    assert r["exit_code"] == 1 and "luogo" in r["error"]


def test_fotogramma_che_non_e_un_immagine_viene_rifiutato(monkeypatch):
    class Risposta:
        def __init__(self, dati):
            self.dati = dati

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n=-1):
            return self.dati[:n] if n >= 0 else self.dati
    monkeypatch.setattr("urllib.request.urlopen", lambda url, timeout=None: Risposta(b"<html>login</html>"))
    with pytest.raises(ValueError, match="did not return an image"):
        T._scarica_fotogramma("http://127.0.0.1:8000", "GDOT-1")
    monkeypatch.setattr("urllib.request.urlopen", lambda url, timeout=None: Risposta(b"\x89PNG" + b"0" * (3 * 1024 * 1024)))
    with pytest.raises(ValueError, match="over 2 MB"):
        T._scarica_fotogramma("http://127.0.0.1:8000", "GDOT-1")
