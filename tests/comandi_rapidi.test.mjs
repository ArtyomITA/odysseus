// Prove dei comandi rapidi (static/js/comandiRapidi.js).
//
// Il requisito e' zero falsi positivi: ogni frase che NON e' un comando secco
// d'interfaccia deve arrivare al modello. Qui:
//  - grammatica pura: frasi che devono scattare e frasi che non devono
//    (domande e richieste con le stesse parole);
//  - contesto: allegati, ultima risposta che e' una domanda, niente in corso;
//  - i due ingressi (turno vocale annullabile e casella scritta) su una pagina
//    finta, senza DOM vero.
import assert from 'node:assert/strict';
import test from 'node:test';

// ── Pagina finta: va preparata PRIMA di caricare il modulo, che al caricamento
// si mette in ascolto di `odysseus:turno-vocale` su window.
const stato = {
  leva: null,
  allegato: false,
  messaggi: [],
  pulsanteTts: null,
  mappaAperta: false,
  mappaPresente: true,
};
const chiamate = [];
const avvisi = [];

function msgFinto(raw) {
  return {
    dataset: { raw },
    classList: { contains: () => false },
    querySelector(sel) {
      if (sel === '.msg-footer') return {};
      if (sel === '.body') return { textContent: raw };
      if (sel.startsWith('.ai-tts-button')) return stato.pulsanteTts;
      return null;
    },
  };
}

const finestra = new EventTarget();
Object.assign(finestra, {
  __odysseusChatBusy: false,
  chatModule: {
    abortCurrentRequest: (stopServer) => chiamate.push(['abort', stopServer]),
    showWelcomeScreen: () => chiamate.push(['benvenuto']),
  },
  aiTTSManager: {
    available: true,
    _provider: 'pocket',
    isPlaying: false,
    _processing: false,
    _queue: [],
    currentAudio: null,
    stop() { chiamate.push(['tts-stop']); this.isPlaying = false; },
    enqueueSpezzato(t) { chiamate.push(['tts-leggi', t]); },
  },
  OdysseusShadowBroker: {
    isOpen: () => stato.mappaAperta,
    open() { chiamate.push(['mappa-apri']); if (stato.mappaPresente) stato.mappaAperta = true; return Promise.resolve(); },
    close() { chiamate.push(['mappa-chiudi']); stato.mappaAperta = false; },
  },
  uiModule: { showToast: (m) => avvisi.push(m) },
});
globalThis.window = finestra;
globalThis.localStorage = { getItem: (k) => (k === 'odysseus.comandiRapidi' ? stato.leva : null) };
globalThis.document = {
  querySelector(sel) {
    if (sel === '#attach-strip .thumb') return stato.allegato ? {} : null;
    if (sel === '#chat-history .msg') return stato.messaggi.length ? {} : null;
    return null;
  },
  querySelectorAll(sel) {
    return sel === '#chat-history .msg-ai' ? stato.messaggi : [];
  },
  getElementById(id) {
    if (id === 'rail-new-session') return { click: () => chiamate.push(['nuova-chat']) };
    return null;
  },
};

const { riconosciComando, decidi, normalizza, eseguiDallaCasella } =
  await import('../static/js/comandiRapidi.js');

function azzera() {
  Object.assign(stato, {
    leva: null, allegato: false, messaggi: [], pulsanteTts: null,
    mappaAperta: false, mappaPresente: true,
  });
  finestra.__odysseusChatBusy = false;
  finestra.aiTTSManager.isPlaying = false;
  chiamate.length = 0;
  avvisi.length = 0;
}

function turnoVocale(testo) {
  const ev = new CustomEvent('odysseus:turno-vocale', { detail: { testo }, cancelable: true });
  const passato = finestra.dispatchEvent(ev);
  return !passato;   // true = preso dai comandi rapidi
}

function casella(testo) {
  const input = { value: testo, dispatchEvent() {} };
  const preso = eseguiDallaCasella(input);
  return { preso, input };
}

