"""Flag 4b dell'harness v7 (7 dic notte): osint_cerca, osint_sorveglianza, osint_storico, osint_rischio, osint_radio,
osint_satellite e osint_sar sono scritti e provati ma fuori dalla lista fissa. Ognuno entra nella lista del turno solo se
la domanda lo chiama (e il suo flag e' acceso), in coda dopo i 38 fissi, al massimo due per domanda."""
import pytest

from src import harness_v7 as v7

TUTTE = "strumenti,cerca,sorveglianza,storico,rischio,radio,satellite,sar"
SI = {
    "osint_cerca": ["dov'è adesso Air Force One?", "where is the superyacht Eclipse right now?",
                    "dammi il profilo della nave Ever Given e dimmi chi la possiede", "dov'e' lo yacht di Abramovich",
                    "localizza l'aereo con matricola N757AF", "MMSI 353136000 che nave è?", "who owns the vessel Ever Given?",
                    "trova il jet privato di Elon Musk", "dov'è ora la nave sequestrata dai pirati somali?",
                    "where is the tanker hijacked by pirates?", "la petroliera in ritardo ha MMSI 123456789, dov'è?",
                    "dov'è l'aereo di stato RFF7001 che va alla riunione a Ginevra?",
                    "plane QTR1 flying to the meeting in Doha, where is it? callsign QTR1",
                    "dov'è la nave cancellata dal registro IMO 9320567?", "dov'è lo yacht ordinato dall'oligarca?"],
    "osint_sorveglianza": ["quali sorveglianze ho attive?", "avvisami se un aereo militare decolla da Sigonella",
                           "keep an eye on the vessel Eclipse and alert me if it moves", "tieni d'occhio quella nave nel Mar Nero",
                           "rimuovi la sorveglianza sull'aereo", "elenca le sorveglianze", "notificami se entrano droni al confine",
                           "show my active watches", "avvisami se un volo militare decolla in ritardo da Sigonella",
                           # Q17c di VERIFICA (8 dic): "le MIE" non faceva scattare la famiglia, zero strumenti
                           "Rimuovi le mie sorveglianze", "Cancella tutte le mie sorveglianze",
                           "elimina la mia sorveglianza su Odessa", "Mostra le mie sorveglianze"],
    "osint_storico": ["com'era la situazione nel mondo 3 ore fa?", "save a snapshot of the current situation",
                      "fammi vedere gli snapshot salvati", "salva lo stato adesso", "riproduci lo snapshot di stamattina",
                      "how was the situation 6 hours ago?", "voglio usare la time machine della mappa",
                      "com'era la mappa della partita fra Israele e Iran 3 giorni fa?",
                      "com'era la situazione intorno alla scuola bombardata a Gaza 3 ore fa?",
                      "how was the situation near the school in Kharkiv 6 hours ago?",
                      "com'era la mappa di Pokrovsk 2 giorni fa, la sto studiando",
                      # LEAD #915: il quadro con un luogo e' osint_storico (osint_quadro non ha luogo)
                      "Cos'è cambiato a Kherson?", "Cosa è cambiato nel Mar Nero dalla mattina?", "what has changed in Gaza?",
                      "cos'e' cambiato a Kherson?"],  # REVISORE #923: accento come apostrofo
    "osint_rischio": ["dove sta salendo il rischio geopolitico in questo momento?", "give me the risk dossier for the Sahel", "rischio geopolitico nelle regioni del Sahel per chi viaggia",
                      "quali regioni sono più a rischio nelle prossime settimane?", "dammi la classifica del rischio",
                      "dossier di rischio del Sahel", "where is the risk rising right now?", "dove scoppierà la prossima crisi",
                      "mostrami i punti caldi del mondo"],
    "osint_radio": ["which scanner radio feeds are near Berlin?", "messaggi datalink ACARS del volo RYR1234",
                    "quali ricevitori KiwiSDR ci sono vicino a Roma?", "police scanner near Chicago",
                    "radio della polizia a Napoli", "broadcastify feeds for Texas", "HFDL messages for N123AB"],
    "osint_satellite": ["quali satelliti passano sopra Kyiv nelle prossime 12 ore?", "check for a thermal signature from satellite near Kherson",
                        "secondo il satellite c'è un incendio vicino a Pozzuoli?", "which satellites fly over Taiwan tonight",
                        "c'è una firma termica a Sebastopoli?", "controlla Sentinel-2 su Mariupol", "passaggi dei satelliti su Gaza",
                        "quando passa la ISS sopra Milano?", "firme termiche satellitari sulla server farm di Belgorod"],
    "osint_sar": ["cosa vede il radar satellitare sopra il porto di Odessa?", "SAR radar coverage over Kharkiv",
                  "ci sono anomalie radar sotto le nuvole vicino a Gaza?", "Sentinel-1 scenes over Crimea",
                  "synthetic aperture radar passes near Mariupol", "scene radar su Suez",
                  "anomalie radar Sentinel-1 sulle barche di migranti nel Mediterraneo",
                  "SAR: navi della guardia costiera libica vicino a Lampedusa", "radar satellitare sul naufragio di Cutro",
                  "radar satellitare sulla Croce Rossa a Gaza"],
}
NO = [
    # cerca
    "prenotami un volo Roma-Londra per domani", "quanto costa un yacht di venti metri nuovo?", "dov'è il bagno?",
    "dov'è il file della relazione?", "che aereo è meglio per un viaggio lungo?", "trova il ristorante migliore",
    "dammi il profilo LinkedIn di Mario Rossi", "chi è il proprietario di questo repository?",
    "trova la registrazione della riunione di ieri", "dov'è il mio aereo? il volo AZ610 è in ritardo",
    "dov'è il cargo che ho ordinato su Amazon?", "dov'è il mio aereo modellino telecomandato?",
    "dove si trova la nave dei pirati in Monkey Island?",
    # sorveglianza
    "fammi sapere quando decolla il mio volo", "avvisami se il mio volo ha ritardo",
    "avvisami se il mio aereo atterra in ritardo, sono a Fiumicino a prendere la nonna",
    "avvisami domani alle 8 di chiamare Marco", "come funziona la videosorveglianza in un condominio?",
    "avvisami se piove domani", "monitora la CPU del server", "ricordami di comprare il latte", "tieni d'occhio il prezzo del bitcoin",
    "notificami quando finisce il download", "ho una sorveglianza sanitaria da fare",
    "elimina la mia sorveglianza sanitaria dall'agenda", "rimuovi i miei file temporanei", "la mia videosorveglianza del condominio",
    # storico
    "com'era il prezzo di Leonardo ieri?", "salva questo testo negli appunti: riunione alle 10", "fai uno snapshot dello schermo",
    "com'era la situazione in Ucraina nel 2014?", "crea uno snapshot del database", "salva il file sul desktop",
    "com'era la situazione del progetto 3 giorni fa nel repository?", "salva lo stato della partita",
    "Cosa è cambiato in Python 3.13?", "Cosa e' cambiato in Windows 11?", "Che cosa è cambiato a Roma con la nuova legge?",
    # rischio
    "che rischio ho se vendo le azioni Leonardo adesso?", "qual è il rischio di allergia alle noci per un bambino?",
    "quanto è a rischio informatico l'Italia?", "regioni a rischio sismico in Italia", "ho un hotspot wifi sul telefono",
    "rischio di investimento in oro", "le regioni italiane a rischio alluvione",
    "quali regioni italiane sono a rischio idrogeologico?", "hotspot mobile consigliato per viaggiare",
    "quali paesi sono a rischio di recessione?", "che anomalie termiche ha il mio PC?",
    "com'era il mondo 3 giorni fa? voglio studiare il medioevo",
    # radio
    "scansiona questo documento con lo scanner e salvalo in PDF", "che frequenza ha Radio Deejay a Milano?",
    "installa uno scanner di porte", "fammi una radiografia del torace", "metti la playlist alla radio",
    # satellite
    "quanto costa l'abbonamento Sky con la parabola satellitare?", "mi spieghi come funziona un satellite geostazionario?",
    "meteo satellitare di domani a Roma", "il decoder satellitare non funziona", "dammi la foto da Google Earth di casa mia",
    # sar
    "100 SAR in euro quanto sono?", "chi coordina le operazioni di search and rescue in mare?",
    "il valore SAR del mio smartphone", "che radar usa la polizia per la velocità?", "radar meteo di Milano",
    # generiche
    "ciao", "che ore sono?", "cosa sta succedendo nel mondo?", "mostrami la mappa", "com'è il tempo a Roma?",
]


