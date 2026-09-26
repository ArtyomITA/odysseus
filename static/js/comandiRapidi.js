// static/js/comandiRapidi.js

/**
 * Comandi rapidi: pochi comandi d'interfaccia eseguiti subito, senza il modello.
 *
 * Senza questo modulo ogni frase, anche "ferma", fa un giro di LFM (5-45 s).
 * Qui una grammatica CHIUSA riconosce i comandi che non hanno bisogno di
 * capire niente ("ferma", "apri la mappa", "nuova chat", "leggi"...) e li
 * esegue nel browser; tutto il resto va al modello come prima.
 *
 * Regole della grammatica (il requisito e' zero falsi positivi):
 *  - il comando e' TUTTA la frase. Si tolgono solo le parole di contorno
 *    ("Vergilius", "ok", "per favore"...) e le ripetizioni ("ferma ferma"),
 *    poi il resto deve coincidere con una voce dell'elenco. Nessuna ricerca di
 *    parole dentro la frase: "ferma la mappa su Roma" non e' "ferma".
 *  - un punto di domanda esclude tutto: una domanda va sempre al modello.
 *  - con un allegato in attesa la frase e' per il modello ("leggi" + un file);
 *    fa eccezione "ferma" mentre qualcosa e' in corso.
 *  - se l'ultima risposta del modello e' una domanda, le parole secche che
 *    potrebbero esserne la risposta ("stop" a riposo, "leggi", "rileggi",
 *    "ripeti") vanno al modello.
 *  - solo azioni reversibili d'interfaccia: niente invii, niente
 *    cancellazioni, niente impostazioni.
 *
 * Due ingressi:
 *  - voce: evento annullabile `odysseus:turno-vocale` di voiceRecorder.js;
 *    riconosciuto il comando si chiama `preventDefault()` e il turno non
 *    entra nella casella.
 *  - scritto: chat.js chiama `eseguiDallaCasella()` sul punto d'invio (e
 *    prima di mettere in coda un messaggio durante una risposta).
 *
 * Leva: localStorage['odysseus.comandiRapidi'] = '0' spegne tutto; accesa di
 * default. Ogni comando eseguito lascia una riga `[comandi-rapidi]` in console
 * e un avviso breve.
 *
 * Il modulo non importa niente: la parte che riconosce e decide e' pura e si
 * prova con node; le azioni usano solo funzioni gia' esposte su window
 * (chatModule, aiTTSManager, OdysseusShadowBroker, uiModule).
 */

const LEVA = 'odysseus.comandiRapidi';

// Oltre questa lunghezza non e' un comando secco: si risparmia anche il lavoro.
const MAX_CARATTERI = 80;

// Parole di contorno ammesse prima del comando (sequenze di parole gia' normalizzate).
const CONTORNO_TESTA = [
  'vergilius', 'virgilius', 'vergilio', 'virgilio',
  'ok', 'okay', 'ehi', 'hey', 'ei', 'eh', 'dai', 'allora', 'no', 'ora', 'adesso', 'scusa',
  'per favore', 'per piacere', 'perfavore', 'ti prego',
].map(s => s.split(' '));

// Parole di contorno ammesse dopo il comando.
const CONTORNO_CODA = [
  'vergilius', 'virgilius', 'vergilio', 'virgilio',
  'per favore', 'per piacere', 'perfavore', 'ti prego',
  'grazie', 'subito', 'adesso', 'ora', 'pure', 'ok', 'dai',
].map(s => s.split(' '));

