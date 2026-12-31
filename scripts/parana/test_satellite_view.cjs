// Smoke-test the simplified auto-latest Parana monitor app in a minimal DOM/Leaflet harness (offline).
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const app = fs.readFileSync(path.join(__dirname, '../../pages/app.js'), 'utf8');
const html = fs.readFileSync(path.join(__dirname, '../../pages/index.html'), 'utf8');

const scene = (id, sensor, dt = '2026-12-18T09:22:00Z') => ({
  snapshot_id: id,
  current: { datetime: dt, date: dt.slice(0, 10), river_height_at_capture_m: 5.13 },
  baseline: { datetime: '2025-11-28T09:21:00Z', date: '2025-11-28', river_height_at_capture_m: 2.55 },
  metrics: { baseline_water_km2: 24.5, current_water_km2: 41.2, new_flood_km2: 16.7, valid_comparison_pct: 99.1, net_change_km2: 16.7 },
  files: {
    flood_png: id + '-flood.png',
    permanent_png: id + '-permanent.png',
    hybrid_flood_png: id + '-hybrid-flood.png',
    hybrid_permanent_png: id + '-hybrid-permanent.png',
    ...(sensor === 'sentinel2'
      ? { current_rgb_png: id + '-current.png', vegetation_png: id + '-veg.png' }
      : { sar_vv_png: id + '-radar.png' }),
  },
});

const report = (s1, s2, generated = '2026-12-30T15:00:00Z', recommended = null) => ({
  generated_at_utc: generated,
  recommended_sensor: recommended || (s1.length ? 'sentinel1' : s2.length ? 'sentinel2' : null),
  aoi: { leaflet_bounds: [[-31.78, -60.62], [-31.66, -60.46]] },
  hydrometry: {
    latest: { height_m: 5.81, cota_ign_m: 15.24, stage: 'evacuacion', trend: 'ascenso', date: '2026-12-30' },
    thresholds: { aguas_bajas_m: 1.61, alerta_m: 4.7, evacuacion_m: 5.0 },
    history_90d: [
      { date: '2026-12-28', valor: 5.62 },
      { date: '2026-12-29', valor: 5.71 },
      { date: '2026-12-30', valor: 5.81 },
    ],
  },
  satellites: { sentinel1: s1[0] || null, sentinel2: s2[0] || null },
  satellite_history: { sentinel1: s1, sentinel2: s2 },
});

async function harness(data, { risingModule, liveInaRows } = {}) {
  function element() {
    const classes = new Set(), handlers = {};
    return {
      classes, dataset: {}, style: {}, disabled: false, children: [],
      classList: {
        add: n => classes.add(n),
        remove: n => classes.delete(n),
        toggle(n, force = !classes.has(n)) { force ? classes.add(n) : classes.delete(n); return force; },
      },
      addEventListener(n, cb) { handlers[n] = cb; },
      click() { if (!this.disabled) handlers.click?.({ target: this }); },
      input(value) { this.value = String(value); handlers.input?.({ target: this }); },
      change(value) { if (value !== undefined) this.value = String(value); handlers.change?.({ target: this }); },
      querySelector: () => element(),
      setAttribute() {},
      replaceChildren() { this.children = []; },
      appendChild(child) { this.children.push(child); },
    };
  }
  const elements = new Map();
  const body = element();
  const get = id => { if (!elements.has(id)) elements.set(id, element()); return elements.get(id); };
  const panes = new Map(), layers = new Set();
  const map = {
    createPane(name) { panes.set(name, element()); },
    getPane: name => panes.get(name),
    on() {}, off() {},
    hasLayer: layer => layers.has(layer),
    removeLayer: layer => layers.delete(layer),
    setView() {},
    getContainer: () => element(),
  };
  const layer = url => ({
    url,
    addTo(target) { if (target === map) layers.add(this); return this; },
    once() {},
    getElement: () => element(),
    setOpacity() {},
  });

  let current = data;
  const intervals = new Map();
  const ctx = {
    L: {
      map: () => map, control: { zoom: layer }, tileLayer: layer, layerGroup: layer,
      divIcon: () => ({}), marker: layer, rectangle: layer, imageOverlay: layer,
    },
    document: {
      body, getElementById: get, createElement: element,
      createElementNS: () => element(),
      querySelectorAll: () => [],
    },
    window: {
      addEventListener() {},
      ...(risingModule ? { __loadRisingWaterModule: async () => risingModule } : {}),
    },
    requestAnimationFrame: cb => cb(),
    setInterval: (cb, ms) => { intervals.set(ms, cb); return ms; },
    clearInterval: id => intervals.delete(id),
    fetch: async (url) => {
      if (String(url).includes('alerta.ina.gob.ar')) {
        if (liveInaRows) return { ok: true, json: async () => liveInaRows };
        return { ok: false, status: 503 };
      }
      return { ok: true, json: async () => current };
    },
    console,
  };
  vm.runInNewContext(app, ctx);
  await new Promise(resolve => setImmediate(resolve));
  await new Promise(resolve => setImmediate(resolve));
  return {
    get, body, layers, intervals,
    refresh: async next => { current = next; await intervals.get(600000)(); },
  };
}

