// Illustrative water-surface motion strictly clipped to observed Sentinel water masks.
// Never modifies classification masks, shorelines, base colors, or area metrics.

export const WATER_MOTION_PRESETS = Object.freeze({
  static: Object.freeze({
    id: 'static',
    label: 'Estático',
    enabled: false,
    opacity: 0,
    sedimentSpeed: 0,
    rippleSpeed: 0,
    sedimentAlpha: 0,
    rippleAlpha: 0,
    glintAlpha: 0,
  }),
  natural: Object.freeze({
    id: 'natural',
    label: 'Natural',
    enabled: true,
    opacity: 0.34,
    sedimentSpeed: 5.5,
    rippleSpeed: 9.5,
    sedimentAlpha: 0.14,
    rippleAlpha: 0.08,
    glintAlpha: 0.06,
  }),
  dynamic: Object.freeze({
    id: 'dynamic',
    label: 'Dinámico',
    enabled: true,
    opacity: 0.62,
    sedimentSpeed: 12.5,
    rippleSpeed: 21.0,
    sedimentAlpha: 0.24,
    rippleAlpha: 0.15,
    glintAlpha: 0.11,
  }),
});

export function normalizeWaterMotion(mode) {
  return Object.prototype.hasOwnProperty.call(WATER_MOTION_PRESETS, mode) ? mode : 'static';
}

// Determine which observed water masks should clip the procedural water shimmer.
export function waterMotionMaskUrls(payload) {
  const { scene, bounds, mode, showFlood, showPermanent, hybrid, version } = payload || {};
  if (!scene?.files || !bounds) return [];
  const files = scene.files;
  const suffix = '?v=' + encodeURIComponent(version || '');
  const urls = [];

  if (hybrid) {
    if (showPermanent && (files.hybrid_permanent_png || files.permanent_png)) {
      urls.push((files.hybrid_permanent_png || files.permanent_png) + suffix);
    }
    if (showFlood && (files.hybrid_flood_png || files.flood_png)) {
      urls.push((files.hybrid_flood_png || files.flood_png) + suffix);
    }
    return urls;
  }

  const rgb = mode === 'swipe' && files.current_rgb_png;
  // In Sentinel-2 RGB mode, permanent water is visually part of the photo;
  // clipping to permanent+flood keeps the river naturally animated without touching land.
  if (rgb) {
    if (files.permanent_png) urls.push(files.permanent_png + suffix);
    if (showFlood && files.flood_png) urls.push(files.flood_png + suffix);
    return urls;
  }
  if (showPermanent && files.permanent_png) urls.push(files.permanent_png + suffix);
  if (showFlood && files.flood_png) urls.push(files.flood_png + suffix);
  return urls;
}

// Deterministic tileable value-noise helpers (zero external assets).
function hash2(x, y, seed) {
  let n = Math.imul(x, 374761393) + Math.imul(y, 668265263) + Math.imul(seed, 1442695041);
  n = (n ^ (n >>> 13)) * 1274126177;
  return ((n ^ (n >>> 16)) >>> 0) / 4294967295;
}

function smoothstep(t) {
  return t * t * (3 - 2 * t);
}

function tileableNoise(u, v, periodX, periodY, seed) {
  const fx = u * periodX;
  const fy = v * periodY;
  const x0 = Math.floor(fx);
  const y0 = Math.floor(fy);
  const tx = smoothstep(fx - x0);
  const ty = smoothstep(fy - y0);
  const ix0 = ((x0 % periodX) + periodX) % periodX;
  const iy0 = ((y0 % periodY) + periodY) % periodY;
  const ix1 = (ix0 + 1) % periodX;
  const iy1 = (iy0 + 1) % periodY;

  const v00 = hash2(ix0, iy0, seed);
  const v10 = hash2(ix1, iy0, seed);
  const v01 = hash2(ix0, iy1, seed);
  const v11 = hash2(ix1, iy1, seed);

  const a = v00 + (v10 - v00) * tx;
  const b = v01 + (v11 - v01) * tx;
  return a + (b - a) * ty;
}