// ── Frasi che DEVONO scattare: [frase, comando atteso, fonte] ──────────────
const DEVONO = [
  ['ferma', 'ferma'],
  ['Ferma!', 'ferma'],
  ['FERMA.', 'ferma'],
  ['Fermati', 'ferma'],
  ['Stop', 'ferma'],
  ['stop stop stop', 'ferma'],
  ['Basta', 'ferma'],
  ['Basta così!', 'ferma'],
  ['basta cosi, grazie', 'ferma'],
  ['Zitto!', 'ferma'],
  ['Stai zitta.', 'ferma'],
  ['Silenzio.', 'ferma'],
  ['Taci', 'ferma'],
  ['Smettila di parlare', 'ferma'],
  ['Vergilius, ferma.', 'ferma'],
  ['Vergilius ferma per favore', 'ferma'],
  ['Ok, stop.', 'ferma'],
  ['No no, basta!', 'ferma'],
  ['Ferma, ferma, ferma.', 'ferma'],
  ['Interrompi', 'ferma'],
  ['Ferma tutto', 'ferma'],
  ['Ferma la lettura', 'ferma'],
  ['Shh', 'ferma'],
  ['Adesso basta.', 'ferma'],
  ['Stop, grazie', 'ferma'],
  ['Ehi Vergilius, zitto', 'ferma'],
  ['Apri la mappa', 'apri-mappa'],
  ['apri la mappa per favore', 'apri-mappa'],
  ['Vergilius, apri la mappa.', 'apri-mappa'],
  ['Mostrami la mappa', 'apri-mappa'],
  ['Fammi vedere la mappa!', 'apri-mappa'],
  ['Apri ShadowBroker', 'apri-mappa'],
  ['apri shadow broker', 'apri-mappa'],
  ['Riapri la mappa', 'apri-mappa'],
  ['Chiudi la mappa', 'chiudi-mappa'],
  ['Chiudi la mappa, grazie.', 'chiudi-mappa'],
  ['Nascondi la mappa', 'chiudi-mappa'],
  ['Ok, chiudi mappa', 'chiudi-mappa'],
  ['Nuova chat', 'nuova-chat'],
  ['Nuova chat, per favore.', 'nuova-chat'],
  ['Apri una nuova chat', 'nuova-chat'],
  ['Inizia una nuova conversazione', 'nuova-chat'],
  ['Vergilius, nuova conversazione', 'nuova-chat'],
  ['Leggi', 'leggi'],
  ['Rileggi', 'leggi'],
  ['Rileggi la risposta', 'leggi'],
  ["Leggi l'ultima risposta", 'leggi'],
  ['Leggi l’ultima risposta', 'leggi'],
  ['Leggi ad alta voce', 'leggi'],
  ['Ripeti', 'leggi', 'voce'],
  ['Ripeti la risposta', 'leggi'],
  ['Rileggimela, per favore', 'leggi'],
  ['Ripeti quello che hai detto', 'leggi'],
];

// ── Frasi che NON devono scattare ──────────────────────────────────────────
const NON_DEVONO = [
  'come si ferma un motore?',
  'come si ferma un motore',
  'ferma la mappa su Roma e dimmi il meteo',
  'apri la mappa del tesoro nel racconto',
  'leggi questo articolo e riassumilo',
  'stop loss su Apple',
  "basta zucchero nel caffe'?",
  'basta zucchero nel caffè',
  'Cosa vuol dire stop loss?',
  'fermati a pensare prima di rispondere',
  'ferma il timer',
  'il silenzio degli innocenti',
  'chi ha scritto il silenzio degli innocenti',
  'come apro una nuova chat?',
  'come apro una nuova chat',
  'apri la mappa e mostrami Roma',
  'chiudi la mappa e apri il calendario',
  'leggi la mail di Mario',
  'leggila',
  'leggimela',
  'ripeti',
  'ripeti dopo di me: ciao',
  'stop alla guerra in Ucraina, cosa ne pensi',
  'basta che funzioni',
  'zitto e mosca',
  'Perché mi dici di stare zitto?',
  'nuova chat con il modello heretic',
  'la mappa è aperta?',
  'apri la mappa?',
  'ferma?',
  'Stop?',
  'Posso fermare la generazione?',
  'mappa',
  'apri',
  'chiudi',
  'nuova',
  'leggi il file allegato',
  'rileggi la mail prima di inviarla',
  'ripeti la ricerca',
  'fermo immagine',
  "fermate dell'autobus a Roma",
  'basta con le domande, dimmi il prezzo di Apple',
  'Metti uno stop a 150 dollari su Apple',
  'Vergilius',
  'ok grazie',
  'per favore',
  '',
  'ferma ' + 'la generazione '.repeat(8),
  'apri la mappa della metro di Milano',
  'mostrami la mappa del Mar Rosso',
  'leggi ad alta voce il documento',
  "cos'è il silenzio stampa",
  'Taci tu, dimmi le notizie',
  'smetti di usare il browser e rispondi',
  'nuova chat? no, continua qui',
  'interrompi la ricerca e dammi i risultati',
  'ssh',
  '.ssh',
];

