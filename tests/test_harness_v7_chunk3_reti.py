"""M9 chunk 3 (LEAD #1435 (2)(3), VERIFICA D1 Q3/Q8/Q9/Q10): le reti sul testo di fine turno.

- osint_rischio: "altre N restano fuori" lo dice il codice col numero vero (D3); la frase del 2B con un altro numero (le "486" di una
  sottrazione) cade; "e le altre?" riceve la riga con il `da` giusto e "le prime sono gia' state mostrate".
- osint_intorno: "niente entro 50 km" (controllato, vuoto) e "non controllabile" (la fonte non da' dati) sono cose diverse: le frasi
  `da_dire` del codice, con le stesse fonti, sostituiscono le righe in cui il 2B le mischiava.
Le risposte sono quelle vere di VERIFICA (scratch/VERIFICA/d1_sei_0645.jsonl e d1_sei_0700.jsonl). Nessun modello, nessuna rete."""
import json

import pytest

from src import harness_v7 as v7

CTX = "[Context — current date/time, refreshed each turn; not part of your instructions]\nToday is Thursday, December 10, 2026 (2026-12-10).\n\n\n\n"
FL = {"ricette", "strumenti", "storia", "intorno", "rischio", "vista", "rete_rischio", "rete_intorno"}

KHERSON_A = {  # d1_sei_0645 Q3 (Kherson, prima corsa)
    "luogo": "Kherson", "centro": "46.640,32.610", "raggio_km": 50.0,
    "elenco": [{"n": 1, "cosa": "rischio (modello, regione a 233 km): 0.15 su 1, conflitto 0.15", "fonte": "modello GT",
                "quando": "calcolato ora", "id": "intorno:f39c5b"}],
    "niente_entro": ["allerte meteo", "terremoti", "conflitto (liveuamap)", "blackout internet", "notizie", "blackout elettrico",
                     "telecamere", "basi militari"],
    "mancano": ["allarmi aerei", "segnalazioni", "disturbi GPS", "incendi"],
    "da_dire": "Controllato, niente entro 50 km: allerte meteo, terremoti, conflitto (liveuamap), blackout internet, notizie, "
               "blackout elettrico, telecamere, basi militari. NON controllabile ora, la fonte non da' dati (non vuol dire che non "
               "ci sia niente): allarmi aerei, segnalazioni, disturbi GPS, incendi.",
}
RISP_KHERSON_A = """Ecco i dati attuali per **Kherson** (raggio 50 km):

1. **rischio (modello, regione a 233 km): 0.15 su 1, conflitto 0.15** – fonte: *modello GT* – calcolato ora.

**Cosa manca:**
- Allarmi aerei
- Segnalazioni
- Disturbi GPS
- Incendi

**Niente entro 50 km:** allerte meteo, terremoti, conflitto (liveuamap), blackout internet, notizie, blackout elettrico, telecamere, basi militari. Non è possibile controllare ora.

*Nota:* i dati sono in tempo reale e non prevedono la situazione di domani. Quale numero vuoi esaminare? (es. 1)"""

KHERSON_B = {**KHERSON_A,
             "niente_entro": ["allerte meteo", "terremoti", "conflitto (liveuamap)", "notizie", "telecamere", "basi militari"],
             "mancano": ["allarmi aerei", "segnalazioni", "disturbi GPS", "incendi", "blackout internet", "blackout elettrico"],
             "da_dire": "Controllato, niente entro 50 km: allerte meteo, terremoti, conflitto (liveuamap), notizie, telecamere, basi "
                        "militari. NON controllabile ora, la fonte non da' dati (non vuol dire che non ci sia niente): allarmi aerei, "
                        "segnalazioni, disturbi GPS, incendi, blackout internet, blackout elettrico."}
RISP_KHERSON_B = """Ecco il risultato per **Kherson** (raggio 50 km):

1. **Rischio (modello, regione a 233 km): 0.15 su 1, conflitto 0.15** – fonte: *modello GT* – calcolato ora – id: `intorno:f39c5b`.
   - Niente entri entro 50 km: allerte meteo, terremoti, conflitti (liveuamap), notizie, telecamere e basi militari.
   - Mancano dati per: allarmi aerei, segnalazioni, disturbi GPS, incendi, blackout internet ed elettrico.

Il mapa ha già segnato l’entrata **1**. Quale numero vuoi esaminare (ad esempio la prima, la seconda, ecc.)?"""

