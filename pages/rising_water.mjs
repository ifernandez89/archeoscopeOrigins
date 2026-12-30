// Real-time literal water-level renderer from the Phase 2 empirical onset surface PNG.
// Decodes `onset_surface.png` once (R=onset height, G=Sentinel-2 NDTI turbidity,
// B=under-canopy/saturated floodplain flag, A=connected floodable domain) and renders
// rising/falling Paraná water instantaneously at any gauge height `targetHeightM`.

export function encodeHeightByte(heightM, minM, maxM) {
  const span = Math.max(Number(maxM) - Number(minM), 0.1);
  const norm = Math.max(0, Math.min(1, (Number(heightM) - Number(minM)) / span));
  return Math.max(1, Math.min(255, Math.round(1 + norm * 254)));
}

export function decodeHeightByte(byteVal, minM, maxM) {
  if (!byteVal || byteVal <= 0) return Number.NaN;
  const span = Math.max(Number(maxM) - Number(minM), 0.1);
  return Number(minM) + ((byteVal - 1) / 254) * span;
}

/**
 * Pure pixel renderer (works identically in Browser ImageData and Node tests).
 *
 * Options:
 * - style: 'natural' (realistic Paraná sediment-ochre -> lagoon-teal + under-canopy saturated water)
 *        | 'turbidity' (enhanced NDTI sediment plume view: clear blue -> amber/ochre active overflow)
 * - minHeightM / maxHeightM: calibration range encoded in channel R (1..255)
 * - onlyAboveHeightM: optional lower cutoff (if set, renders only water newly added above this height)
 */
export function renderWaterFrame(
  sourceRGBA,
  outRGBA,
  width,
  height,
  targetHeightM,
  minHeightM,
  maxHeightM,
  opts = {},
) {
  const style = opts.style || 'natural';
  const onlyAbove = Number.isFinite(opts.onlyAboveHeightM) ? opts.onlyAboveHeightM : null;
  const span = Math.max(maxHeightM - minHeightM, 0.1);
  const clampedH = Math.max(minHeightM, Math.min(maxHeightM, Number(targetHeightM)));
  const threshByte = encodeHeightByte(clampedH, minHeightM, maxHeightM);
  const lowByte = onlyAbove !== null ? encodeHeightByte(onlyAbove, minHeightM, maxHeightM) : 0;
  // ~0.10 m leading wet-shoreline transition in encoded byte units
  const edgeSpan = Math.max(2, Math.round((0.10 / span) * 254));

  let wetPixels = 0;
  let openPixels = 0;
  let canopyPixels = 0;
  const total = width * height;

  for (let p = 0; p < total; p++) {
    const o = p * 4;
    const a = sourceRGBA[o + 3];
    const r = sourceRGBA[o];

    if (a < 128 || r === 0 || r > threshByte || (lowByte > 0 && r <= lowByte)) {
      outRGBA[o] = 0;
      outRGBA[o + 1] = 0;
      outRGBA[o + 2] = 0;
      outRGBA[o + 3] = 0;
      continue;
    }

    wetPixels++;
    const turb = sourceRGBA[o + 1] / 255; // 0 = clear lagoon, 1 = sediment-laden Paraná overflow
    const isCanopy = sourceRGBA[o + 2] >= 100;
    const depthBytes = threshByte - r;
    const isLeadingEdge = depthBytes <= edgeSpan;
    const depthFactor = Math.min(1, depthBytes / Math.max(edgeSpan * 2.5, 1));

    let cr, cg, cb, ca;

    if (style === 'turbidity') {
      // Enhanced NDTI turbidity view: clear blue -> turquoise -> warm amber/ochre sediment plume
      if (isCanopy) {
        cr = Math.round(30 + turb * 75);
        cg = Math.round(92 + turb * 38);
        cb = Math.round(108 - turb * 46);
        ca = 178;
      } else if (turb < 0.45) {
        const k = turb / 0.45;
        cr = Math.round(18 + k * 28);
        cg = Math.round(95 + k * 55);
        cb = Math.round(168 - k * 24);
        ca = 212;
      } else {
        const k = (turb - 0.45) / 0.55;
        cr = Math.round(46 + k * 172);
        cg = Math.round(150 - k * 18);
        cb = Math.round(144 - k * 96);
        ca = 222;
      }
      if (isLeadingEdge) {
        cr = Math.min(255, cr + 24);
        cg = Math.min(255, cg + 22);
        cb = Math.min(255, cb + 16);
      }
    } else {
      // Literal realistic Paraná water: blends seamlessly with the real river tone
      if (isCanopy) {
        canopyPixels++;
        // Under-canopy / saturated floodplain water (NDMI + connected to river)
        cr = Math.round(32 + turb * 54);
        cg = Math.round(80 + turb * 20);
        cb = Math.round(88 - turb * 24);
        ca = Math.round(155 + depthFactor * 36);
      } else {
        openPixels++;
        // Deep lagoon teal (low NDTI) -> authentic Paraná ochre-brown sediment (high NDTI)
        cr = Math.round(28 + turb * 124);
        cg = Math.round(96 + turb * 22);
        cb = Math.round(120 - turb * 42);
        // Slightly darker in deeper water, glistening lighter along the advancing shoreline rim
        const shade = 0.90 + (1 - depthFactor) * 0.14;
        cr = Math.min(255, Math.round(cr * shade));
        cg = Math.min(255, Math.round(cg * shade));
        cb = Math.min(255, Math.round(cb * shade));
        ca = Math.round(196 + depthFactor * 28);
        if (isLeadingEdge) {
          cr = Math.min(255, cr + 24);
          cg = Math.min(255, cg + 22);
          cb = Math.min(255, cb + 16);
          ca = Math.min(242, ca + 18);
        }
      }
    }

    if (style === 'turbidity') {
      if (isCanopy) canopyPixels++;
      else openPixels++;
    }

    outRGBA[o] = cr;
    outRGBA[o + 1] = cg;
    outRGBA[o + 2] = cb;
    outRGBA[o + 3] = ca;
  }

  return { wetPixels, openPixels, canopyPixels };
}