function createCanvasElement(width, height) {
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  return canvas;
}

// Precompute two small seamless procedural textures once per session:
// 1. Soft sediment filaments (warm silt / subtle shadow, zero artificial foam).
// 2. Micro-ripples & delicate solar glint streaks aligned along the NE -> SW river flow.
function buildProceduralTiles() {
  const size = 256;
  const sedCanvas = createCanvasElement(size, size);
  const sedCtx = sedCanvas.getContext('2d');
  const sedImg = sedCtx.createImageData(size, size);

  const ripCanvas = createCanvasElement(size, size);
  const ripCtx = ripCanvas.getContext('2d');
  const ripImg = ripCtx.createImageData(size, size);

  // Rotate sampling coordinates to align streaks roughly NE -> SW (Parana flow axis)
  const angle = Math.atan2(0.56, -0.83);
  const cosA = Math.cos(angle);
  const sinA = Math.sin(angle);

  for (let y = 0; y < size; y++) {
    const v = y / size;
    for (let x = 0; x < size; x++) {
      const u = x / size;
      const idx = (y * size + x) * 4;

      // Soft multi-octave sediment drift (elongated filaments, very low contrast)
      const s1 = tileableNoise(u, v, 6, 12, 11);
      const s2 = tileableNoise(u, v, 14, 24, 29);
      const sed = s1 * 0.65 + s2 * 0.35;
      const sedDelta = sed - 0.5;
      if (sedDelta >= 0) {
        // Subtle warm silt highlight (preserves natural brown Parana hue)
        sedImg.data[idx] = 222;
        sedImg.data[idx + 1] = 192;
        sedImg.data[idx + 2] = 148;
        sedImg.data[idx + 3] = Math.round(Math.min(1, sedDelta * 2.1) * 190);
      } else {
        // Subtle deeper current shadow
        sedImg.data[idx] = 66;
        sedImg.data[idx + 1] = 52;
        sedImg.data[idx + 2] = 36;
        sedImg.data[idx + 3] = Math.round(Math.min(1, -sedDelta * 2.1) * 170);
      }

      // Fine surface ripples + soft solar sheen
      const r1 = tileableNoise(u, v, 24, 24, 47);
      const r2 = tileableNoise(u, v, 48, 36, 83);
      const wavePhase = ((u * cosA - v * sinA) * 18 + (r1 - 0.5) * 1.4) * Math.PI * 2;
      const crest = Math.pow(0.5 + 0.5 * Math.sin(wavePhase), 3) * (0.45 + 0.55 * r2);
      ripImg.data[idx] = 255;
      ripImg.data[idx + 1] = 247;
      ripImg.data[idx + 2] = 228;
      ripImg.data[idx + 3] = Math.round(Math.min(1, crest) * 210);
    }
  }

  sedCtx.putImageData(sedImg, 0, 0);
  ripCtx.putImageData(ripImg, 0, 0);
  return { sedCanvas, ripCanvas, size };
}

function loadImage(url) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error('No se pudo cargar máscara de agua: ' + url));
    img.src = url;
  });
}

// Binarize water alpha and erode 1 px inward so shorelines, islands, and buildings
// never show animation bleed even under WebGL bilinear filtering.
function refineWaterMask(maskCtx, width, height) {
  if (typeof maskCtx.getImageData !== 'function' || typeof maskCtx.putImageData !== 'function') return;
  const img = maskCtx.getImageData(0, 0, width, height);
  const src = img.data;
  const bin = new Uint8Array(width * height);
  for (let i = 0; i < bin.length; i++) {
    bin[i] = src[i * 4 + 3] > 16 ? 1 : 0;
  }
  for (let y = 0; y < height; y++) {
    const row = y * width;
    for (let x = 0; x < width; x++) {
      const idx = row + x;
      const keep =
        bin[idx] &&
        x > 0 && x < width - 1 && y > 0 && y < height - 1 &&
        bin[idx - 1] && bin[idx + 1] && bin[idx - width] && bin[idx + width];
      const o = idx * 4;
      src[o] = 255;
      src[o + 1] = 255;
      src[o + 2] = 255;
      src[o + 3] = keep ? 255 : 0;
    }
  }
  maskCtx.putImageData(img, 0, 0);
}

