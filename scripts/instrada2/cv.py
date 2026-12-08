# Convalida incrociata a 5 parti (gruppi: le 3 frasi di una riga A stanno nella stessa parte) dello stadio famiglie.
# Uso: python cv.py [m2v|char|both]   (venv con model2vec e scikit-learn; solo CPU)
import json, os, re, sys, time
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.feature_extraction.text import TfidfVectorizer

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, QUI)
from dati import CLASSI, descrizioni  # noqa: E402
from cintura import coda_regex, v  # noqa: E402
from src import harness_p5 as h  # noqa: E402

M2V = "E:/hf-cache/hub/models--minishlab--potion-multilingual-128M/snapshots/73908c3438cf03b6a01bcb9611d62b23d0726f08"
BERSAGLIO = ("U", "criteri", "A", "A15", "adrian")

dati = json.load(open(os.path.join(QUI, "frasi.json"), encoding="utf-8"))
testi = [d["testo"] for d in dati]
y = np.array([CLASSI.index(d["etichetta"].split("|")[0]) for d in dati])
gruppi = [d["gruppo"] for d in dati]
accetta = [set(d["etichetta"].split("|")) for d in dati]
regex = [coda_regex(t) for t in testi]
EXTRA = descrizioni()  # solo addestramento, mai misurate
if not os.environ.get("NOAUG"):  # come allena.py
    from aumenti import AUMENTI
    EXTRA += [(t, c) for c, l in AUMENTI.items() for t in l]
ex_t, ex_y = [t for t, _c in EXTRA], np.array([CLASSI.index(c) for _t, c in EXTRA])


def vietata(fam, t):
    return v._vietata_i2(fam, h.pulisci(t))


def ordine(t):
    """Stadio 1 di harness_v7: (True, famiglie) se la frase e' un ordine secco della tabella."""
    t = h.pulisci(t)
    for rx, fam in v._ORDINI:
        if rx.search(t):
            return True, [fam] if fam else []
    return False, []


def oof(feat_fn, C=4.0):
    P = np.zeros((len(dati), len(CLASSI)))
    for tr, te in StratifiedGroupKFold(5, shuffle=True, random_state=0).split(testi, y, gruppi):
        Xtr, Xte = feat_fn([testi[i] for i in tr] + ex_t, [testi[i] for i in te])
        clf = LogisticRegression(C=C, max_iter=3000, class_weight="balanced").fit(Xtr, np.concatenate([y[tr], ex_y]))
        P[np.ix_(te, clf.classes_)] = clf.predict_proba(Xte)
    return P


def finale(P, i, tau, k=2):
    si, fam = ordine(testi[i])
    if not si:
        fam = [CLASSI[j] for j in np.argsort(-P[i]) if CLASSI[j] != "nessuna" and P[i, j] >= tau][:k]
        fam = [f for f in fam if not vietata(f, testi[i])]
    return list(dict.fromkeys(regex[i] + fam)), fam


def misura(P, tau, nome, stampa=False):
    hit = tot = agg_n = n_n = cong = hs = ts = 0
    sbagli, fonti = [], {}
    for i, d in enumerate(dati):
        tutti, fam = finale(P, i, tau)
        if d["fonte"] == "casi-congelate":
            cong += bool(fam and set(tutti) != set(regex[i]))
            continue
        if d["fonte"] not in BERSAGLIO:
            continue
        a = accetta[i]
        if "nessuna" in a:
            n_n += 1
            agg_n += bool(set(tutti) - a)  # nessuna accettata: conta le frasi con aggiunte fuori etichetta
            continue
        ok = bool(a & set(tutti))
        if d["seguito"]:
            ts += 1
            hs += ok
            continue
        tot += 1
        hit += ok
        k = "U+A15" if d["fonte"] in ("U", "A15") else d["fonte"]
        fonti.setdefault(k, [0, 0])[0] += ok
        fonti[k][1] += 1
        if not ok:
            sbagli.append((d["gruppo"], d["etichetta"], tutti, d["testo"][:70]))
    print(f"{nome:10} tau={tau:.2f} top2 {hit}/{tot} = {100*hit/tot:.1f}%  | frasi 'nessuna' con aggiunte {agg_n}/{n_n}"
          f" | congelate cambiate {cong}/59 | seguiti {hs}/{ts}\n{'':10} " + "  ".join(
              f"{k} {a}/{b}={100*a/b:.0f}%" for k, (a, b) in sorted(fonti.items())))
    if stampa:
        for s in sbagli:
            print("   MISS", s)
    return hit / tot, cong


def base_regex():
    hit = tot = 0
    for i, d in enumerate(dati):
        if d["fonte"] in BERSAGLIO and "nessuna" not in accetta[i]:
            tot += 1
            hit += bool(accetta[i] & set(regex[i]))
    print(f"solo regex oggi: {hit}/{tot} = {100*hit/tot:.1f}%")


if __name__ == "__main__":
    modo = sys.argv[1] if len(sys.argv) > 1 else "both"
    base_regex()
    if modo in ("m2v", "both"):
        from model2vec import StaticModel
        m = StaticModel.from_pretrained(M2V, normalize=False)
        f = lambda a, b: (m.encode(a), m.encode(b))
        P = oof(f)
        for tau in (0.15, 0.2, 0.25, 0.3, 0.35, 0.4):
            misura(P, tau, "m2v")
    if modo in ("char", "both"):
        def f(a, b):
            vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True, min_df=1)
            return vec.fit_transform([h.pulisci(x).lower() for x in a]), vec.transform([h.pulisci(x).lower() for x in b])
        P2 = oof(f, C=10.0)
        for tau in (0.15, 0.2, 0.25, 0.3, 0.35, 0.4):
            misura(P2, tau, "char", stampa=tau == 0.25 and "-v" in sys.argv)
