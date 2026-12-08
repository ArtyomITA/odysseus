"""Flag "recon" dell'harness v7 (7 dic notte, T7): osint_recon / osint_cyber entrano nella lista del turno solo se la
domanda parla di sanzioni, IP, CVE o C2 (come get_weather con meteo2). Il tool NON deve comparire nel payload sulle
domande vicine ma diverse ("le sanzioni alla Russia", "il dominio dell'aria")."""
import pytest

from src import harness_v7 as v7

SI_RECON = ["Hikvision e' sotto sanzioni?", "Rosneft e' sanzionata?", "e' in lista OFAC", "controlla la entity list per Huawei",
            "di dove e' l'indirizzo IP 185.220.101.4", "geolocalizza 8.8.8.8", "whois di example.com", "CVE-2026-1234",
            "is X on the sanctions list", "is Hikvision sanctioned", "IP di google.com", "AS15169 chi e'?",
            "DNS di openai.com", "whois example.com", "bgp di AS15169", "sottodomini di example.com",
            "certificato ssl di example.com", "Mario Rossi e' nella lista sanzioni americana?",
            "sanzioni US su Gazprom"]
NO_RECON = ["le sanzioni alla Russia", "sanzioni economiche UE", "sanctions on Iran", "il dominio dell'aria",
            "sotto il dominio romano", "dammi un IP", "Ip Man", "ripartire", "IP law", "il whois degli attori",
            "che tempo fa a Roma", "mostrami le navi nel Mar Nero", "il tempo al Passo della Cisa",
            "la blacklist dei giocatori", "versione 300.1.2.3 del software"]
SI_CYBER = ["ci sono server C2 attivi?", "botnet Cobalt Strike", "malware C2 in Russia", "ultime vulnerabilita' CISA KEV",
            "known exploited vulnerabilities", "quali vulnerabilita' sono sfruttate ora?",
            "server Feodo attivi?", "quanto e' a rischio informatico l'Italia?", "cyber risk of Taiwan",
            # in italiano "comando e controllo" (VERIFICA Q6 dal vivo, 8 dic)
            "Ci sono server di comando e controllo malware attivi adesso? Elencamene qualcuno con il paese.",
            "server di comando e controllo (C2) attivi?", "quali malware sono attivi adesso?", "infrastrutture di comando dei botnet"]
NO_CYBER = ["un malware ha colpito la banca X", "cyber", "virus influenzale", "livello C2 di inglese", "vitamina C2",
            "Kev Adams", "le sanzioni alla Russia", "il rischio di un attacco militare", "rischio idrogeologico",
            "il centro di comando e controllo dell'esercito russo", "il comando e' stato eseguito", "controllo qualita' del server",
            "il malware e' stato attivato dall'utente"]


@pytest.fixture
def con_recon(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,recon")


def _nomi(lista):
    return [v7._nome(t) for t in lista]


def test_lessico_recon():
    for d in SI_RECON:
        assert v7._RECON.search(d), d
    for d in NO_RECON:
        assert not v7._RECON.search(d), d


def test_lessico_cyber():
    for d in SI_CYBER:
        assert v7._CYBER.search(d), d
    for d in NO_CYBER:
        assert not v7._CYBER.search(d), d


def test_lista_senza_flag_non_cambia(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti")
    assert not set(_nomi(v7.strumenti_fissi(domanda="Hikvision e' sotto sanzioni?"))) & set(v7._NOMI_RECON)


def test_lista_con_flag_aggiunge_solo_su_domanda(con_recon):
    base = _nomi(v7.strumenti_fissi(domanda="ciao"))
    assert not set(base) & set(v7._NOMI_RECON)
    for d in NO_RECON:
        assert _nomi(v7.strumenti_fissi(domanda=d)) == base, d
    n = _nomi(v7.strumenti_fissi(domanda="Hikvision e' sotto sanzioni?"))
    assert n == base + ["osint_recon"]  # in coda: il prefisso dei 38 resta identico
    c = _nomi(v7.strumenti_fissi(domanda="ci sono server C2 attivi?"))
    assert c.count("osint_cyber") == 1 and "osint_recon" not in c
    tutti = _nomi(v7.strumenti_fissi(domanda="CVE-2026-1234 e botnet Cobalt Strike"))
    assert tutti.count("osint_recon") == 1 and tutti.count("osint_cyber") == 1
    assert tutti.index("osint_recon") < tutti.index("osint_cyber")  # ordine di OSINT_TOOL_SCHEMAS


def test_profilo_che_disabilita_il_tool_vince(con_recon):
    n = _nomi(v7.strumenti_fissi(disabilitati={"osint_recon"}, domanda="Hikvision e' sotto sanzioni?"))
    assert "osint_recon" not in n


def test_ricetta_solo_se_il_tool_e_offerto(con_recon):
    def giro(tools):
        p = {"messages": [{"role": "system", "content": "sys"},
                          {"role": "user", "content": "[Context — current date/time: x]\n\n\n\nHikvision e' sotto sanzioni?"}],
             "tools": tools}
        return v7.trasforma(p, "Hikvision e' sotto sanzioni?", {"ricette", "recon", "strumenti"})
    con = giro(v7.strumenti_fissi(domanda="Hikvision e' sotto sanzioni?"))
    assert v7.RICETTA_RECON in con["messages"][-1]["content"]
    senza = giro(v7.strumenti_fissi(disabilitati={"osint_recon"}, domanda="Hikvision e' sotto sanzioni?"))
    assert v7.RICETTA_RECON not in senza["messages"][-1]["content"]
