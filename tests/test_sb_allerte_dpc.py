"""D2 (SB #1715, contratti sezione 21): le zone del bollettino della Protezione Civile (DPC) nel livello
`weather_alerts` e il giorno verde. Il bollettino elenca solo le zone GIALLE O PEGGIO: in un giorno verde non
ci sono voci e `osint_allerte` deve rispondere "nessuna allerta gialla o peggiore nel bollettino del <data>",
non "non lo so". Fixture con la forma delle voci di ShadowBroker (`parse_dpc`)."""
from datetime import datetime, timezone

import pytest

from src.shadowbroker import briefing as B

GENOVA = "44.41, 8.93"
MILANO = "45.46, 9.19"
LIONE = "45.76, 4.84"
HOUSTON = "29.76, -95.37"
SOLO_OGGI = "(valida solo oggi, fino alle 24:00 / valid today only, until midnight tonight) "
EVENTO = "Allerta arancione: idrogeologico, idraulico"  # 43 caratteri: la forma compatta di SB lo taglia a 40


@pytest.fixture(autouse=True)
def _senza_rete(monkeypatch):
    """Il timbro di freschezza di SB e' un giro HTTP: nei test lo si da' a mano."""
    monkeypatch.setattr(B, "_freschezza_sorgenti", lambda: {"weather_alerts": "2026-12-10T08:30:00.123456"})
    monkeypatch.setattr(B, "_ora", lambda: datetime(2026, 12, 10, 8, 30, tzinfo=timezone.utc))


class _Store:
    def __init__(self, layer):
        self.layer = layer

    def carica_molti(self, nomi, forza=False):
        return {n: list(self.layer.get(n, [])) for n in nomi}

    def carica(self, layer, forza=False, limite=None):
        return list(self.layer.get(layer, []))

    def riepilogo(self):
        return {}


def _con(monkeypatch, *voci):
    monkeypatch.setattr(B, "get_store", lambda: _Store({"weather_alerts": list(voci)}))


def _dpc(zona="Liguria-A", sud=44.0, ovest=8.5, nord=44.6, est=9.4, **altro):
    e = {"_id": f"weather_alerts:dpc-20261210-{zona}", "id": f"dpc-20261210-{zona}", "event": EVENTO,
         "severity": "Severe", "headline": f"{EVENTO} (zona {zona})",
         "description": f"Protezione Civile, 10/12/2026, zona {zona}. idrogeologico arancione; idraulico arancione. "
                        "Comuni: Genova, Savona",
         "sender": "Dipartimento della Protezione Civile", "onset": "2026-12-10T00:00:00+01:00",
         "expires": "2026-12-11T00:00:00+01:00", "area": zona, "country": "IT", "source": "Protezione Civile",
         "lat": (sud + nord) / 2, "lng": (ovest + est) / 2,
         "bounds": {"south": sud, "west": ovest, "north": nord, "east": est}}
    e.update(altro)
    return e


def _meteoalarm(**altro):
    e = {"_id": "weather_alerts:ma-liguria", "event": "Orange Rain warning", "severity": "Severe",
         "headline": "Rain warning Liguria", "source": "meteoalarm", "lat": 44.3, "lng": 8.6,
         "bounds": {"south": 43.7, "west": 7.5, "north": 44.7, "east": 10.1}}
    e.update(altro)
    return e


def test_zona_che_contiene_il_posto_e_un_allerta_per_il_posto(monkeypatch):
    _con(monkeypatch, _dpc())
    r = B.allerte(luogo=GENOVA, raggio_km=30)
    v = r["allerte"][0]
    assert v["origine"] == "Protezione Civile" and v["km"] == 0
    assert v["cosa"] == EVENTO and len(v["cosa"]) == 43  # intero: il taglio a 40 e' della forma compatta di SB
    assert v["zona"] == "Liguria-A" and v["dal"].startswith("2026-12-10")
    assert v["descrizione"].startswith("Protezione Civile, 10/12/2026, zona Liguria-A") and "Comuni: Genova" in v["descrizione"]
    pc = r["protezione_civile"]
    assert pc["zone_sul_posto"] == 1 and pc["zone_altrove"] == 0
    assert "risposta" not in pc and "non_provato" not in pc  # c'e' un'allerta: niente frase da giorno verde
    assert "OFFICIAL" in pc["ufficiale"]


