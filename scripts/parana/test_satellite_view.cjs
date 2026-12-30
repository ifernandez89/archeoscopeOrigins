// Smoke-test the real app in a minimal DOM/Leaflet harness (offline).
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const app = fs.readFileSync(path.join(__dirname, '../../pages/app.js'), 'utf8');
const scene = (id, sensor) => ({
  snapshot_id: id,
  current: { datetime: '2026-12-06T14:11:00Z', date: '2026-12-06', river_height_at_capture_m: 5.16 },
  baseline: { datetime: '2026-05-15T14:11:00Z', date: '2026-05-15', river_height_at_capture_m: 2.4 },
  files: { flood_png: id + '-flood.png', permanent_png: id + '-permanent.png',
    ...(sensor === 'sentinel2'
      ? { current_rgb_png: id + '-current.png', baseline_rgb_png: id + '-baseline.png' }
      : { sar_vv_png: id + '-radar.png' }) },
});
const report = (s1, s2, generated = '2026-12-29T00:00:00Z') => ({
  generated_at_utc: generated,
  recommended_sensor: s1.length ? 'sentinel1' : s2.length ? 'sentinel2' : null,
  aoi: { leaflet_bounds: [[-31.78, -60.62], [-31.66, -60.46]] },
  hydrometry: { latest: { height_m: 5.71, stage: 'evacuacion', date: '2026-12-29' },
    thresholds: {}, history_90d: [] },
  satellites: { sentinel1: s1[0] || null, sentinel2: s2[0] || null },
  satellite_history: { sentinel1: s1, sentinel2: s2 },
});

async function harness(data) {
  const rectangle = { left: 0, width: 1200 };
  function element() {
    const classes = new Set(), handlers = {};
    return {
      classes, dataset: {}, style: {}, disabled: false, children: [],
      classList: { add: n => classes.add(n), remove: n => classes.delete(n),
        toggle(n, force = !classes.has(n)) { force ? classes.add(n) : classes.delete(n); return force; } },
      addEventListener(n, cb) { handlers[n] = cb; },
      click() { if (!this.disabled) handlers.click?.({ target: this }); },
      change(value) { this.value = value; handlers.change?.({ target: this }); },
      input(value) { this.value = value; handlers.input?.({ target: this }); },
      querySelector: () => element(), setAttribute() {}, replaceChildren() { this.children = []; },
      appendChild(child) { this.children.push(child); }, getBoundingClientRect: () => rectangle,
    };
  }
  const elements = new Map();
  const body = element();
  const get = id => { if (!elements.has(id)) elements.set(id, element()); return elements.get(id); };
  const modes = { mask: get('modeMask'), swipe: get('btnModeSwipe'), sar: get('btnModeSar') };
  for (const [mode, node] of Object.entries(modes)) node.dataset.mode = mode;
  const panes = new Map(), layers = new Set();
  const map = {
    createPane(name) { panes.set(name, element()); }, getPane: name => panes.get(name),
    on() {}, hasLayer: layer => layers.has(layer), removeLayer: layer => layers.delete(layer),
    getSize: () => ({ x: rectangle.width }), getContainer: () => element(),
  };
  const layer = url => ({ url, addTo(target) { if (target === map) layers.add(this); return this; },
    once() {}, getElement: () => element(), setOpacity() {} });
  let current = data;
  const intervals = new Map();
  const frames = [];
  vm.runInNewContext(app.replace("import('./rising_water.mjs')", 'waterModule'), {
    waterModule: { createRisingWaterController: ({ onReady }) => ({
      isReady: () => true, loadSurface: onReady,
      renderAtHeight: (h, options) => frames.push([h, options.style]),
    }) },
    L: { map: () => map, control: { zoom: layer }, tileLayer: layer, layerGroup: layer,
      divIcon: () => ({}), marker: layer, rectangle: layer, imageOverlay: layer },
    document: { body, getElementById: get, createElement: element, createElementNS: element,
      querySelectorAll: selector => selector === '.mode-chip' ? Object.values(modes) : [] },
    window: { addEventListener() {} }, requestAnimationFrame: cb => cb(),
    setInterval: (cb, ms) => { intervals.set(ms, cb); return ms; },
    clearInterval: ms => intervals.delete(ms),
    fetch: async () => ({ ok: true, json: async () => current }),
    console,
  });
  await new Promise(resolve => setImmediate(resolve));
  return { get, body, modes, layers, frames, intervals, refresh: async next => { current = next; await intervals.get(600000)(); } };
}

test('rising water follows fresh INA reports, preserves manual levels and stops on older scenes', async () => {
  const data = report([], [scene('new', 'sentinel2'), scene('old', 'sentinel2')]);
  data.hydro_dynamic = { rising_surface: { url: 'onset.png', min_m: 2.7, max_m: 5.96 } };
  data.hydrometry.thresholds = { aguas_bajas_m: 1.61, alerta_m: 4.7, evacuacion_m: 5 };
  data.hydrometry.history_90d = [{ date: '2026-12-28', valor: 5.6 }, { date: '2026-12-29', valor: 5.71 }];
  const { get, frames, intervals, refresh } = await harness(data);
  assert.deepEqual(frames.at(-1), [5.71, 'natural']);
  const next = structuredClone(data);
  next.generated_at_utc = '2026-12-30T00:00:00Z';
  Object.assign(next.hydrometry.latest, { height_m: 5.81, date: '2026-12-30' });
  next.hydrometry.history_90d.push({ date: '2026-12-30', valor: 5.81 });
  await refresh(next);
  assert.equal(frames.at(-1)[0], 5.81);
  get('risingSlider').input('5.82');
  assert.match(get('risingDateLabel').textContent, /Proyección/);
  await refresh({ ...next, generated_at_utc: '2026-12-30T03:00:00Z' });
  get('btnRisingTurbidity').click();
  assert.deepEqual(frames.at(-1), [5.82, 'turbidity']);
  get('btnRisingPlay').click();
  assert.equal(frames.at(-1)[0], 5.6);
  intervals.get(160)();
  assert.equal(frames.at(-1)[0], 5.71);
  get('sceneSelect').change('1');
  assert(!intervals.has(160));
  assert(get('risingBar').classes.has('hidden'));
  get('sceneSelect').change('0');
  get('btnRisingToday').click();
  assert.equal(frames.at(-1)[0], 5.81);
});