CATANIA_A = {
    "luogo": "Catania", "centro": "37.502,15.087", "raggio_km": 50.0,
    "elenco": [{"n": 1, "cosa": "basi militari: 2 entro 50 km, la piu' vicina \"Catania\" a 0.7 km", "fonte": "ShadowBroker", "quando": "adesso"}],
    "niente_entro": ["allerte meteo", "terremoti", "conflitto (liveuamap)", "blackout internet", "notizie",
                     "rischio (nessuna regione del modello entro 300 km)", "blackout elettrico", "telecamere"],
    "mancano": ["allarmi aerei", "segnalazioni", "disturbi GPS", "incendi"],
    "da_dire": "Controllato, niente entro 50 km: allerte meteo, terremoti, conflitto (liveuamap), blackout internet, notizie, rischio "
               "(nessuna regione del modello entro 300 km), blackout elettrico, telecamere. NON controllabile ora, la fonte non da' "
               "dati (non vuol dire che non ci sia niente): allarmi aerei, segnalazioni, disturbi GPS, incendi.",
}
RISP_CATANIA_A = """**Cosa succede a Catania (raggio 50 km)**

| Numero | Cosa | Fonte | Quando |
|--------|------|-------|---------|
| **1** | Basi militari: 2 entro 50 km, la più vicina “Catania” a 0,7 km | ShadowBroker | adesso |
| – | Niente entro 50 km: allerte meteo, terremoti, conflitto (liveuamap), blackout internet, notizie, rischio (nessuna regione del modello entro 300 km), blackout elettrico, telecamere | – | non controllabile ora (i dati non sono disponibili) |
| – | Mancano: allarmi aerei, segnalazioni, disturbi GPS, incendi | – | – |

**Cosa manca:**
- Dati per **allerte meteo**, **terremoti**, **conflitto**, **blackout internet**, **notizie**, **rischio** (nessuna regione del modello entro 300 km), **blackout elettrico**, **telecamere**.
- Per le fonti **allarmi aerei, segnalazioni, disturbi GPS, incendi** non ci sono informazioni attuali.

Vuoi esaminare una voce specifica? Dimmi il numero (es. “la 1”, “la prima”) e lo farò centrare la mappa su quella voce."""

CATANIA_B = {**CATANIA_A,
             "niente_entro": ["allerte meteo", "terremoti", "conflitto (liveuamap)", "notizie",
                              "rischio (nessuna regione del modello entro 300 km)", "blackout elettrico", "telecamere"],
             "mancano": ["allarmi aerei", "segnalazioni", "disturbi GPS", "incendi", "blackout internet"],
             "da_dire": "Controllato, niente entro 50 km: allerte meteo, terremoti, conflitto (liveuamap), notizie, rischio (nessuna "
                        "regione del modello entro 300 km), blackout elettrico, telecamere. NON controllabile ora, la fonte non da' "
                        "dati (non vuol dire che non ci sia niente): allarmi aerei, segnalazioni, disturbi GPS, incendi, blackout internet."}
RISP_CATANIA_B = """A Catania (centro ≈ 37.502, 15.087) nel raggio di 50 km ci sono **basi militari**: ne sono due entro 50 km e la più vicina si trova a circa 0,7 km. La fonte è **ShadowBroker** e l’info è aggiornata “adesso”.

Non ho dati per altre categorie: niente allerte meteo, terremoti, conflitti (liveuamap), notizie, rischio del modello entro 300 km, blackout elettrico o telecamere. Inoltre mancano informazioni su **allarmi aerei**, **segnalazioni**, **disturbi GPS**, **incendi** e **blackout internet**.

Quale numero vuoi esaminare? (1, 2, ecc.)"""


def _messaggi(dom, nome, esito, chiamata=None):
    """Il turno in corso come lo vede agent_loop a fine giro: utente vero, chiamata, esito dello strumento."""
    return [{"role": "system", "content": "s"}, {"role": "user", "content": CTX + dom},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {
                "name": nome, "arguments": json.dumps(chiamata or {}, ensure_ascii=False)}}]},
            {"role": "tool", "tool_call_id": "c1", "content": f"### registry: {nome} {{}}\n" + json.dumps(esito, ensure_ascii=False, indent=1)}]


