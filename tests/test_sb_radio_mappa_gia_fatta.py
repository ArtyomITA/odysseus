"""10 dic, LEAD #1530 + #1538 (la GIF radio e il caso Catania).

(1) Dopo osint_radio "ricevitori" il CODICE ha gia' acceso il livello, centrato e segnato le antenne. Il modello chiamava lo stesso
    osint_mappa 'centra' (senza bersaglio: errore) ed 'evidenzia' su `kiwisdr:N` (non sono nello store: "None of these resolved").
    Ora l'esito lo dice ("do NOT call osint_mappa") e osint_mappa risponde `gia_fatto` invece di un errore, ma solo per i segni che
    il CODICE ha messo e che il cruscotto tiene ancora: i segni del modello e quelli scaduti hanno gli errori di prima.
(2) La risposta segue la lingua della domanda: le frasi dell'esito lo dicono (domanda inglese, campi italiani = dati).
(3) osint_zona su un luogo ('Cosa succede a Catania?') centra la mappa dal codice, col flag `zona_mappa` (spento di serie).
Client e magazzino finti: nessuna rete, nessun modello."""
import json

import pytest

from src import harness_v7 as v7
from src.agent_tools import shadowbroker_tools as T
from tests.test_sb_radio3 import BOLOGNA, Finto, _dati, _ricevitori

GIF = "Which public KiwiSDR radio receivers are near Milan? Show them on the map."


class Store:
    def dettaglio(self, i):
        return {"_id": i, "lat": 46.5, "lng": 30.7, "title": "Strike near Odesa"} if i == "gdelt:1" else None


@pytest.fixture(autouse=True)
def _pulito(monkeypatch):
    T._SEGNI_CODICE.update(punti=[], t=0.0, ttl=0, codice=False)
    T._SCELTA_CODICE.update(ids=frozenset(), t=0.0)
    T._ULTIMA_LISTA.clear()
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,radio,radio3")
    monkeypatch.setattr("src.shadowbroker.store.get_store", lambda: Store())
    monkeypatch.setattr("src.shadowbroker.geo.nome_del_posto", lambda lat, lng: "Bologna, Emilia-Romagna, Italia")


def _radio(monkeypatch, n=3):
    c = Finto({"radio_receivers_near": _ricevitori(n)})
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
    d = _dati(T.RadioTool().run({"luogo": BOLOGNA}, {}))
    assert d["mappa"]["segnati"] == n
    return c, d


def _mappa(a):
    return T.MappaTool().run(a, {})


# ── (1) l'esito lo dice, osint_mappa non e' piu' un errore ────────────────────────────────────────────────────────────────

def test_l_esito_radio_dice_al_modello_che_la_mappa_e_gia_fatta(monkeypatch):
    _c, d = _radio(monkeypatch)
    nota = d["mappa"]["nota"]
    assert "ALREADY centered the map" in nota and "do NOT call osint_mappa or mostra_sulla_mappa" in nota
    assert "language of the user's question" in d["leggi_cosi"]


def test_evidenzia_su_id_kiwisdr_dopo_radio_non_e_un_errore_e_non_rifa_la_mappa(monkeypatch):
    c, _d = _radio(monkeypatch)
    dopo = len(c.mappa)
    r = _mappa({"azione": "evidenzia", "ids": ["kiwisdr:2"]})
    d = _dati(r)
    assert d["azione"] == "evidenzia" and d["gia_fatto"] is True and d["quanti"] == 1
    assert d["evidenziati"] == [{"id": "kiwisdr:2", "etichetta": "2. Ricevitore 2"}]
    assert "already centered the map" in d["nota"] and "nothing more to do" in d["nota"]
    assert len(c.mappa) == dopo  # nessun secondo highlight: il cruscotto sostituisce i segni a ogni chiamata