// Grammatica chiusa: frase normalizzata (minuscole, senza accenti, senza
// punteggiatura, apostrofo = spazio) -> comando.
const GRAMMATICA = {
  ferma: [
    'ferma', 'fermati', 'fermalo', 'fermala', 'ferma tutto',
    'ferma la risposta', 'ferma la generazione', 'ferma la lettura', 'ferma la voce',
    'stop', 'stoppa', 'stoppalo', 'stoppala', 'stop tutto',
    'basta', 'basta cosi', 'basta parlare',
    'zitto', 'zitta', 'stai zitto', 'stai zitta', 'silenzio', 'taci',
    'smetti', 'smettila', 'smetti di parlare', 'smettila di parlare',
    'interrompi', 'interrompiti', 'interrompi tutto',
    // Niente "ssh": e' anche il nome del protocollo.
    'shh', 'shhh', 'sst', 'ssst',
  ],
  'apri-mappa': [
    'apri la mappa', 'apri mappa', 'riapri la mappa',
    'mostra la mappa', 'mostrami la mappa', 'fammi vedere la mappa', 'visualizza la mappa',
    'apri la cartina', 'mostra la cartina',
    'apri shadowbroker', 'apri shadow broker',
  ],
  'chiudi-mappa': [
    'chiudi la mappa', 'chiudi mappa', 'nascondi la mappa', 'togli la mappa',
    'chiudi la cartina', 'chiudi shadowbroker', 'chiudi shadow broker',
  ],
  'nuova-chat': [
    'nuova chat', 'chat nuova', 'nuova conversazione', 'nuova sessione',
    'apri una nuova chat', 'apri nuova chat', 'apri una nuova conversazione',
    'crea una nuova chat', 'crea nuova chat',
    'inizia una nuova chat', 'iniziamo una nuova chat', 'inizia una nuova conversazione',
    'new chat',
  ],
  // "leggila", "leggimela" restano fuori di proposito: il pronome puo' voler
  // dire la mail o l'articolo appena nominati, e quello e' lavoro del modello.
  leggi: [
    'leggi', 'leggi la risposta', 'leggimi la risposta',
    'leggi l ultima risposta', 'leggimi l ultima risposta',
    'leggi ad alta voce', 'leggi la risposta ad alta voce', 'leggi l ultima risposta ad alta voce',
    'rileggi', 'rileggimela', 'rileggimelo', 'rileggi la risposta', 'rileggi l ultima risposta',
    'rileggi ad alta voce', 'rileggila ad alta voce', 'rileggimela ad alta voce',
    'ripeti', 'ripetimelo', 'ripetimela', 'ripeti la risposta', 'ripeti l ultima risposta',
    'ripeti ad alta voce', 'ripeti quello che hai detto', 'ripeti cosa hai detto',
  ],
};

// "ripeti" secco solo a voce: scritto in chat vuol dire spesso "riprova".
const SOLO_VOCE = new Set(['ripeti']);

// Parole secche che possono essere la risposta a una domanda del modello.
const SECCHE = new Set(['leggi', 'rileggi', 'ripeti']);

const _INDICE = new Map();
for (const [id, frasi] of Object.entries(GRAMMATICA)) {
  for (const f of frasi) _INDICE.set(f, id);
}

function _combaciaInTesta(parole, seq) {
  if (parole.length <= seq.length) return false;   // resta almeno una parola
  for (let i = 0; i < seq.length; i++) if (parole[i] !== seq[i]) return false;
  return true;
}

function _combaciaInCoda(parole, seq) {
  if (parole.length <= seq.length) return false;
  const base = parole.length - seq.length;
  for (let i = 0; i < seq.length; i++) if (parole[base + i] !== seq[i]) return false;
  return true;
}

function _togliContorno(parole) {
  let p = parole.slice();
  let cambiato = true;
  while (cambiato) {
    cambiato = false;
    for (const seq of CONTORNO_TESTA) {
      if (_combaciaInTesta(p, seq)) { p = p.slice(seq.length); cambiato = true; break; }
    }
    if (cambiato) continue;
    for (const seq of CONTORNO_CODA) {
      if (_combaciaInCoda(p, seq)) { p = p.slice(0, p.length - seq.length); cambiato = true; break; }
    }
  }
  return p;
}

/**
 * Riduce la frase al suo nucleo confrontabile, o '' se non puo' essere un
 * comando (troppo lunga, domanda, vuota).
 */
export function normalizza(testo) {
  let s = String(testo == null ? '' : testo);
  if (s.length > MAX_CARATTERI) return '';
  if (/[?¿]/.test(s)) return '';
  s = s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
  s = s.replace(/[^a-z0-9]+/g, ' ').trim();
  if (!s) return '';
  // "ferma ferma", "stop stop stop": le ripetizioni contano una volta.
  const parole = [];
  for (const w of s.split(' ')) if (w !== parole[parole.length - 1]) parole.push(w);
  return _togliContorno(parole).join(' ');
}

/**
 * Solo grammatica: { id, nucleo } se la frase e' un comando, altrimenti null.
 * `fonte` e' 'voce' o 'scritto'.
 */
