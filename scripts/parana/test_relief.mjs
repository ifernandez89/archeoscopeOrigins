import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { terrainStyle, imageCorners, observationLayers, createReliefView } from '../../pages/relief.mjs';
import { WATER_MOTION_PRESETS, normalizeWaterMotion, waterMotionMaskUrls } from '../../pages/water_motion.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

const bounds = [[-31.78, -60.62], [-31.66, -60.46]];
const payload = {
  bounds, mode: 'swipe', opacity: 0.8, showFlood: true, showPermanent: true,
  showUnknown: true, showReceded: true, showLandmarks: false, landmarks: [], version: '2026-12-30',
  scene: { files: { current_rgb_png: 'data/current.png', baseline_rgb_png: 'data/baseline.png',
    flood_png: 'data/flood.png', permanent_png: 'data/permanent.png', unknown_png: 'data/unknown.png',
    receded_png: 'data/receded.png', sar_vv_png: 'data/radar.png' } },
};

test('terrain uses real Terrarium elevation tiles, hillshade and a separate satellite texture', () => {
  const style = terrainStyle(2);
  assert.equal(style.terrain.source, 'elevation');
  assert.equal(style.terrain.exaggeration, 2);
  assert.equal(style.sources.elevation.type, 'raster-dem');
  assert.equal(style.sources.elevation.encoding, 'terrarium');
  assert.match(style.sources.elevation.tiles[0], /elevation-tiles-prod\/terrarium/);
  assert.equal(style.sources.hillshadeDem.type, 'raster-dem');
  assert.equal(style.sources.hillshadeDem.encoding, 'terrarium');
  assert.equal(style.sources.imagery.type, 'raster');
  assert.equal(style.sources.elevation.maxzoom, 14);
  assert(style.layers.some(l => l.id === 'terrain-hillshade' && l.type === 'hillshade'));
  assert(style.sky && style.sky['sky-color']);
});

test('capture is georeferenced in clockwise longitude/latitude order', () => {
  assert.deepEqual(imageCorners(bounds), [[-60.62, -31.66], [-60.46, -31.66], [-60.46, -31.78], [-60.62, -31.78]]);
});

test('3D RGB displays only the selected current image and observed new water', () => {
  const layers = observationLayers(payload);
  assert.deepEqual(layers.map(l => l.id), ['capture', 'flood']);
  assert.match(layers[0].url, /current\.png/);
  assert.equal(layers[1].opacity, 0.52);
  assert.deepEqual(layers[0].coordinates, imageCorners(bounds));
  assert.deepEqual(observationLayers({ ...payload, scene: null }), []);
});

test('radar and mask use the selected toggle state, never infer more water', () => {
  const layers = observationLayers({ ...payload, mode: 'sar', showFlood: false });
  assert.deepEqual(layers.map(l => l.id), ['capture', 'permanent', 'unknown', 'receded']);
  assert.match(layers[0].url, /radar\.png/);
  assert.deepEqual(observationLayers({ ...payload, mode: 'mask', showPermanent: false }).map(l => l.id),
    ['flood', 'unknown', 'receded']);
});