def test_evidenzia_col_numero_dell_elenco_o_senza_ids(monkeypatch):
    c, _d = _radio(monkeypatch)
    dopo = len(c.mappa)
    d = _dati(_mappa({"azione": "evidenzia", "ids": "1, 3"}))
    assert d["gia_fatto"] is True and [e["id"] for e in d["evidenziati"]] == ["kiwisdr:1", "kiwisdr:3"]
    d = _dati(_mappa({"azione": "evidenzia"}))  # nessun id: i segni vivi sono quelli del codice
    assert d["gia_fatto"] is True and d["quanti"] == 3
    d = _dati(_mappa({"azione": "evidenzia", "ids": ["kiwisdr:1", "pippo"]}))
    assert d["gia_fatto"] is True and d["quanti"] == 1 and d["non_trovati"] == ["pippo"]
    assert len(c.mappa) == dopo


def test_evidenzia_con_gli_indirizzi_dei_ricevitori_non_e_un_errore(monkeypatch):
    """LEAD #1936, vivo 599cd76c: il 2B passava a `evidenzia` gli URL letti nell'elenco; il segno e' `kiwisdr:N`."""
    c, _d = _radio(monkeypatch)
    dopo = len(c.mappa)
    d = _dati(_mappa({"azione": "evidenzia", "ids": ["http://kiwi1.example:8073", "http://kiwi3.example:8073/"]}))
    assert d["gia_fatto"] is True and [e["id"] for e in d["evidenziati"]] == ["kiwisdr:1", "kiwisdr:3"]
    d = _dati(_mappa({"azione": "evidenzia", "ids": "HTTP://KIWI2.example:8073, http://altro.example:8073"}))
    assert d["gia_fatto"] is True and [e["id"] for e in d["evidenziati"]] == ["kiwisdr:2"]
    assert d["non_trovati"] == ["http://altro.example:8073"]
    d = _dati(_mappa({"azione": "centra", "ids": ["http://kiwi1.example:8073"]}))  # stessa strada di `centra`
    assert d["azione"] == "centra" and d["lat"] == 44.5 and c.mappa[-1][0] == "map_focus"
    assert len(c.mappa) == dopo + 1  # solo il map_focus di centra: nessun secondo highlight


def test_evidenzia_con_indirizzi_che_non_sono_dell_elenco_resta_l_errore_di_prima(monkeypatch):
    _radio(monkeypatch)
    r = _mappa({"azione": "evidenzia", "ids": ["http://sconosciuto.example:8073"]})
    assert r.get("exit_code") == 1 and "None of these resolved" in r["error"]
    T._SEGNI_CODICE.update(punti=[], t=0.0, ttl=0, codice=False)  # segni scaduti: l'indirizzo non basta piu'
    assert _mappa({"azione": "evidenzia", "ids": ["http://kiwi1.example:8073"]}).get("exit_code") != 0


def test_centra_senza_bersaglio_o_su_piu_antenne_dopo_radio_non_e_un_errore(monkeypatch):
    c, _d = _radio(monkeypatch)
    dopo = len(c.mappa)
    d = _dati(_mappa({"azione": "centra"}))  # il caso della GIF: centra senza luogo, falliva due volte
    assert d["azione"] == "centra" and d["gia_fatto"] is True and d["quanti"] == 3
    d = _dati(_mappa({"azione": "centra", "ids": ["kiwisdr:1", "kiwisdr:2"]}))  # `ids` ora si legge anche in centra
    assert d["gia_fatto"] is True and d["quanti"] == 2
    assert len(c.mappa) == dopo


def test_centra_su_una_sola_antenna_la_inquadra_e_non_la_cerca_nel_geocoder(monkeypatch):
    c, _d = _radio(monkeypatch)
    monkeypatch.setattr("src.shadowbroker.geo.trova_posto", lambda t: pytest.fail("il geocoder non serve: e' un segno del codice"))
    d = _dati(_mappa({"azione": "centra", "id": "kiwisdr:2"}))
    assert d["azione"] == "centra" and d["lat"] == 44.5 and d["lng"] == 11.3 and "gia_fatto" not in d
    assert c.mappa[-1][0] == "map_focus" and c.mappa[-1][1]["lat"] == 44.5
    d = _dati(_mappa({"azione": "centra", "luogo": "2"}))  # il numero dell'elenco
    assert d["lat"] == 44.5 and c.mappa[-1][0] == "map_focus"


