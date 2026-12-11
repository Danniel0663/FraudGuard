const key = 'fraudguard-public-v1';
let fallback = [];
let release;

async function readJson(path) {
  const response = await fetch(new URL(path, import.meta.url));
  if (!response.ok) throw new Error('El artefacto del modelo no está disponible.');
  return response.json();
}

const sigmoid = margin => 1 / (1 + Math.exp(-margin));

function scorer(name, model) {
  if (name === 'logistic') {
    return features => sigmoid(features.reduce(
      (sum, value, index) => sum + (value - model.mean[index]) / model.scale[index] * model.coef[index],
      model.intercept,
    ));
  }
  const {learner} = model;
  const {trees} = learner.gradient_booster.model;
  const base = Math.fround(Number(learner.learner_model_param.base_score.replace(/[\[\]]/g, '')));
  if (learner.objective.name !== 'binary:logistic' || trees.some(tree => tree.categories.length)) {
    throw new Error('La estructura de esta versión del modelo requiere el servidor original.');
  }
  const bias = Math.fround(-Math.log(Math.fround(Math.fround(1 / base) - 1)));
  return features => {
    const values = features.map(Math.fround);
    let margin = bias;
    for (const tree of trees) {
      let index = 0;
      while (tree.left_children[index] >= 0) {
        index = values[tree.split_indices[index]] < Math.fround(tree.split_conditions[index])
          ? tree.left_children[index] : tree.right_children[index];
      }
      margin = Math.fround(margin + Math.fround(tree.split_conditions[index]));
    }
    // The XGBoost predictor uses single-precision arithmetic for the logistic transform.
    return Math.fround(1 / Math.fround(1 + Math.fround(Math.exp(-margin))));
  };
}

async function loadModel() {
  const manifest = await readJson('./release/benchmark.json');
  const {selected, dataset, time_splits, models, method, examples} = manifest;
  const artifact = manifest.artifacts[selected];
  const model = await readJson('./release/' + artifact.file);
  return {
    manifest, score: scorer(selected, model),
    benchmark: {dataset, selected, time_splits, models, method, model_version: selected + '-' + artifact.sha256.slice(0, 12),
      threshold: models[selected].threshold, examples: examples.map(({label}, id) => ({id, label}))},
  };
}

function readCases() {
  try { return JSON.parse(localStorage.getItem(key) ?? '[]'); } catch { return fallback; }
}

function save(cases) {
  fallback = cases;
  try { localStorage.setItem(key, JSON.stringify(cases)); } catch { /* Keep the current session. */ }
}

function visible({fingerprint, ...entry}) { return entry; }

async function evaluate(model, payload, origin, features) {
  const fields = model.manifest.features;
  const id = payload.transaction_id?.toLowerCase();
  if (!id || !/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(id)) {
    throw new Error('Indica un UUID válido.');
  }
  if (!features || Object.keys(features).length !== fields.length || !fields.every(field => Number.isFinite(features[field]))) {
    throw new Error('Se requieren exactamente V1–V28 y Amount.');
  }
  if (features.Amount < 0 || features.Amount > 1e9 || fields.slice(0, -1).some(field => Math.abs(features[field]) > 1e6)) {
    throw new Error('Monto o componentes fuera del rango admitido.');
  }
  const values = fields.map(field => features[field] || 0);
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(JSON.stringify(values)));
  const fingerprint = Array.from(new Uint8Array(bytes), byte => byte.toString(16).padStart(2, '0')).join('');
  const cases = readCases();
  const existing = cases.find(entry => entry.transaction_id === id);
  if (existing) {
    if (existing.fingerprint !== fingerprint || existing.origin !== origin) {
      throw new Error('Este ID ya está asociado a una evaluación diferente.');
    }
    return visible(existing);
  }
  const {threshold, model_version} = model.benchmark;
  const score = model.score(values);
  const review = score >= threshold;
  const entry = {transaction_id: id, fingerprint, origin, model_version, score, threshold,
    decision: review ? 'review' : 'normal', review_status: review ? 'pending' : 'not_required',
    review_note: null, evaluated_at: new Date().toISOString(), reviewed_at: null};
  save([entry, ...cases]);
  return visible(entry);
}

export async function demoRequest(path, options) {
  release ??= loadModel().catch(error => { release = undefined; throw error; });
  const model = await release;
  const {pathname, searchParams} = new URL(path, location.origin);
  const body = options.body ? JSON.parse(options.body) : {};
  if (options.method === 'POST') {
    if (pathname === '/evaluate') return evaluate(model, body, 'manual', body.features);
    const demo = /^\/demos\/(\d+)\/evaluate$/.exec(pathname);
    if (demo) {
      const example = model.manifest.examples[Number(demo[1])];
      if (!example) throw new Error('Este prototipo no existe.');
      return evaluate(model, body, 'prototype', example.features);
    }
  }
  const cases = readCases();
  if (options.method === 'PUT') {
    const id = /^\/evaluations\/([^/]+)\/review$/.exec(pathname)?.[1];
    const entry = cases.find(row => row.transaction_id === id);
    if (!entry) throw new Error('La evaluación no existe.');
    const note = body.note?.trim();
    if (!['confirmed_fraud', 'legitimate'].includes(body.outcome) || !note || note.length < 3 || note.length > 300) {
      throw new Error('Indica un resultado y una nota de 3 a 300 caracteres.');
    }
    if (entry.review_status === body.outcome && entry.review_note === note) return visible(entry);
    if (entry.review_status !== 'pending') throw new Error('Solo se pueden cerrar evaluaciones pendientes.');
    Object.assign(entry, {review_status: body.outcome, review_note: note, reviewed_at: new Date().toISOString()});
    save(cases);
    return visible(entry);
  }
  if (pathname === '/benchmark') return model.benchmark;
  if (pathname === '/summary') {
    const count = outcome => cases.filter(entry => entry.review_status === outcome).length;
    return {evaluated: cases.length, pending: count('pending'), confirmed_fraud: count('confirmed_fraud'), legitimate: count('legitimate')};
  }
  if (pathname === '/evaluations') {
    const status = searchParams.get('status');
    const offset = Number(searchParams.get('offset') ?? 0);
    const limit = Number(searchParams.get('limit') ?? 25);
    return cases.filter(entry => !status || entry.review_status === status).slice(offset, offset + limit).map(visible);
  }
  throw new Error('La operación no existe.');
}