test('UI removes manual sensor/layer/mode/basemap selectors so only 2D, 3D, and rising-water controls exist', () => {
  for (const forbidden of [
    'btnSensorS1', 'btnSensorS2', 'sceneSelect', 'btnModeSwipe', 'btnModeSar',
    'chkEstimated', 'chkFlood', 'chkPermanent', 'chkReceded', 'chkUnknown',
    'chkLandmarks', 'hybridEnabled', 'textureSlider', 'opacitySlider',
    'reliefExaggeration', 'reliefVegetation', 'btnRisingTurbidity', 'data-basemap',
  ]) {
    assert(!html.includes(forbidden), `selector "${forbidden}" must not exist in simplified UI`);
  }
  for (const required of ['btnRelief', 'btnResetView', 'risingBar', 'btnRisingPlay', 'risingSlider', 'btnRisingToday']) {
    assert(html.includes(required), `required control "${required}" missing from index.html`);
  }
});

test('automatically picks the newest available satellite pass and renders literal Phase 2 projection', async () => {
  const s1 = scene('r1', 'sentinel1', '2026-12-18T09:22:00Z');
  const s2 = scene('o1', 'sentinel2', '2026-12-06T14:11:00Z');
  const data = {
    ...report([s1], [s2], '2026-12-30T15:00:00Z', 'sentinel1'),
    hydro_dynamic: {
      status: 'ready',
      atlas: { validation: { expansion_precision: 0.874 } },
      by_sensor: {
        sentinel1: {
          mode: 'expansion',
          snapshot_id: 'r1',
          reference_scene_date: '2026-12-18',
          target_height_m: 5.81,
          delta_m: 0.68,
          estimated_area_km2: 34.46,
          canopy_saturated_area_km2: 26.72,
          estimated_png: 'data/hydro_dynamic/estimated_sentinel1.png',
        },
      },
    },
  };
  const ui = await harness(data);
  assert.match(ui.get('satLagBadge').textContent, /Sentinel-1 Radar/);
  assert(!ui.get('hydroDynamicCard').classes.has('hidden'));
  assert.match(ui.get('hdTitle').textContent, /5,81 m/);
  assert.match(ui.get('hdDetail').textContent, /26,7 km² bajo vegetación/);
  assert([...ui.layers].some(l => String(l.url).includes('estimated_sentinel1.png')));
});

test('rising water playback advances measurement by measurement, preserves manual height, and follows fresh INA reports', async () => {
  const frames = [];
  let ready = false;
  const risingModule = {
    createRisingWaterController() {
      return {
        canvas: { style: {} },
        isReady: () => ready,
        async loadSurface() { ready = true; return true; },
        renderAtHeight(h, opts) { frames.push([h, opts.style]); return { wetPixels: 100 }; },
      };
    },
  };
  const base = {
    ...report([scene('r1', 'sentinel1')], [scene('o1', 'sentinel2')]),
    hydro_dynamic: {
      status: 'ready',
      rising_surface: { url: 'data/hydro_dynamic/onset_surface.png', min_m: 2.7, max_m: 5.96, latest_height_m: 5.81 },
      by_sensor: {},
    },
  };
  const ui = await harness(base, { risingModule });
  assert(!ui.get('risingBar').classes.has('hidden'));
  assert.equal(frames.at(-1)[0], 5.81);
  assert.equal(frames.at(-1)[1], 'natural');

  // Auto-refresh follows new INA reading when user is on Today
  const newer = structuredClone(base);
  newer.generated_at_utc = '2026-12-30T18:00:00Z';
  newer.hydrometry.latest.height_m = 5.90;
  await ui.refresh(newer);
  assert.equal(frames.at(-1)[0], 5.90);

  // Manual slider move is preserved across background refreshes until user clicks Hoy
  ui.get('risingSlider').input(4.85);
  assert.equal(frames.at(-1)[0], 4.85);
  const newest = structuredClone(newer);
  newest.generated_at_utc = '2026-12-30T21:00:00Z';
  newest.hydrometry.latest.height_m = 5.94;
  await ui.refresh(newest);
  assert.equal(frames.at(-1)[0], 4.85);

  // Clicking Hoy snaps straight back to latest INA reading (5.94 m)
  ui.get('btnRisingToday').click();
  assert.equal(frames.at(-1)[0], 5.94);

  // Clicking Creciente plays day-by-day through history_90d
  ui.get('btnRisingPlay').click();
  assert(ui.intervals.has(160));
  assert.equal(frames.at(-1)[0], 5.62);
  ui.intervals.get(160)();
  assert.equal(frames.at(-1)[0], 5.71);
});

