/*
 * Vergilius: banner dei cookie nel browser del modello.
 *
 * Decisione del proprietario: i banner si RIFIUTANO SEMPRE, non si accettano MAI.
 *
 * Questo file e' la testa dell'init script di Playwright MCP (`--init-script`):
 * gira in ogni pagina e in ogni iframe, prima degli script della pagina.
 * `src/browser_consent.py` lo compone con:
 *   - le regole compatte di DuckDuckGo autoconsent (MPL-2.0, `src/vendor/autoconsent/`),
 *     al posto di `/*@@RULES@@*\/null`;
 *   - il pacchetto `autoconsent.playwright.js`, accodato senza modifiche, che legge
 *     `window.autoconsentSendMessage` definito qui sotto.
 *
 * Tre livelli, in quest'ordine:
 *   1. autoconsent in modalita' opt-out (regole curate per centinaia di CMP, anche
 *      dentro gli iframe; euristica solo "reject": clicca soltanto pulsanti di rifiuto);
 *   2. regole nostre: selettori noti delle CMP diffuse in Italia/UE e pulsanti per testo
 *      (esempi: "Rifiuta tutto", "Rifiuta tutti", "Solo necessari", "Continua senza
 *      accettare", "Reject all", "Decline", "Necessary only"), anche negli iframe e nelle
 *      shadow root aperte; se c'e' solo "accetta", la X solo se chiudere non vale consenso;
 *   3. guardia: mentre agiamo noi, un click automatico (non generato da un utente) su un
 *      pulsante di accettazione ("Accetta", "Accept", "OK", "Agree", "Consenti") viene
 *      annullato e registrato. I click veri (utente o modello via Playwright) non si toccano.
 *
 * Il frame principale raccoglie gli esiti di tutti i frame (postMessage) ed espone
 * `window.__vgConsent.settle(budget_ms)`, chiamato da `browser_page_state.js`.
 */
