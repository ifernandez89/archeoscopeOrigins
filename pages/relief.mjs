// Optional WebGL terrain view. The scientific observation layers stay unchanged.
import {
  WATER_MOTION_NATURAL,
  waterMotionMaskUrls,
  createWaterMotionController,
} from './water_motion.mjs';

const SDK = 'https://unpkg.com/maplibre-gl@6.23.1/dist/';
export const DEM_TILES = 'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png';
const IMAGERY_TILES = 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}';
const DEM_CREDIT = '<a href="https://registry.opendata.aws/terrain-tiles/" target="_blank" rel="noopener">Mapzen Terrain Tiles / AWS Open Data</a> · <a href="https://github.com/tilezen/joerd/blob/master/docs/attribution.md" target="_blank" rel="noopener">fuentes DEM</a>';

export function terrainStyle(exaggeration = 3) {
  return {
    version: 8,
    sources: {
      imagery: {
        type: 'raster', tiles: [IMAGERY_TILES], tileSize: 256, maxzoom: 18,
        attribution: 'Esri World Imagery',
      },
      elevation: {
        type: 'raster-dem', tiles: [DEM_TILES], encoding: 'terrarium', tileSize: 256,
        maxzoom: 14, attribution: DEM_CREDIT,
      },
      hillshadeDem: {
        type: 'raster-dem', tiles: [DEM_TILES], encoding: 'terrarium', tileSize: 256,
        maxzoom: 14,
      },
    },
    layers: [
      { id: 'background', type: 'background', paint: { 'background-color': '#0a1220' } },
      { id: 'imagery', type: 'raster', source: 'imagery' },
      {
        id: 'terrain-hillshade',
        type: 'hillshade',
        source: 'hillshadeDem',
        paint: {
          'hillshade-method': 'standard',
          'hillshade-illumination-anchor': 'map',
          'hillshade-illumination-direction': 315,
          'hillshade-exaggeration': 0.55,
          'hillshade-shadow-color': '#040a14',
          'hillshade-highlight-color': '#fff7e6',
          'hillshade-accent-color': '#081526',
        },
      },
    ],
    sky: {
      'sky-color': '#0b1829',
      'horizon-color': '#1d3557',
      'fog-color': '#102036',
      'sky-horizon-blend': 0.5,
      'horizon-fog-blend': 0.6,
      'fog-ground-blend': 0.45,
    },
    terrain: { source: 'elevation', exaggeration },
  };
}

export function imageCorners(bounds) {
  const [[south, west], [north, east]] = bounds;
  return [[west, north], [east, north], [east, south], [west, south]];
}

// Reproduce the latest real observation + NDVI vegetation under hillshade + literal Phase 2 water.
export function observationLayers(payload) {
  const {
    scene, bounds, mode, opacity, showFlood, showPermanent, showReceded, showUnknown,
    showVegetation = true, vegetationUrl, version,
  } = payload;
  if (!scene?.files || !bounds) return [];
  const files = scene.files;
  const result = [];
  const addUrl = (id, path, alpha) => {
    if (path) result.push({ id, url: path + '?v=' + encodeURIComponent(version || ''),
      coordinates: imageCorners(bounds), opacity: alpha });
  };
  const add = (id, key, alpha) => addUrl(id, files[key], alpha);
  const vegPath = showVegetation ? (vegetationUrl || files.vegetation_png || null) : null;

  if (payload.risingActive) {
    if (payload.hybrid) add('capture', 'current_rgb_png', payload.textureOpacity ?? 0.18);
    else if (mode === 'sar') add('capture', 'sar_vv_png', 0.94);
    if (vegPath) addUrl('vegetation', vegPath, 0.62);
    return result;
  }
  const estPng = payload.showEstimated ? payload.hydroDynamic?.estimated_png : null;

  if (payload.hybrid) {
    add('capture', 'current_rgb_png', payload.textureOpacity ?? 0.18);
    if (vegPath) addUrl('vegetation', vegPath, 0.62);
    if (showPermanent) add('permanent', 'hybrid_permanent_png', opacity);
    if (showFlood) add('flood', 'hybrid_flood_png', opacity);
    if (estPng) addUrl('estimated', estPng, Math.min(1, opacity * 0.92));
    if (showUnknown) add('unknown', 'unknown_png', opacity);
    if (showReceded) add('receded', 'receded_png', opacity);
    return result;
  }
  const rgb = mode === 'swipe' && files.current_rgb_png;
  const sar = mode === 'sar' && files.sar_vv_png;
  const alpha = opacity * (rgb ? 0.65 : sar ? 0.72 : 1);
  if (rgb) add('capture', 'current_rgb_png', 1);
  else if (sar) add('capture', 'sar_vv_png', 0.94);
  if (vegPath) addUrl('vegetation', vegPath, 0.62);
  if (!rgb && showPermanent) add('permanent', 'permanent_png', alpha);
  if (showFlood) add('flood', 'flood_png', alpha);
  if (estPng) addUrl('estimated', estPng, Math.min(1, opacity * 0.92));
  if (!rgb && showUnknown) add('unknown', 'unknown_png', alpha);
  if (!rgb && showReceded) add('receded', 'receded_png', alpha);
  return result;
}

