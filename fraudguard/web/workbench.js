import { riskGlyph } from './risk-glyphs.js';

const main = document.querySelector('#main');
const dialog = document.querySelector('#review');
const reviewForm = document.querySelector('#review-form');
const names = { logistic: 'Regresión logística', xgboost: 'XGBoost' };
const statuses = {
  pending: 'Pendiente', confirmed_fraud: 'Fraude confirmado', legitimate: 'Legítima', not_required: 'Sin alerta',
};
const originLabels = { manual: 'Manual', prototype: 'Prototipo' };
const number = new Intl.NumberFormat('es-CO');
const decimals = new Intl.NumberFormat('es-CO', { minimumFractionDigits: 3, maximumFractionDigits: 3 });
const percent = new Intl.NumberFormat('es-CO', { style: 'percent', maximumFractionDigits: 1 });
const date = new Intl.DateTimeFormat('es-CO', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'America/Bogota' });
let version = 0;
let selectedCase = null;
let filter = 'pending';
let page = 0;
let notice = document.body.dataset.publicDemo === 'true'
  ? 'Demo pública. El modelo se ejecuta en tu navegador y el historial se guarda en este dispositivo.'
  : '';
const pageSize = 12;

function node(tag, textValue, className) {
  const item = document.createElement(tag);
  if (textValue !== undefined) item.textContent = textValue;
  if (className) item.className = className;
  return item;
}

function write(id, value) { document.getElementById(id).textContent = value; }

async function api(path, options = {}) {
  if (document.body.dataset.publicDemo === 'true') {
    return (await import('./public-demo.js')).demoRequest(path, options);
  }
  const response = await fetch('/api/v1' + path, {
    ...options,
    headers: { Accept: 'application/json', ...(options.body ? { 'Content-Type': 'application/json' } : {}) },
  });
  if (!response.ok) {
    const result = await response.json().catch(() => ({}));
    const error = typeof result.detail === 'string' ? result.detail :
      (result.detail?.[0]?.msg?.replace(/^Value error, /, '') || 'Revisa los datos ingresados.');
    throw new Error(error);
  }
  return response.json();
}

function request(method, payload) { return { method, body: JSON.stringify(payload) }; }

function appendTableRow(tableBody, values) {
  const row = node('tr');
  for (const value of values) {
    const field = node('td');
    if (value instanceof HTMLElement) field.append(value);
    else field.textContent = value;
    row.append(field);
  }
  tableBody.append(row);
}

function showNotice() {
  if (!notice) return;
  const message = node('div', notice, 'notice');
  message.setAttribute('role', 'status');
  main.prepend(message);
  notice = '';
}

function shortId(id) { return id.slice(0, 8); }

function overview(benchmark, summary, pending) {
  const result = benchmark.models[benchmark.selected].test;
  write('metric-ap', decimals.format(result.average_precision));
  write('metric-recall', percent.format(result.recall));
  write('metric-recall-sub', number.format(result.true_positive) + ' fraudes detectados en prueba');
  write('metric-precision', percent.format(result.precision));
  write('metric-precision-sub', number.format(result.false_positive) + ' falsos positivos en prueba');
  write('metric-pending', number.format(summary.pending));
  write('metric-total', number.format(summary.evaluated) + ' evaluaciones registradas');
  write('benchmark-subtitle', number.format(benchmark.time_splits.test.rows) + ' transacciones · ' +
    number.format(benchmark.time_splits.test.frauds) + ' fraudes etiquetados');
  write('model-name', names[benchmark.selected]);
  write('threshold-value', decimals.format(benchmark.threshold));
  const grid = document.getElementById('confusion');
  for (const [key, group, label] of [
    ['true_positive', 'correct', 'Fraudes detectados'], ['false_negative', 'missed', 'Fraudes no detectados'],
    ['false_positive', 'flagged', 'Alertas sobre legítimas'], ['true_negative', 'correct', 'Legítimas sin alerta'],
  ]) {
    const cell = node('div', undefined, 'confusion-cell ' + group);
    cell.append(node('span', label), node('strong', number.format(result[key])));
    grid.append(cell);
  }
  const list = document.getElementById('pending-list');
  if (!pending.length) list.append(node('p', 'No hay casos pendientes. Puedes generar una evaluación con los prototipos.', 'empty'));
  for (const entry of pending) {
    const row = node('button', undefined, 'pending-row');
    row.type = 'button';
    row.addEventListener('click', () => openReview(entry));
    const description = node('span', undefined, 'pending-description');
    description.append(node('strong', 'Revisar caso ' + shortId(entry.transaction_id)),
      node('small', originLabels[entry.origin] + ' · ' + date.format(new Date(entry.evaluated_at))));
    const score = node('span', decimals.format(entry.score), 'badge review');
    score.setAttribute('aria-label', 'Puntuación ' + decimals.format(entry.score));
    row.append(riskGlyph('review'), description, score);
    list.append(row);
  }
  const comparison = document.getElementById('comparison');
  for (const [name, evaluation] of Object.entries(benchmark.models)) {
    appendTableRow(comparison, [
      names[name] + (name === benchmark.selected ? ' · Seleccionado' : ''),
      decimals.format(evaluation.validation.average_precision), decimals.format(evaluation.test.average_precision),
      percent.format(evaluation.test.precision), percent.format(evaluation.test.recall),
    ]);
  }
}

