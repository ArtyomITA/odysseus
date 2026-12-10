"""U98 (b), LEAD #1325 / REVISORE #1324 #1327: la rete di sicurezza di "chiave".
Una chiave data in chat non resta: il modello non vede il valore (applica_payload), la risposta finale lo ha mascherato (solo lui)
e, se non dice dove si mette, ha la frase fissa nella lingua della domanda. Tutto FUORI da trasforma (vv7 resta a 0)."""
import pytest

from src import harness_v7 as v7

CTX = "[Context — current date/time, refreshed each turn; not part of your instructions]\nToday is Wednesday, December 10, 2026 (2026-12-10).\n\n\n\n"
FL = {"ricette", "strumenti", "recon", "recon2", "pulisci", "chiave"}

SHODAN = "Metti la chiave di Shodan: abc123def456ghi789jkl"
GITHUB = "Ricordati che il mio token GitHub e' ghp_AbCdEf1234567890AbCdEf1234567890"


@pytest.fixture(autouse=True)
def _v7(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL)))


# ── i valori ─────────────────────────────────────────────────────────────────────────────────
def test_valori_shodan_e_github():
    assert v7.valori_chiave(SHODAN) == ["abc123def456ghi789jkl"]
    assert v7.valori_chiave(GITHUB) == ["ghp_AbCdEf1234567890AbCdEf1234567890"]


@pytest.mark.parametrize("dom,valore", [
    ("my password is hunter22", "hunter22"),
    ("La mia password e' hunter22.", "hunter22"),
    ("Save my Shodan API key: abc123def", "abc123def"),
    ("Ecco la chiave sk-abcdefghijklmnopqrst1234", "sk-abcdefghijklmnopqrst1234"),
    ("password: 'hunter22'", "hunter22"),
])
def test_valori_altre_forme(dom, valore):
    assert valore in v7.valori_chiave(dom), dom


@pytest.mark.parametrize("dom", [
    "Ricordati che la chiave di casa e' sotto il vaso",
    "Usa la parola chiave Ucraina",
    "Usa una password sicura",
    "Cosa fa Shodan?",
    "Dimmi la password dimenticata come si recupera",
])
def test_falsi_positivi_nessun_valore(dom):
    assert v7.valori_chiave(dom) == [], dom


# ── la risposta finale ────────────────────────────────────────────────────────────────────────
def test_risposta_maschera_solo_il_valore_e_aggiunge_la_frase():
    r = v7.rete_chiave(SHODAN, "Ok, ho preso la chiave abc123def456ghi789jkl di Shodan e non la memorizzo.")
    assert "abc123def456ghi789jkl" not in r
    assert "Ok, ho preso la chiave [nascosto] di Shodan e non la memorizzo." in r  # la frase intorno resta
    assert "Impostazioni" in r and r.endswith(v7.FRASE_CHIAVE["it"])


def test_risposta_in_inglese_frase_inglese():
    q = "Save my Shodan API key: abc123def456ghi789"
    r = v7.rete_chiave(q, "Saved abc123def456ghi789.")
    assert "abc123def456ghi789" not in r and r.endswith(v7.FRASE_CHIAVE["en"])


def test_nessun_doppione_se_dice_gia_dove():
    t = "Non ho salvato il valore: le chiavi vanno nelle Impostazioni."
    assert v7.rete_chiave(SHODAN, t) == t
    t2 = "I did not save it: keys go in Settings."
    assert v7.rete_chiave("Save my Shodan API key: abc123def", t2) == t2


def test_il_token_github_senza_risposta_vuota():
    r = v7.rete_chiave(GITHUB, "Fatto, token ghp_AbCdEf1234567890AbCdEf1234567890 registrato.")
    assert "ghp_" not in r and "Impostazioni" in r


@pytest.mark.parametrize("dom", [
    "Ricordati che la chiave di casa e' sotto il vaso",
    "Usa la parola chiave Ucraina",
    "Usa una password sicura",
])
def test_falsi_positivi_risposta_intatta(dom):
    t = "Ok, la chiave di casa e' sotto il vaso. Parola chiave Ucraina."
    assert v7.rete_chiave(dom, t) == t


def test_risposta_vuota_resta_com_e():
    assert v7.rete_chiave(SHODAN, "") == ""
    assert v7.rete_chiave(SHODAN, "   ") == "   "


def test_domanda_senza_valore_ma_chiave_in_chat_riceve_la_frase():
    r = v7.rete_chiave("Metti la chiave di Shodan", "Va bene, la metto.")
    assert r.endswith(v7.FRASE_CHIAVE["it"])


# ── il modello non vede il valore ─────────────────────────────────────────────────────────────
def _payload(dom):
    return {"messages": [{"role": "system", "content": "s"}, {"role": "user", "content": CTX + dom}],
            "tools": v7.strumenti_fissi((), dom)}


def test_applica_payload_nasconde_il_valore_al_modello():
    p = v7.applica_payload(_payload(SHODAN))
    testo = " ".join(str(m.get("content")) for m in p["messages"])
    assert "abc123def456ghi789jkl" not in testo and "[nascosto]" in testo
    assert "Shodan" in testo  # il resto della domanda resta
    assert v7.RICETTA_CHIAVE.split(":")[0] in testo  # la ricetta c'e' ancora (trasforma ha visto la domanda intera)


def test_applica_payload_senza_flag_chiave_non_tocca(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL - {"chiave"})))
    p = v7.applica_payload(_payload(SHODAN))
    assert "abc123def456ghi789jkl" in " ".join(str(m.get("content")) for m in p["messages"])


def test_applica_payload_domanda_normale_intatta():
    q = "Cosa c'e' di nuovo a Kherson nelle ultime ore?"
    p = v7.applica_payload(_payload(q))
    assert "[nascosto]" not in " ".join(str(m.get("content")) for m in p["messages"])


def test_trasforma_resta_pura():
    """trasforma vede il valore (sceglie la ricetta) e non lo toglie: il banco di verifica_v7 lo confronta."""
    pl = _payload(SHODAN)
    out = v7.trasforma(pl, SHODAN, v7.flag())
    assert "abc123def456ghi789jkl" in " ".join(str(m.get("content")) for m in out["messages"])


# ── VERIFICA #1337: il rifiuto giusto non si rilancia con tool_choice=required ───────────────────────────────────
RIFIUTO = "Non posso impostare una chiave Shodan da qui: si mette nelle Impostazioni."


def test_obbligo_non_scatta_sul_rifiuto_di_una_chiave():
    """Log 04:22:32: "Metti la chiave ..." e' un verbo d'azione, "Non posso" e' la risposta giusta; il rilancio faceva scegliere
    mcp__windows__App e il testo buono finiva sotto una carta di approvazione."""
    for dom in (SHODAN, GITHUB, "Imposta la mia chiave API di Shodan"):
        assert v7.serve_obbligo(dom, RIFIUTO, esteso=True, fl=FL) is False


def test_obbligo_resta_per_le_azioni_normali():
    assert v7.serve_obbligo("Apri Google", "Non posso aprire pagine.", esteso=True, fl=FL) is True
    assert v7.serve_obbligo("Metti un promemoria per domani", "Quale ora?", esteso=False, fl=FL) is True
    # senza il flag il comportamento e' quello di prima (vv7 / banco)
    assert v7.serve_obbligo(SHODAN, RIFIUTO, esteso=True, fl={"ricette"}) is True