export function riconosciComando(testo, fonte = 'scritto') {
  const nucleo = normalizza(testo);
  if (!nucleo) return null;
  const id = _INDICE.get(nucleo);
  if (!id) return null;
  if (SOLO_VOCE.has(nucleo) && fonte !== 'voce') return null;
  return { id, nucleo };
}

/**
 * Grammatica + contesto: decide se il comando si esegue qui o va al modello.
 *
 * ctx: { fonte, allegati, ultimaEDomanda, inCorso }
 *  - allegati: c'e' un file in attesa di invio;
 *  - ultimaEDomanda: l'ultima risposta del modello finisce con "?";
 *  - inCorso: una risposta in generazione o una lettura ad alta voce.
 */
export function decidi(testo, ctx = {}) {
  const c = riconosciComando(testo, ctx.fonte);
  if (!c) return null;
  if (c.id === 'ferma') {
    // Con qualcosa in corso e' sempre lo stop. A riposo "stop" puo' essere la
    // risposta a una domanda del modello o la didascalia di un allegato.
    if (!ctx.inCorso && (ctx.allegati || ctx.ultimaEDomanda)) return null;
    return c;
  }
  if (ctx.allegati) return null;
  if (ctx.ultimaEDomanda && SECCHE.has(c.nucleo)) return null;
  return c;
}

// ── Parte che tocca la pagina ─────────────────────────────────────────────

function _leva() {
  try { return localStorage.getItem(LEVA) !== '0'; } catch (_) { return true; }
}

function _tts() {
  try { return window.aiTTSManager || null; } catch (_) { return null; }
}

function _voceAttiva(mgr) {
  try {
    if (mgr && (mgr.isPlaying || mgr._processing || (mgr._queue && mgr._queue.length)
      || (mgr.currentAudio && !mgr.currentAudio.paused))) return true;
    return !!(window.speechSynthesis && window.speechSynthesis.speaking);
  } catch (_) { return false; }
}

function _generazioneInCorso() {
  try { return !!window.__odysseusChatBusy; } catch (_) { return false; }
}

function _testoRisposta(msg) {
  if (!msg) return '';
  const raw = msg.dataset.raw || msg.querySelector('.body')?.textContent || '';
  return raw
    .replace(/<think(?:ing)?\b[^>]*>[\s\S]*?<\/think(?:ing)?>/gi, '')
    .replace(/<think(?:ing)?\b[^>]*>[\s\S]*$/i, '')
    .trim();
}

/** Ultima risposta completa (con il suo piede: chi e' ancora in corso non ce l'ha). */
function _ultimaRisposta() {
  const tutte = document.querySelectorAll('#chat-history .msg-ai');
  for (let i = tutte.length - 1; i >= 0; i--) {
    const m = tutte[i];
    if (m.classList.contains('generated-image-wrap') || m.classList.contains('agent-thinking-dots')) continue;
    if (!m.querySelector('.msg-footer')) continue;
    if (!_testoRisposta(m)) continue;
    return m;
  }
  return null;
}

