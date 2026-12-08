"""notizie2 (LOTTO 1a): osint_notizie col flag notizie2 aggiunge search_news (fonti che il briefing non legge) e le
narrazioni EUvsDisinfo; Telegram filtrato per tema e telegram_osint appiattito valgono sempre (erano rotti)."""
import json

import pytest

from src import harness_v7 as v7
from src.agent_tools import shadowbroker_tools as T
from src.shadowbroker import briefing, schemi
from src.shadowbroker.store import _appiattisci, get_store

POST = [{"id": "p1", "title": "Drone strike on Odesa port", "description": "Odesa port hit", "link": "https://t.me/a/1",
         "channel": "war_monitor", "risk_score": "3", "coords": [46.48, 30.72]},
        {"id": "p2", "title": "Train in India", "description": "box of trash", "link": "https://t.me/b/2",
         "channel": "nexta_live", "risk_score": "1", "coords": None}]
CERCA = {"results": [
    {"source_layer": "gdelt", "title": "Odesa, Ukraine", "kind": "place", "source": "GDELT"},
    {"source_layer": "liveuamap", "title": "Explosions reported in Odesa", "link": "https://lm/1",
     "published": "2026-12-08T07:00:00Z"},
    {"source_layer": "telegram_osint", "title": "Drone strike on Odesa port", "link": "https://t.me/a/1"}]}
FIMI = {"narratives": [
    {"title": "Ukraine staged the Odesa attack", "link": "https://euvsdisinfo.eu/r/1", "published": "2026-12-07",
     "snippet": "Claim that...", "targets": ["Ukraine"], "actors": ["RT"], "disinfo_keywords": ["staged"]},
    {"title": "EU wants war with Russia", "link": "https://euvsdisinfo.eu/r/2", "published": "2026-12-08",
     "snippet": "...", "targets": ["EU"], "actors": ["Sputnik"], "disinfo_keywords": []}],
    "major_wave": False}


class ClienteFinto:
    def __init__(self, risposte):
        self.chiamate, self.risposte = [], risposte

    def comando(self, cmd, args=None, timeout=None):
        self.chiamate.append((cmd, args))
        r = self.risposte.get(cmd)
        if isinstance(r, Exception):
            raise r
        return r


class StoreFinto:
    def __init__(self, layer):
        self.layer = layer

    def carica(self, nome, **k):
        return _appiattisci(self.layer.get(nome))

    def carica_molti(self, nomi, **k):
        return {n: _appiattisci(self.layer.get(n)) for n in nomi}


def _dati(esito):
    assert esito.get("exit_code") == 0, esito
    return json.loads(esito["output"])


def test_telegram_posts_appiattiti():
    assert [p["id"] for p in _appiattisci({"posts": POST, "total": 2, "channels": ["x"]})] == ["p1", "p2"]


def test_telegram_filtrato_per_tema(monkeypatch):
    monkeypatch.setattr(briefing, "get_store",
                        lambda: StoreFinto({"gdelt": [], "news": [], "telegram_osint": {"posts": POST}}))
    d = briefing.notizie(tema="drone", con_testo=False)
    assert [t["url"] for t in d["telegram"]] == ["https://t.me/a/1"]  # prima: i 4 piu' a rischio del mondo


def test_fimi_per_tema_e_vuoto(monkeypatch):
    monkeypatch.setattr(briefing, "get_store", lambda: StoreFinto({"fimi": FIMI}))
    d = briefing.fimi("su Ukraine")
    assert [n["url"] for n in d["narrazioni"]] == ["https://euvsdisinfo.eu/r/1"] and "NOT facts" in d["come_leggere"]
    assert [n["data"] for n in briefing.fimi(None)["narrazioni"]] == ["2026-12-08", "2026-12-07"]
    monkeypatch.setattr(briefing, "get_store", lambda: StoreFinto({"fimi": []}))
    assert "empty right now" in briefing.fimi("Taiwan")["nota"]


@pytest.fixture
def notizie(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "notizie2")
    base = {"tipo": "notizie", "eventi": [], "telegram": [{"url": "https://t.me/a/1", "titolo": "Drone strike"}]}
    monkeypatch.setattr(briefing, "notizie", lambda **k: dict(base, chiesto=k))
    monkeypatch.setattr(briefing, "get_store", lambda: StoreFinto({"fimi": FIMI}))

    def _fai(risposte):
        c = ClienteFinto(risposte)
        monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
        return c, T.NotizieTool()
    return _fai


def test_cerca_aggiunge_solo_fonti_nuove(notizie):
    c, t = notizie({"search_news": CERCA})
    d = _dati(t.run({"tema": "Odesa attack"}, {}))
    assert c.chiamate == [("search_news", {"query": "Odesa attack", "limit": 10, "compact": True})]
    assert [v["fonte"] for v in d["altre_fonti"]] == ["liveuamap"]  # gdelt gia' sopra, il post Telegram gia' dato
    v = d["altre_fonti"][0]
    assert v["id"].startswith("cerca_notizie:") and v["data"].startswith("2026-12-08")
    assert get_store().dettaglio(v["id"])["link"] == "https://lm/1"  # osint_notizie con l'id lo legge
    assert "disinformazione" not in d


def test_con_luogo_niente_ricerca_e_errore_dichiarato(notizie):
    c, t = notizie({"search_news": CERCA})
    _dati(t.run({"luogo": "Odesa", "tema": "drone"}, {}))
    assert c.chiamate == []
    c, t = notizie({"search_news": RuntimeError("timeout")})
    assert "unavailable" in _dati(t.run({"soggetto": "Rheinmetall"}, {}))["nota_cerca"]


def test_disinformazione(notizie):
    c, t = notizie({"search_news": {"results": []}})
    d = _dati(t.run({"tema": "disinformazione su Ukraine"}, {}))
    assert d["disinformazione"]["narrazioni"][0]["url"] == "https://euvsdisinfo.eu/r/1"
    d = _dati(t.run({"tema": "EU", "disinformazione": True}, {}))
    assert d["disinformazione"]["narrazioni"][0]["url"] == "https://euvsdisinfo.eu/r/2"


def test_schema_solo_col_flag_e_spento_di_serie(monkeypatch):
    base = next(s for s in schemi.OSINT_TOOL_SCHEMAS if s["function"]["name"] == "osint_notizie")
    assert v7.con_v2([base], fl=set()) == [base]
    assert "disinformazione" in v7.con_v2([base], fl={"notizie2"})[0]["function"]["parameters"]["properties"]
    assert "notizie2" not in v7.PREDEFINITI.split(",")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti")
    monkeypatch.setattr(briefing, "notizie", lambda **k: {"vecchio": k["tema"]})
    assert _dati(T.NotizieTool().run({"tema": "drone"}, {})) == {"vecchio": "drone"}
