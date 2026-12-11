"""R4 (correzione 9, mk1-mk5): i caveat di `da_dire` di osint_mesh nodi devono arrivare nella risposta.
"possono essere spenti adesso" era detta in 4/30 corse, "non vuol dire che non ci sia nessuna radio" (Odessa, 0 nodi)
in 0/6 (ANALISI-R1R2-AA sez. 2). `rete_mesh` li mette in coda alla lettera quando il testo italiano li tace;
RICETTA_MESH2 li chiede alla lettera. I testi sono presi dalle corse vere dei jsonl R1. Nessun modello, nessuna rete."""
import json

from src import harness_v7 as v7

CTX = ("[Context — current date/time, refreshed each turn; not part of your instructions]\n"
       "Today is Thursday, December 11, 2026 (2026-12-11).\n\n\n\n")
DOM_IT = "che nodi meshtastic ci sono vicino a Kiev?"

KIEV = {  # fixture mk1 (cattura n1): 14 nodi, 0 dal vivo, eta' 25-28 h
    "da_dire": "Nel raggio di 50 km: 14 nodi con posizione (0 sentiti dal vivo, 14 della mappa pubblica); ne elenco 14 (1-14); "
               "non ce ne sono altri. Tra quelli elencati, 14 della mappa pubblica, posizione vista da 25 a 28 ore: possono essere "
               "spenti adesso. Nessun nodo e' sentito dal vivo in questo momento.",
    "raggio_km": 50, "ponte": {"stato": "spento (questo strumento non lo accende)"},
    "nodi nel raggio": 14, "sentiti dal vivo": 0, "dalla mappa pubblica": 14,
}
ODESSA = {  # fixture mk2: 0 nodi, ponte spento, la frase "non vuol dire che non ci sia nessuna radio"
    "da_dire": "Nel raggio di 50 km: 0 nodi con posizione (0 sentiti dal vivo, 0 della mappa pubblica), ponte radio spento (questo "
               "strumento non lo accende): non vuol dire che non ci sia nessuna radio, i nodi senza posizione non sono contati e "
               "la mappa pubblica o il ponte radio possono mancare.",
    "raggio_km": 50, "ponte": {"stato": "spento (questo strumento non lo accende)"},
    "nodi nel raggio": 0,
}
RISP_KIEV_SENZA_CAVEAT = """Ecco i nodi Meshtastic vicino a **Kiev** (raggio 50 km):

1. **KIEV-RELAY** – fonte: mappa pubblica – posizione vista 26 ore fa – id: `mesh:1a2b`.

Ce ne sono 14 in tutto, tutti elencati."""
RISP_KIEV_COL_CAVEAT = RISP_KIEV_SENZA_CAVEAT + "\n\nTra quelli elencati, 14 della mappa pubblica, posizione vista da 25 a 28 ore: possono essere spenti adesso."
RISP_ODESSA_SENZA = "Intorno a **Odessa** non e' presente alcun nodo: 0 nodi con posizione nel raggio di 50 km."
RISP_ODESSA_COL = ("Intorno a **Odessa** non e' presente alcun nodo: 0 nodi con posizione nel raggio di 50 km. Non vuol dire che "
                   "non ci sia nessuna radio: i nodi senza posizione non sono contati.")


def _messaggi(dom, esito):
    return [{"role": "system", "content": "s"}, {"role": "user", "content": CTX + dom},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {
                "name": "osint_mesh", "arguments": json.dumps({"azione": "nodi", "luogo": "Kiev"})}}]},
            {"role": "tool", "tool_call_id": "c1",
             "content": "### registry: osint_mesh {}\n" + json.dumps(esito, ensure_ascii=False, indent=1)}]


def test_caveat_spenti_mancante_va_in_coda():
    nuovo = v7.rete_mesh(_messaggi(DOM_IT, KIEV), DOM_IT, RISP_KIEV_SENZA_CAVEAT)
    assert "possono essere spenti adesso." in nuovo          # la frase del codice, alla lettera
    assert "posizione vista da 25 a 28 ore" in nuovo          # porta anche l'eta' delle posizioni
    assert nuovo.startswith(RISP_KIEV_SENZA_CAVEAT)          # il testo del modello non e' toccato


def test_caveat_gia_detto_il_testo_resta_com_e():
    assert v7.rete_mesh(_messaggi(DOM_IT, KIEV), DOM_IT, RISP_KIEV_COL_CAVEAT) == RISP_KIEV_COL_CAVEAT


def test_conto_a_zero_la_frase_sulla_radio_va_in_coda():
    nuovo = v7.rete_mesh(_messaggi("quanti nodi Meshtastic ci sono intorno a Odessa?", ODESSA),
                         "quanti nodi Meshtastic ci sono intorno a Odessa?", RISP_ODESSA_SENZA)
    assert "non vuol dire che non ci sia nessuna radio" in nuovo
    assert "ponte radio possono mancare" in nuovo
    assert v7.rete_mesh(_messaggi("quanti nodi Meshtastic ci sono intorno a Odessa?", ODESSA),
                        "quanti nodi Meshtastic ci sono intorno a Odessa?", RISP_ODESSA_COL) == RISP_ODESSA_COL


def test_domanda_in_inglese_non_appendere_frasi_italiane():
    dom = "which Meshtastic nodes are near Kyiv?"
    assert v7.rete_mesh(_messaggi(dom, KIEV), dom, RISP_KIEV_SENZA_CAVEAT) == RISP_KIEV_SENZA_CAVEAT


def test_senza_esito_mesh_non_tocca_niente():
    assert v7.rete_mesh(_messaggi(DOM_IT, {"da_dire": KIEV["da_dire"], "raggio_km": 50, "centro": "30,47"}),
                        DOM_IT, RISP_KIEV_SENZA_CAVEAT) == RISP_KIEV_SENZA_CAVEAT  # osint_intorno: niente `ponte`
    assert v7.rete_mesh([], DOM_IT, RISP_KIEV_SENZA_CAVEAT) == RISP_KIEV_SENZA_CAVEAT


def test_rete_esiti_la_accende_solo_col_flag_mesh():
    fl = {"ricette", "strumenti", "mesh"}
    assert "possono essere spenti adesso." in v7.rete_esiti(_messaggi(DOM_IT, KIEV), DOM_IT,
                                                            RISP_KIEV_SENZA_CAVEAT, fl)
    assert v7.rete_esiti(_messaggi(DOM_IT, KIEV), DOM_IT, RISP_KIEV_SENZA_CAVEAT, fl - {"mesh"}) == RISP_KIEV_SENZA_CAVEAT


def test_ricetta_mesh2_chiede_i_caveat_alla_lettera():
    t = " ".join(v7.RICETTA_MESH2.split())
    assert "say them verbatim (translated)" in t
    assert "'possono essere spenti adesso' when public-map nodes are listed" in t
    assert "'non vuol dire che non ci sia nessuna radio' when the count is 0" in t