function showResult(value) {
  const panel = document.getElementById('result');
  if (!panel) return;
  panel.replaceChildren(node('h2', 'Resultado'));
  if (!value) return;
  if (value instanceof Error) {
    panel.append(node('p', value.message, 'form-error'));
    return;
  }
  const flagged = value.decision === 'review';
  panel.append(node('span', flagged ? 'Enviar a revisión' : 'Sin alerta', 'badge ' + (flagged ? 'review' : 'normal')),
    node('strong', decimals.format(value.score), 'result-score'),
    node('p', 'Puntuación del modelo · umbral ' + decimals.format(value.threshold), 'muted'),
    node('p', 'Evaluación ' + shortId(value.transaction_id) + ' · ' + originLabels[value.origin], 'small muted'));
  if (flagged) {
    const link = node('a', 'Abrir cola de revisión →', 'text-link');
    link.href = '#revisiones';
    panel.append(link);
  }
}

function evaluationForm(benchmark) {
  const examples = document.getElementById('examples');
  async function evaluate(path, payload, button) {
    button.disabled = true;
    try { showResult(await api(path, request('POST', payload))); }
    catch (error) { if (document.getElementById('result')) showResult(error); }
    finally { button.disabled = false; }
  }
  for (const example of benchmark.examples) {
    const row = node('button', undefined, 'example');
    row.type = 'button';
    const descriptive = node('strong', example.label, 'example-name');
    descriptive.prepend(riskGlyph(example.id === 0 ? 'habitual' : 'positive'));
    row.append(descriptive, node('span', 'Evaluar →'));
    let id = null;
    row.addEventListener('click', async () => {
      let completed = false;
      id ??= crypto.randomUUID();
      row.disabled = true;
      try {
        const result = await api('/demos/' + example.id + '/evaluate', request('POST', { transaction_id: id }));
        completed = true;
        if (document.getElementById('result')) showResult(result);
      } catch (error) { if (document.getElementById('result')) showResult(error); }
      finally {
        if (completed) id = null;
        row.disabled = false;
      }
    });
    examples.append(row);
  }
  const form = document.getElementById('score-form');
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    let features;
    try { features = JSON.parse(document.getElementById('features').value); }
    catch { showResult(new Error('El texto ingresado no es JSON válido.')); return; }
    if (!features || typeof features !== 'object' || Array.isArray(features)) {
      showResult(new Error('Ingresa un objeto JSON con las características.')); return;
    }
    void evaluate('/evaluate', { transaction_id: crypto.randomUUID(), features }, event.submitter);
  });
}