test('desktop HUD can be hidden to the left and restored cleanly', async () => {
  const ui = await harness(report([scene('r1', 'sentinel1')], []));
  ui.get('panelToggleBtn').click();
  assert(ui.get('hudPanel').classes.has('collapsed'));
  assert(ui.body.classes.has('panel-collapsed'));
  assert.equal(ui.get('hudPanel').inert, true);
  assert.equal(ui.get('panelToggleLabel').textContent, 'Mostrar panel');
  ui.get('panelToggleBtn').click();
  assert(!ui.get('hudPanel').classes.has('collapsed'));
  assert(!ui.body.classes.has('panel-collapsed'));
  assert.equal(ui.get('hudPanel').inert, false);
});

test('syncLiveInaHydrometry updates height, Phase 2 card, and rising water canvas to live 6.02 m reading', async () => {
  const frames = [];
  let ready = false;
  const risingModule = {
    createRisingWaterController() {
      return {
        canvas: { style: {} },
        isReady: () => ready,
        async loadSurface() { ready = true; return true; },
        renderAtHeight(h, opts) { frames.push([h, opts.style]); return { wetPixels: 100 }; },
      };
    },
  };
  const staleData = {
    ...report([scene('r1', 'sentinel1')], [scene('o1', 'sentinel2')]),
    hydro_dynamic: {
      status: 'ready',
      rising_surface: { url: 'data/hydro_dynamic/onset_surface.png', min_m: 2.7, max_m: 6.5, latest_height_m: 5.81 },
      by_sensor: {
        sentinel1: {
          mode: 'expansion',
          snapshot_id: 'r1',
          reference_height_m: 5.13,
          reference_scene_date: '2026-12-18',
          target_height_m: 5.81,
          delta_m: 0.68,
          estimated_area_km2: 34.46,
          estimated_png: 'data/hydro_dynamic/estimated_sentinel1.png',
        },
      },
    },
  };
  const liveInaRows = [
    { timestart: '2026-12-30T03:00:00.000Z', timeupdate: '2026-12-30T14:47:21.197Z', valor: 5.81 },
    { timestart: '2026-12-31T03:00:00.000Z', timeupdate: '2026-12-31T14:42:58.659Z', valor: 6.0 },
    { timestart: '2026-12-31T03:09:00.000Z', timeupdate: '2026-12-31T13:42:44.870Z', valor: 6.02 },
  ];
  const ui = await harness(staleData, { risingModule, liveInaRows });
  assert.equal(ui.get('heightValue').textContent, '6,02');
  assert.match(ui.get('hdTitle').textContent, /6,02 m/);
  assert.equal(ui.get('risingHeightLabel').textContent, '6,02 m');
  assert.match(ui.get('risingDateLabel').textContent, /En vivo INA/);
  assert.equal(frames.at(-1)[0], 6.02);
});

test('mobile CSS hides BOTH bottom boxes in 3D view, hides rising bar when panel is open, and shrinks landmark chips', () => {
  const css = fs.readFileSync(path.join(__dirname, '../../pages/styles.css'), 'utf8');
  assert.match(css, /@media\s*\(max-width:\s*900px\)[\s\S]*\.relief-caption\s*\{\s*display:\s*none\s*!important;/);
  assert.match(css, /@media\s*\(max-width:\s*900px\)[\s\S]*body\.relief-active\s+\.rising-bar,[\s\S]*body:not\(\.panel-collapsed\)\s+\.rising-bar\s*\{\s*display:\s*none\s*!important;/);
  assert.match(css, /@media\s*\(max-width:\s*900px\)[\s\S]*\.landmark-chip\s*\{[\s\S]*font-size:\s*8\.5px\s*!important;/);
  assert.match(css, /@media\s*\(max-width:\s*900px\)[\s\S]*\.terrain-marker\s+\.landmark-chip\s*\{[\s\S]*transform:\s*scale\(0\.84\)\s*!important;/);
  assert.match(html, /styles\.css\?v=/);
  assert.match(html, /app\.js\?v=/);
});