def test_centra_con_un_luogo_vero_dopo_radio_resta_il_geocoder(monkeypatch):
    from src.shadowbroker.geo import Posto
    c, _d = _radio(monkeypatch)
    visti = []
    monkeypatch.setattr("src.shadowbroker.geo.trova_posto",
                        lambda t: visti.append(t) or Posto(lat=45.46, lng=9.19, nome=t, fonte="dizionario"))
    d = _dati(_mappa({"azione": "centra", "luogo": "Milano"}))
    assert visti == ["Milano"] and d["lat"] == 45.46 and "gia_fatto" not in d


def test_id_dello_store_dopo_radio_resta_evidenzia_come_prima(monkeypatch):
    c, _d = _radio(monkeypatch)
    d = _dati(_mappa({"azione": "evidenzia", "ids": ["gdelt:1"]}))
    assert d["quanti"] == 1 and "gia_fatto" not in d
    assert c.mappa[-1][0] == "highlight" and c.mappa[-1][1]["punti"][0]["id"] == "gdelt:1"
    # ora l'ultimo highlight e' del modello: i segni del codice non ci sono piu' (il cruscotto li ha sostituiti)
    r = _mappa({"azione": "evidenzia", "ids": ["kiwisdr:2"]})
    assert r["exit_code"] == 1 and "None of these resolved" in r["error"]


def test_segni_scaduti_o_del_modello_hanno_gli_errori_di_prima(monkeypatch):
    c, _d = _radio(monkeypatch)
    T._SEGNI_CODICE["t"] -= 400  # ttl 300: il cruscotto li ha tolti
    assert _mappa({"azione": "evidenzia", "ids": ["kiwisdr:2"]})["exit_code"] == 1
    assert _mappa({"azione": "evidenzia"})["exit_code"] == 1
    assert _mappa({"azione": "centra"})["exit_code"] == 1
    # segni messi dal modello (codice=False): niente scorciatoia
    T._segni_messi([{"id": "kiwisdr:2", "lat": 44.5, "lng": 11.3, "etichetta": "2. x"}], 300)
    assert _mappa({"azione": "evidenzia", "ids": ["kiwisdr:2"]})["exit_code"] == 1
    assert _mappa({"azione": "evidenzia"})["exit_code"] == 1


def test_senza_nessun_segno_osint_mappa_e_quello_di_prima(monkeypatch):
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: Finto())
    assert _mappa({"azione": "evidenzia"})["exit_code"] == 1
    assert _mappa({"azione": "centra"})["exit_code"] == 1


def test_togliere_i_segni_azzera_il_codice(monkeypatch):
    c, _d = _radio(monkeypatch)
    assert T._segni_del_codice() and T._togli_segni_codice(c) is True
    assert T._segni_del_codice() == [] and T._SEGNI_CODICE["codice"] is False


def test_la_domanda_della_gif_e_inglese_e_quella_italiana_no():
    # la lingua della domanda la legge l'harness (riga "Reply language") e le frasi dell'esito rimandano a lei
    assert v7.lingua(GIF) == "en"
    assert v7.lingua("Quali ricevitori KiwiSDR pubblici ci sono vicino a Milano? Mostrali sulla mappa.") == "it"


# ── (2) la lingua della risposta ────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("nome", ["_LEGGI_RADIO", "_LEGGI_RICEVITORI", "_LEGGI_RETI", "_LEGGI_MISURA", "_LEGGI_SINTONIA"])
def test_i_suggerimenti_radio_dicono_di_rispondere_nella_lingua_della_domanda(nome):
    testo = getattr(T, nome, None)
    assert testo is not None, nome
    assert "language of the user's question" in testo and "keep proper names as written" in testo


def test_la_ricetta_radio_dice_la_lingua_e_tiene_le_frasi_di_prima():
    r = v7.RICETTA_RADIO3
    assert "language of the user's question" in r and "English question = English answer" in r
    for frase in ("'altri N'", "'non classificata'", "private service network, listening is the user's responsibility",
                  "never refuse", "RECEIVE ONLY"):
        assert frase in r, frase


# ── (3) osint_zona su un luogo centra la mappa dal codice (flag zona_mappa) ───────────────────────────────────────────────