// Create a browser-side masked animated canvas controller for MapLibre CanvasSource.
export function createWaterMotionController({
  width = 512,
  height = 452,
  fps = 18,
  onFrame = () => {},
} = {}) {
  const canvas = createCanvasElement(width, height);
  const ctx = canvas.getContext('2d');
  const maskCanvas = createCanvasElement(width, height);
  const maskCtx = maskCanvas.getContext('2d');

  let tiles = null;
  let sedPattern = null;
  let ripPattern = null;
  let preset = WATER_MOTION_PRESETS.static;
  let hasMask = false;
  let maskSignature = '';
  let maskGeneration = 0;
  let rafId = 0;
  let running = false;
  let lastFrameMs = 0;
  let startMs = 0;
  const frameIntervalMs = Math.round(1000 / Math.max(1, fps));

  // Downstream flow direction of the Rio Parana across the AOI (NE -> SW).
  const FLOW_X = -0.83;
  const FLOW_Y = 0.56;

  function ensurePatterns() {
    if (!tiles && ctx) {
      tiles = buildProceduralTiles();
      sedPattern = ctx.createPattern(tiles.sedCanvas, 'repeat');
      ripPattern = ctx.createPattern(tiles.ripCanvas, 'repeat');
    }
  }

  function clearCanvas() {
    if (ctx) ctx.clearRect(0, 0, width, height);
  }

  function drawFrame(nowMs) {
    if (!ctx || !preset.enabled || !hasMask) {
      clearCanvas();
      return false;
    }
    ensurePatterns();
    if (!sedPattern || !ripPattern) return false;

    if (!startMs) startMs = nowMs;
    const t = (nowMs - startMs) / 1000;
    const tileSize = tiles.size;

    ctx.save();
    ctx.globalCompositeOperation = 'source-over';
    ctx.clearRect(0, 0, width, height);

    // Layer 1: Primary slow sediment drift downstream (NE -> SW)
    const ox1 = ((t * preset.sedimentSpeed * FLOW_X) % tileSize + tileSize) % tileSize;
    const oy1 = ((t * preset.sedimentSpeed * FLOW_Y) % tileSize + tileSize) % tileSize;
    ctx.globalAlpha = preset.sedimentAlpha;
    ctx.fillStyle = sedPattern;
    ctx.translate(ox1, oy1);
    ctx.fillRect(-ox1, -oy1, width + tileSize, height + tileSize);
    ctx.setTransform(1, 0, 0, 1, 0, 0);

    // Layer 2: Secondary counter-phased sediment veil for organic non-repeating flow
    const ox2 = ((t * preset.sedimentSpeed * 0.62 * (FLOW_X - 0.14)) % tileSize + tileSize) % tileSize;
    const oy2 = ((t * preset.sedimentSpeed * 0.62 * (FLOW_Y + 0.12)) % tileSize + tileSize) % tileSize;
    ctx.globalAlpha = preset.sedimentAlpha * 0.68;
    ctx.translate(ox2, oy2);
    ctx.fillRect(-ox2, -oy2, width + tileSize, height + tileSize);
    ctx.setTransform(1, 0, 0, 1, 0, 0);

    // Layer 3: Gentle surface micro-ripples & solar sheen (1-3% natural luminance swing)
    const rx1 = ((t * preset.rippleSpeed * FLOW_X) % tileSize + tileSize) % tileSize;
    const ry1 = ((t * preset.rippleSpeed * FLOW_Y) % tileSize + tileSize) % tileSize;
    const shimmer = 0.82 + 0.18 * Math.sin(t * 0.85);
    ctx.globalAlpha = preset.rippleAlpha * shimmer;
    ctx.fillStyle = ripPattern;
    ctx.translate(rx1, ry1);
    ctx.fillRect(-rx1, -ry1, width + tileSize, height + tileSize);
    ctx.setTransform(1, 0, 0, 1, 0, 0);

    // Layer 4: Cross-angled ultra-soft sun glint pulse
    const rx2 = ((t * preset.rippleSpeed * 0.55 * (FLOW_X + 0.25)) % tileSize + tileSize) % tileSize;
    const ry2 = ((t * preset.rippleSpeed * 0.55 * (FLOW_Y - 0.22)) % tileSize + tileSize) % tileSize;
    ctx.globalAlpha = preset.glintAlpha * (0.75 + 0.25 * Math.cos(t * 0.62 + 1.1));
    ctx.translate(rx2, ry2);
    ctx.fillRect(-rx2, -ry2, width + tileSize, height + tileSize);
    ctx.setTransform(1, 0, 0, 1, 0, 0);

    // Strict mask clipping: zero pixels outside observed water masks (protects islands, bluffs, city)
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = 'destination-in';
    ctx.drawImage(maskCanvas, 0, 0, width, height);
    ctx.restore();
    return true;
  }

  function tick(nowMs) {
    if (!running) return;
    rafId = requestAnimationFrame(tick);
    if (typeof document !== 'undefined' && document.hidden) return;
    if (nowMs - lastFrameMs < frameIntervalMs) return;
    lastFrameMs = nowMs;
    if (drawFrame(nowMs)) onFrame();
  }

  function startLoop() {
    if (running || !preset.enabled || !hasMask) return;
    if (typeof requestAnimationFrame !== 'function') return;
    running = true;
    lastFrameMs = 0;
    rafId = requestAnimationFrame(tick);
  }

  function stopLoop() {
    running = false;
    if (rafId && typeof cancelAnimationFrame === 'function') cancelAnimationFrame(rafId);
    rafId = 0;
  }

  async function setMaskUrls(urls) {
    const clean = (urls || []).filter(Boolean);
    const sig = clean.join('|');
    if (sig === maskSignature) {
      if (preset.enabled && hasMask) startLoop();
      return hasMask;
    }
    maskSignature = sig;
    const gen = ++maskGeneration;
    hasMask = false;
    stopLoop();
    clearCanvas();

    if (!clean.length || !maskCtx) {
      onFrame();
      return false;
    }

    try {
      const images = await Promise.all(clean.map(loadImage));
      if (gen !== maskGeneration) return false;
      maskCtx.clearRect(0, 0, width, height);
      // Slight inward soften keeps shoreline edges crisp without bleeding onto dry land.
      maskCtx.globalCompositeOperation = 'source-over';
      for (const img of images) {
        maskCtx.drawImage(img, 0, 0, width, height);
      }
      refineWaterMask(maskCtx, width, height);
      hasMask = true;
      if (preset.enabled) {
        if (drawFrame(typeof performance !== 'undefined' ? performance.now() : Date.now())) onFrame();
        startLoop();
      }
      return true;
    } catch {
      if (gen === maskGeneration) {
        hasMask = false;
        clearCanvas();
        onFrame();
      }
      return false;
    }
  }

  function setMode(mode) {
    preset = WATER_MOTION_PRESETS[normalizeWaterMotion(mode)];
    if (!preset.enabled) {
      stopLoop();
      clearCanvas();
      onFrame();
    } else if (hasMask) {
      if (drawFrame(typeof performance !== 'undefined' ? performance.now() : Date.now())) onFrame();
      startLoop();
    }
    return preset;
  }

  function handleVisibility() {
    if (typeof document !== 'undefined' && document.hidden) {
      stopLoop();
    } else if (preset.enabled && hasMask) {
      startLoop();
    }
  }

  if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
    document.addEventListener('visibilitychange', handleVisibility);
  }

  function destroy() {
    maskGeneration++;
    stopLoop();
    clearCanvas();
    if (typeof document !== 'undefined' && typeof document.removeEventListener === 'function') {
      document.removeEventListener('visibilitychange', handleVisibility);
    }
  }

  return {
    canvas,
    setMaskUrls,
    setMode,
    getPreset: () => preset,
    destroy,
  };
}
