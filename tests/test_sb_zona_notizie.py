"""osint_zona rende le voci piu' ricche di search_news / topic_news (ShadowBroker 9ae8369, contratti sezione 22.6):
ora e fonte prima dell'etichetta, origine, luogo, distanza, "riportata N volte", luogo GDELT con articoli e titoli veri,
voci lontane dal punto in fondo e dichiarate, quante voci non sono scritte. Le forme dei dati sono quelle del test di ShadowBroker
(backend/tests/test_zona_notizie.py). Con ShadowBroker vecchio (nessun campo nuovo) la riga e' quella di prima."""
import json

import pytest

from src.agent_tools import shadowbroker_tools as T

TESTO = ("At least four Palestinians were killed and nine others were wounded in an Israeli air strike on Gaza City. "
         "Eyewitnesses said a warplane struck three apartments.")


def _titoli():
    return [{"title": "Rainstorm Kills Four Palestinians In Gaza", "host": "dailytimes.com.pk", "url": "https://dailytimes.com.pk/1"},
            {"title": "Israeli Forces Shoot And Kill Boy In Gaza", "host": "news.antiwar.com", "url": "https://news.antiwar.com/2"},
            {"title": "Winter Storm Floods Tents In Gaza", "host": "example.org", "url": "https://example.org/3"},
            {"title": "Aid Trucks Wait At The Border", "host": "example.net", "url": "https://example.net/4"},
            {"title": "Ceasefire Talks Resume", "host": "example.com", "url": "https://example.com/5"}]


ESFAHAN = {"source_layer": "gdelt", "kind": "place", "title": "Gazan, Esfahan, Iran", "published": "2026-12-10",
           "source": "GDELT", "distance_km": 1605.3, "n_articles": 1, "n_sources": 1, "lat": 31.64, "lng": 51.41}
GAZA = {"source_layer": "gdelt", "kind": "place", "title": "Gaza, Israel (general), Israel", "published": "2026-12-10",
        "source": "GDELT", "distance_km": 9.0, "n_articles": 897, "n_sources": 246, "tone": -11.2, "goldstein": -10.0,
        "event_kind": "threaten", "headlines": _titoli(), "headlines_more": 1, "summary": ""}
RILANCIATA = {"source_layer": "liveuamap", "title": TESTO, "summary": "", "source": "liveuamap", "origin": "t.me/tv360/224890",
              "place": "Israel-Palestine", "published": "2026-12-06T08:00Z", "distance_km": 5.2, "repeats": 2,
              "also_in": ["telegram_osint"], "link": "https://israelpalestine.liveuamap.com/en/2026/6-december-08-x"}
LONTANA = {"source_layer": "news", "title": "Nat'l Assembly votes to impeach chief justice", "source": "Yonhap",
           "published": "2026-12-10T11:28Z", "distance_km": 8040.0, "link": "https://en.yna.co.kr/a"}
SIRENE = {"source_layer": "telegram_osint", "title": "Gaza: sirens heard", "summary": "", "source": "t.me/x",
          "published": "2026-12-10T18:00Z", "distance_km": 3.0}


class ClienteFinto:
    def __init__(self, risposte):
        self.chiamate, self.risposte = [], risposte

    def comando(self, cmd, args=None, timeout=None):
        self.chiamate.append((cmd, args))
        return self.risposte.get(cmd)


@pytest.fixture
def zona(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "zona2")
    monkeypatch.setattr("src.shadowbroker.briefing.zona", lambda **k: {"vicino": {}})
    monkeypatch.setattr(T, "_punto_da", lambda a: (31.5, 34.45))

    def _fai(topic_news):
        c = ClienteFinto({"brief_area": {"center": {"lat": 31.5, "lng": 34.45}, "radius_km": 50.0,
                                         "nearby": {"results": []}, "topic_news": topic_news}})
        monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
        return json.loads(T.ZonaTool().run({"luogo": "Gaza"}, {})["output"])
    return _fai