test('almeno 40 frasi per parte', () => {
  assert.ok(DEVONO.length >= 40, `positivi: ${DEVONO.length}`);
  assert.ok(NON_DEVONO.length >= 40, `negativi: ${NON_DEVONO.length}`);
});

test('le frasi di comando scattano col comando giusto', () => {
  const sbagliate = [];
  for (const [frase, atteso, fonte = 'scritto'] of DEVONO) {
    const c = riconosciComando(frase, fonte);
    if (!c || c.id !== atteso) sbagliate.push(`${JSON.stringify(frase)} -> ${c ? c.id : 'null'} (atteso ${atteso})`);
  }
  assert.deepEqual(sbagliate, []);
});

test('nessun falso positivo, ne\' a voce ne\' scritto', () => {
  const scattate = [];
  for (const frase of NON_DEVONO) {
    for (const fonte of ['scritto', 'voce']) {
      if (frase === 'ripeti' && fonte === 'voce') continue;   // a voce e' un comando (vedi sotto)
      const c = decidi(frase, { fonte });
      if (c) scattate.push(`${JSON.stringify(frase)} (${fonte}) -> ${c.id}`);
    }
  }
  assert.deepEqual(scattate, []);
});

test('normalizza: accenti, apostrofi, contorno e ripetizioni', () => {
  assert.equal(normalizza('  Vergilius, BASTA COSÌ!!  '), 'basta cosi');
  assert.equal(normalizza('Leggi l’ultima risposta.'), 'leggi l ultima risposta');
  // Il contorno non si mangia mai tutta la frase: resta 'ok', che non e' un comando.
  assert.equal(normalizza('ok ok ok'), 'ok');
  assert.equal(riconosciComando('ok ok ok'), null);
  assert.equal(normalizza('stop?'), '');
});

test('"ripeti" secco vale solo a voce', () => {
  assert.equal(riconosciComando('ripeti', 'scritto'), null);
  assert.equal(riconosciComando('Ripeti.', 'voce').id, 'leggi');
});

test('contesto: allegato in attesa, domanda del modello, niente in corso', () => {
  // Con un file allegato la frase e' per il modello.
  assert.equal(decidi('leggi', { allegati: true }), null);
  assert.equal(decidi('apri la mappa', { allegati: true }), null);
  assert.equal(decidi('stop', { allegati: true, inCorso: false }), null);
  // ...ma durante una risposta "ferma" resta lo stop anche con un file in attesa.
  assert.equal(decidi('ferma', { allegati: true, inCorso: true }).id, 'ferma');
  // Il modello ha appena chiesto qualcosa: le parole secche possono essere la risposta.
  assert.equal(decidi('leggi', { ultimaEDomanda: true }), null);
  assert.equal(decidi('rileggi', { ultimaEDomanda: true }), null);
  assert.equal(decidi('ripeti', { fonte: 'voce', ultimaEDomanda: true }), null);
  assert.equal(decidi('stop', { ultimaEDomanda: true, inCorso: false }), null);
  // ...ma se c'e' qualcosa da fermare "stop" resta un comando.
  assert.equal(decidi('stop', { ultimaEDomanda: true, inCorso: true }).id, 'ferma');
  // Le forme esplicite non dipendono dalla domanda.
  assert.equal(decidi('leggi la risposta', { ultimaEDomanda: true }).id, 'leggi');
  assert.equal(decidi('apri la mappa', { ultimaEDomanda: true }).id, 'apri-mappa');
  assert.equal(decidi('nuova chat', { ultimaEDomanda: true }).id, 'nuova-chat');
});

