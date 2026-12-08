# instrada2 (S1 di FABLE-VERIFICA): frasi etichettate per l'instradatore a famiglie.
# Etichetta = "primaria|alternativa|..." (classi = strumenti di coda senza "osint_"; "nessuna" = bastano i fissi).
# Fonti: banco U (VERIFICA), criteri LOTTO 1 (casa dal PIANO 5.1), PARTE A (3 frasi per riga, PIANO 5.10),
# A.15 di MAPPA-FUNZIONI, frasi di Adrian, casi.py (gruppi 4b, trappole, e le 59 congelate come "nessuna").
# Uso: python dati.py  -> scrive frasi.json accanto (testo, etichetta, fonte, gruppo per la convalida a 5).
import json, os, re, sys

VER = "D:/assistenteeee/.chatroom/upstream-notte/scratch/VERIFICA"
CASI_DIR = "D:/assistenteeee/scripts/banco-vero"
QUI = os.path.dirname(os.path.abspath(__file__))

CLASSI = ["nessuna", "vista", "cerca", "sorveglianza", "storico", "rischio", "radio", "satellite", "sar", "recon", "cyber",
          "telecamere", "percorso", "articolo", "segni", "quadro", "infonet", "mesh"]
CONGELATE = ("vere", "nuove", "en", "gemelle", "base", "turni", "attese")  # le 59 del banco di regressione

U = {  # dal comando atteso del banco comune e dalla casa del PIANO 5.1
    "U1": "nessuna", "U2": "quadro", "U3": "nessuna", "U4": "nessuna", "U5": "quadro", "U6": "quadro", "U7": "quadro",
    "U8": "cerca", "U9": "cerca", "U10": "recon", "U11": "recon", "U12": "recon", "U13": "recon", "U14": "recon",
    "U15": "recon", "U16": "nessuna", "U17": "nessuna", "U18": "vista", "U19": "nessuna|vista|cerca", "U20": "segni",
    "U21": "nessuna", "U22": "satellite", "U23": "sorveglianza", "U24": "sorveglianza", "U25": "storico",
    "U26": "quadro|storico", "U27": "telecamere", "U28": "telecamere|percorso", "U29": "percorso", "U30": "percorso",
    "U31": "cerca", "U32": "radio", "U33": "radio", "U34": "radio", "U35": "radio", "U36": "mesh", "U37": "mesh",
    "U38": "infonet", "U39": "infonet", "U40": "nessuna", "U41": "segni", "U42": "cerca", "U43": "segni", "U44": "radio",
    "U45": "rischio", "U46": "rischio", "U47": "rischio", "U48": "infonet", "U49": "recon|nessuna", "U50": "nessuna",
    "U51": "quadro", "U52": "sar|vista", "U53": "nessuna", "U54": "cerca", "U55": "storico", "U56": "infonet",
    "U57": "segni", "U58": "segni", "U59": "segni", "U60": "segni", "U61": "infonet", "U62": "segni", "U63": "segni",
    "U64": "sar", "U65": "infonet", "U66": "satellite", "U67": "segni", "U68": "sar", "U69": "sar", "U70": "sar",
    "U71": "sar", "U72": "storico", "U73": "sorveglianza", "U74": "sorveglianza", "U75": "sorveglianza",
    "U76": "nessuna", "U77": "nessuna", "U78": "nessuna", "U79": "articolo", "U80": "cerca", "U81": "nessuna",
    "U82": "sar", "U83": "sar", "U84": "sar", "U85": "sar", "U86": "sar", "U87": "nessuna", "U88": "rischio",
    "U89": "nessuna", "U90": "nessuna", "U91": "rischio", "U92": "rischio", "U93": "sorveglianza", "U94": "nessuna"}

CASA_CMD = {  # PIANO 5.1: comando del canale -> famiglia
    "brief_area": "nessuna", "entities_near": "nessuna|vista|cerca", "search_news": "nessuna", "route_query": "nessuna",
    "find_entity": "cerca", "get_entity_trail": "cerca", "search_telemetry": "cerca",
    "what_changed": "quadro|storico", "run_playbook": "quadro", "get_correlations": "quadro", "get_fetch_health": "quadro",
    "get_prediction_markets": "quadro", "show_satellite": "satellite", "show_sentinel": "satellite",
    "add_watch": "sorveglianza", "timemachine_config": "storico", "get_sigint_totals": "radio",
    "osint_tools": "recon|nessuna", "osint_sweep": "recon"}
for _c in ("gt_backtest", "gt_micro_rolling", "gt_risk_heatmap", "gt_rolling_backtest", "gt_rolling_freeze",
           "gt_rolling_label"):
    CASA_CMD[_c] = "rischio"