def test_le_voci_lontane_vanno_in_fondo_e_lo_dicono(zona):
    d = zona({"results": [ESFAHAN, SIRENE, LONTANA, RILANCIATA, GAZA]})
    righe = d["notizie_sul_posto"]
    assert [r["n"] for r in righe] == [1, 2, 3, 4, 5]
    titoli = [r["etichetta"] for r in righe]
    assert titoli[:3] == ["Gaza: sirens heard", TESTO, "Gaza, Israel (general), Israel"]  # vicine: l'ordine di ShadowBroker resta
    assert titoli[3:] == ["Gazan, Esfahan, Iran", "Nat'l Assembly votes to impeach chief justice"]
    esfahan, yonhap = righe[3], righe[4]
    assert "NOT this place" in esfahan["lontano"] and "1605" in esfahan["lontano"] and "50 km zone" in esfahan["lontano"]
    assert "centre of a country" in yonhap["lontano"] and "never as an event at the place" in yonhap["lontano"]
    assert esfahan["km_dal_punto"] == 1605.3
    assert all("lontano" not in r for r in righe[:3])


def test_ora_e_fonte_prima_dell_etichetta(zona):
    righe = zona({"results": [RILANCIATA]})["notizie_sul_posto"]
    r = righe[0]
    chiavi = list(r)
    assert chiavi.index("data") < chiavi.index("fonte") < chiavi.index("origine") < chiavi.index("etichetta")
    assert r["data"] == "2026-12-06T08:00Z" and r["fonte"] == "liveuamap" and r["origine"] == "t.me/tv360/224890"
    assert r["luogo"] == "Israel-Palestine" and r["km_dal_punto"] == 5.2
    assert r["ripetuta"] == "reported 2 times (also in telegram_osint)"
    assert r["etichetta"] == TESTO  # 230 caratteri: il testo di una liveuamap non si taglia a meta'
    assert "riassunto" not in r and "lontano" not in r


def test_luogo_gdelt_con_articoli_titoli_veri_e_quanti_mancano(zona):
    g = zona({"results": [GAZA]})["notizie_sul_posto"][0]
    assert g["articoli"] == "897 articles from 246 sites" and "-11.2" in g["tono"] and "threaten" in g["evento"]
    assert g["titoli"] == ["Rainstorm Kills Four Palestinians In Gaza (dailytimes.com.pk)",
                           "Israeli Forces Shoot And Kill Boy In Gaza (news.antiwar.com)",
                           "Winter Storm Floods Tents In Gaza (example.org)"]
    assert g["titoli_non_mostrati"] == 3  # 2 di quelli che ShadowBroker ha mandato + 1 di headlines_more
    assert "'titoli'" in g["nota"] and "not a headline" in g["nota"]


def test_etichetta_lunga_tagliata_dopo_ora_e_fonte_con_i_puntini(zona):
    lunga = {**LONTANA, "title": "x" * 300, "distance_km": 4.0}
    r = zona({"results": [lunga]})["notizie_sul_posto"][0]
    assert len(r["etichetta"]) == 200 and r["etichetta"].endswith("…")
    assert r["data"] == "2026-12-10T11:28Z" and r["fonte"] == "Yonhap"


def test_riassunto_solo_se_diverso_dal_titolo(zona):
    con = {**SIRENE, "summary": TESTO}
    uguale = {**SIRENE, "title": "Same text", "summary": "Same text", "published": "2026-12-09T10:00Z"}
    r = zona({"results": [con, uguale]})["notizie_sul_posto"]
    assert r[0]["riassunto"] == TESTO and "riassunto" not in r[1]


def test_quante_voci_non_sono_scritte(zona):
    d = zona({"results": [SIRENE, RILANCIATA, GAZA], "matched": 16, "truncated": True,
              "by_layer": {"gdelt": 1, "liveuamap": 2, "telegram_osint": 13}})
    t = d["notizie_non_mostrate"]
    assert t.startswith("13 more matches exist and are NOT listed") and "gdelt 1, liveuamap 2, telegram_osint 13" in t
    assert "never describe them" in t


