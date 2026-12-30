import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { terrainStyle, imageCorners, observationLayers, createReliefView } from '../../pages/relief.mjs';
import { WATER_MOTION_NATURAL, waterMotionMaskUrls } from '../../pages/water_motion.mjs';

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

test('vegetation NDVI texture is enabled by default, supports cross-sensor fallback, and renders below terrain-hillshade', async () => {
  const vegetationPayload = {
    ...payload,
    scene: { files: { ...payload.scene.files, vegetation_png: 'data/vegetation.png' } },
  };
  assert.deepEqual(observationLayers(vegetationPayload).map(l => [l.id, l.opacity]), [
    ['capture', 1],
    ['vegetation', 0.62],
    ['flood', 0.52],
  ]);
  // Cross-sensor fallback (Sentinel-1 scene using latest Sentinel-2 vegetationUrl)
  const s1WithVeg = { ...payload, mode: 'sar', vegetationUrl: 'data/s2_veg.png' };
  const s1Layers = observationLayers(s1WithVeg);
  assert(s1Layers.some(l => l.id === 'vegetation' && l.url.startsWith('data/s2_veg.png')));

  // Verify vegetation is added BEFORE terrain-hillshade in MapLibre so 3D shading drapes over foliage
  const beforeMap = {};
  class HillshadeFakeMap {
    constructor(options) {
      this.options = options;
      this.layers = new Map([['terrain-hillshade', { id: 'terrain-hillshade', type: 'hillshade' }]]);
      this.sources = new Map();
    }
    addControl() {}
    once(event, cb) { if (event === 'load') queueMicrotask(cb); }
    on() {}
    getLayer(id) { return this.layers.get(id); }
    getSource(id) { return this.sources.get(id); }
    addSource(id, src) { this.sources.set(id, src); }
    addLayer(layer, beforeId) { this.layers.set(layer.id, layer); beforeMap[layer.id] = beforeId; }
    removeLayer(id) { this.layers.delete(id); }
    removeSource(id) { this.sources.delete(id); }
    setPaintProperty() {}
    getCenter() { return { lng: -60.53, lat: -31.72 }; }
    getZoom() { return 12; }
    remove() {}
  }
  const view = await createReliefView({
    container: {},
    camera: { lat: -31.72, lng: -60.53, zoom: 13 },
    load: async () => ({ Map: HillshadeFakeMap, NavigationControl: class {} }),
  });
  view.sync(vegetationPayload);
  assert.equal(beforeMap['observation-capture'], 'terrain-hillshade');
  assert.equal(beforeMap['observation-vegetation'], 'terrain-hillshade');
  assert.equal(beforeMap['observation-flood'], undefined);
  view.close();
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

test('Phase 2 estimated layer renders separately in 3D hybrid and standard modes without contaminating motion masks', () => {
  const files = { current_rgb_png: 'rgb.png', hybrid_permanent_png: 'mud.png', hybrid_flood_png: 'ochre.png', flood_png: 'f.png', permanent_png: 'p.png' };
  const hd = { mode: 'expansion', estimated_png: 'data/hydro_dynamic/estimated_sentinel2.png', delta_m: 0.65 };
  const hybridArgs = { ...payload, hybrid: true, showEstimated: true, hydroDynamic: hd, scene: { files } };
  const layers = observationLayers(hybridArgs);
  assert.deepEqual(layers.map(l => l.id), ['capture', 'permanent', 'flood', 'estimated']);
  assert.match(layers[3].url, /estimated_sentinel2\.png/);
  // Motion masks remain strictly clipped to observed water, excluding estimated polygons.
  assert.deepEqual(waterMotionMaskUrls(hybridArgs), ['mud.png?v=2026-12-30', 'ochre.png?v=2026-12-30']);
  // Turning off showEstimated removes estimated layer cleanly.
  assert.deepEqual(
    observationLayers({ ...hybridArgs, showEstimated: false }).map(l => l.id),
    ['capture', 'permanent', 'flood'],
  );
  // Standard RGB mode also shows separated estimated layer when enabled.
  const stdLayers = observationLayers({ ...payload, showEstimated: true, hydroDynamic: hd, scene: { files } });
  assert.deepEqual(stdLayers.map(l => l.id), ['capture', 'flood', 'estimated']);
});

test('natural water motion stays subtle and clips strictly to active observed water masks', () => {
  assert.equal(WATER_MOTION_NATURAL.id, 'natural');
  assert(WATER_MOTION_NATURAL.opacity > 0 && WATER_MOTION_NATURAL.opacity <= 0.4);
  assert(WATER_MOTION_NATURAL.sedimentSpeed > 0 && WATER_MOTION_NATURAL.sedimentSpeed < 10);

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

  const html = fs.readFileSync(path.join(__dirname, '../../pages/index.html'), 'utf8');
  assert(!html.includes('waterMotionMode'));
});

test('3D view activates natural water motion by default in Stack 1 and detaches when no water mask is active', async () => {
  let map;
  let frameCb = null;
  let destroyed = false;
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
        setMaskUrls(u) { lastUrls = u; },
        destroy() { destroyed = true; },
      };
    },
  });

  // Natural water motion activates automatically on sync when water masks exist.
  const hybridPayload = {
    ...payload,
    hybrid: true,
    scene: { files: { current_rgb_png: 'rgb.png', hybrid_permanent_png: 'hp.png', hybrid_flood_png: 'hf.png' } },
  };
  view.sync(hybridPayload);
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

  // Opacity change scales water-motion raster opacity without recreating the CanvasSource.
  const srcRef = map.sources.get('water-motion');
  view.sync({ ...hybridPayload, opacity: 0.5 });
  assert.equal(map.sources.get('water-motion'), srcRef);
  assert.equal(map.layers.get('water-motion').paint['raster-opacity'], WATER_MOTION_NATURAL.opacity * 0.5);

  const rising = { ...hybridPayload, risingActive: true, risingCanvas: fakeCanvas, showReceded: true };
  view.sync(rising);
  assert(!map.sources.has('water-motion'));
  assert.deepEqual(observationLayers(rising).map(layer => layer.id), ['capture']);
  const surface = map.sources.get('rising-water-canvas');
  assert.equal(surface.canvas, fakeCanvas);
  assert.deepEqual(surface.coordinates, imageCorners(bounds));
  const rev = map.layers.get('rising-water-rev').terrainTileRevision;
  view.sync(rising);
  assert.equal(map.sources.get('rising-water-canvas'), surface);
  assert.equal(map.layers.get('rising-water-rev').terrainTileRevision, rev + 1);
  view.sync(hybridPayload);
  assert(!map.sources.has('rising-water-canvas'));
  assert(map.sources.has('water-motion'));

  // Turning off both water masks detaches water-motion layers cleanly.
  view.sync({ ...hybridPayload, showPermanent: false, showFlood: false });
  assert(!map.sources.has('water-motion'));
  assert(!map.layers.has('water-motion'));
  assert(!map.layers.has('water-motion-split'));
  assert(!map.layers.has('water-motion-rev'));

  view.close();
  assert.equal(destroyed, true);
});