test('3D lifecycle syncs imagery, opacity, camera and removes resources when closed', async () => {
  let map;
  class FakeMap {
    constructor(options) { map = this; this.options = options; this.layers = new Map(); this.sources = new Map(); }
    addControl() {}
    once(event, callback) { if (event === 'load') queueMicrotask(callback); }
    on() {}
    getLayer(id) { return this.layers.get(id); }
    getSource(id) { return this.sources.get(id); }
    addSource(id, source) { this.sources.set(id, source); }
    addLayer(layer) { this.layers.set(layer.id, layer); }
    removeLayer(id) { this.layers.delete(id); }
    removeSource(id) { this.sources.delete(id); }
    setPaintProperty(id, key, value) { this.layers.get(id).paint[key] = value; }
    setTerrain(terrain) { this.options.style.terrain = terrain; }
    getCenter() { return { lng: this.options.center[0], lat: this.options.center[1] }; }
    getZoom() { return this.options.zoom; }
    jumpTo(camera) { Object.assign(this.options, camera); }
    resize() {}
    remove() { this.removed = true; }
  }
  const camera = { lat: -31.72, lng: -60.53, zoom: 13 };
  const view = await createReliefView({ container: {}, camera,
    load: async () => ({ Map: FakeMap, NavigationControl: class {} }) });
  assert.equal(map.options.zoom, 12);
  assert.deepEqual(view.camera(), camera);
  view.sync(payload);
  assert.deepEqual([...map.layers.keys()], ['observation-capture', 'observation-flood']);
  // Regression: MapLibre source_image spec forbids unknown properties such as attribution.
  for (const src of map.sources.values()) {
    assert.deepEqual(Object.keys(src).sort(), ['coordinates', 'type', 'url']);
  }
  const flood = map.sources.get('observation-flood');
  view.sync({ ...payload, opacity: 0.4 });
  assert.equal(map.sources.get('observation-flood'), flood);
  assert.equal(map.layers.get('observation-flood').paint['raster-opacity'], 0.26);
  view.sync({ ...payload, scene: null });
  assert.equal(map.layers.size, 0);
  assert.equal(map.sources.size, 0);
  view.setExaggeration(1);
  assert.equal(map.options.style.terrain.exaggeration, 1);
  view.close();
  assert.equal(map.removed, true);
});