def test_tagliate_da_questo_lato_si_contano_anche_senza_matched(zona):
    voci = [{**SIRENE, "title": f"Report {i}", "published": f"2026-12-10T{i:02d}:00Z"} for i in range(12)]
    d = zona({"results": voci})
    assert len(d["notizie_sul_posto"]) == 10
    assert d["notizie_non_mostrate"].startswith("2 more matches exist")


def test_tagliata_da_shadowbroker_senza_numero(zona):
    d = zona({"results": [SIRENE], "truncated": True})
    assert "the number is unknown" in d["notizie_non_mostrate"]


def test_tutto_mostrato_niente_riga_in_piu(zona):
    d = zona({"results": [SIRENE, GAZA], "matched": 2, "truncated": False})
    assert "notizie_non_mostrate" not in d


def test_shadowbroker_vecchio_la_riga_e_quella_di_prima(zona):
    vecchia = {"source_layer": "gdelt", "title": "Kharkiv", "kind": "place", "pub_date": "2026-12-08T06:00:00Z", "source": "GDELT"}
    d = zona({"results": [vecchia]})
    assert set(d["notizie_sul_posto"][0]) == {"n", "id", "data", "fonte", "etichetta", "nota"}
    assert d["notizie_sul_posto"][0]["nota"] == "GDELT place name, not a headline"
    assert "notizie_non_mostrate" not in d


def test_senza_raggio_niente_lontano():
    righe = T._righe_notizie([ESFAHAN, SIRENE])
    assert [r["etichetta"] for r in righe] == ["Gazan, Esfahan, Iran", "Gaza: sirens heard"] and all("lontano" not in r for r in righe)


def test_una_scossa_tiene_il_prefisso_della_magnitudo():
    r = T._righe_notizie([{"source_layer": "earthquakes", "title": "12 km E of Tel Aviv", "mag": 4.5, "published": "2026-12-10T09:00Z"}])[0]
    assert r["etichetta"] == "M4.5 12 km E of Tel Aviv" and r["data"] == "2026-12-10T09:00Z"


def test_newest_first_solo_se_le_voci_sono_davvero_in_quell_ordine(zona):
    ordinate = zona({"results": [SIRENE, RILANCIATA]})  # 2026-12-10T18:00Z poi 2026-12-06T08:00Z
    assert "newest first" in ordinate["leggi_cosi"]
    vecchio = zona({"results": [RILANCIATA, SIRENE]})   # ShadowBroker vecchio: l'ordine e' un altro
    assert "newest first" not in vecchio["leggi_cosi"] and "say the time (UTC)" in vecchio["leggi_cosi"]
    senza_date = zona({"results": [{"source_layer": "news", "title": "a"}, {"source_layer": "news", "title": "b"}]})
    assert "newest first" not in senza_date["leggi_cosi"]  # ShadowBroker vecchio: nessuna data, nessun ordine da dichiarare
    una_sola = zona({"results": [SIRENE, {"source_layer": "news", "title": "c"}]})
    assert "newest first" not in una_sola["leggi_cosi"]    # una data sola non prova un ordine
    lontana_in_fondo = zona({"results": [SIRENE, RILANCIATA, LONTANA, ESFAHAN]})  # le lontane non contano per l'ordine
    assert "newest first" in lontana_in_fondo["leggi_cosi"]


def test_il_testo_guida_nomina_i_campi_nuovi(zona):
    d = zona({"results": [SIRENE, RILANCIATA]})
    g = d["leggi_cosi"]
    assert "newest first" in g and "time (UTC)" in g and "'lontano'" in g and "'titoli'" in g and "50 km" in g
    assert "NOT 'quiet area'" in g