test('voce: "ferma" durante una risposta annulla il turno e ferma tutto', () => {
  azzera();
  finestra.__odysseusChatBusy = true;
  finestra.aiTTSManager.isPlaying = true;
  assert.equal(turnoVocale('Ferma!'), true);
  assert.deepEqual(chiamate, [['abort', true], ['tts-stop']]);
  assert.deepEqual(avvisi, ['Fermato.']);
});

test('voce: una domanda con le stesse parole passa al modello senza effetti', () => {
  azzera();
  finestra.__odysseusChatBusy = true;
  assert.equal(turnoVocale('come si ferma un motore?'), false);
  assert.equal(turnoVocale('ferma la mappa su Roma e dimmi il meteo'), false);
  assert.deepEqual(chiamate, []);
  assert.deepEqual(avvisi, []);
});

test('leva spenta: nessun comando', () => {
  azzera();
  stato.leva = '0';
  assert.equal(turnoVocale('stop'), false);
  const { preso, input } = casella('apri la mappa');
  assert.equal(preso, false);
  assert.equal(input.value, 'apri la mappa');
  assert.deepEqual(chiamate, []);
});

test('scritto: "apri la mappa" svuota la casella e apre il pannello', () => {
  azzera();
  const { preso, input } = casella('Apri la mappa');
  assert.equal(preso, true);
  assert.equal(input.value, '');
  assert.ok(chiamate.some(c => c[0] === 'mappa-apri'));
  assert.deepEqual(avvisi, ['Mappa aperta.']);
  // Chat vuota: la schermata di benvenuto torna com'era.
  assert.ok(chiamate.some(c => c[0] === 'benvenuto'));
});

test('scritto: "chiudi la mappa" e mappa gia\' chiusa', () => {
  azzera();
  stato.mappaAperta = true;
  assert.equal(casella('chiudi la mappa').preso, true);
  assert.equal(stato.mappaAperta, false);
  assert.equal(casella('chiudi la mappa').preso, true);
  assert.deepEqual(avvisi, ['Mappa chiusa.', 'La mappa è già chiusa.']);
});

test('scritto: "nuova chat" usa il pulsante esistente', () => {
  azzera();
  assert.equal(casella('Nuova chat').preso, true);
  assert.ok(chiamate.some(c => c[0] === 'nuova-chat'));
});

test('scritto: "ferma" a riposo, con e senza domanda del modello', () => {
  azzera();
  stato.messaggi = [msgFinto('Ecco il meteo di Roma.')];
  assert.equal(casella('ferma').preso, true);
  assert.deepEqual(avvisi, ['Niente da fermare.']);
  assert.ok(!chiamate.some(c => c[0] === 'abort'));
  azzera();
  stato.messaggi = [msgFinto('Che segnale e\' quello rosso ottagonale?')];
  assert.equal(casella('stop').preso, false);   // e' la risposta al quiz
});

test('scritto: "leggi" usa il pulsante della risposta o la coda della voce', () => {
  azzera();
  let cliccato = 0;
  stato.messaggi = [msgFinto('Prima risposta.'), msgFinto('<think>ragiono</think>Ultima risposta.')];
  stato.pulsanteTts = { click: () => { cliccato++; } };
  assert.equal(casella('leggi').preso, true);
  assert.equal(cliccato, 1);
  azzera();
  stato.messaggi = [msgFinto('Risposta ricaricata dalla storia.')];
  assert.equal(casella('rileggi la risposta').preso, true);
  assert.deepEqual(chiamate.filter(c => c[0] === 'tts-leggi'), [['tts-leggi', 'Risposta ricaricata dalla storia.']]);
  // Ultima risposta che chiede qualcosa: "leggi" e' la risposta, va al modello.
  azzera();
  stato.messaggi = [msgFinto('Ho trovato la mail di Mario. Vuoi che te la legga?')];
  const { preso, input } = casella('leggi');
  assert.equal(preso, false);
  assert.equal(input.value, 'leggi');
});

test('scritto: con un allegato in attesa niente comandi', () => {
  azzera();
  stato.allegato = true;
  assert.equal(casella('leggi').preso, false);
  assert.equal(turnoVocale('apri la mappa'), false);
});