def test_giorno_verde_risponde_con_la_data_non_con_non_lo_so(monkeypatch):
    _con(monkeypatch)  # nessuna voce nel livello
    r = B.allerte(luogo=MILANO, raggio_km=50)
    assert r["allerte"] == [] and r["trovate"] == 0
    pc = r["protezione_civile"]
    assert pc["risposta"] == ("nessuna allerta gialla o peggiore nel bollettino del 10/12/2026 "
                              "(copre il giorno di uscita e il successivo)")
    assert pc["zone_sul_posto"] == 0 and pc["zone_altrove"] == 0
    assert "non lo so" in pc["come"] and "yellow or worse" in pc["come"]
    assert "AND the next one" in pc["come"]  # REVISORE #1737/#1745: copre il giorno di uscita e il successivo
    assert "oggi e domani" not in pc["risposta"]  # falso fra la mezzanotte e il bollettino nuovo
    # nessuna voce DPC in tutto il livello: puo' essere verde o bollettino non letto, e lo dice
    assert "non_provato" in pc and "not proof" in pc["non_provato"]


def test_voce_dpc_altrove_nel_livello_toglie_il_non_provato(monkeypatch):
    _con(monkeypatch, _dpc("Sicilia-B", sud=36.8, ovest=13.0, nord=38.0, est=15.0))
    r = B.allerte(luogo=MILANO, raggio_km=50)  # la zona siciliana e' fuori dal raggio
    pc = r["protezione_civile"]
    assert r["trovate"] == 0 and pc["risposta"].endswith("10/12/2026 " + B._COPRE.strip()) and "non_provato" not in pc


def test_zona_lontana_resta_nell_elenco_ma_non_e_un_allerta_per_il_posto(monkeypatch):
    # raggio predefinito 1000 km: la zona calabrese arriva nell'elenco con km > 0 (D3: niente tolto al modello)
    _con(monkeypatch, _dpc("Calabria-C", sud=37.9, ovest=15.6, nord=39.5, est=16.9))
    r = B.allerte(luogo=GENOVA)
    assert r["trovate"] == 1 and r["allerte"][0]["km"] > 0
    pc = r["protezione_civile"]
    assert pc["zone_sul_posto"] == 0 and pc["zone_altrove"] == 1
    assert pc["risposta"] == ("nessuna allerta gialla o peggiore nel bollettino del 10/12/2026 "
                              "(copre il giorno di uscita e il successivo)")
    assert "km 0 = the place is inside the zone" in pc["km"]


def test_a_parita_di_gravita_passa_avanti_la_voce_ufficiale(monkeypatch):
    _con(monkeypatch, _meteoalarm(), _dpc())  # MeteoAlarm arriva prima nel livello
    r = B.allerte(luogo=GENOVA, raggio_km=30)
    assert [v["origine"] for v in r["allerte"]] == ["Protezione Civile", "meteoalarm"]
    assert "descrizione" not in r["allerte"][1]  # solo le voci DPC portano la descrizione (300 caratteri)


def test_la_data_e_quella_d_italia(monkeypatch):
    monkeypatch.setattr(B, "_freschezza_sorgenti", lambda: {"weather_alerts": "2026-12-10T23:30:00"})  # UTC
    _con(monkeypatch)
    assert B.allerte(luogo=MILANO)["protezione_civile"]["risposta"].endswith("11/12/2026 " + B._COPRE.strip())


@pytest.mark.parametrize("fr", [None, {}, {"weather_alerts": "boh"}, {"weather_alerts": ""}, "x"])
def test_senza_timbro_dice_letto_adesso(monkeypatch, fr):
    monkeypatch.setattr(B, "_freschezza_sorgenti", lambda: fr)
    _con(monkeypatch)
    assert B.allerte(luogo=MILANO)["protezione_civile"]["risposta"] == \
        "nessuna allerta gialla o peggiore nel bollettino letto adesso" + B._COPRE


def test_fuori_dall_italia_nessuna_nota_se_non_ci_sono_voci_dpc(monkeypatch):
    _con(monkeypatch)
    assert "protezione_civile" not in B.allerte(luogo=HOUSTON)
    assert "protezione_civile" not in B.allerte()  # il mondo senza voci DPC


