// Chart.js (vendor/chart.umd.js) is no longer a <script> in index.html: charts.js
// fetches it the first time a ```chart box needs it. Pagina finta, nessun DOM vero.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const ROOT = new URL('../static/', import.meta.url);

function pagina() {
  const caricati = [];
  const costruiti = [];
  const document = {
    head: { appendChild(el) { caricati.push(el); } },
    createElement() { return { setAttribute() {}, appendChild() {} }; },
  };
  const window = { console };
  const ctx = vm.createContext({ window, document, console, Promise });
  vm.runInContext(readFileSync(new URL('js/charts.js', ROOT), 'utf8'), ctx);
  const box = {
    attrs: {},
    querySelector(sel) {
      if (sel.startsWith('script')) return { textContent: '{"type":"bar","labels":["a","b"],"data":[1,2]}' };
      return {}; // canvas
    },
    setAttribute(k, v) { this.attrs[k] = v; },
  };
  const container = { querySelectorAll: () => (box.attrs['data-processed'] ? [] : [box]) };
  return { window, caricati, costruiti, box, container };
}

const microtask = () => new Promise((r) => setTimeout(r, 0));

test('index.html non carica piu chart.umd.js', () => {
  const html = readFileSync(new URL('index.html', ROOT), 'utf8');
  assert.ok(!/<script[^>]+chart\.umd\.js/.test(html));
  assert.ok(/<script[^>]+js\/charts\.js/.test(html));
});

test('sw.js precarica chart.umd.js (offline senza aver mai visto un grafico)', () => {
  const sw = readFileSync(new URL('sw.js', ROOT), 'utf8');
  assert.ok(sw.includes("'/static/js/vendor/chart.umd.js'"));
});

test('primo grafico: una sola fetch, poi render', async () => {
  const p = pagina();
  p.window.OdysseusCharts.renderCharts(p.container);
  p.window.OdysseusCharts.renderCharts(p.container);
  assert.equal(p.caricati.length, 1);
  assert.equal(p.caricati[0].src, '/static/js/vendor/chart.umd.js');
  assert.equal(p.box.attrs['data-processed'], undefined);

  p.window.Chart = function Chart(canvas, cfg) { p.costruiti.push(cfg); };
  p.caricati[0].onload();
  await microtask();
  assert.equal(p.costruiti.length, 1);
  assert.equal(p.box.attrs['data-processed'], '1');
});

test('fetch fallita: nessun render, la prossima chiamata riprova', async () => {
  const p = pagina();
  p.window.OdysseusCharts.renderCharts(p.container);
  p.caricati[0].onerror();
  await microtask();
  assert.equal(p.box.attrs['data-processed'], undefined);
  p.window.OdysseusCharts.renderCharts(p.container);
  assert.equal(p.caricati.length, 2);
});

test('script caricato ma Chart assente: niente ciclo infinito', async () => {
  const p = pagina();
  p.window.OdysseusCharts.renderCharts(p.container);
  p.caricati[0].onload();
  await microtask();
  assert.equal(p.caricati.length, 1);
});