test('CSS protects #reliefMap against MapLibre position:relative collapse and keeps landmark chips full-width', () => {
  const css = fs.readFileSync(path.join(__dirname, '../../pages/styles.css'), 'utf8');
  assert.match(css, /#reliefMap\.relief-map\s*\{[^}]*position:\s*fixed[^}]*width:\s*100%[^}]*height:\s*100%/s);
  assert.match(css, /\.landmark-chip\s*\{[^}]*width:\s*max-content/s);
});

test('hybrid keeps texture and water opacity independent, including radar without RGB', () => {
  const files = { current_rgb_png: 'rgb.png', hybrid_permanent_png: 'mud.png', hybrid_flood_png: 'ochre.png' };
  const args = { ...payload, hybrid: true, textureOpacity: 0, scene: { files } };
  assert.deepEqual(observationLayers(args).map(l => [l.id,l.opacity]), [['capture',0],['permanent',0.8],['flood',0.8]]);
  assert.deepEqual(observationLayers({ ...args, textureOpacity: 1, opacity: 0 }).map(l => l.opacity), [1,0,0]);
  delete files.current_rgb_png;
  assert.deepEqual(observationLayers(args).map(l => l.id), ['permanent','flood']);
});

test('water motion presets default safely and clip strictly to active observed water masks', () => {
  assert.equal(normalizeWaterMotion('unknown'), 'static');
  assert.equal(WATER_MOTION_PRESETS.static.enabled, false);
  assert.equal(WATER_MOTION_PRESETS.natural.enabled, true);
  assert.equal(WATER_MOTION_PRESETS.dynamic.enabled, true);
  assert(WATER_MOTION_PRESETS.natural.opacity < WATER_MOTION_PRESETS.dynamic.opacity);
  assert(WATER_MOTION_PRESETS.natural.sedimentSpeed < WATER_MOTION_PRESETS.dynamic.sedimentSpeed);

  const hybridFiles = { hybrid_permanent_png: 'h_perm.png', hybrid_flood_png: 'h_flood.png', current_rgb_png: 'rgb.png' };
  assert.deepEqual(
    waterMotionMaskUrls({ ...payload, hybrid: true, scene: { files: hybridFiles } }),
    ['h_perm.png?v=2026-12-30', 'h_flood.png?v=2026-12-30'],
  );
  assert.deepEqual(
    waterMotionMaskUrls({ ...payload, hybrid: true, showPermanent: false, scene: { files: hybridFiles } }),
    ['h_flood.png?v=2026-12-30'],
  );
  assert.deepEqual(
    waterMotionMaskUrls({ ...payload, hybrid: true, showPermanent: false, showFlood: false, scene: { files: hybridFiles } }),
    [],
  );
  assert.deepEqual(waterMotionMaskUrls({ ...payload, scene: null }), []);
});

test('3D water motion attaches isolated Stack 1 canvas source when active and removes completely on static/close', async () => {
  let map;
  let frameCb = null;
  let destroyed = false;
  let lastMode = 'static';
  let lastUrls = [];
  const fakeCanvas = { width: 512, height: 452 };

  class FakeMap {
    constructor(options) {
      map = this;
      this.options = options;
      this.layers = new Map();
      this.sources = new Map();
      this.repaints = 0;
    }
    addControl() {}
    once(event, callback) { if (event === 'load') queueMicrotask(callback); }
    on() {}
    getLayer(id) { return this.layers.get(id); }
    getSource(id) { return this.sources.get(id); }
    addSource(id, source) { this.sources.set(id, source); }
    addLayer(layer) { this.layers.set(layer.id, layer); }
    removeLayer(id) { this.layers.delete(id); }
    removeSource(id) { this.sources.delete(id); }
    setPaintProperty(id, key, value) { this.layers.get(id).paint[key] = value; }
    setTerrain(terrain) { this.options.style.terrain = terrain; }
    triggerRepaint() { this.repaints++; }
    getCenter() { return { lng: this.options.center[0], lat: this.options.center[1] }; }
    getZoom() { return this.options.zoom; }
    jumpTo(camera) { Object.assign(this.options, camera); }
    resize() {}
    remove() { this.removed = true; }
  }

  const view = await createReliefView({
    container: {},
    camera: { lat: -31.72, lng: -60.53, zoom: 13 },
    load: async () => ({ Map: FakeMap, NavigationControl: class {} }),
    createMotion: ({ onFrame }) => {
      frameCb = onFrame;
      return {
        canvas: fakeCanvas,
        setMode(m) { lastMode = m; },
        setMaskUrls(u) { lastUrls = u; },
        destroy() { destroyed = true; },
      };
    },
  });

  // Static default leaves Híbrido HD layers 100% untouched (zero extra sources/layers).
  const hybridPayload = {
    ...payload,
    hybrid: true,
    scene: { files: { current_rgb_png: 'rgb.png', hybrid_permanent_png: 'hp.png', hybrid_flood_png: 'hf.png' } },
  };
  view.sync(hybridPayload);
  assert(!map.sources.has('water-motion'));
  assert(!map.layers.has('water-motion'));

  // Enable Natural motion: adds isolated Stack 1 (split + CanvasSource + raster + revision ticker).
  view.setWaterMotion('natural');
  assert.equal(lastMode, 'natural');
  assert.deepEqual(lastUrls, ['hp.png?v=2026-12-30', 'hf.png?v=2026-12-30']);
  assert.equal(map.sources.get('water-motion').type, 'canvas');
  assert.equal(map.sources.get('water-motion').animate, true);
  assert.deepEqual(map.sources.get('water-motion').coordinates, imageCorners(bounds));
  assert(map.layers.has('water-motion-split'));
  assert(map.layers.has('water-motion'));
  assert(map.layers.has('water-motion-rev'));

  // Frame tick bumps terrainTileRevision and triggers repaint so MapLibre refreshes Stack 1 on 3D terrain.
  const revBefore = map.layers.get('water-motion-rev').terrainTileRevision;
  frameCb();
  assert.equal(map.layers.get('water-motion-rev').terrainTileRevision, revBefore + 1);
  assert.equal(map.repaints, 1);

  // Switch to Dynamic updates opacity without recreating the CanvasSource.
  const srcRef = map.sources.get('water-motion');
  view.setWaterMotion('dynamic');
  assert.equal(map.sources.get('water-motion'), srcRef);
  assert(map.layers.get('water-motion').paint['raster-opacity'] > WATER_MOTION_PRESETS.natural.opacity * 0.8);

  // Back to Static removes all water-motion resources cleanly.
  view.setWaterMotion('static');
  assert(!map.sources.has('water-motion'));
  assert(!map.layers.has('water-motion'));
  assert(!map.layers.has('water-motion-split'));
  assert(!map.layers.has('water-motion-rev'));

  view.close();
  assert.equal(destroyed, true);
});
