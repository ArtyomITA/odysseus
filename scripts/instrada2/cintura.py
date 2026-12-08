# Le regex di oggi (la "cintura" di S1): strumenti di coda che harness_v7 aggiunge alla lista per una domanda.
import os, sys

RADICE = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, RADICE)
os.environ["VERGILIUS_HARNESS"] = "v7"
# i flag della prova di Fable (instrada.py): tutte le famiglie di coda accese
FLAG = ("appunti,articolo,articolo2,browser,browser2,camere2,cerca,ciclo,confine,descrizioni,descrizioni2,descrizioni3,"
        "fresco,giorno2,intenti,lingua,memoria,meteo2,obbligo,obbligo2,panoramica,percorso,prossimo,pulisci,radio,recon,"
        "ricette,rilancio,rischio,sar,satellite,scrivi,sorveglianza,storico,storico2,strumenti,telecamere,tetto8k,vista")
os.environ.setdefault("VERGILIUS_HARNESS_V7", FLAG)
from src import harness_v7 as v  # noqa: E402


def coda_regex(d, fl=None):
    """Nomi degli strumenti di coda (senza 'osint_') che le regex di oggi aggiungono."""
    fl = v.flag() if fl is None else fl
    n = [v._nome(s) for f in (v.schemi_recon, v.schemi_telecamere, v.schemi_articolo, v.schemi_percorso) for s in f(d)]
    n += v.nomi_4b(d, fl)
    return [x[6:] for x in n if x.startswith("osint_")]