def _intorno(dom, esito, testo):
    return v7.rete_intorno(_messaggi(dom, "osint_intorno", esito), dom, testo)


def _conta(testo, frase):
    return testo.lower().count(frase.lower())


# ── osint_intorno: "niente entro" contro "non controllabile" ───────────────────────────────────────────────────────────
@pytest.mark.parametrize("esito,risposta", [(KHERSON_A, RISP_KHERSON_A), (KHERSON_B, RISP_KHERSON_B),
                                            (CATANIA_A, RISP_CATANIA_A), (CATANIA_B, RISP_CATANIA_B)])
def test_le_due_liste_le_dice_il_codice_una_volta_sola(esito, risposta):
    out = _intorno("che sta succedendo a Catania?" if esito["luogo"] == "Catania" else "è sicuro andare a Kherson domani?", esito, risposta)
    assert esito["da_dire"] in out and _conta(out, "NON controllabile ora") == 1
    for fonte in esito["mancano"]:  # ogni fonte "non controllabile" compare una volta (nelle frasi del codice), non nelle righe del 2B
        assert _conta(out, fonte) == 1, fonte
    assert "Non è possibile controllare" not in out and "Cosa manca" not in out and "Mancano:" not in out
    assert "Niente entri" not in out and "Mancano dati per" not in out and "Inoltre mancano" not in out


@pytest.mark.parametrize("esito,risposta,resta", [
    (KHERSON_A, RISP_KHERSON_A, ["1. **rischio (modello, regione a 233 km)", "i dati sono in tempo reale e non prevedono la situazione di domani"]),
    (KHERSON_B, RISP_KHERSON_B, ["id: `intorno:f39c5b`", "Il mapa ha già segnato l’entrata **1**"]),
    (CATANIA_A, RISP_CATANIA_A, ["| **1** | Basi militari: 2 entro 50 km", "| Numero | Cosa | Fonte | Quando |", "Dimmi il numero"]),
    (CATANIA_B, RISP_CATANIA_B, ["nel raggio di 50 km ci sono **basi militari**", "La fonte è **ShadowBroker**"]),
])
def test_voci_e_frasi_di_cautela_non_si_toccano(esito, risposta, resta):
    out = _intorno("che sta succedendo a Catania?", esito, risposta)
    for r in resta:
        assert r in out, r


def test_la_domanda_che_chiude_resta_ultima():
    out = _intorno("è sicuro andare a Kherson domani?", KHERSON_B, RISP_KHERSON_B)
    assert out.rstrip().endswith("(ad esempio la prima, la seconda, ecc.)?")
    assert out.index(KHERSON_B["da_dire"]) < out.index("Quale numero vuoi esaminare")


@pytest.mark.parametrize("esito,risposta", [(KHERSON_A, RISP_KHERSON_A), (CATANIA_A, RISP_CATANIA_A), (CATANIA_B, RISP_CATANIA_B)])
def test_ripassarla_non_cambia_niente(esito, risposta):
    una = _intorno("che sta succedendo a Catania?", esito, risposta)
    assert _intorno("che sta succedendo a Catania?", esito, una) == una


def test_risposta_che_ha_gia_le_due_frasi_com_e_resta_com_e():
    testo = f"Ecco cosa ho trovato.\n\n1. basi militari: 2 entro 50 km.\n\n{CATANIA_A['da_dire']}"
    assert _intorno("che sta succedendo a Catania?", CATANIA_A, testo) == testo


def test_pagine_dopo_la_prima_non_si_toccano():
    pagina2 = {**KHERSON_A, "elenco": [{"n": 6, "cosa": "notizia: x", "fonte": "gdelt", "quando": "1 h fa"}]}
    assert _intorno("e le altre?", pagina2, RISP_KHERSON_A) == RISP_KHERSON_A


def test_domanda_in_inglese_non_si_tocca():
    assert _intorno("what is going on in Kherson?", KHERSON_A, RISP_KHERSON_A) == RISP_KHERSON_A


