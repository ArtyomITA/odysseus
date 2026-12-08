# Addestra lo stadio famiglie di instrada2 su tutte le frasi (frasi.json + descrizioni + aumenti) e scrive
# src/harness_v7_instrada2.npz: vocabolario n-grammi, idf, pesi (float16), bias, soglia. Il vivo lo legge con solo numpy.
# Uso: python allena.py   (venv con scikit-learn). Controlla che il runtime di harness_v7 dia le stesse probabilita'.
import json, os, sys
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, QUI)
from dati import CLASSI, descrizioni  # noqa: E402
from aumenti import AUMENTI  # noqa: E402
from cintura import v  # noqa: E402
from src import harness_p5 as h  # noqa: E402

TAU = 0.25  # dalla CV a 5 parti (cv.py, AUG=1): 87,6% top2 (U+A15 94%), 3/59 congelate cambiate fuori campione, 0/59 nel modello finale
USCITA = os.path.join(QUI, "..", "..", "src", "harness_v7_instrada2.npz")

dati = json.load(open(os.path.join(QUI, "frasi.json"), encoding="utf-8"))
coppie = [(d["testo"], d["etichetta"].split("|")[0]) for d in dati] + descrizioni()
coppie += [(t, c) for c, l in AUMENTI.items() for t in l]
testi = [h.pulisci(t).lower() for t, _c in coppie]
y = np.array([CLASSI.index(c) for _t, c in coppie])

vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True, min_df=1)
X = vec.fit_transform(testi)
clf = LogisticRegression(C=10.0, max_iter=3000, class_weight="balanced").fit(X, y)
assert list(clf.classes_) == list(range(len(CLASSI)))
vocab = vec.get_feature_names_out().astype(str)
np.savez_compressed(USCITA, classi=np.array(CLASSI), vocab=vocab, idf=vec.idf_.astype(np.float32),
                    W=clf.coef_.T.astype(np.float16), b=clf.intercept_.astype(np.float32), tau=np.float32(TAU))
print(f"{len(coppie)} frasi, {len(vocab)} n-grammi, {os.path.getsize(USCITA) / 1e6:.2f} MB -> {os.path.normpath(USCITA)}")

# parita' con il runtime (pesi float16: differenze sotto 1e-2)
v._I2 = None
ref = clf.predict_proba(vec.transform(testi))
dif = max(float(np.abs(v._prob_instrada2(t)[1] - ref[i]).max()) for i, t in enumerate(testi[:300]))
print(f"parita' runtime/sklearn su 300 frasi: max diff {dif:.4f}")
assert dif < 0.02