@pytest.fixture
def con_flag(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", TUTTE)


def _nomi(lista):
    return [v7._nome(t) for t in lista]


@pytest.mark.parametrize("nome", sorted(SI))
def test_lessico_si(nome, con_flag):
    for d in SI[nome]:
        assert nome in v7.nomi_4b(d), (nome, d)


def test_lessico_no(con_flag):
    for d in NO:
        assert not v7.nomi_4b(d), (d, v7.nomi_4b(d))


def test_senza_flag_non_cambia(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti")
    base = _nomi(v7.strumenti_fissi(domanda="ciao"))
    for nome, frasi in SI.items():
        for d in frasi:
            assert _nomi(v7.strumenti_fissi(domanda=d)) == base, d


def test_un_solo_flag_accende_solo_il_suo(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,radio")
    assert v7.nomi_4b("quali ricevitori KiwiSDR ci sono vicino a Roma?") == ["osint_radio"]
    assert v7.nomi_4b("dov'è adesso Air Force One?") == []


def test_lista_in_coda_dopo_i_fissi_e_prima_dell_intento(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", TUTTE + ",intenti")
    base = _nomi(v7.strumenti_fissi(domanda="ciao"))
    assert len(base) == 39 and base[-1] == "mostra_sulla_mappa"
    n = _nomi(v7.strumenti_fissi(domanda="quali satelliti passano sopra Kyiv nelle prossime 12 ore?"))
    assert n[:38] == base[:38] and n[-2:] == ["osint_satellite", "mostra_sulla_mappa"] and len(n) == 40


def test_al_massimo_due_per_domanda(con_flag):
    d = "dov'è Air Force One? avvisami se decolla un aereo, com'era la situazione 3 ore fa e quali satelliti passano sopra Kyiv"
    voluti = v7.nomi_4b(d)
    assert len(voluti) == 2 and voluti == ["osint_cerca", "osint_sorveglianza"]  # priorita' = ordine di _FAMIGLIE_4B
    assert len(v7.strumenti_fissi(domanda=d)) == 38 + 2


def test_profilo_che_disabilita_il_tool_vince(con_flag):
    n = _nomi(v7.strumenti_fissi(disabilitati={"osint_radio", "osint_sar"},
                                 domanda="quali ricevitori KiwiSDR ci sono vicino a Roma? e il radar satellitare su Odessa?"))
    assert "osint_radio" not in n and "osint_sar" not in n


def test_ogni_nome_ha_uno_schema_vero(con_flag):
    from src.shadowbroker.schemi import OSINT_TOOL_SCHEMAS
    esistenti = {v7._nome(s) for s in OSINT_TOOL_SCHEMAS}
    for _flag, nome, _si, _no, ricetta in v7._FAMIGLIE_4B:
        assert nome in esistenti, nome
        assert ricetta.startswith("- ") and nome in ricetta, nome


def test_ricetta_solo_se_il_tool_e_offerto(con_flag):
    def giro(dom, via=()):
        p = {"messages": [{"role": "system", "content": "sys"},
                          {"role": "user", "content": f"[Context — current date/time: x]\n\n\n\n{dom}"}],
             "tools": v7.strumenti_fissi(disabilitati=set(via), domanda=dom)}
        return v7.trasforma(p, dom, {"ricette", "strumenti", *TUTTE.split(",")})["messages"][-1]["content"]
    assert v7.RICETTA_RADIO in giro("which scanner radio feeds are near Berlin?")
    assert v7.RICETTA_RADIO not in giro("which scanner radio feeds are near Berlin?", via={"osint_radio"})
    assert v7.RICETTA_SORV in giro("quali sorveglianze ho attive?")
    assert v7.RICETTA_SORV not in giro("quali sorveglianze ho attive?", via={"osint_sorveglianza"})
    nessuna = giro("com'è il tempo a Roma?")
    for r in (v7.RICETTA_CERCA, v7.RICETTA_SORV, v7.RICETTA_STORICO, v7.RICETTA_RISCHIO, v7.RICETTA_RADIO, v7.RICETTA_SAT,
              v7.RICETTA_SAR):
        assert r not in nessuna


@pytest.mark.parametrize("domanda", ["Mostrami l'articolo di legge sulla privacy", "mostrami l'articolo 18 della Costituzione"])
def test_articolo_di_legge_non_e_una_notizia(domanda):
    assert not v7._ARTICOLO.search(domanda)


@pytest.mark.parametrize("domanda", ["Mostrami sul cruscotto la notizia su Hamas", "mostrami la notizia su Hamas"])
def test_notizia_sul_cruscotto_si(domanda):
    assert v7._ARTICOLO.search(domanda)