async function reviewTable() {
  const holder = document.getElementById('reviews-content');
  if (!holder) return;
  const status = filter;
  const offset = page;
  try {
    const params = new URLSearchParams({ limit: pageSize + 1, offset: offset * pageSize });
    if (status) params.set('status', status);
    const response = await api('/evaluations?' + params);
    if (holder !== document.getElementById('reviews-content') || offset !== page || status !== filter) return;
    if (!response.length) holder.replaceChildren(node('p', 'No hay evaluaciones en esta vista.', 'empty'));
    else {
      const wrapper = node('div', undefined, 'scroll');
      const table = node('table');
      const header = table.createTHead().insertRow();
      for (const title of ['Caso', 'Origen', 'Puntuación', 'Estado', 'Fecha', 'Acción']) header.append(node('th', title));
      const body = table.createTBody();
      for (const entry of response.slice(0, pageSize)) {
        const action = node('button', 'Revisar', 'secondary');
        action.addEventListener('click', () => openReview(entry));
        const badge = node('span', statuses[entry.review_status], 'badge ' + (entry.review_status === 'pending' ? 'review' : 'normal'));
        appendTableRow(body, ['Caso ' + shortId(entry.transaction_id), originLabels[entry.origin], decimals.format(entry.score),
          badge, date.format(new Date(entry.evaluated_at)), entry.review_status === 'pending' ? action : '—']);
      }
      wrapper.append(table);
      holder.replaceChildren(wrapper);
    }
    const next = document.getElementById('next');
    document.getElementById('review-pager').hidden = !(page || response.length > pageSize);
    document.getElementById('previous').disabled = page === 0;
    next.disabled = response.length <= pageSize;
    write('page-count', 'Página ' + (page + 1));
  } catch (error) { holder.replaceChildren(node('p', error.message, 'form-error')); }
}

function openReview(entry) {
  selectedCase = entry.transaction_id;
  reviewForm.reset();
  reviewForm.querySelector('.form-error').hidden = true;
  write('review-title', 'Cerrar revisión · ' + shortId(selectedCase));
  dialog.showModal();
}

document.getElementById('close-review').addEventListener('click', () => dialog.close());
reviewForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  if (!selectedCase) return;
  const button = event.submitter;
  const id = selectedCase;
  button.disabled = true;
  try {
    await api('/evaluations/' + id + '/review', request('PUT', Object.fromEntries(new FormData(reviewForm))));
    dialog.close();
    notice = 'Revisión registrada.';
    await render();
  } catch (error) {
    const message = reviewForm.querySelector('.form-error');
    message.textContent = error.message;
    message.hidden = false;
  } finally {
    button.disabled = false;
  }
});

async function render() {
  const revision = ++version;
  const route = location.hash.slice(1);
  const routeName = ['resumen', 'evaluar', 'revisiones'].includes(route) ? route : 'resumen';
  for (const link of document.querySelectorAll('nav a')) {
    if (link.dataset.page === routeName) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  const service = document.getElementById('service');
  main.replaceChildren(node('p', 'Cargando el tablero…', 'loading'));
  try {
    if (routeName === 'resumen') {
      const [benchmark, summary, pending] = await Promise.all([
        api('/benchmark'), api('/summary'), api('/evaluations?status=pending&limit=4'),
      ]);
      if (revision !== version) return;
      main.replaceChildren(document.getElementById('overview-template').content.cloneNode(true));
      overview(benchmark, summary, pending);
    } else if (routeName === 'evaluar') {
      const benchmark = await api('/benchmark');
      if (revision !== version) return;
      main.replaceChildren(document.getElementById('evaluate-template').content.cloneNode(true));
      evaluationForm(benchmark);
    } else {
      main.replaceChildren(document.getElementById('reviews-template').content.cloneNode(true));
      const select = document.getElementById('review-filter');
      select.value = filter;
      select.addEventListener('change', () => { filter = select.value; page = 0; void reviewTable(); });
      document.getElementById('next').addEventListener('click', () => { page++; void reviewTable(); });
      document.getElementById('previous').addEventListener('click', () => { page--; void reviewTable(); });
      await reviewTable();
    }
    if (revision !== version) return;
    service.replaceChildren(node('i'), document.createTextNode('Servicio activo'));
    showNotice();
  } catch (error) {
    if (revision !== version) return;
    const retry = node('button', 'Reintentar', 'secondary');
    retry.addEventListener('click', render);
    const panel = node('div', undefined, 'card card-pad');
    panel.setAttribute('role', 'alert');
    panel.append(node('p', error.message, 'form-error'), retry);
    main.replaceChildren(panel);
    service.replaceChildren(node('i', undefined, 'offline'), document.createTextNode('Sin conexión'));
  }
}

window.addEventListener('hashchange', () => { page = 0; void render(); });
void render();