function _finisceConDomanda(msg) {
  return /\?[\s*_~"'»”)\]]*$/.test(_testoRisposta(msg));
}

function _contesto(fonte) {
  let allegati = false;
  let ultimaEDomanda = false;
  try { allegati = !!document.querySelector('#attach-strip .thumb'); } catch (_) {}
  try { ultimaEDomanda = _finisceConDomanda(_ultimaRisposta()); } catch (_) {}
  return {
    fonte,
    allegati,
    ultimaEDomanda,
    inCorso: _generazioneInCorso() || _voceAttiva(_tts()),
  };
}

function _avviso(testo) {
  try { window.uiModule?.showToast?.(testo); } catch (_) {}
}

const AZIONI = {
  ferma() {
    let fermato = false;
    if (_generazioneInCorso() && window.chatModule?.abortCurrentRequest) {
      // Lo stesso Stop esplicito del pulsante nel riquadro di stallo: ferma
      // anche la corsa sul server; il resto lo chiude il flusso stesso.
      window.chatModule.abortCurrentRequest(true);
      fermato = true;
    }
    const mgr = _tts();
    if (_voceAttiva(mgr)) fermato = true;
    if (mgr?.stop) mgr.stop();
    return fermato ? 'Fermato.' : 'Niente da fermare.';
  },

  'apri-mappa'() {
    const sb = window.OdysseusShadowBroker;
    if (!sb) return 'Mappa non disponibile.';
    if (sb.isOpen()) return 'La mappa è già aperta.';
    const p = sb.open();
    if (p && p.catch) p.catch(err => console.warn('[comandi-rapidi] apertura mappa fallita', err));
    return sb.isOpen() ? 'Mappa aperta.' : 'Mappa non disponibile.';
  },

  'chiudi-mappa'() {
    const sb = window.OdysseusShadowBroker;
    if (!sb || !sb.isOpen()) return 'La mappa è già chiusa.';
    sb.close();
    return 'Mappa chiusa.';
  },

  'nuova-chat'() {
    // Stesso pulsante che usano Invio a casella vuota e /email in app.js.
    const btn = document.getElementById('rail-new-session')
      || document.getElementById('sidebar-new-chat-btn');
    if (!btn) return 'Nuova chat non disponibile.';
    btn.click();
    return 'Nuova chat.';
  },

  leggi() {
    const mgr = _tts();
    if (!mgr || !mgr.available || mgr._provider === 'disabled') return 'Lettura ad alta voce non disponibile.';
    const msg = _ultimaRisposta();
    if (!msg) return 'Nessuna risposta da leggere.';
    if (_voceAttiva(mgr)) mgr.stop();
    // Il pulsante "Leggi ad alta voce" della risposta, se c'e' (tiene anche
    // l'icona in pari); le risposte ricaricate dalla storia non lo hanno.
    const btn = msg.querySelector('.ai-tts-button:not(.streaming-placeholder)');
    if (btn) btn.click();
    else mgr.enqueueSpezzato(msg.dataset.raw || msg.querySelector('.body')?.textContent || '');
    return "Leggo l'ultima risposta.";
  },
};

function _esegui(c, fonte, testo) {
  let esito;
  try {
    esito = AZIONI[c.id]();
  } catch (err) {
    console.warn('[comandi-rapidi] azione fallita', c.id, err);
    esito = 'Comando non riuscito.';
  }
  console.info('[comandi-rapidi]', c.id, `(${fonte})`, JSON.stringify(testo), '->', esito);
  _avviso(esito);
}

function _svuotaCasella(input) {
  input.value = '';
  try { input.dispatchEvent(new Event('input', { bubbles: true })); } catch (_) {}
  try { window.uiModule?.autoResize?.(input); } catch (_) {}
  try { window._updateSendBtnIcon?.(); } catch (_) {}
  try { window._syncModelPickerAutohide?.(); } catch (_) {}
}

/**
 * Ingresso scritto. `input` e' la casella del messaggio. Se il suo testo e' un
 * comando lo esegue, svuota la casella e restituisce true (l'invio si ferma
 * li'); altrimenti false e l'invio prosegue come sempre.
 */
export function eseguiDallaCasella(input) {
  if (!input || !_leva()) return false;
  const testo = input.value || '';
  const c = decidi(testo, _contesto('scritto'));
  if (!c) return false;
  _svuotaCasella(input);
  // L'invio e' stato consumato qui: il segnale "metti in coda" di app.js non vale piu'.
  try { window.__odysseusQueueStreamingSubmit = 0; } catch (_) {}
  // app.js nasconde la schermata di benvenuto prima di passare l'invio a
  // chat.js: su una chat vuota la si rimette com'era.
  try {
    if (!document.querySelector('#chat-history .msg')) window.chatModule?.showWelcomeScreen?.();
  } catch (_) {}
  _esegui(c, 'scritto', testo);
  return true;
}

/** Ingresso vocale: turno chiuso annunciato da voiceRecorder.js. */
function _suTurnoVocale(e) {
  if (!_leva()) return;
  const testo = (e && e.detail && e.detail.testo) || '';
  const c = decidi(testo, _contesto('voce'));
  if (!c) return;
  e.preventDefault();
  _esegui(c, 'voce', testo);
}

try {
  if (typeof window !== 'undefined' && window.addEventListener && !window.__odysseusComandiRapidi) {
    window.__odysseusComandiRapidi = true;
    window.addEventListener('odysseus:turno-vocale', _suTurnoVocale);
  }
} catch (_) { /* ambiente senza window (test): solo la parte pura */ }

const comandiRapidi = { normalizza, riconosciComando, decidi, eseguiDallaCasella };
export default comandiRapidi;
