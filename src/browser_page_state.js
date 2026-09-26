async () => {
  // Vergilius: stato della pagina per il modello, calcolato in modo deterministico.
  // Gira nel frame principale con `browser_evaluate`; e' una COSTANTE nostra (il
  // modello non ne controlla un carattere). Due parti:
  //   cookie  - esito del gestore dei banner (init script `browser_consent.js`),
  //             atteso al massimo per il budget indicato;
  //   blocked - "login" (campo password visibile in una pagina di accesso),
  //             "captcha" (reCAPTCHA/hCaptcha/Turnstile visibili, "verify you are human"...)
  //             oppure "none".
  const BUDGET = /*@@BUDGET@@*/0;
  // Estrattore del testo leggibile (`_PAGE_TEXT_JS` di browser_tools) e suo tetto:
  // testo e stato viaggiano nello STESSO browser_evaluate, perche' ogni chiamata a
  // Playwright MCP costa almeno mezzo secondo di assestamento.
  const TEXT_FN = /*@@TEXT@@*/null;
  const TEXT_MAX = /*@@TEXT_MAX@@*/0;
  // Etichetta unica di questa chiamata (solo esadecimale, scelta da Python): l'esito
  // viene copiato anche nella console, vedi in fondo.
  const TAG = /*@@TAG@@*/'';
  const t0 = Date.now();
  let cookie = null;
  const S = window.__vgConsent;
  if (S && typeof S.settle === 'function') {
    try { cookie = await S.settle(BUDGET); } catch (e) { cookie = { status: 'error', via: String(e && e.message || e).slice(0, 80) }; }
  }

  const vis = (el, w, h) => {
    try {
      const r = el.getBoundingClientRect();
      if (r.width < w || r.height < h) return false;
      if (el.checkVisibility && !el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) return false;
      return true;
    } catch (e) {
      return false;
    }
  };
  const all = (sel) => {
    try { return Array.from(document.querySelectorAll(sel)); } catch (e) { return []; }
  };
  let bodyText = '';
  try { bodyText = String((document.body && document.body.innerText) || ''); } catch (e) { bodyText = ''; }
  const title = String(document.title || '');

  let blocked = 'none';
  let why = '';

  // --- captcha ---------------------------------------------------------------
  const CAPTCHA_FRAME = /(?:google\.com|recaptcha\.net)\/recaptcha\/(?:api2|enterprise)\/(?:anchor|bframe)|hcaptcha\.com\/captcha|challenges\.cloudflare\.com|captcha-delivery\.com|arkoselabs\.com|funcaptcha\.com/i;
  for (const f of all('iframe')) {
    const src = String(f.src || f.getAttribute('src') || '');
    if (!CAPTCHA_FRAME.test(src)) continue;
    if (/[?&#]size=invisible/i.test(src)) continue; // reCAPTCHA v3 / invisibile: non blocca nessuno
    if (f.closest('.grecaptcha-badge')) continue;
    if (vis(f, 60, 40)) { blocked = 'captcha'; why = 'frame'; break; }
  }
  if (blocked === 'none') {
    const widgets = all('.g-recaptcha:not([data-size="invisible"]), .h-captcha:not([data-size="invisible"]), .cf-turnstile, #challenge-form, #challenge-stage, #cf-challenge-running, #px-captcha, #captcha-container');
    if (widgets.some((el) => vis(el, 40, 20))) { blocked = 'captcha'; why = 'widget'; }
  }
  if (blocked === 'none') {
    const CAPTCHA_TEXT = /verify (?:that )?you are (?:a )?human|verify you.?re (?:a )?human|verifica(?:re)? (?:di essere|che sei) (?:un )?(?:essere )?umano|i.?m not a robot|non sono un robot|are you a robot|sei un robot|press (?:&|and) hold|tieni premuto|checking (?:if the site connection is secure|your browser)|unusual traffic from your computer|traffico insolito/i;
    const CAPTCHA_TITLE = /^(?:just a moment|un momento|attention required|captcha|are you a robot)/i;
    if (CAPTCHA_TITLE.test(title.trim()) || (bodyText.length < 3000 && CAPTCHA_TEXT.test(bodyText))) {
      blocked = 'captcha';
      why = 'text';
    }
  }

  // --- login -------------------------------------------------------------------
  if (blocked === 'none') {
    const host = String(location.hostname || '');
    const path = String(location.pathname || '') + String(location.search || '');
    const LOGIN_PATH = /(?:^|[\/._=-])(?:log-?in|log-?on|sign-?in|sign_in|signon|accedi|accesso|auth|authorize|oauth2?|sso|idp|identifier|servicelogin|anmelden|connexion)(?=$|[\/._?#&=-])/i;
    const LOGIN_HOST = /^(?:accounts?|login|auth|signin|sso|idp|id|secure)\./i;
    const LOGIN_TITLE = /log ?in|sign ?in|accedi|accesso|anmelden|connexion|iniciar sesi/i;
    const loginUrl = LOGIN_HOST.test(host) || LOGIN_PATH.test(path);
    // I campi si cercano anche nelle shadow root aperte (web component, fino a 3
    // livelli) e negli iframe visibili della stessa origine: un campo password li'
    // dentro non deve passare per "blocked: none".
    const roots = [];
    const addRoots = (root, depth) => {
      if (roots.length >= 40) return;
      roots.push(root);
      if (depth >= 3) return;
      let els = [];
      try { els = Array.from(root.querySelectorAll('*')); } catch (e) { els = []; }
      for (const el of els) {
        if (roots.length >= 40) return;
        if (el.shadowRoot) addRoots(el.shadowRoot, depth + 1);
      }
    };
    addRoots(document, 0);
    const otherFrames = [];
    for (const f of all('iframe')) {
      if (!vis(f, 60, 40)) continue;
      let doc = null;
      try { doc = f.contentDocument; } catch (e) { doc = null; }
      if (doc && doc.documentElement) addRoots(doc, 1);
      else otherFrames.push(f);
    }
    const deep = (sel) => roots.flatMap((r) => {
      try { return Array.from(r.querySelectorAll(sel)); } catch (e) { return []; }
    });
    const passwords = deep('input[type="password"]').filter((i) => !i.disabled && vis(i, 30, 10));
    const inDialog = (el) => !!el.closest('[role="dialog"],[aria-modal="true"],dialog');
    if (passwords.length && (loginUrl || bodyText.length < 3000 || passwords.some(inDialog) || LOGIN_TITLE.test(title))) {
      blocked = 'login';
      why = 'password';
    } else if (!passwords.length && loginUrl && bodyText.length < 3000) {
      // primo passo di un accesso: solo utente/email (es. Google), la password arriva dopo
      const users = deep('input[autocomplete~="username"], input[type="email"], input[name*="user" i], input[name*="login" i], input[id*="identifier" i]')
        .filter((i) => !i.disabled && vis(i, 30, 10));
      if (users.length) { blocked = 'login'; why = 'username'; }
    }
    if (blocked === 'none') {
      // iframe di altra origine (non si legge dentro) grande e con un indirizzo di
      // accesso: e' un modulo di login. "Accedi con Google" (/gsi/) non blocca la pagina.
      for (const f of otherFrames) {
        let u = null;
        try { u = new URL(f.src || f.getAttribute('src') || '', location.href); } catch (e) { u = null; }
        if (!u || !/^https?:$/.test(u.protocol) || /\/gsi\//i.test(u.pathname)) continue;
        if (!vis(f, 250, 150)) continue;
        if (LOGIN_HOST.test(u.hostname) || LOGIN_PATH.test(u.pathname + u.search)) {
          blocked = 'login';
          why = 'frame';
          break;
        }
      }
    }
  }

  let text = null;
  if (typeof TEXT_FN === 'function') {
    try { text = String(TEXT_FN() || '').slice(0, TEXT_MAX + 200); } catch (e) { text = null; }
  }

  const out = JSON.stringify({
    text,
    cookie: cookie ? cookie.status : 'off',
    via: cookie ? String(cookie.via || '') : '',
    label: cookie ? String(cookie.label || '') : '',
    blocked,
    why,
    url: String(location.href || '').slice(0, 300),
    ms: Date.now() - t0,
  });
  // Copia dell'esito nella console, livello debug (fuori dal registro che vede il
  // modello). Playwright MCP, dopo ogni browser_evaluate, aspetta mezzo secondo piu'
  // le richieste di rete partite nel frattempo (fino a 5 s sulle pagine con molta
  // pubblicita'): Python legge questa copia con browser_console_messages, che non
  // aspetta nulla, e non paga quell'attesa. `S.log` e' console.debug preso
  // dall'init script prima degli script della pagina (che spesso la spengono).
  if (TAG) {
    try {
      const log = (S && typeof S.log === 'function') ? S.log : console.debug.bind(console);
      log(TAG + out);
    } catch (e) { /* niente: resta il risultato normale */ }
  }
  return out;
}