function deadline(promise, message, ms = 25000) {
  let timer;
  return Promise.race([promise, new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(message)), ms);
  })]).finally(() => clearTimeout(timer));
}

let sdkPromise;
function loadSDK() {
  if (!sdkPromise) {
    // Defer the external SDK and stylesheet until the user actually requests 3D.
    sdkPromise = Promise.all([
      import('https://unpkg.com/maplibre-gl@6.23.1/dist/maplibre-gl.mjs'),
      new Promise((resolve, reject) => {
        const link = document.createElement('link');
        link.rel = 'stylesheet';
        link.href = SDK + 'maplibre-gl.css';
        link.onload = resolve;
        link.onerror = () => { link.remove(); reject(new Error('No se pudo cargar el estilo 3D')); };
        // Prepend so local styles.css always overrides .maplibregl-map defaults.
        document.head.prepend(link);
      }),
    ]).then(([lib]) => lib).catch(err => { sdkPromise = null; throw err; });
  }
  return deadline(sdkPromise, 'El motor 3D no respondió a tiempo');
}

const DEFAULT_3D_PITCH = 64;
const DEFAULT_3D_BEARING = 148;

export async function createReliefView({
  container,
  camera,
  exaggeration = 3,
  onWarning = () => {},
  load = loadSDK,
  createMotion = createWaterMotionController,
}) {
  const lib = await load();
  let map;
  const markers = [];
  let markerSignature = '';
  let layerSignature = '';
  let layerIds = [];
  let lastPayload = null;
  let motionCtrl = null;
  let motionRevLayer = null;
  let motionAttached = false;
  let motionCoordsKey = '';
  let risingAttached = false;
  let risingCoordsKey = '';
  let risingRevLayer = null;

  const MOTION_SPLIT_ID = 'water-motion-split';
  const MOTION_SOURCE_ID = 'water-motion';
  const MOTION_LAYER_ID = 'water-motion';
  const MOTION_REV_ID = 'water-motion-rev';
  const RISING_SOURCE_ID = 'rising-water-canvas';
  const RISING_LAYER_ID = 'rising-water-canvas';
  const RISING_REV_ID = 'rising-water-rev';

  try {
    // Leaflet uses 256 px zoom convention; MapLibre uses 512 px.
    // Bearing 148° faces SSE from the river/Santa Fe toward the Parque Urquiza bluffs.
    map = new lib.Map({
      container, style: terrainStyle(exaggeration),
      center: [camera.lng, camera.lat], zoom: camera.zoom - 1,
      pitch: DEFAULT_3D_PITCH, bearing: DEFAULT_3D_BEARING,
      minZoom: 9, maxZoom: 17, maxPitch: 75,
      renderWorldCopies: false,
      attributionControl: {
        compact: false,
        customAttribution: 'Sentinel / Copernicus · detección ArcheoScope Origins',
      },
    });
    map.addControl(new lib.NavigationControl({ visualizePitch: true }), 'top-right');
    const loaded = new Promise((resolve, reject) => {
      map.once('load', resolve);
      map.on('error', event => {
        console.warn('Error en visor 3D:', event?.error || event);
        // Incomplete tiles must never silently be presented as fully loaded terrain.
        onWarning('Carga parcial de cartografía o relieve; revisá la conexión.');
        if (!map.isStyleLoaded() && !event.sourceId) reject(event.error || new Error('No se pudo iniciar el mapa 3D'));
      });
      map.on('webglcontextlost', () => onWarning('WebGL interrumpido. Volvé a 2D o recargá el relieve.'));
    });
    await deadline(loaded, 'No se pudo cargar el relieve 3D a tiempo');
  } catch (err) {
    map?.remove();
    throw err;
  }

  function detachWaterMotion() {
    for (const id of [MOTION_REV_ID, MOTION_LAYER_ID, MOTION_SPLIT_ID]) {
      if (map.getLayer(id)) map.removeLayer(id);
    }
    if (map.getSource(MOTION_SOURCE_ID)) map.removeSource(MOTION_SOURCE_ID);
    motionAttached = false;
    motionCoordsKey = '';
    motionRevLayer = null;
  }

  function ensureMotionController() {
    if (!motionCtrl) {
      motionCtrl = createMotion({
        onFrame() {
          if (motionRevLayer) {
            motionRevLayer.terrainTileRevision = ((motionRevLayer.terrainTileRevision || 0) + 1) | 0;
          }
          map.triggerRepaint?.();
        },
      });
    }
    return motionCtrl;
  }

  function syncWaterMotion() {
    const maskUrls = lastPayload && !lastPayload.risingActive ? waterMotionMaskUrls(lastPayload) : [];
    const bounds = lastPayload?.bounds;

    if (!bounds || !maskUrls.length) {
      if (motionAttached) detachWaterMotion();
      motionCtrl?.setMaskUrls([]);
      return;
    }

    const ctrl = ensureMotionController();
    if (!ctrl) return;
    const coordinates = imageCorners(bounds);
    const coordsKey = JSON.stringify(coordinates);
    const effectiveOpacity = Math.max(0, Math.min(1, WATER_MOTION_NATURAL.opacity * (lastPayload.opacity ?? 1)));

    if (!motionAttached || coordsKey !== motionCoordsKey) {
      if (motionAttached) detachWaterMotion();
      // Split static Stack 0 (Esri + Sentinel + hillshade + water masks) from dynamic Stack 1
      // so MapLibre keeps Stack 0 cached in RTT while only Stack 1 refreshes per frame.
      map.addLayer({ id: MOTION_SPLIT_ID, type: 'custom', render() {} });
      map.addSource(MOTION_SOURCE_ID, {
        type: 'canvas',
        canvas: ctrl.canvas,
        coordinates,
        animate: true,
      });
      map.addLayer({
        id: MOTION_LAYER_ID,
        type: 'raster',
        source: MOTION_SOURCE_ID,
        paint: { 'raster-opacity': effectiveOpacity, 'raster-fade-duration': 0 },
      });
      motionRevLayer = {
        id: MOTION_REV_ID,
        type: 'custom',
        terrainTileRevision: 0,
        render() {},
        renderToTerrainTile() {},
      };
      map.addLayer(motionRevLayer);
      motionAttached = true;
      motionCoordsKey = coordsKey;
    } else if (map.getLayer(MOTION_LAYER_ID)) {
      map.setPaintProperty(MOTION_LAYER_ID, 'raster-opacity', effectiveOpacity);
    }

    ctrl.setMaskUrls(maskUrls);
  }

  function detachRisingCanvas() {
    for (const id of [RISING_REV_ID, RISING_LAYER_ID]) {
      if (map.getLayer(id)) map.removeLayer(id);
    }
    if (map.getSource(RISING_SOURCE_ID)) map.removeSource(RISING_SOURCE_ID);
    risingAttached = false;
    risingCoordsKey = '';
    risingRevLayer = null;
  }

  function syncRisingCanvas() {
    const canvas = lastPayload?.risingActive ? lastPayload?.risingCanvas : null;
    const bounds = lastPayload?.bounds;
    if (!canvas || !bounds) {
      if (risingAttached) detachRisingCanvas();
      return;
    }
    const coordinates = imageCorners(bounds);
    const coordsKey = JSON.stringify(coordinates);
    const effectiveOpacity = Math.max(0, Math.min(1, (lastPayload.opacity ?? 0.82) * 0.95));

    if (!risingAttached || risingCoordsKey !== coordsKey) {
      if (risingAttached) detachRisingCanvas();
      map.addSource(RISING_SOURCE_ID, {
        type: 'canvas',
        canvas,
        coordinates,
        animate: true,
      });
      map.addLayer({
        id: RISING_LAYER_ID,
        type: 'raster',
        source: RISING_SOURCE_ID,
        paint: { 'raster-opacity': effectiveOpacity, 'raster-fade-duration': 0 },
      });
      risingRevLayer = {
        id: RISING_REV_ID,
        type: 'custom',
        terrainTileRevision: 0,
        render() {},
        renderToTerrainTile() {},
      };
      map.addLayer(risingRevLayer);
      risingAttached = true;
      risingCoordsKey = coordsKey;
    } else if (map.getLayer(RISING_LAYER_ID)) {
      map.setPaintProperty(RISING_LAYER_ID, 'raster-opacity', effectiveOpacity);
    }
    if (risingRevLayer) {
      risingRevLayer.terrainTileRevision = ((risingRevLayer.terrainTileRevision || 0) + 1) | 0;
    }
    map.triggerRepaint?.();
  }

  function sync(payload) {
    lastPayload = payload;
    const next = observationLayers(payload);
    const signature = JSON.stringify(next.map(({ id, url, coordinates }) => [id, url, coordinates]));
    if (signature !== layerSignature) {
      if (motionAttached) detachWaterMotion();
      if (risingAttached) detachRisingCanvas();
      for (const id of layerIds) {
        if (map.getLayer(id)) map.removeLayer(id);
        if (map.getSource(id)) map.removeSource(id);
      }
      layerIds = [];
      const hillshadeId = map.getLayer('terrain-hillshade') ? 'terrain-hillshade' : undefined;
      for (const layer of next) {
        const id = 'observation-' + layer.id;
        // MapLibre source_image spec only permits { type, url, coordinates }.
        map.addSource(id, { type: 'image', url: layer.url, coordinates: layer.coordinates });
        // Place satellite capture and NDVI vegetation BELOW terrain-hillshade so 3D relief shadows drape over foliage.
        const beforeId = (layer.id === 'capture' || layer.id === 'vegetation') ? hillshadeId : undefined;
        map.addLayer(
          { id, type: 'raster', source: id, paint: { 'raster-opacity': layer.opacity, 'raster-fade-duration': 0 } },
          beforeId,
        );
        layerIds.push(id);
      }
      layerSignature = signature;
    } else {
      next.forEach(layer => map.setPaintProperty('observation-' + layer.id, 'raster-opacity', layer.opacity));
    }

    syncRisingCanvas();
    syncWaterMotion();

    const landmarks = payload.showLandmarks ? payload.landmarks : [];
    const key = JSON.stringify(landmarks);
    if (key !== markerSignature) {
      markers.splice(0).forEach(marker => marker.remove());
      landmarks.forEach(lm => {
        const node = document.createElement('div');
        node.className = 'terrain-marker';
        const chip = document.createElement('span');
        chip.className = 'landmark-chip ' + lm.cls;
        chip.textContent = lm.name;
        node.appendChild(chip);
        markers.push(new lib.Marker({ element: node, anchor: 'center' }).setLngLat([lm.coords[1], lm.coords[0]]).addTo(map));
      });
      markerSignature = key;
    }
  }

  return {
    sync,
    setExaggeration(value) { map.setTerrain({ source: 'elevation', exaggeration: value }); },
    reset(camera) {
      map.jumpTo({
        center: [camera.lng, camera.lat],
        zoom: camera.zoom - 1,
        pitch: DEFAULT_3D_PITCH,
        bearing: DEFAULT_3D_BEARING,
      });
    },
    camera() { const center = map.getCenter(); return { lat: center.lat, lng: center.lng, zoom: map.getZoom() + 1 }; },
    resize() { map.resize(); },
    close() {
      if (risingAttached) detachRisingCanvas();
      if (motionAttached) detachWaterMotion();
      motionCtrl?.destroy();
      motionCtrl = null;
      markers.splice(0).forEach(marker => marker.remove());
      map.remove();
    },
  };
}
