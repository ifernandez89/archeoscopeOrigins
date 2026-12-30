(() => {
  const DEFAULT_CENTER = [-31.7185, -60.5335];
  const DEFAULT_ZOOM = 13;

  const LANDMARKS = [
    { name: 'Paraná', coords: [-31.7305, -60.5135], cls: 'landmark-city' },
    { name: 'Isla Curupí', coords: [-31.7155, -60.5295], cls: 'landmark-water' },
    { name: 'Costanera Baja / Puerto', coords: [-31.7192, -60.5175], cls: 'landmark-water' },
    { name: 'Parque Urquiza (Barranca)', coords: [-31.7245, -60.5330], cls: 'landmark-high' },
    { name: 'Bajada Grande', coords: [-31.7345, -60.5665], cls: 'landmark-water' },
    { name: 'Llanura aluvial Santa Fe', coords: [-31.6980, -60.5680], cls: 'landmark-water' },
    { name: 'Hospital San Roque', coords: [-31.7365, -60.5170], cls: 'landmark-high' },
  ];

  const STAGE_LABELS = {
    evacuacion: 'Evacuación',
    alerta: 'Alerta',
    normal: 'Normal',
    aguas_bajas: 'Aguas bajas',
  };

  const state = {
    data: null,
    sensor: null,       // 'sentinel1' | 'sentinel2'
    mode: 'mask',       // 'mask' | 'swipe' | 'sar'
    opacity: 0.82,
    swipeRatio: 0.56,
    showFlood: true,
    showPermanent: true,
    showReceded: false,
    showLandmarks: true,
    overlays: {},
    aoiRect: null,
    basemaps: {},
    activeBasemap: 'satellite',
  };

  // Initialize Leaflet map
  const map = L.map('map', {
    center: DEFAULT_CENTER,
    zoom: DEFAULT_ZOOM,
    zoomControl: false,
    minZoom: 11,
    maxZoom: 17,
  });
  L.control.zoom({ position: 'topright' }).addTo(map);

  // Custom panes so satellite RGB, SAR, and water masks stack cleanly
  map.createPane('satRgbBasePane');
  map.getPane('satRgbBasePane').style.zIndex = 240;

  map.createPane('satRgbCurrPane');
  map.getPane('satRgbCurrPane').style.zIndex = 245;

  map.createPane('waterPermPane');
  map.getPane('waterPermPane').style.zIndex = 260;

  map.createPane('waterFloodPane');
  map.getPane('waterFloodPane').style.zIndex = 270;

  // Basemaps
  state.basemaps.satellite = L.tileLayer(
    'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
    { attribution: 'Esri World Imagery', maxZoom: 18 }
  );
  state.basemaps.dark = L.tileLayer(
    'https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png',
    { attribution: '© OpenStreetMap · CARTO', maxZoom: 19 }
  );
  state.basemaps.streets = L.tileLayer(
    'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
    { attribution: '© OpenStreetMap', maxZoom: 19 }
  );
  state.basemaps.satellite.addTo(map);

  // Landmark reference chips (pure geographic orientation, no station pins)
  const landmarkGroup = L.layerGroup().addTo(map);
  LANDMARKS.forEach((lm) => {
    const icon = L.divIcon({
      className: '',
      html: `<div class="landmark-chip ${lm.cls}">${lm.name}</div>`,
      iconSize: [0, 0],
    });
    L.marker(lm.coords, { icon, interactive: false }).addTo(landmarkGroup);
  });

  // Formatting helpers
  const fmtNum = (n, dec = 2) =>
    n == null || Number.isNaN(n) ? '—' : Number(n).toFixed(dec).replace('.', ',');

  const fmtSigned = (n, dec = 2) => {
    if (n == null || Number.isNaN(n)) return '—';
    const sign = n > 0 ? '+' : '';
    return `${sign}${Number(n).toFixed(dec).replace('.', ',')} m`;
  };

  const fmtShortDate = (isoDate) => {
    if (!isoDate) return '—';
    const [y, m, d] = isoDate.slice(0, 10).split('-');
    return `${d}/${m}/${y}`;
  };

  const fmtDayMonth = (isoDate) => {
    if (!isoDate) return '—';
    const [, m, d] = isoDate.slice(0, 10).split('-');
    return `${d}/${m}`;
  };

  function daysBetween(isoA, isoB) {
    const a = new Date(`${isoA.slice(0, 10)}T00:00:00Z`);
    const b = new Date(`${isoB.slice(0, 10)}T00:00:00Z`);
    return Math.round((b - a) / 86400000);
  }

  // Render Hydrometry HUD
  function renderHydrometry(data) {
    const h = data.hydrometry;
    const latest = h.latest;
    const th = h.thresholds;

    document.getElementById('heightValue').textContent = fmtNum(latest.height_m);
    document.getElementById('cotaIgnValue').textContent = `${fmtNum(latest.cota_ign_m)} m IGN`;
    document.getElementById('ceroIgnHint').textContent = `Cero escala: ${fmtNum(h.cero_ign_m, 3)} m IGN`;
    // La fecha de generación del sitio no es la fecha de observación del hidrómetro.
    const observationDate = latest.timestart ? new Date(latest.timestart) : null;
    const observationValid = observationDate && !Number.isNaN(observationDate.getTime());
    const observationLabel = observationValid
      ? new Intl.DateTimeFormat('es-AR', {
          timeZone: 'America/Argentina/Buenos_Aires',
          day: '2-digit', month: '2-digit', year: 'numeric',
          hour: '2-digit', minute: '2-digit', hour12: false,
        }).format(observationDate)
      : fmtShortDate(latest.date);
    document.getElementById('hydroTimestamp').textContent = `Lectura INA/PNA: ${observationLabel} (ARG)`;

    const freshnessNote = document.getElementById('hydroFreshnessNote');
    const generatedAt = data.generated_at_utc ? new Date(data.generated_at_utc) : new Date();
    const ageHours = observationValid ? (generatedAt - observationDate) / 3600000 : NaN;
    const stale = !Number.isFinite(ageHours) || ageHours > 24;
    freshnessNote.classList.toggle('hidden', !stale);
    if (stale) {
      const freshnessText = freshnessNote.querySelector('.freshness-text');
      freshnessText.textContent = Number.isFinite(ageHours)
        ? `Dato de hace ${Math.floor(Math.max(0, ageHours))} h al generarse este reporte. No representa necesariamente la altura del río en este instante.`
        : 'No se pudo confirmar la antigüedad de esta observación.';
    }

    const stageBadge = document.getElementById('stageBadge');
    stageBadge.textContent = STAGE_LABELS[latest.stage] || latest.stage;
    stageBadge.className = `stage-badge stage-${latest.stage}`;

    // Mobile toggle pill summary
    document.getElementById('toggleSummary').textContent =
      `Paraná ${fmtNum(latest.height_m)} m · ${STAGE_LABELS[latest.stage] || ''}`;

    // Trend badge
    const trendEl = document.getElementById('trendPill');
    if (latest.trend === 'ascenso') {
      trendEl.textContent = '↑ En ascenso';
      trendEl.className = 'trend-pill trend-up';
    } else if (latest.trend === 'descenso') {
      trendEl.textContent = '↓ En descenso';
      trendEl.className = 'trend-pill trend-down';
    } else {
      trendEl.textContent = '→ Estacionario';
      trendEl.className = 'trend-pill trend-flat';
    }

    document.getElementById('deltaSub').textContent =
      `24h: ${fmtSigned(latest.delta_24h_m)} · 72h: ${fmtSigned(latest.delta_72h_m)}`;

    // Progress bar (0m .. 6.5m)
    const pct = Math.max(0, Math.min(100, (latest.height_m / 6.5) * 100));
    document.getElementById('thresholdFill').style.width = `${pct.toFixed(1)}%`;

    const genDate = data.generated_at_utc ? data.generated_at_utc.replace('T', ' ').replace('Z', ' UTC') : '—';
    document.getElementById('generatedAtText').textContent = `Actualizado: ${genDate}`;

    renderSparkline(h.history_90d || [], th, data.satellites);
  }

  function renderSparkline(history, thresholds, satellites) {
    const svg = document.getElementById('historyChart');
    svg.innerHTML = '';
    if (!history.length) return;

    const W = 320;
    const H = 76;
    const padL = 28;
    const padR = 8;
    const padT = 8;
    const padB = 16;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;

    const vals = history.map((d) => d.valor);
    const minV = Math.max(0, Math.floor(Math.min(...vals, thresholds.aguas_bajas_m) - 0.4));
    const maxV = Math.ceil(Math.max(...vals, thresholds.evacuacion_m + 0.5));

    const xOf = (idx) => padL + (idx / Math.max(1, history.length - 1)) * plotW;
    const yOf = (v) => padT + (1 - (v - minV) / Math.max(0.5, maxV - minV)) * plotH;

    const ns = 'http://www.w3.org/2000/svg';
    const addEl = (tag, attrs, text) => {
      const el = document.createElementNS(ns, tag);
      for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
      if (text != null) el.textContent = text;
      svg.appendChild(el);
      return el;
    };

    // Grid & Y labels
    [minV, (minV + maxV) / 2, maxV].forEach((v) => {
      const y = yOf(v);
      addEl('line', { x1: padL, x2: W - padR, y1: y, y2: y, stroke: 'rgba(148,163,184,0.16)', 'stroke-width': 1 });
      addEl('text', { x: padL - 4, y: y + 3, fill: '#94a3b8', 'font-size': 9.5, 'text-anchor': 'end', 'font-family': 'monospace' }, `${v.toFixed(0)}m`);
    });

    // Alert & Evacuation dashed lines
    if (thresholds.alerta_m >= minV && thresholds.alerta_m <= maxV) {
      const yA = yOf(thresholds.alerta_m);
      addEl('line', { x1: padL, x2: W - padR, y1: yA, y2: yA, stroke: '#f59e0b', 'stroke-width': 1, 'stroke-dasharray': '3,3', opacity: 0.75 });
    }
    if (thresholds.evacuacion_m >= minV && thresholds.evacuacion_m <= maxV) {
      const yE = yOf(thresholds.evacuacion_m);
      addEl('line', { x1: padL, x2: W - padR, y1: yE, y2: yE, stroke: '#ef4444', 'stroke-width': 1, 'stroke-dasharray': '3,2', opacity: 0.85 });
    }

    // Area fill under curve
    const pts = history.map((d, i) => `${xOf(i).toFixed(1)},${yOf(d.valor).toFixed(1)}`);
    const areaD = `M ${padL},${padT + plotH} L ${pts.join(' L ')} L ${xOf(history.length - 1).toFixed(1)},${padT + plotH} Z`;
    addEl('path', { d: areaD, fill: 'rgba(0, 229, 255, 0.12)' });
    addEl('path', { d: `M ${pts.join(' L ')}`, fill: 'none', stroke: '#38bdf8', 'stroke-width': 2, 'stroke-linejoin': 'round' });

    // Satellite capture vertical markers
    const satDates = [];
    if (satellites?.sentinel1?.current?.date) satDates.push({ date: satellites.sentinel1.current.date, tag: 'S1' });
    if (satellites?.sentinel2?.current?.date) satDates.push({ date: satellites.sentinel2.current.date, tag: 'S2' });

    satDates.forEach((sd) => {
      const idx = history.findIndex((d) => d.date === sd.date);
      if (idx >= 0) {
        const x = xOf(idx);
        const y = yOf(history[idx].valor);
        addEl('line', { x1: x, x2: x, y1: padT, y2: padT + plotH, stroke: '#00e5ff', 'stroke-width': 1, 'stroke-dasharray': '2,2', opacity: 0.8 });
        addEl('circle', { cx: x, cy: y, r: 3.2, fill: '#00e5ff', stroke: '#0b111b', 'stroke-width': 1.2 });
      }
    });

    // Latest point highlight
    const lastIdx = history.length - 1;
    addEl('circle', { cx: xOf(lastIdx), cy: yOf(history[lastIdx].valor), r: 3.6, fill: '#f8fafc', stroke: '#ef4444', 'stroke-width': 1.5 });

    // Start & end dates
    addEl('text', { x: padL, y: H - 3, fill: '#94a3b8', 'font-size': 9.5, 'font-family': 'monospace' }, fmtDayMonth(history[0].date));
    addEl('text', { x: W - padR, y: H - 3, fill: '#e2e8f0', 'font-size': 9.5, 'text-anchor': 'end', 'font-family': 'monospace' }, fmtDayMonth(history[lastIdx].date));
  }

  // Clear all active satellite overlays
  function clearOverlays() {
    Object.values(state.overlays).forEach((layer) => {
      if (layer && map.hasLayer(layer)) map.removeLayer(layer);
    });
    state.overlays = {};
    document.getElementById('swipeControl').classList.add('hidden');
  }

  function applySwipeClip() {
    if (state.mode !== 'swipe' || !state.overlays.currRgb) return;
    const currImg = state.overlays.currRgb.getElement();
    if (!currImg) return;

    const mapSize = map.getSize();
    const cutX = Math.round(mapSize.x * state.swipeRatio);

    // Convert viewport pixel X into image-local coordinates
    const mapRect = map.getContainer().getBoundingClientRect();
    const imgRect = currImg.getBoundingClientRect();
    const localCut = Math.max(0, Math.min(imgRect.width, mapRect.left + cutX - imgRect.left));
    const leftPct = imgRect.width > 0 ? (localCut / imgRect.width) * 100 : 50;

    currImg.style.clipPath = `inset(0 0 0 ${leftPct.toFixed(2)}%)`;

    // Also clip flood overlay if checked during swipe mode
    if (state.overlays.flood) {
      const fImg = state.overlays.flood.getElement();
      if (fImg) fImg.style.clipPath = `inset(0 0 0 ${leftPct.toFixed(2)}%)`;
    }
    if (state.overlays.permanent) {
      const pImg = state.overlays.permanent.getElement();
      if (pImg) pImg.style.clipPath = `inset(0 0 0 ${leftPct.toFixed(2)}%)`;
    }

    document.getElementById('swipeDivider').style.left = `${cutX}px`;
  }

  function renderSatelliteLayers() {
    clearOverlays();
    const data = state.data;
    if (!data) return;

    const bounds = data.aoi.leaflet_bounds;
    const sat = state.sensor ? data.satellites?.[state.sensor] : null;

    // Draw subtle AOI frame
    if (state.aoiRect && map.hasLayer(state.aoiRect)) map.removeLayer(state.aoiRect);
    state.aoiRect = L.rectangle(bounds, {
      color: 'rgba(0, 229, 255, 0.45)',
      weight: 1.2,
      dashArray: '5,5',
      fill: false,
      interactive: false,
    }).addTo(map);

    const noSatNotice = document.getElementById('noSatNotice');
    const satControlsWrap = document.getElementById('satControlsWrap');
    if (!sat) {
      noSatNotice.classList.remove('hidden');
      satControlsWrap.classList.add('hidden');
      document.getElementById('satLagBadge').textContent = 'Pendiente de Action';
      return;
    }

    noSatNotice.classList.add('hidden');
    satControlsWrap.classList.remove('hidden');

    // Update sensor buttons active state
    document.getElementById('btnSensorS1').classList.toggle('active', state.sensor === 'sentinel1');
    document.getElementById('btnSensorS2').classList.toggle('active', state.sensor === 'sentinel2');

    // Mode availability per sensor
    const canSwipe = state.sensor === 'sentinel2' && sat.files?.current_rgb_png && sat.files?.baseline_rgb_png;
    const canSar = state.sensor === 'sentinel1' && sat.files?.sar_vv_png;
    document.getElementById('btnModeSwipe').disabled = !canSwipe;
    document.getElementById('btnModeSar').disabled = !canSar;

    if (state.mode === 'swipe' && !canSwipe) state.mode = 'mask';
    if (state.mode === 'sar' && !canSar) state.mode = 'mask';

    document.querySelectorAll('.mode-chip').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.mode === state.mode);
    });

    // Update satellite lag badge & honesty box
    const latestDate = data.hydrometry.latest.date;
    const lagDays = daysBetween(sat.current.date, latestDate);
    const lagLabel = lagDays <= 0 ? 'Mismo día' : lagDays === 1 ? 'Hace 1 día' : `Hace ${lagDays} días`;
    document.getElementById('satLagBadge').textContent = `${fmtDayMonth(sat.current.date)} · ${lagLabel}`;

    const deltaH = sat.current.delta_vs_latest_m;
    const deltaMsg =
      deltaH == null
        ? ''
        : Math.abs(deltaH) < 0.05
          ? 'Misma altura que la última lectura.'
          : deltaH > 0
            ? `<span class="pass-delta-warn">Hoy el río está ${fmtSigned(deltaH)} más alto que en esta pasada.</span>`
            : `<span class="pass-delta-warn">Hoy el río bajó ${fmtNum(Math.abs(deltaH))} m desde esta pasada.</span>`;

    const cloudNote =
      state.sensor === 'sentinel2'
        ? ` · Nubes en recorte: ${fmtNum(sat.current.aoi_cloud_pct, 1)}%`
        : ` · Radar todo tiempo (órbita ${sat.orbit?.relative_orbit ?? '—'})`;

    document.getElementById('satPassDetail').innerHTML =
      `<strong>Pasada:</strong> ${fmtShortDate(sat.current.date)} (río en <strong>${fmtNum(sat.current.river_height_at_capture_m)} m</strong>${cloudNote})<br>` +
      `<strong>Referencia normal:</strong> ${fmtShortDate(sat.baseline.date)} (río en ${fmtNum(sat.baseline.river_height_at_capture_m)} m)<br>` +
      deltaMsg;

    // Area metrics
    const m = sat.metrics || {};
    document.getElementById('areaBase').textContent = `${fmtNum(m.baseline_water_km2, 1)} km²`;
    document.getElementById('areaCurr').textContent = `${fmtNum(m.current_water_km2, 1)} km²`;
    const pctStr = m.pct_change != null ? ` (${m.pct_change >= 0 ? '+' : ''}${fmtNum(m.pct_change, 0)}%)` : '';
    document.getElementById('areaNew').textContent = `+${fmtNum(m.new_flood_km2, 1)} km²${pctStr}`;

    // Add overlays based on mode
    const cacheBust = `?v=${encodeURIComponent(data.generated_at_utc || '')}`;

    if (state.mode === 'swipe' && canSwipe) {
      state.overlays.baseRgb = L.imageOverlay(sat.files.baseline_rgb_png + cacheBust, bounds, {
        opacity: 1,
        pane: 'satRgbBasePane',
      }).addTo(map);
      state.overlays.currRgb = L.imageOverlay(sat.files.current_rgb_png + cacheBust, bounds, {
        opacity: 1,
        pane: 'satRgbCurrPane',
      }).addTo(map);
      state.overlays.currRgb.once('load', applySwipeClip);

      if (state.showFlood && sat.files.flood_png) {
        state.overlays.flood = L.imageOverlay(sat.files.flood_png + cacheBust, bounds, {
          opacity: state.opacity * 0.65,
          pane: 'waterFloodPane',
        }).addTo(map);
        state.overlays.flood.once('load', applySwipeClip);
      }

      document.getElementById('swipeLeftLabel').textContent =
        `Normal · ${fmtDayMonth(sat.baseline.date)} (${fmtNum(sat.baseline.river_height_at_capture_m)} m)`;
      document.getElementById('swipeRightLabel').textContent =
        `Pasada · ${fmtDayMonth(sat.current.date)} (${fmtNum(sat.current.river_height_at_capture_m)} m)`;
      document.getElementById('swipeControl').classList.remove('hidden');

      requestAnimationFrame(applySwipeClip);
    } else if (state.mode === 'sar' && canSar) {
      state.overlays.sar = L.imageOverlay(sat.files.sar_vv_png + cacheBust, bounds, {
        opacity: 0.94,
        pane: 'satRgbCurrPane',
      }).addTo(map);
      addWaterMasks(sat, bounds, cacheBust, state.opacity * 0.72);
    } else {
      // Mask mode
      addWaterMasks(sat, bounds, cacheBust, state.opacity);
    }
  }

  function addWaterMasks(sat, bounds, cacheBust, op) {
    if (state.showPermanent && sat.files.permanent_png) {
      state.overlays.permanent = L.imageOverlay(sat.files.permanent_png + cacheBust, bounds, {
        opacity: op,
        pane: 'waterPermPane',
      }).addTo(map);
    }
    if (state.showFlood && sat.files.flood_png) {
      state.overlays.flood = L.imageOverlay(sat.files.flood_png + cacheBust, bounds, {
        opacity: op,
        pane: 'waterFloodPane',
      }).addTo(map);
    }
    if (state.showReceded && sat.files.receded_png) {
      state.overlays.receded = L.imageOverlay(sat.files.receded_png + cacheBust, bounds, {
        opacity: op,
        pane: 'waterFloodPane',
      }).addTo(map);
    }
  }

  function updateSensorButtons(satellites) {
    const s1 = satellites?.sentinel1;
    const s2 = satellites?.sentinel2;
    const b1 = document.getElementById('btnSensorS1');
    const b2 = document.getElementById('btnSensorS2');

    b1.disabled = !s1;
    b2.disabled = !s2;

    document.getElementById('metaBtnS1').textContent = s1
      ? `${fmtDayMonth(s1.current.date)} · ${fmtNum(s1.current.river_height_at_capture_m)} m`
      : 'No disponible';

    document.getElementById('metaBtnS2').textContent = s2
      ? `${fmtDayMonth(s2.current.date)} · ${fmtNum(s2.current.river_height_at_capture_m)} m`
      : 'Nublado / s/d';
  }

  // Event wiring
  document.getElementById('btnSensorS1').addEventListener('click', () => {
    if (!state.data?.satellites?.sentinel1) return;
    state.sensor = 'sentinel1';
    renderSatelliteLayers();
  });

  document.getElementById('btnSensorS2').addEventListener('click', () => {
    if (!state.data?.satellites?.sentinel2) return;
    state.sensor = 'sentinel2';
    renderSatelliteLayers();
  });

  document.querySelectorAll('.mode-chip').forEach((btn) => {
    btn.addEventListener('click', () => {
      if (btn.disabled) return;
      state.mode = btn.dataset.mode;
      if (data.hydrometry?.latest?.stage === 'aguas_bajas') {
        state.showReceded = true;
        document.getElementById('chkReceded').checked = true;
      }

      renderSatelliteLayers();
    });
  });

  document.getElementById('chkFlood').addEventListener('change', (e) => {
    state.showFlood = e.target.checked;
    renderSatelliteLayers();
  });
  document.getElementById('chkPermanent').addEventListener('change', (e) => {
    state.showPermanent = e.target.checked;
    renderSatelliteLayers();
  });
  document.getElementById('chkReceded').addEventListener('change', (e) => {
    state.showReceded = e.target.checked;
    renderSatelliteLayers();
  });
  document.getElementById('chkLandmarks').addEventListener('change', (e) => {
    state.showLandmarks = e.target.checked;
    if (state.showLandmarks) landmarkGroup.addTo(map);
    else map.removeLayer(landmarkGroup);
  });

  document.getElementById('opacitySlider').addEventListener('input', (e) => {
    const val = Number(e.target.value);
    state.opacity = val / 100;
    document.getElementById('opacityValue').textContent = `${val}%`;
    const eff = state.mode === 'swipe' ? state.opacity * 0.65 : state.mode === 'sar' ? state.opacity * 0.72 : state.opacity;
    ['permanent', 'flood', 'receded'].forEach((k) => {
      if (state.overlays[k]) state.overlays[k].setOpacity(eff);
    });
  });

  document.querySelectorAll('[data-basemap]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const target = btn.dataset.basemap;
      if (target === state.activeBasemap) return;
      map.removeLayer(state.basemaps[state.activeBasemap]);
      state.basemaps[target].addTo(map);
      state.activeBasemap = target;
      document.querySelectorAll('[data-basemap]').forEach((b) =>
        b.classList.toggle('active', b.dataset.basemap === target)
      );
    });
  });

  document.getElementById('btnResetView').addEventListener('click', () => {
    map.setView(DEFAULT_CENTER, DEFAULT_ZOOM, { animate: true });
  });

  // Mobile HUD drawer toggle
  const toggleBtn = document.getElementById('panelToggleBtn');
  const hudPanel = document.getElementById('hudPanel');
  toggleBtn.addEventListener('click', () => {
    const collapsed = hudPanel.classList.toggle('collapsed');
    toggleBtn.setAttribute('aria-expanded', String(!collapsed));
    toggleBtn.querySelector('.toggle-chevron').textContent = collapsed ? '▸' : '▾';
  });

  // Interactive swipe divider drag
  const swipeDivider = document.getElementById('swipeDivider');
  let draggingSwipe = false;

  const updateSwipeFromClientX = (clientX) => {
    const rect = map.getContainer().getBoundingClientRect();
    const ratio = (clientX - rect.left) / rect.width;
    state.swipeRatio = Math.max(0.08, Math.min(0.92, ratio));
    applySwipeClip();
  };

  swipeDivider.addEventListener('pointerdown', (e) => {
    draggingSwipe = true;
    swipeDivider.setPointerCapture(e.pointerId);
    e.preventDefault();
  });
  window.addEventListener('pointermove', (e) => {
    if (!draggingSwipe) return;
    updateSwipeFromClientX(e.clientX);
  });
  window.addEventListener('pointerup', () => {
    draggingSwipe = false;
  });

  map.on('move zoom moveend zoomend resize', applySwipeClip);

  // Boot: load parana_status.json
  async function boot() {
    try {
      const resp = await fetch(`data/parana_status.json?t=${Date.now()}`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      state.data = data;

      renderHydrometry(data);
      updateSensorButtons(data.satellites);

      state.sensor =
        data.recommended_sensor ||
        (data.satellites?.sentinel1 ? 'sentinel1' : data.satellites?.sentinel2 ? 'sentinel2' : null);

      if (data.hydrometry?.latest?.stage === 'aguas_bajas') {
        state.showReceded = true;
        document.getElementById('chkReceded').checked = true;
      }

      renderSatelliteLayers();
    } catch (err) {
      console.error('Error cargando datos del río Paraná:', err);
      document.getElementById('stageBadge').textContent = 'Error de carga';
      document.getElementById('hydroTimestamp').textContent = 'No se pudo cargar data/parana_status.json';
    }
  }

  boot();
})();