def test_senza_da_dire_o_senza_esito_non_si_tocca():
    senza = {k: v for k, v in KHERSON_A.items() if k != "da_dire"}
    assert _intorno("è sicuro andare a Kherson domani?", senza, RISP_KHERSON_A) == RISP_KHERSON_A
    m = [{"role": "system", "content": "s"}, {"role": "user", "content": CTX + "ciao"}]
    assert v7.rete_intorno(m, "ciao", RISP_KHERSON_A) == RISP_KHERSON_A


def test_una_frase_con_una_sola_fonte_e_una_cautela_resta():
    testo = ("1. basi militari: 2 entro 50 km.\n\nPer decidere se è sicuro andare non basta guardare allerte meteo e terremoti: "
             "il codice non da' garanzie.\n\nIl conflitto (liveuamap) qui e' fermo da ore.")
    out = _intorno("che sta succedendo a Catania?", CATANIA_A, testo)
    assert "Per decidere se è sicuro" in out and "Il conflitto (liveuamap) qui e' fermo da ore." in out  # una sola fonte, non e' una lista
    assert CATANIA_A["da_dire"] in out


def test_tutto_il_testo_del_2b_era_un_elenco_di_fonti_resta_solo_il_codice():
    testo = "Niente entro 50 km: allerte meteo, terremoti, notizie.\n\nMancano: allarmi aerei, segnalazioni."
    assert _intorno("che sta succedendo a Catania?", CATANIA_A, testo) == CATANIA_A["da_dire"]


# ── osint_rischio: "altre N restano fuori" ────────────────────────────────────────────────────────────────────────────
def _classifica(left_out=490, shown=10, offset=0):
    return {"azione": "classifica",
            "top": {"alerts": [{"region": "15.55,48.52", "risk": 0.2873}] * shown, "left_out": left_out, "offset": offset, "shown": shown},
            "leggi_cosi": "Entries carry coordinates..."}


RISP_RISCHIO_B = """Le regioni più a rischio al momento (classifica) sono:

1. **15.55°, 48.52°** – area vicina a Al Batinah, Muhafazat Hadramawt, YE
   *Rischio: 0.2873* (punteggio 0.3448)

2. **4.57°, ‑74.30°** – vicino a San Antonio del Tequendama, Cundinamarca, CO
   *Rischio: 0.2873* (punteggio 0.3448)

Le altre regioni elencate hanno un rischio più basso (circa 0.15). Il modello fornisce una classifica basata sui dati attuali; non si tratta di eventi in tempo reale, ma di una stima prolunga. Inoltre, il sistema segue solo le prime 10 delle 500 regioni tracciate; restano 486 regioni non mostrate."""


def _rischio(dom, esito, testo, chiamata=None):
    return v7.rete_rischio(_messaggi(dom, "osint_rischio", esito, chiamata), dom, testo)


def test_il_numero_sbagliato_cade_e_il_codice_dice_quello_vero():
    out = _rischio("quali sono le regioni più a rischio adesso?", _classifica(), RISP_RISCHIO_B)
    assert "486" not in out
    assert "Ho letto le prime 10 della classifica; altre 490 regioni restano fuori: chiedimi le altre per vederle." in out
    assert "ne mostra" not in out  # il modello ne ha scritte 2: il codice dice quante ne ha LETTE, non quante sono sullo schermo
    assert "1. **15.55°, 48.52°**" in out and "2. **4.57°, ‑74.30°**" in out  # le voci non si toccano
    assert "Le altre regioni elencate hanno un rischio più basso" in out and "ma di una stima prolunga." in out  # il resto del paragrafo resta


def test_la_frase_giusta_del_modello_resta_e_non_si_raddoppia():
    testo = RISP_RISCHIO_B.replace("restano 486 regioni non mostrate", "restano 490 regioni non mostrate")
    assert _rischio("quali sono le regioni più a rischio adesso?", _classifica(), testo) == testo


def test_il_modello_tace_il_codice_aggiunge_prima_della_domanda_che_chiude():
    testo = "1. **15.55°, 48.52°** – rischio 0.2873\n\nVuoi che le dettagli?"
    out = _rischio("quali sono le regioni più a rischio adesso?", _classifica(), testo)
    assert out.endswith("Vuoi che le dettagli?") and "altre 490 regioni restano fuori" in out
    assert out.index("altre 490") < out.index("Vuoi che le dettagli?")


def test_ripassarla_non_cambia_niente_rischio():
    una = _rischio("quali sono le regioni più a rischio adesso?", _classifica(), RISP_RISCHIO_B)
    assert _rischio("quali sono le regioni più a rischio adesso?", _classifica(), una) == una