def test_luogo_fuori_dall_italia_con_zone_dpc_vicine_non_ha_la_frase_del_verde(monkeypatch):
    _con(monkeypatch, _dpc("Piemonte-A", sud=44.0, ovest=6.6, nord=45.0, est=7.7))
    r = B.allerte(luogo=LIONE, raggio_km=1000)
    pc = r["protezione_civile"]
    assert pc["zone_sul_posto"] == 0 and pc["zone_altrove"] == 1 and "risposta" not in pc


def test_il_mondo_con_voci_dpc_porta_solo_la_nota_della_fonte(monkeypatch):
    _con(monkeypatch, _dpc())
    r = B.allerte()
    pc = r["protezione_civile"]
    assert "OFFICIAL" in pc["ufficiale"] and "zone_sul_posto" not in pc and "risposta" not in pc
    assert r["allerte"][0]["origine"] == "Protezione Civile" and r["allerte"][0]["cosa"] == EVENTO


def test_voce_che_parte_domani_lo_dice(monkeypatch):
    """REVISORE #1737: un bollettino con solo domani in allerta non deve diventare "allerta oggi"."""
    _con(monkeypatch, _dpc("Liguria-A"), _dpc("Liguria-B", onset="2026-12-11T00:00:00+01:00"),
         _dpc("Liguria-C", onset="non una data"))
    r = B.allerte(luogo=GENOVA, raggio_km=30)
    g = {v["zona"]: v.get("giorno") for v in r["allerte"]}
    assert g == {"Liguria-A": "oggi", "Liguria-B": "domani", "Liguria-C": None}
    assert "'domani' = starts tomorrow" in r["protezione_civile"]["giorno"]


def test_la_voce_di_domani_porta_la_parola_nel_testo_e_le_altre_no(monkeypatch):
    """REVISORE #1873: `giorno` da solo non bastava, il 2B citava `testo` e la data ISO e diceva "c'e' un'allerta"."""
    _con(monkeypatch, _dpc("Liguria-A"), _dpc("Liguria-B", onset="2026-12-11T00:00:00+01:00"),
         _dpc("Liguria-C", onset="non una data"))
    r = B.allerte(luogo=GENOVA, raggio_km=30)
    t = {v["zona"]: v["testo"] for v in r["allerte"]}
    assert t["Liguria-B"] == "(da domani / starts tomorrow) " + f"{EVENTO} (zona Liguria-B)"
    # la zona di oggi scade alla mezzanotte che chiude oggi (default della fixture): ora lo dice (dpc3);
    # senza un inizio leggibile `giorno` non c'e' e la riga resta quella di prima
    assert t["Liguria-A"] == SOLO_OGGI + f"{EVENTO} (zona Liguria-A)"
    assert t["Liguria-C"] == f"{EVENTO} (zona Liguria-C)"
    assert "da domani" not in t["Liguria-A"] and "starts tomorrow" not in t["Liguria-A"]


def test_zona_che_scade_a_mezzanotte_dice_valida_solo_oggi(monkeypatch):
    """VERIFICA #1959 (dal vivo, 11/12): "domani Campania?" -> "si'" perche' `scade` era "12 dicembre 00:00", cioe' la
    mezzanotte che chiude oggi. La riga che il modello cita deve dirlo; una scadenza piu' lontana o non leggibile no."""
    _con(monkeypatch, _dpc("Liguria-A"),
         _dpc("Liguria-B", expires="2026-12-12T00:00:00+01:00"),  # due giorni: non e' "solo oggi"
         _dpc("Liguria-C", expires="2026-12-11T18:00:00+01:00"),  # scade di sera, non a mezzanotte: non lo si dice
         _dpc("Liguria-D", expires="non una data"), _dpc("Liguria-E", expires=None))
    r = B.allerte(luogo=GENOVA, raggio_km=30)
    t = {v["zona"]: v["testo"] for v in r["allerte"]}
    assert t["Liguria-A"].startswith("(valida solo oggi, fino alle 24:00 / valid today only, until midnight tonight) ")
    for z in "BCDE":
        assert "solo oggi" not in t["Liguria-" + z]
    assert "valida solo oggi" in r["protezione_civile"]["giorno"] and "NOT in force tomorrow" in r["protezione_civile"]["giorno"]


