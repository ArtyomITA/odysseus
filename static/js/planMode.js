// static/js/planMode.js
//
// Modo Piano nel browser: quale piano ha davvero prodotto il turno appena
// chiuso, e come si spiegano all'utente gli errori d'invio legati al Piano e
// alle approvazioni. Funzioni pure, senza DOM ne' localStorage: chat.js le usa
// e i test le eseguono con node.
//
// Nate dal caso Mar Nero (27 set 2026, D:\vergilius-lab\qa\mar-nero\):
// - il pulsante del piano rileggeva un piano vecchio dal localStorage anche
//   quando il turno aveva prodotto solo pensiero;
// - un 409 delle approvazioni compariva come JSON grezzo in inglese;
// - i 409 con la parola "tool" nel testo passavano l'interfaccia in Chat.

// Codice (campo `error_code`, in cima al corpo o dentro `detail`) con cui il
// server puo' dichiarare che il modello scelto non accetta strumenti. SOLO
// questo codice fa passare l'interfaccia in modalita' Chat: prima bastava la
// parola "tool" nel testo, e "This tool approval is invalid..." spegneva
// l'agente. Oggi nessuna rotta lo manda: il passaggio resta fermo finche' il
// server non lo dichiara in modo esplicito.
export const CODICE_MODELLO_SENZA_STRUMENTI = 'model_no_tool_support';

const RIGA_CASELLA = /^\s*(?:[-*]|\d+\.)\s+\[[ x-]\]\s+/i;
const RIGA_PASSO = /^\s*(?:[-*+]|\d+[.)])\s+\S/;

// Toglie il ragionamento: blocchi chiusi e, se lo stream e' finito a meta',
// anche un blocco aperto e mai chiuso (va fino in fondo al testo).
function _senzaPensiero(testo) {
  return String(testo || '')
    .replace(/<think[\s\S]*?<\/think>/gi, '')
    .replace(/<thought[\s\S]*?<\/thought>/gi, '')
    .replace(/<(?:think|thought)\b[^>]*>[\s\S]*$/i, '')
    .trim();
}

// Il testo del piano dentro una risposta: dalla prima riga di checklist, o dal
// primo titolo "piano"/"plan", altrimenti tutta la risposta senza pensiero.
export function estraiPiano(testo) {
  const pulito = _senzaPensiero(testo);
  if (!pulito) return '';
  const righe = pulito.split('\n');
  const primaCasella = righe.findIndex(r => RIGA_CASELLA.test(r));
  if (primaCasella >= 0) return righe.slice(primaCasella).join('\n').trim();
  const primoTitolo = righe.findIndex(r =>
    /^\s{0,3}#{1,4}\s+.*(?:plan|piano)/i.test(r)
    || /^\s*(?:plan|proposed plan|piano|piano proposto)\s*:?$/i.test(r));
  if (primoTitolo >= 0) return righe.slice(primoTitolo).join('\n').trim();
  return pulito;
}

// Il piano del turno appena chiuso, oppure '' se il turno non ne ha prodotto
// uno. Un piano ha dei passi: almeno una riga di checklist ("- [ ] ...") o
// almeno due voci di elenco. Un turno di solo pensiero, una riga di attesa
// ("In attesa della tua approvazione...") o una risposta in prosa non danno
// piano, quindi niente pulsante per eseguirlo.
export function pianoDelTurno(testo) {
  const piano = estraiPiano(testo);
  if (!piano) return '';
  const righe = piano.split('\n');
  if (righe.some(r => RIGA_CASELLA.test(r))) return piano;
  const passi = righe.filter(r => RIGA_PASSO.test(r)).length;
  return passi >= 2 ? piano : '';
}