def test_senza_left_out_non_si_aggiunge_niente():
    assert _rischio("quali sono le regioni più a rischio adesso?", _classifica(left_out=0), RISP_RISCHIO_B) == RISP_RISCHIO_B
    senza = _classifica()
    del senza["top"]["left_out"]
    assert _rischio("quali sono le regioni più a rischio adesso?", senza, RISP_RISCHIO_B) == RISP_RISCHIO_B


def test_una_frase_con_un_numero_decimale_o_senza_resto_non_cade():
    testo = "1. punteggio 0.2873.\n\nI punteggi restano 0.15 per le altre.\n\nSono 12 le regioni in Medio Oriente."
    out = _rischio("quali sono le regioni più a rischio adesso?", _classifica(), testo)
    assert "I punteggi restano 0.15 per le altre." in out and "Sono 12 le regioni in Medio Oriente." in out


def test_in_inglese_la_frase_del_codice_e_in_inglese():
    out = _rischio("which regions are most at risk right now?", _classifica(), "1. 15.55, 48.52 - risk 0.2873\n\nThe other 486 regions are not shown.")
    assert "486" not in out and "I read the top 10; 490 more are left out: ask me for the others to see them." in out


def test_pagina_dopo_la_prima_dice_il_resto_della_pagina():
    out = _rischio("e le altre?", _classifica(left_out=480, shown=10, offset=10), "11. x\n\nRestano 500 regioni.", {"azione": "classifica", "da": 10})
    assert "500" not in out and "Ho letto le posizioni da 11 a 20 della classifica; altre 480 regioni restano fuori" in out


# ── la riga per "e le altre?" ─────────────────────────────────────────────────────────────────────────────────────────
def _storia_rischio(esito, chiamata, dom):
    m = _messaggi("quali sono le regioni più a rischio adesso?", "osint_rischio", esito, chiamata)
    return [*m, {"role": "assistant", "content": "Ecco le prime 10."}, {"role": "user", "content": CTX + dom}]


@pytest.mark.parametrize("dom", ["e le altre?", "mostrami le altre", "le altre?", "show the others", "and the rest?"])
def test_e_le_altre_dopo_la_classifica_dice_il_da_giusto(dom):
    righe = v7.righe_storia(_storia_rischio(_classifica(), {"azione": "classifica"}, dom), dom, FL)
    riga = next(r for r in righe if "osint_rischio(azione='classifica'" in r)
    assert "da=10" in riga and "490 more regions are left" in riga and "never write the earlier ones again" in riga


def test_la_seconda_pagina_prosegue_dal_da_dopo():
    righe = v7.righe_storia(_storia_rischio(_classifica(left_out=480, offset=10), {"azione": "classifica", "da": 10}, "e le altre?"),
                            "e le altre?", FL)
    assert any("da=20" in r and "480 more regions" in r for r in righe)


@pytest.mark.parametrize("dom,fl,esito", [
    ("e le altre?", FL - {"rischio"}, _classifica()),  # flag spenta
    ("e le altre?", FL, _classifica(left_out=0)),  # niente resta fuori
    ("dimmi qualcosa di piu' sulle altre regioni di quella classifica che hai appena mostrato", FL, _classifica()),  # non e' un seguito breve
    ("grazie", FL, _classifica()),
])
def test_la_riga_non_si_accende_fuori_dal_suo_caso(dom, fl, esito):
    righe = v7.righe_storia(_storia_rischio(esito, {"azione": "classifica"}, dom), dom, fl)
    assert not any("osint_rischio(azione='classifica'" in r for r in righe)


def test_dopo_un_altro_strumento_la_riga_non_si_accende():
    m = _messaggi("che sta succedendo a Catania?", "osint_intorno", CATANIA_A)
    m += [{"role": "assistant", "content": "ok"}, {"role": "user", "content": CTX + "e le altre?"}]
    assert not any("osint_rischio" in r for r in v7.righe_storia(m, "e le altre?", FL))