(() => {
  'use strict';
  if (window.__vgConsent) return;

  let TOP = false;
  try { TOP = window.top === window; } catch (e) { TOP = false; }

  const RULES = /*@@RULES@@*/null;
  const TAG = 'vgc1';

  const S = {
    v: 1,
    ac: [],          // messaggi di autoconsent (di tutti i frame, solo nel principale)
    clicks: [],      // etichette dei click automatici lasciati passare
    guarded: [],     // click di accettazione annullati dalla guardia
    fb: [],          // esiti delle regole nostre
    carried: null,   // esito portato oltre un ricaricamento della pagina
    guardUntil: 0,
    paywallSeen: false, // la pagina ha mostrato un muro "paga o accetta"
    // console.debug originale, preso prima degli script della pagina (molti siti la
    // spengono): `browser_page_state.js` ci copia l'esito per Python.
    log: (() => { try { return console.debug.bind(console); } catch (e) { return null; } })(),
  };
  try {
    Object.defineProperty(window, '__vgConsent', { value: S, configurable: false, enumerable: false, writable: false });
  } catch (e) {
    return;
  }

  const now = () => Date.now();
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  // --- testi ---------------------------------------------------------------
  // Minuscolo, niente apostrofi ("don't" -> "dont"), punteggiatura/frecce/emoji -> spazio.
  const norm = (s) => String(s || '')
    .toLowerCase()
    .replace(/[‘’“”'"`´]/g, '')
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim();

  // Pulsanti di rifiuto: corrispondenza sull'intera etichetta normalizzata.
  const REJECT = new RegExp('^(?:' + [
    'rifiuta(?:re)?(?: tutt[oiae])?(?: (?:i |gli )?cookies?)?(?: e chiudi)?',
    'rifiuta (?:i |tutti i )?(?:cookies? )?(?:non necessari|non essenziali|facoltativi|opzionali|aggiuntivi|di profilazione|di terze parti)',
    'rifiuto(?: tutto| tutti)?', 'non accett[oa](?: tutto)?', 'non acconsento', 'nega(?: tutto| il consenso)?', 'nego il consenso',
    '(?:accetta |accetto |usa |consenti |continua con |prosegui con |mantieni )?(?:solo|soltanto|unicamente) (?:i |gli )?(?:cookies? )?(?:strettamente )?(?:necessari|tecnici|essenziali|obbligatori|funzionali)(?: cookies?)?',
    '(?:continua|prosegui|chiudi|naviga) senza accettare',
    'reject(?: all)?(?: cookies)?', 'reject (?:all )?(?:non essential|optional|additional|unnecessary|marketing)(?: cookies)?',
    'decline(?: all)?(?: cookies)?', 'decline (?:all )?(?:optional|non essential|additional)(?: cookies)?',
    'deny(?: all)?(?: cookies)?', 'refuse(?: all)?(?: cookies)?', '(?:i )?disagree(?: to all)?',
    '(?:i )?do not (?:agree|accept|consent)', '(?:i )?dont (?:agree|accept|consent)',
    '(?:accept |allow |use |continue with )?(?:only )?(?:strictly )?(?:necessary|essential|required)(?: cookies)?(?: only)?',
    'continue without (?:accepting|agreeing|consenting)',
    '(?:alle )?ablehnen', 'nur (?:notwendige|essenzielle|erforderliche)(?: cookies)?(?: akzeptieren| zulassen| verwenden)?',
    'tout refuser', 'refuser(?: tout)?', 'continuer sans accepter',
    'rechazar(?: todo| todas| cookies)?', 'solo (?:las )?(?:necesarias|esenciales)', 'rejeitar(?: tudo| todos)?', '(?:alles )?weigeren',
  ].join('|') + ')$');

  // Parole di accettazione. Un'etichetta che le contiene e' un "accetta" (ne' noi ne'
  // autoconsent la premiamo) salvo negazioni o parole "sicure", vedi isAcceptish.
  const ACCEPTISH = /(?:^| )(?:accett\S*|acconsent\S*|consen\S*|autorizz\S*|accept\S*|agree\S*|allow\S*|akzept\S*|zustimm\S*|einverstanden|zulass\S*|erlaub\S*|accepter|jaccepte|autoris\S*|acept\S*|aceit\S*|aceito|permit\S*|akkoord|toestaan|daccord\S*|approv\S*|confirm\S*|conferm\S*|ok|okay|capito|va bene|got it|understood|continu\S*|prosegui\S*|fine)(?: |$)/;
  // Negazioni e rifiuti: vincono sempre ("Continua senza accettare", "Don't accept").
  // Tutte le liste qui sotto guardano l'INIZIO di una parola, non una sottostringa.
  const NEGATION = /(?:^| )(?:rifiut|reject|declin|deny|denied|refus|disagree|dont|do not|non accett|non acconsent|nega|nego|senza|without|ablehn|verweiger|weiger|refuser|rechaz|rejeit)/;
  // Parole che rendono "sicura" un'etichetta con un verbo di accettazione
  // ("Accetta solo i necessari", "Conferma le mie scelte").
  const SAFE = /(?:^| )(?:solo|soltanto|unicamente|only|necessar|essenzial|essential|tecnic|obbligator|required|funzional|notwendig|essenziell|erforderlich|salva|save|conferma|confirm|selezion|selection|selected|scelt|choice|preferenz|preference|impostazion|setting|personalizz|customi|gestisci|manage|opzion|option)/;
  // "non necessari", "non-essential": non rendono sicura un'etichetta.
  const NOT_NEEDED = /(?:^| )(?:non|not|nicht) (?:strettamente |strictly )?(?:necessar|essenzial|essential|tecnic|obbligator|required|funzional|notwendig|essenziell|erforderlich)\S*/g;
  // Verbo di accettazione + "tutto": vince sulle parole sicure ("Accetta tutto e
  // salva", "Accept all options").
  const ALL_WORD = /(?:^| )(?:all|alle|alles|tutt[oiae]|tout|toutes|tous|todas|todos|todo)(?: |$)/;
  const isAcceptish = (label) => {
    const t = norm(label);
    if (!t || t.length > 80 || !ACCEPTISH.test(t)) return false;
    if (NEGATION.test(t)) return false;
    if (ALL_WORD.test(t)) return true;
    return !SAFE.test(t.replace(NOT_NEEDED, ' '));
  };

  // Prova per dire "c'e' un banner": un modulo di iscrizione, un invito o una chat
  // con la parola "privacy" non bastano, serve "cookie" o consenso + finalita'/partner.
  const STRONG_COOKIE = /cookie|gdpr|\btcf\b|consen[st]\w*[\s\S]{0,400}?(?:partner|finalit|purpose|tracciament|tracking|pubblicit|advertis|profilazion|fornitori|vendor)|(?:partner|finalit|purpose|fornitori|vendor)[\s\S]{0,400}?consen[st]/i;
  // La X del banner NON si preme se il testo dice che chiudere vale come consenso.
  // Si guarda frase per frase: in una frase che parla di chiudere (o continuare,
  // scorrere) una parola di consenso fuori da una negazione ("senza accettare")
  // basta a lasciare stare la X. Nel dubbio la X resta: meglio left_open.
  const CLOSE_TRIGGER = /chiud|chiusura|cliccando (?:sulla |sull |la )?x\b|clicking (?:on )?(?:the )?x\b|\bclos(?:e|es|ing)\b|dismiss|continuando|proseguendo|continuing|if you continue|scorrendo|scrolling|fermant|fermer|en continuant|schlie(?:ss|ß)|weitersurf|cerrar|cerrando|cierras/i;
  const CONSENT_WORD = /acconsent|accett|consen[st]|agree|accept|akzeptier|zustimm|stimm(?:en|st) (?:sie|du)\b|einverstanden|einwillig|acept/i;
  const NO_CONSENT = /(?:senza|without|sans|ohne|sin|non|not|nicht|pas)\s+(?:(?:il|i|tuo|tuoi|your|the|prestare|dare|giving|aver|having|votre|ihre?|dein\w*)\s+)*(?:acconsent|accett|consen[st]|agree|accept|zustimm|zuzustimm|einwillig|acept)\w*/gi;
  const closeMeansConsent = (prose) => String(prose || '')
    .replace(/\s+/g, ' ')
    .split(/[.!?]+/)
    .some((s) => CLOSE_TRIGGER.test(s) && CONSENT_WORD.test(s.replace(NO_CONSENT, ' ')));
  const CLOSE_LABEL = /^(?:x|chiudi|close|dismiss|chiudi banner|close banner|chiudi informativa|chiudi questa informativa|chiudi il banner|close this notice|close cookie banner|close the cookie banner|chiudi il banner dei cookie)$/;

  // Selettori di pulsanti di rifiuto delle CMP diffuse (l'etichetta viene controllata lo stesso).
  const REJECT_SEL = [
    '#onetrust-reject-all-handler', '.ot-pc-refuse-all-handler',
    '#didomi-notice-disagree-button', '.didomi-continue-without-agreeing', '#didomi-popup .didomi-button-standard.didomi-button-highlight[aria-label^="Disagree"]',
    '#CybotCookiebotDialogBodyButtonDecline', '#CybotCookiebotDialogBodyLevelButtonLevelOptinDeclineAll',
    '.iubenda-cs-reject-btn',
    'button[data-testid="uc-deny-all-button"]', '#uc-center-container button[data-action-type="deny"]',
    '#truste-consent-required', '.truste-consent-required',
    '.fc-cta-do-not-consent',
    'button.sp_choice_type_13', 'button[title="Reject all" i]', 'button[title="Rifiuta tutto" i]',
    '#cmpbntnotxt', '.cmpboxbtnno', '#cmpwelcomebtnno a',
    '.cky-btn-reject', '.cmplz-deny', '#cn-refuse-cookie', 'a[data-cookie-refuse]', '.brlbs-btn-accept-only-essential',
    '#axeptio_btn_dismiss', '.cm-btn-decline', '.osano-cm-denyAll', '[data-tid="banner-decline"]',
    '#ccc-reject-settings', '#ccc-notify-reject', '#cookie_action_close_header_reject', '[data-cli_action="reject"]',
    '.cc-deny', '#cookiescript_reject', '.moove-gdpr-infobar-reject-btn', '#wt-cli-reject-btn',
    'form[action*="consent."][action$="/save"]:has(input[name="set_eom"][value="true"]) button',
  ].join(',');

  // Contenitori noti di banner/finestre di consenso.
  const ROOT_SEL = [
    '#onetrust-banner-sdk', '#onetrust-pc-sdk', '#didomi-notice', '#didomi-popup', '#didomi-host',
    '#CybotCookiebotDialog', '#iubenda-cs-banner', '.qc-cmp2-container', '#qc-cmp2-ui', '#usercentrics-root',
    '#usercentrics-cmp-ui', '#truste-consent-track', '#consent_blackbar', '.truste_box_overlay', '.fc-consent-root',
    '#cmpbox', '#cmpwrapper', '#cookie-law-info-bar', '.cky-consent-container', '#cmplz-cookiebanner-container',
    '#cookie-notice', '#BorlabsCookieBox', '.axeptio_mount', '#klaro', '.osano-cm-window', '#termly-code-snippet-support',
    '#ccc', '#cookiescript_injected', 'ytd-consent-bump-v2-lightbox', 'form[action*="consent."]',
    '[id^="sp_message_container"]', '#moove_gdpr_cookie_info_bar', '#gdpr-cookie-message',
  ].join(',');
  const GENERIC_SEL = [
    '[role="dialog"]', '[role="alertdialog"]', '[aria-modal="true"]', 'dialog[open]',
    '[id*="cookie" i]', '[class*="cookie" i]', '[id*="consent" i]', '[class*="consent" i]', '[id*="gdpr" i]',
    '[class*="gdpr" i]', '[id*="privacy" i]', '[class*="privacy" i]', '[id*="banner" i]', '[class*="banner" i]',
  ].join(',');
  const CLICKABLE_SEL = 'button, a, [role="button"], [role="link"], input[type="button"], input[type="submit"], [onclick]';
  const CONSENT_FRAME = /sp_message_iframe|privacy-mgmt|trustarc|truste|consent|cookielaw|onetrust|didomi|quantcast|usercentrics|cookiebot|iubenda|gdpr|sourcepoint|fundingchoices|cmp/i;

  // --- DOM -----------------------------------------------------------------
  const visibleBox = (el, minW = 1, minH = 1) => {
    try {
      if (!el || !el.getBoundingClientRect) return false;
      const r = el.getBoundingClientRect();
      if (r.width < minW || r.height < minH) return false;
      if (el.checkVisibility && !el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) return false;
      return true;
    } catch (e) {
      return false;
    }
  };
  const textOf = (el, max = 3000) => {
    try { return String(el.innerText || el.textContent || '').slice(0, max); } catch (e) { return ''; }
  };
  const labelOf = (el) => {
    if (!el) return '';
    if (el.tagName === 'INPUT') return String(el.value || el.getAttribute('aria-label') || '');
    const t = textOf(el, 200).trim();
    return t || String(el.getAttribute('aria-label') || el.getAttribute('title') || '');
  };
  const clickableOf = (el) => {
    try { return el && el.closest ? (el.closest(CLICKABLE_SEL) || el) : el; } catch (e) { return el; }
  };

  const qsa = (root, sel) => {
    try { return Array.from(root.querySelectorAll(sel)); } catch (e) { return []; }
  };
  // Radici in cui cercare: il documento piu' le shadow root aperte (fino a 3 livelli).
  // Il giro su tutti gli elementi costa: il risultato vale 400 ms.
  let rootsCache = null;
  let rootsAt = 0;
  const searchRoots = () => {
    if (rootsCache && now() - rootsAt < 400) return rootsCache;
    const roots = [document];
    const walk = (root, depth) => {
      if (depth > 3) return;
      for (const el of qsa(root, '*')) {
        if (el.shadowRoot && roots.length < 40) {
          roots.push(el.shadowRoot);
          walk(el.shadowRoot, depth + 1);
        }
      }
    };
    walk(document, 1);
    rootsCache = roots;
    rootsAt = now();
    return roots;
  };
  // Testo del banner SENZA le etichette dei pulsanti: "Chiudi" + "Accetta" non sono
  // una frase che dice "chiudendo accetti". I link lunghi (dentro la frase) restano.
  const CONTROL_SEL = 'button, a, [role="button"], [role="link"], input';
  const proseOf = (container, max = 4000, depth = 0) => {
    let out = '';
    try {
      const doc = container.ownerDocument || document;
      const walker = doc.createTreeWalker(container, NodeFilter.SHOW_TEXT);
      for (let n = walker.nextNode(); n && out.length < max; n = walker.nextNode()) {
        const ctl = n.parentElement && n.parentElement.closest(CONTROL_SEL);
        if (ctl && textOf(ctl, 60).trim().length <= 40) continue;
        out += ' ' + n.nodeValue;
      }
      // anche il testo dentro le shadow root annidate (banner fatti di componenti)
      if (depth < 3) {
        if (container.shadowRoot) out += ' ' + proseOf(container.shadowRoot, max, depth + 1);
        for (const el of qsa(container, '*')) {
          if (out.length >= max) break;
          if (el.shadowRoot) out += ' ' + proseOf(el.shadowRoot, max, depth + 1);
        }
      }
    } catch (e) {
      return textOf(container, max);
    }
    return out.slice(0, max);
  };
  // Testo anche dentro le shadow root annidate (textContent non le attraversa).
  const deepText = (root, max = 4000) => {
    let out = '';
    const walk = (node, depth) => {
      if (out.length >= max) return;
      try { out += ' ' + String(node.textContent || ''); } catch (e) { /* niente */ }
      if (depth >= 3) return;
      for (const el of qsa(node, '*')) {
        if (el.shadowRoot) walk(el.shadowRoot, depth + 1);
        if (out.length >= max) return;
      }
    };
    walk(root, 0);
    return out.slice(0, max);
  };
  // Un banner vero sta sopra la pagina: posizione fissa/sticky (sua o di un antenato
  // vicino) oppure semantica di finestra di dialogo. Cosi' un pie' di pagina con la
  // parola "privacy" non passa per banner.
  const isOverlay = (el) => {
    let cur = el;
    for (let i = 0; i < 5 && cur && cur.nodeType === 1; i += 1) {
      const role = cur.getAttribute('role');
      if (role === 'dialog' || role === 'alertdialog' || cur.getAttribute('aria-modal') === 'true') return true;
      if (cur.tagName === 'DIALOG' && cur.open) return true;
      try {
        const pos = getComputedStyle(cur).position;
        if (pos === 'fixed' || pos === 'sticky') return true;
      } catch (e) { return false; }
      cur = cur.parentElement;
    }
    return false;
  };

  // Contenitori di consenso nel frame corrente. strict=true: solo quelli che stanno
  // sopra la pagina (per dire "banner visibile" e per la X); strict=false: anche quelli
  // nel flusso (per cercare un pulsante di rifiuto, che ha comunque un'etichetta esatta).
  const consentContainers = (roots, strict) => {
    const out = [];
    const seen = new Set();
    const add = (el) => { if (el && !seen.has(el)) { seen.add(el); out.push(el); } };
    for (const root of roots) {
      qsa(root, ROOT_SEL).forEach(add);
      // strict: contano solo i contenitori sopra la pagina. Prima contavano anche i
      // grandi contenitori del sito con "cookie" nel pie' di pagina, e su Repubblica
      // il muro, in fondo al body, non veniva mai raggiunto.
      let n = 0;
      let looked = 0;
      for (const el of qsa(root, GENERIC_SEL)) {
        if (n >= 80 || looked >= 800) break;
        looked += 1;
        if (!visibleBox(el, 180, 30)) continue;
        const txt = String(el.textContent || '').slice(0, 4000);
        // anche per cercare il rifiuto serve un testo di consenso vero: una finestra
        // d'invito o un widget che nomina solo "privacy" non e' un banner
        if (!STRONG_COOKIE.test(txt)) continue;
        if (strict && !isOverlay(el)) continue;
        n += 1;
        add(el);
      }
      // la shadow root di un host di consenso conta come contenitore
      if (root !== document && root.host && (root.host.matches(ROOT_SEL) || STRONG_COOKIE.test(deepText(root)))) add(root);
    }
    // in un iframe che mostra solo il banner (Sourcepoint, TrustArc...) il contenitore e' la pagina
    if (!TOP && document.body) {
      const t = textOf(document.body, 6000);
      if (t.length < 6000 && STRONG_COOKIE.test(t)) add(document.body);
    }
    return out;
  };
  // Pulsanti del contenitore, anche dentro shadow root annidate (banner fatti di
  // componenti: il testo in uno, i pulsanti in un altro).
  const clickablesIn = (container) => {
    const found = [];
    const walk = (root, depth) => {
      found.push(...qsa(root, CLICKABLE_SEL));
      if (depth >= 3) return;
      if (root.shadowRoot) walk(root.shadowRoot, depth + 1);
      for (const el of qsa(root, '*')) {
        if (el.shadowRoot) walk(el.shadowRoot, depth + 1);
      }
    };
    walk(container, 0);
    return Array.from(new Set(found)).filter((el) => !el.disabled && visibleBox(el, 8, 8));
  };
  const hasVisibleButton = (container) => {
    if (container.nodeType === 11) return clickablesIn(container).length > 0; // shadow root
    if (container.shadowRoot) return clickablesIn(container).length > 0;
    return visibleBox(container, 180, 30) && clickablesIn(container).length > 0;
  };

  // "Paga o accetta": l'unico rifiuto e' un abbonamento. Non si preme (porterebbe
  // alla cassa) e il modello deve saperlo.
  const PAYWALL = /abbona|abbonati|subscribe|subscription|abonn|abonnier|pur.?abo|werbefrei|zahlen/i;
  // Pulsante di una scelta sul consenso: rifiuta, accetta, preferenze, abbonati, X.
  const CHOICE = /impostazion|preferenz|personalizz|gestisci|opzioni|scelte|settings|preferences|customi[sz]|manage|options|einstellung|param[eè]tr|configur|abbona|subscri|abonn/i;
  const isChoice = (b) => {
    const l = labelOf(b).trim().slice(0, 80);
    const t = norm(l);
    if (!t) {
      // icona senza testo: conta solo se e' una X di chiusura
      const cls = String(b.className && b.className.baseVal !== undefined ? b.className.baseVal : b.className || '') + ' ' + (b.id || '');
      return /close|dismiss|chiudi/i.test(cls);
    }
    return t === 'x' || CLOSE_LABEL.test(t) || REJECT.test(t) || isAcceptish(l) || CHOICE.test(l);
  };
  // Un banner di consenso e' visibile in questo frame? (risultato valido 200 ms)
  let bannerCache = false;
  let bannerAt = 0;
  let bannerPaywall = false;
  const bannerHere = () => {
    if (now() - bannerAt < 200) return bannerCache;
    bannerCache = false;
    bannerPaywall = false;
    // Tutti i contenitori, non solo il primo: dopo "Rifiuta e abbonati" Repubblica
    // mostra le offerte in un livello e il muro con i pulsanti in un altro.
    for (const c of consentContainers(searchRoots(), true)) {
      if (c.nodeType !== 11 && !c.shadowRoot && !visibleBox(c, 180, 30)) continue;
      // serve almeno un pulsante di scelta: una testata fissa che parla di cookie
      // (il sito di Cookiebot) non e' un banner
      const buttons = clickablesIn(c).filter(isChoice);
      if (!buttons.length) continue;
      bannerCache = true;
      // pulsante "rifiuta e abbonati", oppure un livello del muro che parla di
      // abbonamento (le offerte di Repubblica dopo il rifiuto)
      if (buttons.some((b) => PAYWALL.test(labelOf(b)) && PAYWALL_REJECT.test(labelOf(b)))
        || PAYWALL.test(textOf(c, 3000))) {
        bannerPaywall = true;
        break;
      }
    }
    bannerAt = now();
    return bannerCache;
  };
  // Il banner di questa pagina e' un "paga o accetta"? Si guarda anche quando e'
  // nascosto (autoconsent lo nasconde mentre lavora nel pannello delle preferenze).
  const PAYWALL_REJECT = /rifiut|reject|refus|ablehn|decline/i;
  const paywallPresent = () => {
    if (bannerPaywall || S.paywallSeen) return true;
    for (const root of searchRoots()) {
      for (const c of qsa(root, ROOT_SEL)) {
        for (const b of qsa(c, CLICKABLE_SEL)) {
          const l = labelOf(b);
          if (PAYWALL.test(l) && PAYWALL_REJECT.test(l)) return true;
        }
      }
    }
    return false;
  };
  // Iframe di una CMP (dall'id, dal nome, dal titolo o dall'indirizzo).
  const isConsentFrame = (f) => {
    let where = '';
    try {
      const u = new URL(f.src || f.getAttribute('src') || '', location.href);
      where = u.hostname + u.pathname;
    } catch (e) { where = ''; }
    return CONSENT_FRAME.test([f.id, f.name, f.title, where].join(' '));
  };
  // ...o un iframe di consenso visibile, visto dal frame principale.
  const consentFrameVisible = () => qsa(document, 'iframe').some((f) => isConsentFrame(f) && visibleBox(f, 150, 80));
  // Finestre degli iframe di consenso di questo frame: solo a loro si chiede di
  // agire. Widget, pubblicita' e video incorporati non si toccano.
  const consentChildren = () => {
    const out = [];
    for (const root of searchRoots()) {
      for (const f of qsa(root, 'iframe')) {
        if (!isConsentFrame(f)) continue;
        try { if (f.contentWindow) out.push(f.contentWindow); } catch (e) { /* niente */ }
      }
    }
    return out;
  };
  // `src` e' una finestra discendente di `win` (fino a 4 livelli)?
  const descends = (win, src, depth = 1) => {
    if (!win || !src || depth > 4) return false;
    let n = 0;
    try { n = win.frames.length; } catch (e) { return false; }
    for (let i = 0; i < n && i < 50; i += 1) {
      let w = null;
      try { w = win.frames[i]; } catch (e) { w = null; }
      if (w && (w === src || descends(w, src, depth + 1))) return true;
    }
    return false;
  };

  // Un pulsante dentro una finestra che non parla di cookie (invito, chat...) non e'
  // del banner, anche se un contenitore largo li tiene insieme.
  const inForeignDialog = (el) => {
    try {
      const d = el.closest('[role="dialog"], [role="alertdialog"], [aria-modal="true"], dialog');
      return !!d && !STRONG_COOKIE.test(deepText(d, 4000));
    } catch (e) {
      return false;
    }
  };

  // Click automatico su un pulsante di rifiuto (mai su un "accetta").
  const pressReject = async (el, via) => {
    const label = labelOf(el).trim().slice(0, 80);
    if (isAcceptish(label)) return null;
    // "Rifiuta e abbonati" (anche via selettore, es. `.iubenda-cs-reject-btn` di
    // Repubblica): apre le offerte di abbonamento, noi non lo premiamo.
    if (PAYWALL.test(label)) return null;
    S.guardUntil = now() + 1500;
    try { el.click(); } catch (e) { return null; }
    // conferma: il pulsante sparisce entro poco; se resta, un secondo click (alcune CMP
    // agganciano il gestore in ritardo), poi si accetta l'esito com'e'.
    for (let i = 0; i < 6; i += 1) {
      await sleep(60);
      if (!el.isConnected || !visibleBox(el, 2, 2)) return { status: 'rejected', via, label };
    }
    try { el.click(); } catch (e) { /* niente */ }
    await sleep(150);
    if (!el.isConnected || !visibleBox(el, 2, 2)) return { status: 'rejected', via, label };
    return { status: 'rejected', via: via + ':unconfirmed', label };
  };

  // Regole nostre nel frame corrente. mode: 'reject' oppure 'close' (la X).
  const runRules = async (mode) => {
    const roots = searchRoots();
    if (mode === 'reject') {
      for (const root of roots) {
        for (const el of qsa(root, REJECT_SEL)) {
          if (!el.disabled && visibleBox(el, 8, 8)) {
            const r = await pressReject(clickableOf(el), 'rules:selector');
            if (r) return r;
          }
        }
      }
      for (const c of consentContainers(roots, false)) {
        for (const el of clickablesIn(c)) {
          const label = labelOf(el);
          if (REJECT.test(norm(label)) && !inForeignDialog(el)) {
            const r = await pressReject(el, 'rules:text');
            if (r) return r;
          }
        }
      }
      return null;
    }
    if (mode === 'close') {
      for (const c of consentContainers(roots, true)) {
        if (!hasVisibleButton(c)) continue;
        if (closeMeansConsent(proseOf(c))) continue;
        for (const el of clickablesIn(c)) {
          if (inForeignDialog(el)) continue;
          const lab = norm(el.getAttribute('aria-label') || el.getAttribute('title') || labelOf(el));
          const cls = String(el.className && el.className.baseVal !== undefined ? el.className.baseVal : el.className || '') + ' ' + (el.id || '');
          const small = visibleBox(el, 4, 4) && el.getBoundingClientRect().width <= 64 && el.getBoundingClientRect().height <= 64;
          const looksClose = CLOSE_LABEL.test(lab) || (small && !norm(labelOf(el)) && /close|dismiss|chiudi/i.test(cls));
          if (!looksClose || isAcceptish(lab)) continue;
          const r = await pressReject(el, 'rules:close');
          if (r) return { status: 'closed', via: r.via, label: r.label || 'X' };
        }
      }
      return null;
    }
    return null;
  };

  // --- guardia -------------------------------------------------------------
  // Anche "rifiuta e abbonati": autoconsent lo preme come un rifiuto qualunque e su
  // 20minutes.fr la pagina finiva sul modulo di iscrizione all'abbonamento.
  window.addEventListener('click', (ev) => {
    if (ev.isTrusted || now() > S.guardUntil) return;
    let target = ev.target;
    try { target = (ev.composedPath && ev.composedPath()[0]) || ev.target; } catch (e) { /* niente */ }
    const el = clickableOf(target);
    const label = labelOf(el).trim().slice(0, 80);
    if (isAcceptish(label) || (PAYWALL.test(label) && PAYWALL_REJECT.test(label))) {
      ev.preventDefault();
      ev.stopImmediatePropagation();
      report('guard', { label });
    } else if (label) {
      report('click', { label });
    }
  }, true);

  // --- messaggi fra frame --------------------------------------------------
  function record(kind, data) {
    const item = Object.assign({}, data || {}, { t: now() }); // l'ora la mette chi riceve
    if (kind === 'ac') S.ac.push(item);
    else if (kind === 'click') S.clicks.push(item);
    else if (kind === 'guard') S.guarded.push(item);
    else if (kind === 'fb') S.fb.push(item);
  }
  function report(kind, data) {
    if (TOP) { record(kind, data); return; }
    try { window.top.postMessage({ [TAG]: 'up', kind, data }, '*'); } catch (e) { /* niente */ }
  }
  // L'ordine di agire va solo agli iframe di consenso (vedi consentChildren).
  const broadcast = (msg) => {
    for (const w of consentChildren()) { try { w.postMessage(msg, '*'); } catch (e) { /* niente */ } }
  };
  window.addEventListener('message', (ev) => {
    const d = ev && ev.data;
    if (!d || typeof d !== 'object' || !d[TAG]) return;
    if (d[TAG] === 'up' && TOP) {
      // Riferiscono solo i frame di questa pagina; un esito delle regole ("fb") solo
      // un iframe di consenso: un widget o una pubblicita' non possono dire "rejected".
      if (!descends(window, ev.source)) return;
      if (d.kind === 'fb' && !consentChildren().some((w) => w === ev.source || descends(w, ev.source))) return;
      record(d.kind, d.kind === 'fb' ? Object.assign({}, d.data, { sub: true }) : d.data);
      return;
    }
    // l'ordine di agire arriva solo dal frame genitore
    if (d[TAG] === 'run' && !TOP && ev.source === window.parent) {
      broadcast(d);
      runRules(d.mode).then((r) => {
        if (r) report('fb', Object.assign({ id: d.id, frame: location.hostname }, r));
      }).catch(() => {});
    }
  });

  // --- autoconsent ---------------------------------------------------------
  // Configurazione: opt-out; euristica solo "reject"; niente prehide (inutile senza
  // schermo); regole cosmetiche si' (nascondono banner di sola informativa senza
  // premere nulla); log spenti.
  const AC_CONFIG = {
    enabled: true,
    autoAction: 'optOut',
    disabledCmps: [],
    enablePrehide: false,
    enableCosmeticRules: true,
    enableGeneratedRules: true,
    enableHeuristicDetection: false,
    heuristicMode: 'reject',
    enablePopupMutationObserver: false,
    detectRetries: 20,
    isMainWorld: true,
    visualTest: false,
    logs: { lifecycle: false, rulesteps: false, detectionsteps: false, evals: false, errors: false, messages: false, waits: false },
  };
  // Stessa selezione di `filterCompactRules` di autoconsent: nel frame principale le
  // regole generiche + quelle del sito; negli iframe solo quelle da iframe.
  const pickRules = (rules) => {
    const url = location.href;
    const ok = (rule) => {
      const ctx = rule[4];
      if (TOP && ctx === 1) return false;
      if (!TOP && [20, 22, 10, 12].includes(ctx)) return false;
      const pattern = rule[3];
      if (pattern) {
        try { if (url.match(pattern) === null) return false; } catch (e) { return false; }
      }
      return true;
    };
    const ix = rules.index || {};
    if (!TOP) {
      const range = ix.frameRuleRange || [0, 0];
      return { v: rules.v, s: rules.s, r: rules.r.slice(range[0], range[1]).filter(ok) };
    }
    const generic = rules.r.slice((ix.genericRuleRange || [0, 0])[0], (ix.genericRuleRange || [0, 0])[1]);
    const specific = rules.r.slice((ix.specificRuleRange || [0, 0])[0], (ix.specificRuleRange || [0, 0])[1]).filter(ok);
    return { v: rules.v, s: rules.s, r: generic.concat(specific) };
  };
  if (RULES && RULES.r) {
    const keep = (msg) => ({ type: msg.type, cmp: msg.cmp || '', result: msg.result, isCosmetic: !!msg.isCosmetic, frame: location.hostname });
    Object.defineProperty(window, 'autoconsentSendMessage', {
      configurable: true,
      enumerable: false,
      writable: false,
      value: (msg) => {
        try {
          const type = msg && msg.type;
          if (type === 'init') {
            setTimeout(() => {
              try {
                window.autoconsentReceiveMessage({ type: 'initResp', config: AC_CONFIG, rules: { compact: pickRules(RULES) } });
              } catch (e) { /* niente */ }
            }, 0);
          } else if (type === 'eval') {
            // con isMainWorld gli snippet girano gia' qui; una richiesta residua riceve "false"
            setTimeout(() => {
              try { window.autoconsentReceiveMessage({ type: 'evalResp', id: msg.id, result: false }); } catch (e) { /* niente */ }
            }, 0);
          } else if (type === 'popupFound') {
            S.guardUntil = now() + 10000;
            report('ac', keep(msg));
            // Un muro "paga o accetta" si riconosce adesso, prima che autoconsent lo
            // nasconda aprendo le preferenze (OneTrust su Il Sole 24 Ore).
            if (TOP) {
              const look = () => { try { if (paywallPresent()) S.paywallSeen = true; } catch (e) { /* niente */ } };
              look();
              setTimeout(look, 300);
            }
          } else if (type === 'optOutResult' || type === 'autoconsentDone') {
            S.guardUntil = now() + 400;
            report('ac', keep(msg));
          } else if (type === 'cmpDetected' || type === 'autoconsentError') {
            report('ac', keep(msg));
          }
        } catch (e) { /* niente */ }
        return Promise.resolve();
      },
    });
  }

  if (!TOP) return;

  // --- solo frame principale: esito per il modello ---------------------------
  // Un rifiuto puo' far ricaricare la pagina: l'esito passa alla pagina nuova solo
  // se e' la STESSA pagina (ricaricamento) e da pochi secondi.
  const CARRY_KEY = '__vgc_consent';
  const pageKey = () => String(location.href || '').split('#')[0];
  try {
    const raw = sessionStorage.getItem(CARRY_KEY);
    if (raw) {
      sessionStorage.removeItem(CARRY_KEY);
      const c = JSON.parse(raw);
      if (c && now() - c.t < 15000 && c.url === pageKey()) S.carried = c;
    }
  } catch (e) { /* niente */ }

  // Per le prove: come il gestore classifica un'etichetta (nessun effetto sulla pagina).
  S.classify = (label) => ({ reject: REJECT.test(norm(label)), accept: isAcceptish(label) });
  // Per le prove: il testo di un banner dice che chiuderlo vale consenso?
  S.closeMeansConsent = (text) => closeMeansConsent(text);

  // `seen`: istante dell'ultimo esito consegnato. Un esito si consegna una volta sola,
  // cosi' i click successivi nella stessa pagina non ripetono "rejected".
  let seen = 0;
  const fresh = (list) => list.filter((m) => m.t > seen);

  const acBusy = () => {
    const found = S.ac.some((m) => m.type === 'popupFound');
    const ended = S.ac.some((m) => m.type === 'optOutResult' || m.type === 'autoconsentDone');
    return found && !ended;
  };
  // autoconsent ha riconosciuto una CMP da poco: il banner puo' ancora comparire.
  const acJustDetected = () => S.ac.some((m) => m.type === 'cmpDetected' && now() - m.t < 1000);
  // CMP dello standard IAB TCF: `ping` (sola lettura) dice se la CMP e' ancora in
  // caricamento o se la sua finestra e' visibile. Cosi' un banner in arrivo si
  // aspetta, e una pagina con consenso gia' deciso non paga attese.
  const tcfPing = () => new Promise((resolve) => {
    let done = false;
    const end = (v) => { if (!done) { done = true; resolve(v); } };
    try {
      if (typeof window.__tcfapi !== 'function') { end(null); return; }
      window.__tcfapi('ping', 2, (p) => end(p && typeof p === 'object' ? p : null));
      setTimeout(() => end(null), 60);
    } catch (e) { end(null); }
  });
  const bannerComing = async () => {
    const p = await tcfPing();
    if (!p) return false;
    return p.cmpLoaded === false || p.displayStatus === 'visible';
  };

  // Un esito delle regole nostre vale solo se il banner non si vede piu': un click
  // finito altrove, o un pulsante di un iframe rimasto al suo posto, non e' un rifiuto.
  const bannerGone = (r) => {
    if (!r || (r.status !== 'rejected' && r.status !== 'closed')) return false;
    bannerAt = 0; // si guarda adesso, non il risultato in memoria
    if (bannerHere()) return false;
    return !(r.sub && /:unconfirmed$/.test(String(r.via || '')) && consentFrameVisible());
  };

  const verdict = (final) => {
    const fb = fresh(S.fb).find(bannerGone);
    if (fb) return { status: fb.status, via: fb.via, label: fb.label };
    if (fresh(S.guarded).length) return null; // autoconsent ha provato un "accetta": decidono le regole nostre
    const ac = fresh(S.ac);
    const done = ac.find((m) => m.type === 'autoconsentDone');
    const ok = ac.find((m) => m.type === 'optOutResult' && m.result);
    if (done && done.isCosmetic) return { status: 'closed', via: 'autoconsent:' + done.cmp, label: '' };
    if (done || (ok && now() - ok.t > 250)) {
      const m = done || ok;
      const found = S.ac.find((x) => x.type === 'popupFound');
      const since = found ? found.t - 200 : m.t - 15000;
      const pressed = S.clicks.filter((c) => c.t >= since).map((c) => c.label);
      // Nessun click: la regola ha solo nascosto il banner (es. "paga o accetta"
      // di Sourcepoint). Nulla e' accettato, ma nemmeno rifiutato.
      if (!pressed.length) return { status: 'closed', via: 'autoconsent:' + m.cmp + ':hidden', label: '' };
      const label = pressed.slice(-2).join(' > ');
      // Rifiuto salvato ma il banner resta: "paga o accetta" o banner che ricompare.
      // Entro 700 ms puo' essere l'animazione di chiusura (Cookiebot): allo scadere
      // del tempo vale l'esito di autoconsent, tranne per un muro "paga o accetta".
      if (bannerHere()) {
        const closing = now() - m.t < 700;
        if (closing && !final) return null;
        if (bannerPaywall) return { status: 'left_open', via: 'paywall', label };
        if (closing) return { status: 'rejected', via: 'autoconsent:' + m.cmp, label };
        return { status: 'left_open', via: 'reappeared', label };
      }
      // "Paga o accetta" (Il Sole 24 Ore): il rifiuto gratuito dal pannello delle
      // preferenze si salva, ma il muro torna poco dopo. Il suo pulsante "rifiuta e
      // abbonati" resta nella pagina anche mentre il muro e' nascosto.
      if (paywallPresent()) return { status: 'left_open', via: 'paywall', label };
      return { status: 'rejected', via: 'autoconsent:' + m.cmp, label };
    }
    return null;
  };

  let runId = 0;
  const runEverywhere = async (mode) => {
    runId += 1;
    const id = runId;
    broadcast({ [TAG]: 'run', mode, id });
    const here = await runRules(mode);
    if (here) {
      record('fb', Object.assign({ id, frame: location.hostname }, here));
      return bannerGone(here) ? here : null;
    }
    const until = now() + 300;
    while (now() < until) {
      const r = S.fb.find((x) => x.id === id);
      if (r) return bannerGone(r) ? r : null;
      await sleep(40);
    }
    return null;
  };
  // Le passate delle regole nostre sono gia' fallite su questa pagina (esito
  // left_open): le letture seguenti non le ripetono.
  let triedHere = false;

  const finish = (v, t0) => {
    const carried = v && v === S.carried;
    const out = Object.assign({ status: 'none', via: '', label: '' }, v || {});
    delete out.t;
    delete out.url;
    out.ms = now() - t0;
    seen = now();
    S.carried = null;
    if (!carried && (out.status === 'rejected' || out.status === 'closed')) {
      try {
        sessionStorage.setItem(CARRY_KEY, JSON.stringify({ status: out.status, via: out.via, label: out.label, t: now(), url: pageKey() }));
      } catch (e) { /* niente */ }
    }
    return out;
  };

  // Attende al massimo `budget` ms; se autoconsent sta rifiutando, fino a 1800 ms
  // (Cookiebot finisce in ~1,6 s). Un giro delle regole nostre (click + conferma,
  // anche negli iframe) costa fino a ~0,8 s e parte solo entro 1350 ms: l'attesa
  // resta sotto ~2,1 s anche nel caso peggiore (Python taglia comunque a 2,5 s).
  S.settle = async (budget) => {
    const t0 = now();
    const b = Math.max(0, Math.min(Number(budget) || 0, 1500));
    let deadline = t0 + b;
    const hard = t0 + Math.min(b + 600, 1800);
    const lastRun = t0 + Math.min(b + 300, 1500) - 150;
    let bannerSince = 0;
    let ranReject = triedHere;
    let ranClose = triedHere;
    // left_open dopo un rifiuto gia' tentato (nostro o di autoconsent): le letture
    // seguenti della stessa pagina non ripetono le passate.
    const settled = (v) => {
      if (v && v.status === 'left_open' && (ranReject || v.via === 'reappeared' || v.via === 'paywall')) triedHere = true;
      return finish(v, t0);
    };
    const MIN_AGE = 1200; // ms di vita della pagina prima di dire "nessun banner"
    for (;;) {
      const v = verdict();
      if (v) return settled(v);
      const busy = acBusy();
      const banner = busy || bannerHere() || consentFrameVisible();
      if (banner && !bannerSince) bannerSince = now();
      if (!banner) {
        if (S.carried) return finish(S.carried, t0);
        if (performance.now() >= MIN_AGE && !acJustDetected() && !(await bannerComing())) {
          return finish({ status: 'none' }, t0);
        }
      }
      const acGaveUp = !busy && (fresh(S.guarded).length > 0 || S.ac.some((m) => m.type === 'optOutResult' && !m.result));
      if (banner && !busy && !ranReject && now() < lastRun && (now() - bannerSince >= 300 || acGaveUp || b < 400)) {
        ranReject = true;
        const r = await runEverywhere('reject');
        if (r) return finish(r, t0);
      }
      if (banner && !busy && ranReject && !ranClose && now() < lastRun && (now() - bannerSince >= 600 || b < 400)) {
        ranClose = true;
        const r = await runEverywhere('close');
        if (r) return finish(r, t0);
      }
      if (busy && deadline < hard) deadline = hard;
      if (now() >= deadline) break;
      await sleep(60);
    }
    const v = verdict(true);
    if (v) return settled(v);
    if (acBusy()) {
      // autoconsent sta ancora rifiutando (es. OneTrust dal pannello delle preferenze:
      // ~3 s su Il Sole 24 Ore) e continua da solo dopo di noi. Se il banner e' un
      // "paga o accetta", il rifiuto gratuito non lo chiude comunque: si dice subito.
      return settled({ status: 'left_open', via: paywallPresent() ? 'paywall' : 'autoconsent:in_progress' });
    }
    if (bannerHere() || consentFrameVisible()) {
      // 'not_closed': un rifiuto o la X premuti, ma il banner e' ancora li'
      return settled({ status: 'left_open', via: bannerPaywall ? 'paywall' : (fresh(S.guarded).length ? 'guard' : (fresh(S.fb).length ? 'not_closed' : '')) });
    }
    if (S.carried) return finish(S.carried, t0);
    const p = await tcfPing();
    if (p && p.displayStatus === 'visible') return finish({ status: 'left_open', via: 'tcf' }, t0);
    return finish({ status: 'none' }, t0);
  };
})();