CASA_CMD["sar_pin_click"] = CASA_CMD["sar_pin_from_anomaly"] = "sar"
for _c in ("get_layers", "get_ai_pins", "place_pin", "delete_pin", "create_layer", "inject_data", "update_layer",
           "delete_layer", "refresh_feed", "clear_analysis_zones"):
    CASA_CMD[_c] = "segni"
for _c in ("infonet_status", "list_gates", "read_gate_messages", "poll_dms", "ensure_infonet_ready", "join_infonet_swarm",
           "post_gate_message", "cast_vote", "send_dm"):
    CASA_CMD[_c] = "infonet"

N = "nessuna"
A = {  # PARTE A: una etichetta per riga o una per frase (stesso ordine di "q")
    "A-01": "segni", "A-02": "segni", "A-03": "segni", "A-04": "segni", "A-05": N, "A-06": [N + "|vista", N, N],
    "A-07": "satellite", "A-08": "satellite", "A-09": N, "A-10": "sar", "A-11": "sar", "A-12": "satellite",
    "A-13": "recon", "A-14": "recon", "A-15": "recon", "A-16": "recon", "A-17": "recon", "A-18": "recon",
    "A-19": "recon", "A-20": "cerca|recon", "A-21": N, "A-22": ["telecamere|recon", "recon", "radio|mesh|recon"],
    "A-25": N, "A-26": "cyber", "A-27": "cyber", "A-28": "percorso", "A-29": "percorso", "A-30": "percorso",
    "A-31": "percorso", "A-32": "percorso|telecamere", "A-33": "percorso", "A-34": "percorso", "A-35": N,
    "A-36": "mesh", "A-37": "mesh", "A-38": "mesh", "A-39": N, "A-40": "mesh", "A-41": "mesh", "A-42": "mesh|radio",
    "A-43": "mesh|radio", "A-44": N, "A-45": "radio", "A-46": "infonet", "A-47": N, "A-48": "infonet", "A-49": N,
    "A-51": "quadro", "A-52": "infonet", "A-53": "radio", "A-54": "radio", "A-55": "radio", "A-56": "radio",
    "A-57": "telecamere", "A-58": "telecamere", "A-59": "telecamere", "A-60": "telecamere", "A-61": "telecamere",
    "A-62": "telecamere", "A-63": "telecamere", "A-64": "telecamere", "A-65": N, "A-66": N, "A-67": "storico",
    "A-68": "storico", "A-69": N, "A-70": [N, N, "articolo"], "A-71": N + "|quadro", "A-72": "quadro",
    "A-73": [N + "|vista", "satellite", N], "A-74": ["rischio", "rischio", N + "|rischio"], "A-75": N, "A-77": "cerca",
    "A-78": N, "A-79": N, "A-80": N, "A-81": N, "A-82": N, "A-83": "quadro|nessuna", "A-84": N, "A-85": N,
    "A-86": "cerca", "A-87": ["cerca|nessuna", N, N], "A-88": "satellite", "A-89": "satellite", "A-90": N,
    "A-91": "sar", "A-92": N, "A-93": N, "A-94": "recon", "A-95": "radio", "A-96": ["mesh|radio", "mesh", "mesh"],
    "A-97": N, "A-98": N, "A-99": N, "A-100": N, "A-101": [N, N, N + "|satellite"], "A-102": N,
    "A-103": "percorso|nessuna", "A-104": N, "A-105": "segni", "A-106": N, "A-107": "vista", "A-108": "vista",
    "A-109": N, "A-110": N, "A-111": N, "A-112": N, "A-113": N, "A-114": N + "|cerca", "A-115": "satellite",
    "A-116": "articolo", "A-117": "vista", "A-118": ["mesh", "telecamere", "storico"]}

A15 = [("quante antenne ci sono a Roma?", "radio|mesh"), ("connettimi alla prima", N + "|mesh|radio|telecamere"),
       ("telecamere piu' vicine", "telecamere"), ("cosa e' successo qui?", "vista|nessuna"),
       ("cosa sto guardando?", "vista"), ("portami a Kherson", N), ("zoom su Roma", N),
       ("mostrami solo i voli militari", N), ("segnami quelli", N), ("togli tutto, com'era prima", N),
       ("segna qui un posto di blocco", N + "|segni"), ("com'e' la strada da Roma a Napoli?", "percorso"),
       ("che aereo e' quello?", N + "|cerca|vista"), ("fammi vedere dall'alto", "satellite"),
       ("com'e' adesso il porto?", "satellite|telecamere|nessuna"), ("salvami la mappa", "vista|storico"),
       ("mandami uno screenshot", "vista|nessuna"), ("chi e' questo IP?", "recon"),
       ("questa societa' e' sanzionata?", "recon"), ("c'e' stato un terremoto?", N), ("incendi in zona", N),
       ("c'e' internet in Ucraina?", N + "|cyber"), ("com'era ieri?", "storico"), ("tienimi d'occhio X", "sorveglianza"),
       ("manda un messaggio a Marco", N + "|infonet|mesh"), ("scrivi in chat", N + "|infonet|mesh")]