test('RGB starts by default even when radar is recommended; sensor modes are restored', async () => {
  const ui = await harness(report([scene('r1', 'sentinel1')], [scene('o1', 'sentinel2')]));
  assert(ui.get('btnSensorS2').classes.has('active'));
  assert(ui.modes.swipe.classes.has('active'));
  assert(!ui.get('swipeControl').classes.has('hidden'));
  assert(ui.get('chkPermanent').disabled);
  assert([...ui.layers].some(l => String(l.url).startsWith('o1-current.png')));
  ui.get('btnSensorS1').click();
  assert(ui.modes.mask.classes.has('active'));
  assert(!ui.get('chkPermanent').disabled);
  ui.modes.sar.click();
  ui.get('btnSensorS2').click();
  assert(ui.modes.swipe.classes.has('active'));
  ui.get('btnSensorS1').click();
  assert(ui.modes.sar.classes.has('active'));
});

test('radar fallback is usable when no optical comparison exists', async () => {
  const ui = await harness(report([scene('r1', 'sentinel1')], []));
  assert(ui.get('btnSensorS1').classes.has('active'));
  assert(ui.modes.mask.classes.has('active'));
  assert(ui.modes.swipe.disabled);
  assert(ui.get('swipeControl').classes.has('hidden'));
});

test('refresh follows the newest pass but retains a historical selection', async () => {
  const s1 = [scene('r1', 'sentinel1')];
  const o1 = scene('o1', 'sentinel2'), o2 = scene('o2', 'sentinel2'), o3 = scene('o3', 'sentinel2');
  const ui = await harness(report(s1, [o1]));
  await ui.refresh(report(s1, [o2, o1], '2026-12-29T01:00:00Z'));
  assert([...ui.layers].some(l => String(l.url).startsWith('o2-current.png')));
  ui.get('sceneSelect').change('1');
  await ui.refresh(report(s1, [o3, o2, o1], '2026-12-29T02:00:00Z'));
  assert.equal(ui.get('sceneSelect').value, '2');
  assert([...ui.layers].some(l => String(l.url).startsWith('o1-current.png')));
});

test('desktop HUD can be hidden to the left and restored without resetting the view', async () => {
  const ui = await harness(report([], [scene('o1', 'sentinel2')]));
  ui.get('panelToggleBtn').click();
  assert(ui.get('hudPanel').classes.has('collapsed'));
  assert(ui.body.classes.has('panel-collapsed'));
  assert.equal(ui.get('hudPanel').inert, true);
  assert.equal(ui.get('panelToggleLabel').textContent, 'Mostrar panel');
  ui.get('panelToggleBtn').click();
  assert(!ui.get('hudPanel').classes.has('collapsed'));
  assert(!ui.body.classes.has('panel-collapsed'));
  assert.equal(ui.get('hudPanel').inert, false);
  assert(ui.modes.swipe.classes.has('active'));
});

test('Phase 2 estimated expansion is enabled by default on latest pass, toggleable, and hidden on older scenes', async () => {
  const o1 = scene('o1', 'sentinel2');
  const o2 = scene('o2', 'sentinel2');
  const data = {
    ...report([], [o1, o2]),
    hydro_dynamic: {
      status: 'ready',
      atlas: { validation: { total_water_iou: 0.94, expansion_f1: 0.72 } },
      by_sensor: {
        sentinel2: {
          mode: 'expansion',
          snapshot_id: 'o1',
          reference_scene_date: '2026-12-06',
          target_height_m: 5.81,
          delta_m: 0.65,
          bracket_low_m: 5.6,
          bracket_high_m: 5.96,
          estimated_area_km2: 4.3,
          uses_historical_2016: true,
          estimated_png: 'data/hydro_dynamic/estimated_sentinel2.png',
        },
      },
    },
  };
  const ui = await harness(data);
  assert(!ui.get('hydroDynamicCard').classes.has('hidden'));
  assert(!ui.get('rowEstimated').classes.has('hidden'));
  assert.equal(ui.get('chkEstimated').checked, true);
  assert.match(ui.get('hdTitle').textContent, /5,81 m/);
  assert.match(ui.get('hdTitle').textContent, /\+0,65 m/);
  assert([...ui.layers].some(l => String(l.url).includes('estimated_sentinel2.png')));

  // Toggling chkEstimated off removes the estimated overlay while keeping observed layers intact.
  ui.get('chkEstimated').checked = false;
  ui.get('chkEstimated').change();
  assert(![...ui.layers].some(l => String(l.url).includes('estimated_sentinel2.png')));
  assert([...ui.layers].some(l => String(l.url).startsWith('o1-current.png')));

  // Re-enabling and switching to an older historical scene hides today's estimate.
  ui.get('chkEstimated').checked = true;
  ui.get('chkEstimated').change();
  ui.get('sceneSelect').change('1');
  assert(ui.get('hydroDynamicCard').classes.has('hidden'));
  assert(![...ui.layers].some(l => String(l.url).includes('estimated_sentinel2.png')));
});
