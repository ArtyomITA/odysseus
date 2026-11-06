"""Vista — gli occhi di Vergilius.

Dal 6 nov 2026 gli occhi sono il modello stesso: il fuso LFM3 1C (llama-swap
`lfm`, con il proiettore di LFM3-VL), sempre acceso. Le immagini allegate in
chat le vede direttamente; lo SCHERMO lo guarda con questi tool, che fanno lo
screenshot e chiamano 1C su uno slot a parte (2), cosi' la cache della chat
(slot 0) resta intatta. Holo-3.1-0.8B e' uscito.

Misure che guidano il design:
- clic sulla 1080 (banco del 1 nov, E:/vergilius-lab/lfm3-banco): ss2 89,7 sui
  300, 2-4 s a clic; se 1C rompe il punto si riprova con l'uscita vincolata;
- dai tempi di Holo (ricerche/vlm-occhi/07-parte1-*.md), tenute: UNA domanda per
  chiamata, JSON con schema, frame singoli per i video, zoom sui target piccoli.
Quindi: Python orchestra (scompone, zooma, sequenzia), 1C guarda e racconta.
"""