BRIEF = {"center": {"lat": 37.5, "lng": 15.08}, "radius_km": 50.0, "nearby": {"results": [], "truncated": False},
         "topic_news": {"results": []}}
VICINI = {"results": [], "version": 1, "truncated": False, "total_in_radius": 0}
VISTA = {"view": {"center": {"lat": 49.99, "lng": 36.23}, "bounds": [35.9, 49.8, 36.6, 50.2], "zoom": 10},
         "layers_on": [], "age_s": 3}


class ClienteZona:
    def __init__(self, risposte, rotta=()):
        self.chiamate, self.rapidi, self.risposte, self.rotta = [], [], risposte, set(rotta)

    def comando(self, cmd, args=None, timeout=None):
        self.chiamate.append((cmd, args))
        return self.risposte.get(cmd)

    def comando_rapido(self, cmd, args=None, timeout=2.0):
        self.rapidi.append((cmd, args, timeout))
        if cmd in self.rotta:
            raise RuntimeError("no dashboard connected")
        return {"queued": True}


@pytest.fixture
def zona(monkeypatch):
    monkeypatch.setattr("src.shadowbroker.briefing.zona", lambda **k: {"vicino": {}})
    monkeypatch.setattr(T, "_punto_da", lambda a: (37.5, 15.08))

    def _fai(flag, rotta=()):
        monkeypatch.setenv("VERGILIUS_HARNESS_V7", flag)
        c = ClienteZona({"brief_area": BRIEF, "entities_near": VICINI, "get_view_state": VISTA}, rotta)
        monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
        return c
    return _fai


def test_zona_senza_il_flag_non_tocca_la_mappa(zona):
    c = zona("zona2")
    d = _dati(T.ZonaTool().run({"luogo": "Catania"}, {}))
    assert "mappa" not in d and c.rapidi == []


def test_zona_con_il_flag_centra_la_mappa_dal_codice_con_un_solo_tentativo(zona):
    c = zona("zona2,zona_mappa")
    d = _dati(T.ZonaTool().run({"luogo": "Catania"}, {}))
    assert c.rapidi == [("map_focus", {"lat": 37.5, "lng": 15.08, "radius_km": 50.0}, 3.0)]
    assert d["mappa"]["centrata"] is True and "ALREADY centered the user's map on Catania" in d["mappa"]["nota"]
    assert "do NOT call osint_mappa" in d["mappa"]["nota"] and "language of the user's question" in d["leggi_cosi"]
    assert [x[0] for x in c.chiamate] == ["brief_area"]  # il briefing e' lo stesso di prima


def test_zona_vicini_centra_come_il_briefing(zona):
    c = zona("zona2,zona_mappa")
    d = _dati(T.ZonaTool().run({"luogo": "Catania", "vicini": "true", "raggio_km": 20}, {}))
    assert c.rapidi[0][1] == {"lat": 37.5, "lng": 15.08, "radius_km": 20.0} and d["mappa"]["centrata"] is True


def test_zona_raggio_grande_e_limitato_a_quello_della_mappa(zona):
    c = zona("zona2,zona_mappa")
    _dati(T.ZonaTool().run({"luogo": "Catania", "raggio_km": 3000}, {}))
    assert c.rapidi[0][1]["radius_km"] == 2000.0


def test_zona_con_la_mappa_che_non_risponde_il_briefing_vale_e_non_si_dice_centrata(zona):
    c = zona("zona2,zona_mappa", rotta=("map_focus",))
    d = _dati(T.ZonaTool().run({"luogo": "Catania"}, {}))
    assert d["mappa"]["centrata"] is False and "NOT moved" in d["mappa"]["nota"] and "centro" in d
    assert len(c.rapidi) == 1  # un solo tentativo, nessun giro in piu'


def test_zona_qui_non_muove_la_mappa_perche_e_gia_li(zona):
    c = zona("zona2,zona_mappa")
    d = _dati(T.ZonaTool().run({"luogo": "qui"}, {}))
    assert "mappa" not in d and c.rapidi == [] and d["da_vista"] is True