// Corpo di una risposta d'errore: il messaggio leggibile e l'eventuale codice.
// FastAPI manda {"detail": "..."} (o una lista per il 422); altri server
// {"error": {"message": ...}} o {"message": ...}.
export function leggiCorpoErrore(corpo) {
  const testo = String(corpo == null ? '' : corpo).trim();
  let dettaglio = '';
  let codice = '';
  let dati = null;
  try { dati = testo ? JSON.parse(testo) : null; } catch (_) { dati = null; }
  if (dati && typeof dati === 'object' && !Array.isArray(dati)) {
    const d = dati.detail;
    if (typeof dati.error_code === 'string') codice = dati.error_code;
    else if (d && typeof d === 'object' && !Array.isArray(d) && typeof d.error_code === 'string') codice = d.error_code;
    if (typeof d === 'string') dettaglio = d;
    else if (Array.isArray(d)) dettaglio = d.map(x => (x && typeof x.msg === 'string') ? x.msg : '').filter(Boolean).join('; ');
    else if (d && typeof d === 'object' && typeof d.message === 'string') dettaglio = d.message;
    else if (typeof dati.message === 'string') dettaglio = dati.message;
    else if (dati.error && typeof dati.error === 'object' && typeof dati.error.message === 'string') dettaglio = dati.error.message;
    else if (typeof dati.error === 'string') dettaglio = dati.error;
  } else if (!dati) {
    const m = testo.match(/"message"\s*:\s*"([^"]+)"/);
    if (m) dettaglio = m[1].replace(/\\"/g, '"');
    else if (testo.length < 200) dettaglio = testo;
  }
  return { dettaglio: String(dettaglio || '').trim(), codice: String(codice || '').trim() };
}

// Messaggio per l'utente quando /api/chat_stream risponde con un errore prima
// dello stream. `approvazione` e `piano` sono cio' che il browser ha MANDATO
// (una scelta su una richiesta di approvazione, plan_mode=true): il
// riconoscimento si basa su questi campi e sul codice di stato, mai su parole
// del testo. `rimettiScheda` dice se la richiesta di approvazione e' ancora
// valida e la sua scheda va mostrata di nuovo.
export function erroreInvioChat({ stato, corpo, approvazione = false, piano = false } = {}) {
  const { dettaglio, codice } = leggiCorpoErrore(corpo);
  if (codice === CODICE_MODELLO_SENZA_STRUMENTI) {
    return {
      testo: "Questo modello non accetta gli strumenti dell'agente: la chat passa in modalità Chat. Riprova.",
      passaAChat: true,
      rimettiScheda: false,
    };
  }
  if (approvazione && stato === 409 && piano) {
    return {
      testo: 'Scelta non inviata: il modo Piano è acceso e con il Piano non si approvano azioni. '
        + "Spegni il Piano (l'interruttore «Modo Piano» nella casella, o il tasto Tab) e scegli di nuovo nel riquadro; "
        + 'se il riquadro non c\'è, ricarica la chat.',
      passaAChat: false,
      rimettiScheda: true,
    };
  }
  if (approvazione && stato === 409) {
    return {
      testo: "Scelta non applicata: questa richiesta di approvazione non è più valida (scaduta, già usata o di un'altra chat). "
        + "Ricarica la chat e, se serve, chiedi di nuovo l'azione.",
      passaAChat: false,
      rimettiScheda: false,
    };
  }
  if (approvazione && stato === 403) {
    return {
      testo: "Scelta non applicata: le approvazioni si danno solo da questa pagina con l'accesso fatto, non con una chiave API.",
      passaAChat: false,
      rimettiScheda: false,
    };
  }
  if (approvazione && stato === 400) {
    return {
      testo: 'Scelta non applicata: la risposta alla richiesta di approvazione non è valida. Ricarica la chat e riprova.',
      passaAChat: false,
      rimettiScheda: false,
    };
  }
  const base = `Errore ${stato || '?'}`;
  return {
    testo: dettaglio ? `${base}: ${dettaglio}` : base,
    passaAChat: false,
    rimettiScheda: false,
  };
}

export default { CODICE_MODELLO_SENZA_STRUMENTI, estraiPiano, pianoDelTurno, leggiCorpoErrore, erroreInvioChat };