/**
 * Browser controller: loads `onset_surface.png` once, renders arbitrary heights onto a
 * georeferenced HTMLCanvasElement (for both Leaflet 2D and MapLibre 3D CanvasSource).
 */
export function createRisingWaterController({ onReady = () => {}, onRender = () => {} } = {}) {
  if (typeof document === 'undefined' || typeof document.createElement !== 'function') {
    return null;
  }

  const canvas = document.createElement('canvas');
  canvas.width = 1;
  canvas.height = 1;
  const ctx = canvas.getContext('2d');

  let sourceRGBA = null;
  let outImageData = null;
  let width = 0;
  let height = 0;
  let meta = null;
  let loadedUrl = '';
  let lastKey = '';
  let lastStats = null;
  let loading = false;

  function loadSurface(surfaceMeta, version = '') {
    if (!surfaceMeta?.url) return Promise.resolve(false);
    const url = surfaceMeta.url + '?v=' + encodeURIComponent(version || '');
    if (url === loadedUrl && sourceRGBA) return Promise.resolve(true);
    if (loading) return Promise.resolve(false);

    loading = true;
    meta = surfaceMeta;
    return new Promise((resolve) => {
      const img = new Image();
      img.crossOrigin = 'anonymous';
      img.onload = () => {
        loading = false;
        width = img.naturalWidth || img.width;
        height = img.naturalHeight || img.height;
        canvas.width = width;
        canvas.height = height;

        const srcCanvas = document.createElement('canvas');
        srcCanvas.width = width;
        srcCanvas.height = height;
        const srcCtx = srcCanvas.getContext('2d');
        srcCtx.drawImage(img, 0, 0);
        sourceRGBA = srcCtx.getImageData(0, 0, width, height).data;
        outImageData = ctx.createImageData(width, height);
        loadedUrl = url;
        lastKey = '';
        onReady();
        resolve(true);
      };
      img.onerror = () => {
        loading = false;
        resolve(false);
      };
      img.src = url;
    });
  }

  function renderAtHeight(targetHeightM, opts = {}) {
    if (!sourceRGBA || !meta || !outImageData) return null;
    const style = opts.style || 'natural';
    const onlyAbove = Number.isFinite(opts.onlyAboveHeightM) ? opts.onlyAboveHeightM.toFixed(2) : 'all';
    const key = `${Number(targetHeightM).toFixed(2)}|${style}|${onlyAbove}`;
    if (key === lastKey) return lastStats;

    lastStats = renderWaterFrame(
      sourceRGBA,
      outImageData.data,
      width,
      height,
      targetHeightM,
      meta.min_m,
      meta.max_m,
      opts,
    );
    ctx.putImageData(outImageData, 0, 0);
    lastKey = key;
    onRender(lastStats);
    return lastStats;
  }

  return {
    canvas,
    loadSurface,
    renderAtHeight,
    isReady: () => Boolean(sourceRGBA),
    getMeta: () => meta,
  };
}