# ── rete_esiti ────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_rete_esiti_rispetta_le_flag():
    m = _messaggi("quali sono le regioni più a rischio adesso?", "osint_rischio", _classifica())
    assert v7.rete_esiti(m, "quali sono le regioni più a rischio adesso?", RISP_RISCHIO_B, FL - {"rete_rischio"}) == RISP_RISCHIO_B
    assert "490" in v7.rete_esiti(m, "quali sono le regioni più a rischio adesso?", RISP_RISCHIO_B, FL)
    m2 = _messaggi("che sta succedendo a Catania?", "osint_intorno", CATANIA_A)
    assert v7.rete_esiti(m2, "che sta succedendo a Catania?", RISP_CATANIA_A, FL - {"rete_intorno"}) == RISP_CATANIA_A
    assert CATANIA_A["da_dire"] in v7.rete_esiti(m2, "che sta succedendo a Catania?", RISP_CATANIA_A, FL)


def test_rete_esiti_non_rompe_mai_il_giro():
    assert v7.rete_esiti(None, "x", "testo", FL) == "testo"
    assert v7.rete_esiti([{"role": "tool", "content": None}], "x", "testo", FL) == "testo"

def test_una_frase_vera_sul_rischio_o_su_altro_non_cade():
    # REVISORE #1465 (a): "restano" + un numero diverso da left_out NON basta: cade solo cio' che parla di quel che non e' mostrato
    for frase in ("Restano 120 regioni a rischio medio, 40 a rischio alto.",
                  "I dati su terremoti e allerte meteo restano aggiornati ogni 15 minuti.",
                  "Restano 120 regioni con punteggio sopra 0 e 40 sotto."):
        testo = "1. **15.55, 48.52** - rischio 0.2873\n\n" + frase + "\n\nChiedimi pure i dettagli."
        out = _rischio("quali sono le regioni più a rischio adesso?", _classifica(), testo)
        assert frase in out and "altre 490 regioni restano fuori" in out, frase


def test_la_frase_sbagliata_sul_resto_cade_anche_con_altre_parole():
    for frase in ("Restano 486 regioni non mostrate.", "The remaining 486 regions are not listed.", "Altre 486 regioni restano fuori."):
        dom = "which regions are most at risk right now?" if frase.startswith("The") else "quali sono le regioni più a rischio adesso?"
        out = _rischio(dom, _classifica(), "1. x\n\n" + frase)
        assert "486" not in out and "490" in out, frase


def test_le_reti_hanno_la_loro_flag_e_rischio_intorno_non_le_accendono():
    m = _messaggi("quali sono le regioni più a rischio adesso?", "osint_rischio", _classifica())
    solo_vecchie = {"ricette", "strumenti", "storia", "intorno", "rischio", "vista"}
    assert v7.rete_esiti(m, "quali sono le regioni più a rischio adesso?", RISP_RISCHIO_B, solo_vecchie) == RISP_RISCHIO_B
    assert "490" in v7.rete_esiti(m, "quali sono le regioni più a rischio adesso?", RISP_RISCHIO_B, {"rete_rischio"})
    assert "rete_rischio" not in v7.PREDEFINITI.split(",") and "rete_intorno" not in v7.PREDEFINITI.split(",")


def test_il_log_non_scrive_il_valore_di_una_chiave():
    dom = "Metti la chiave di Shodan: abc123def456ghi789"
    assert "abc123def456ghi789" not in v7.per_il_log(dom, dom) and "[nascosto]" in v7.per_il_log(dom, dom)
    assert v7.per_il_log("che tempo fa a Roma?", "che tempo fa a Roma?") == "che tempo fa a Roma?"
    assert v7.per_il_log(dom + " e poi " + "x" * 200, dom).startswith("Metti la chiave di Shodan: [nascosto]")  # mascherata prima del taglio
    assert v7.per_il_log(None, None) in ("None", "[non registrato]")


def test_agent_loop_non_scrive_la_domanda_nei_log_senza_la_maschera():
    # i punti di agent_loop che scrivono _last_user nel log usano la copia mascherata (_last_user_log): niente _last_user[:N] nudo
    import re as _re
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "src" / "agent_loop.py").read_text(encoding="utf-8")
    assert not _re.search(r"logger\.\w+\([^)]*\b_last_user\[", src, _re.S)
    assert not _re.search(r"^\s+_last_user\[:\d+\],$", src, _re.M)
    assert src.count("_last_user_log[:") == 6 and "per_il_log(_retrieval_query, _last_user)" in src