ADRIAN = [("Che cos'è successo qua?", "vista|nessuna"), ("Quali sono gli ultimi incidenti nel mondo?", N),
          ("quante antenne ci stanno in questa zona qua, tipo a Roma?", "radio|mesh"),
          ("Qual è l'antenna più vicino a me?", "radio|mesh"), ("Ti puoi connettere a questa antenna?", "mesh|radio"),
          ("Connettimi a questa antenna", "mesh|radio"), ("disconnettimi da questa antenna", "mesh|radio"),
          ("fammi l'elenco delle antenne vicino a Roma e connettimi alla prima", "radio|mesh"),
          ("Disconnettimi dalla prima e connettimi alla seconda", "mesh|radio"),
          ("dove sono concentrate le 20.000 videocamere?", "telecamere"),
          ("quali sono le videocamere più vicine dentro l'Italia?", "telecamere"),
          ("incidente successo qua, mettimelo sulla mappa", "vista|segni|nessuna"), ("aprimi il desktop", N),
          ("aprimi Chrome", N), ("mettimi questo sito", N), ("torna indietro", N), ("aprimi una nuova finestra", N),
          ("prendi informazioni su questo sito", "recon"), ("prendi informazioni su questo IP 8.8.8.8", "recon"),
          ("fatti uno screenshot della mappa", "vista"), ("fatti uno screenshot delle videocamere", "telecamere|vista"),
          ("senti su questa radio qua", "radio"), ("senti sulle radio in zona e dimmi ognuna di che cosa sta parlando", "radio"),
          ("sentimi tutte le radio in questa zona", "radio"), ("sì, senti e dimmi di che cosa parlano", N + "|radio"),
          ("la seconda", N), ("sì", N), ("confermo", N), ("e a Napoli?", N),
          ("ascolta le radio della zona, quelle dei radioamatori", "radio"), ("cosa dice la mesh?", "mesh"),
          ("com'era ieri?", "storico"), ("fammi vedere dall'alto", "satellite"), ("tienimi d'occhio Taiwan", "sorveglianza")]

# Seguiti: frasi che senza il turno prima non dicono la famiglia (le prende S2, famiglie vive dalla storia).
# Misurate a parte, non tolte dal banco.
SEGUITO = {"E vicino a Odessa ce ne sono?", "Dove e' stata?", "Che discussioni ci sono?", "Ho messaggi?", "Vota si'",
           "Togli tutto", "Collegati", "Aggiorna", "Cos'e' quel punto rosso?", "E' cambiato qualcosa?",
           "togli l'area di prima", "quanto ci metto?", "c'e' qualcuno in rete?", "collegami alla prima",
           "manda un messaggio", "silenzia questo", "dove si trova chi ha scritto?", "chi e' quel nodo?", "e' attivo?",
           "quanta batteria ha?", "probabilita' che...", "metti quella sullo schermo", "fammi vedere questa",
           "aprimi la prima", "fammi vedere quella di Roma", "perche' non si vede?", "e' in diretta?", "e a Kyiv?",
           "dov'e' piu' coperto?", "torna a adesso", "ce ne sono molte qui?", "devo aggiornare qualcosa?",
           "ingrandiscila", "mettila sulla mappa", "dammi il link", "cancella il percorso", "disegnamela sulla mappa",
           "e' cambiato qualcosa dall'ultima volta?", "cosa c'e' scritto sul punto?", "togli quel segno",
           "chiedi aiuto", "la seconda", "sì", "confermo", "e a Napoli?", "sì, senti e dimmi di che cosa parlano",
           "connettimi alla prima", "segnami quelli", "dimmi come ci arrivo", "c'e' traffico adesso?",
           "tienilo cosi'", "perche' si e' riacceso?", "come lo disattivo?", "e' arrivato?", "riprova"}

GRUPPO_4B = {"cerca", "sorveglianza", "storico", "rischio", "radio", "satellite", "sar", "vista", "recon", "telecamere",
             "percorso", "articolo"}


def _righe_md(path, prefisso):
    for r in open(path, encoding="utf-8"):
        if r.startswith(prefisso):
            yield [x.strip() for x in r.strip().strip("|").split("|")]