def test_la_mezzanotte_e_quella_d_italia(monkeypatch):
    """23:30 UTC del 10/12 e' gia' l'11/12 in Italia: la mezzanotte che chiude "oggi" e' quella del 12/12."""
    monkeypatch.setattr(B, "_ora", lambda: datetime(2026, 12, 10, 23, 30, tzinfo=timezone.utc))
    assert B._valida_solo_oggi("2026-12-12T00:00:00+01:00") is True
    assert B._valida_solo_oggi("2026-12-11T00:00:00+01:00") is False  # gia' scaduta: oggi e' l'11
    assert B._valida_solo_oggi("2026-12-11T23:00:00Z") is True  # mezzanotte italiana del 12/12 in UTC
    assert B._valida_solo_oggi(None) is False and B._valida_solo_oggi("") is False


def test_voce_di_domani_non_prende_anche_solo_oggi(monkeypatch):
    """Una zona che parte domani resta "(da domani ...)": la nuova frase vale solo per le zone di oggi."""
    _con(monkeypatch, _dpc("Liguria-B", onset="2026-12-11T00:00:00+01:00"))
    t = B.allerte(luogo=GENOVA, raggio_km=30)["allerte"][0]["testo"]
    assert t.startswith("(da domani / starts tomorrow) ") and "solo oggi" not in t


def test_il_giorno_e_quello_d_italia(monkeypatch):
    """23:30 UTC del 10/12 e' gia' l'11/12 in Italia: una zona che parte alle 00:00 italiane dell'11/12 e' di OGGI."""
    monkeypatch.setattr(B, "_ora", lambda: datetime(2026, 12, 10, 23, 30, tzinfo=timezone.utc))
    assert B._giorno_dpc("2026-12-11T00:00:00+01:00") == "oggi"
    assert B._giorno_dpc("2026-12-11T00:00:00") == "oggi"  # senza fuso conta come UTC: 01:00 italiane dell'11/12
    assert B._giorno_dpc("2026-12-12T00:00:00+01:00") == "domani"
    assert B._giorno_dpc("2026-12-09T00:00:00+01:00") == "oggi"  # gia' in corso
    assert B._giorno_dpc(None) is None and B._giorno_dpc("") is None


def test_la_descrizione_dello_strumento_manda_a_leggere_la_nota():
    from src.shadowbroker.schemi import OSINT_TOOL_SCHEMAS
    f = next(s["function"] for s in OSINT_TOOL_SCHEMAS if s["function"]["name"] == "osint_allerte")
    assert "Protezione Civile" in f["description"] and "protezione_civile" in f["description"]
    assert "non lo so" in f["description"]


def test_per_domani_lo_dice_il_codice_quando_tutte_le_voci_valgono_solo_oggi(monkeypatch):
    """VERIFICA #1993 (dal vivo, 3 K su 4): "domani Campania?" -> "si', domani ci sono allerte"; ora il codice scrive la frase."""
    _con(monkeypatch, _dpc("Liguria-A"), _dpc("Liguria-B"))  # default della fixture: parte oggi, scade alla mezzanotte che chiude oggi
    monkeypatch.setattr(B, "_ora", lambda: datetime(2026, 12, 10, 14, 30, tzinfo=timezone.utc))  # 15:30 in Italia: il bollettino di oggi e' uscito
    pd = B.allerte(luogo=GENOVA, raggio_km=30)["protezione_civile"]["per_domani"]
    assert pd.startswith("nessuna allerta Protezione Civile per domani nelle zone cercate: tutte le voci elencate valgono solo oggi")
    assert "never say that today's entries cover tomorrow" in pd
    assert "per_domani" in B.allerte(luogo=GENOVA)["protezione_civile"]  # senza raggio e senza luogo: stessa frase
    assert "per_domani" in B.allerte()["protezione_civile"]


@pytest.mark.parametrize("ora_utc,uscito", [(0, False), (8, False), (13, False), (14, True), (22, True)])
def test_per_domani_prima_delle_15_non_garantisce_niente_su_domani(monkeypatch, ora_utc, uscito):
    """REVISORE #2001 (dal vivo, 03:24): dopo mezzanotte il bollettino letto e' di ieri e di domani non dice niente: la frase
    "nessuna allerta per domani" era una garanzia falsa. Il confine e' alle 15 d'Italia (14 UTC d'inverno)."""
    _con(monkeypatch, _dpc("Liguria-A"), _dpc("Liguria-B"))
    monkeypatch.setattr(B, "_ora", lambda: datetime(2026, 12, 10, ora_utc, 30, tzinfo=timezone.utc))
    pd = B.allerte(luogo=GENOVA, raggio_km=30)["protezione_civile"]["per_domani"]
    if uscito:
        assert pd.startswith("nessuna allerta Protezione Civile per domani")
    else:
        assert "not out yet" in pd and "NO data about tomorrow" in pd and "never say there are no alerts for tomorrow" in pd
        assert not pd.startswith("nessuna allerta")  # la frase della garanzia non c'e'