def costruisci():
    out = []
    add = lambda testo, et, fonte, gruppo: out.append(dict(testo=testo.strip().strip('"'), etichetta=et, fonte=fonte,
                                                           gruppo=gruppo))
    for c in _righe_md(f"{VER}/BANCO-UTENTE-COMUNE.md", "| U"):
        add(c[3], U[c[0]], "U", c[0])
    for c in _righe_md(f"{VER}/CRITERI-LOTTO1-46.md", "| "):
        if not c[0].isdigit():
            continue
        for testo in (c[3], c[4]):
            add(testo, CASA_CMD[c[1]], "criteri", "C" + c[0])
    for r in json.load(open(f"{VER}/banco_a.json", encoding="utf-8")):
        if not r["q"] or r["id"] not in A:
            continue
        et = A[r["id"]]
        for i, testo in enumerate(r["q"]):
            add(testo, et[i] if isinstance(et, list) else et, "A", r["id"])
    for i, (testo, et) in enumerate(A15):
        add(testo, et, "A15", f"A15-{i}")
    for i, (testo, et) in enumerate(ADRIAN):
        add(testo, et, "adrian", f"AD{i}")
    sys.path.insert(0, CASI_DIR)
    import casi
    from cintura import coda_regex
    for c in casi.CASI:
        g, primo = c["gruppo"], c.get("primo") or set()
        if g in GRUPPO_4B:
            # vietato lo strumento del gruppo = trappola; se no la famiglia che le regex di oggi danno (recon o cyber)
            vietati = {x[6:] for x in (c.get("vietati") or ()) if x.startswith("osint_")}
            rx = [x for x in coda_regex(c["domanda"]) if x in CLASSI and x not in vietati]
            et = N if g in vietati else "|".join(dict.fromkeys(rx + [g]))
        else:
            et = N
        add(c["domanda"], et, "casi-congelate" if g in CONGELATE else "casi-" + g, "K" + c["id"])
    for d in out:
        d["seguito"] = d["testo"] in SEGUITO
        for e in d["etichetta"].split("|"):
            assert e in CLASSI, (e, d)
    return out


if __name__ == "__main__":
    dati = costruisci()
    json.dump(dati, open(os.path.join(QUI, "frasi.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    from collections import Counter
    print(len(dati), Counter(d["fonte"] for d in dati))
    print(Counter(d["etichetta"].split("|")[0] for d in dati))


# Solo addestramento (mai misurate): le descrizioni degli strumenti di coda e i loro esempi "Use for '...'", e per le
# famiglie che non hanno ancora lo schema (LOTTO 1) la descrizione dal PIANO 5.1 e 5.2.
FUTURE = {
    "segni": "AI pins and layers on the map: place a pin, list my pins, delete a pin, create a layer of points, show or "
             "hide a layer, delete a layer, add points to a layer, refresh a layer's data, clear all analysis squares. "
             "segna un punto sulla mappa, i miei segni, togli il pin, crea un livello con questi punti, cancella il "
             "livello, aggiungi al livello, togli tutti i quadrati.",
    "quadro": "Situation picture of the platform: what changed since last time, morning brief, status check, anomalies "
              "and correlations across feeds, freshness of the data, prediction market odds. cosa e' cambiato, "
              "buongiorno cosa e' successo stanotte, c'e' qualcosa di strano, i dati sono freschi, che probabilita' "
              "danno le scommesse.",
    "infonet": "Infonet network of ShadowBroker: status, gates (discussion rooms), read gate messages, private messages, "
               "join the swarm, write in a gate, vote a proposal, send a private message. le discussioni nella rete, "
               "ho messaggi privati, scrivi nel gate, vota la proposta, unisciti allo sciame.",
    "mesh": "Meshtastic mesh radio network: mesh nodes near a place, the mesh chat channel, messages on the mesh, node "
            "battery and signal, connect or disconnect the mesh bridge, send a message on the mesh. nodi mesh, "
            "chat Meshtastic, cosa dice la mesh, connettimi alla mesh, antenne mesh a Roma.",
}


def descrizioni():
    sys.path.insert(0, os.path.abspath(os.path.join(QUI, "..", "..")))
    from src.shadowbroker.schemi import OSINT_TOOL_SCHEMAS
    out = []
    for s in OSINT_TOOL_SCHEMAS:
        f = s["function"]
        c = f["name"][6:]
        if c not in CLASSI:
            continue
        testo = f["description"]
        for uso in re.findall(r"Use for (.+?)'(?:\.|\s+when|$)", testo):  # 'a', 'b', 'c' (gli apostrofi interni restano)
            out += [(q.strip(" '"), c) for q in re.split(r"',\s*(?:or\s+)?'", uso) if len(q.strip(" '")) > 5]
        out += [(x, c) for x in re.split(r"(?<=[.:;])\s+", testo) if len(x) > 25 and "Use for" not in x]
    for c, testo in FUTURE.items():
        out += [(x, c) for x in re.split(r"(?<=[.:,])\s+", testo) if len(x) > 6]
    return out