@pytest.mark.parametrize("altra", [
    {"onset": "2026-12-11T00:00:00+01:00"},       # una zona parte domani: la frase sarebbe falsa
    {"expires": "2026-12-12T00:00:00+01:00"},     # vale anche domani
    {"expires": "2026-12-11T18:00:00+01:00"},     # scade di sera: non e' la mezzanotte, non si afferma
    {"onset": "non una data"},                    # senza giorno leggibile non si afferma
])
def test_per_domani_non_c_e_se_anche_una_sola_voce_non_e_solo_oggi(monkeypatch, altra):
    _con(monkeypatch, _dpc("Liguria-A"), _dpc("Liguria-B", **altra))
    assert "per_domani" not in B.allerte(luogo=GENOVA, raggio_km=30)["protezione_civile"]


def test_per_domani_non_c_e_senza_voci_dpc(monkeypatch):
    _con(monkeypatch)  # giorno verde: ha gia' la sua frase `risposta`, che copre il giorno dopo
    pc = B.allerte(luogo=MILANO, raggio_km=50)["protezione_civile"]
    assert "per_domani" not in pc and "risposta" in pc


def test_con_un_luogo_la_zona_del_posto_va_in_cima_anche_dopo_voci_piu_gravi(monkeypatch):
    """VERIFICA #1993 (Salerno): la zona DPC del posto era la 5a di 15 dopo le righe MeteoAlarm."""
    _con(monkeypatch, _meteoalarm(severity="Extreme"), _dpc("Calabria-C", sud=37.9, ovest=15.6, nord=39.5, est=16.9, severity="Extreme"),
         _dpc("Liguria-A"))
    r = B.allerte(luogo=GENOVA)
    assert [v.get("zona") or v["origine"] for v in r["allerte"]] == ["Liguria-A", "Calabria-C", "meteoalarm"]
    assert r["trovate"] == 3  # niente tolto: cambia solo l'ordine
    assert r["allerte"][0]["km"] == 0 and r["allerte"][1]["km"] > 0


def test_senza_luogo_l_ordine_resta_per_gravita(monkeypatch):
    _con(monkeypatch, _dpc("Liguria-A"), _meteoalarm(severity="Extreme"))
    assert [v["origine"] for v in B.allerte()["allerte"]] == ["meteoalarm", "Protezione Civile"]


def test_la_nota_dpc_sta_prima_delle_voci_e_per_domani_e_il_suo_primo_campo(monkeypatch):
    """VERIFICA #2023 (dal vivo, "domani Campania?" 0 P su 3 con la nota giusta): il 2B legge le 15 voci e salta la nota che
    veniva dopo, e il tetto di caratteri taglia la coda: la nota va prima delle voci, la frase su domani e' il suo primo campo."""
    _con(monkeypatch, _dpc("Liguria-A"), _dpc("Liguria-B"))
    monkeypatch.setattr(B, "_ora", lambda: datetime(2026, 12, 10, 14, 30, tzinfo=timezone.utc))
    out = B.allerte(luogo=GENOVA, raggio_km=30)
    chiavi = list(out)
    assert chiavi.index("protezione_civile") < chiavi.index("allerte")
    assert next(iter(out["protezione_civile"])) == "per_domani"
    assert {"tipo", "ora_utc", "allerte", "trovate", "protezione_civile"} <= set(out) and out["trovate"] >= 2  # nulla e' tolto
    assert len(out["protezione_civile"]) >= 5  # fonte, ufficiale, zone_sul_posto, zone_altrove, giorno, km restano
    _con(monkeypatch)  # giorno verde: la nota c'e' ancora, prima delle voci, senza per_domani
    verde = B.allerte(luogo=MILANO, raggio_km=50)
    ch = list(verde)
    assert ch.index("protezione_civile") < ch.index("allerte") and "per_domani" not in verde["protezione_civile"]
