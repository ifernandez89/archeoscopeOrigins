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
    sceneIndex: 0,
    showUnknown: false,
    sensor: null,       // 'sentinel1' | 'sentinel2'
    mode: 'mask',       // effective mode for the selected scene
    preferredModes: { sentinel2: 'swipe', sentinel1: 'mask' },
    opacity: 0.82,
    swipeRatio: 0.56,
    showFlood: true,
    showPermanent: true,
    showReceded: false,
    showEstimated: true,
    showLandmarks: true,
    risingHeightM: null,
    risingDate: null,
    risingStyle: 'natural', // 'natural' | 'turbidity'
    risingPlaying: false,
    risingPlayTimer: null,
    risingPlayIdx: 0,
    followLatest: true,
    preferSwipeOverRising: false,
    overlays: {},
    aoiRect: null,
    basemaps: {},
    activeBasemap: 'satellite',
  };

  // Real-time literal rising-water canvas controller (loaded lazily in browser)
  let risingCtrl = null;
  let risingLeafletLayer = null;
  let sparklineCursor = null;

  function risingMeta() {
    return state.data?.hydro_dynamic?.rising_surface || null;
  }

  function isLiveRisingActive() {
    return Boolean(
      state.showEstimated
      && !state.preferSwipeOverRising
      && state.sceneIndex === 0
      && risingCtrl?.isReady()
      && risingMeta()
      && Number.isFinite(state.risingHeightM),
    );
  }

  function ensureRisingLeafletLayer() {
    if (risingLeafletLayer || typeof L.Layer !== 'function' || !risingCtrl) return risingLeafletLayer;
    const CanvasOverlay = L.Layer.extend({
      onAdd(targetMap) {
        this._map = targetMap;
        this._pane = targetMap.getPane('waterEstimatedPane');
        this._el = risingCtrl.canvas;
        this._el.className = 'leaflet-image-layer leaflet-zoom-animated rising-water-canvas';
        this._el.style.pointerEvents = 'none';
        this._el.style.position = 'absolute';
        this._pane.appendChild(this._el);
        targetMap.on('zoom viewreset zoomend moveend resize', this._reset, this);
        this._reset();
      },
      onRemove(targetMap) {
        targetMap.off('zoom viewreset zoomend moveend resize', this._reset, this);
        if (this._el && this._el.parentNode) this._el.parentNode.removeChild(this._el);
      },
      setBounds(bounds) {
        this._bounds = L.latLngBounds(bounds);
        this._reset();
        return this;
      },
      setOpacity(val) {
        if (this._el) this._el.style.opacity = String(val);
        return this;
      },
      _reset() {
        if (!this._map || !this._bounds || !this._el) return;
        const nw = this._map.latLngToLayerPoint(this._bounds.getNorthWest());
        const se = this._map.latLngToLayerPoint(this._bounds.getSouthEast());
        L.DomUtil.setPosition(this._el, nw);
        this._el.style.width = `${Math.max(1, se.x - nw.x)}px`;
        this._el.style.height = `${Math.max(1, se.y - nw.y)}px`;
      },
    });
    risingLeafletLayer = new CanvasOverlay();
    return risingLeafletLayer;
  }

  function stopRisingPlayback() {
    state.risingPlaying = false;
    if (state.risingPlayTimer) {
      clearInterval(state.risingPlayTimer);
      state.risingPlayTimer = null;
    }
    const btn = document.getElementById('btnRisingPlay');
    const icon = document.getElementById('risingPlayIcon');
    const txt = document.getElementById('risingPlayText');
    if (btn) btn.classList.remove('is-playing');
    if (icon) icon.textContent = '▶';
    if (txt) txt.textContent = 'Creciente';
  }

  function updateRisingBarUI() {
    const bar = document.getElementById('risingBar');
    const meta = risingMeta();
    if (!bar) return;
    if (!meta || !risingCtrl?.isReady() || state.sceneIndex !== 0 || !state.data?.hydrometry?.latest) {
      bar.classList.add('hidden');
      return;
    }
    bar.classList.remove('hidden');
    const latest = state.data.hydrometry.latest;
    const th = state.data.hydrometry.thresholds || {};
    const h = Number.isFinite(state.risingHeightM) ? state.risingHeightM : latest.height_m;
    const slider = document.getElementById('risingSlider');
    if (slider) {
      slider.min = String(meta.min_m);
      slider.max = String(meta.max_m);
      slider.value = String(Math.max(meta.min_m, Math.min(meta.max_m, h)));
    }
    const minTick = document.getElementById('risingMinTick');
    const maxTick = document.getElementById('risingMaxTick');
    if (minTick) minTick.textContent = `${fmtNum(meta.min_m, 2)} m`;
    if (maxTick) maxTick.textContent = `${fmtNum(meta.max_m, 2)} m`;

    const hLbl = document.getElementById('risingHeightLabel');
    if (hLbl) hLbl.textContent = `${fmtNum(h, 2)} m`;

    const isToday = state.followLatest && !state.risingPlaying;
    const dLbl = document.getElementById('risingDateLabel');
    if (dLbl) {
      if (!isLiveRisingActive()) dLbl.textContent = 'Proyección desactivada';
      else if (h < meta.min_m || h > meta.max_m) dLbl.textContent = 'Mapa limitado al rango del atlas';
      else if (isToday) dLbl.textContent = `${fmtDayMonth(latest.date)} · Última INA`;
      else if (state.risingDate) dLbl.textContent = `${fmtDayMonth(state.risingDate)} · Medición INA`;
      else if (h > latest.height_m) dLbl.textContent = `Proyección +${fmtNum(h - latest.height_m, 2)} m`;
      else dLbl.textContent = `Cota proyectada`;
    }

    const stagePill = document.getElementById('risingStagePill');
    if (stagePill) {
      const st = h >= (th.evacuacion_m ?? 5.0) ? 'evacuacion'
        : h >= (th.alerta_m ?? 4.7) ? 'alerta'
        : h <= (th.aguas_bajas_m ?? 1.61) ? 'aguas_bajas' : 'normal';
      stagePill.textContent = STAGE_LABELS[st] || st;
      stagePill.className = `rising-stage-pill stage-${st}`;
    }

    const btnToday = document.getElementById('btnRisingToday');
    if (btnToday) btnToday.classList.toggle('active', isToday);
    const btnTurb = document.getElementById('btnRisingTurbidity');
    if (btnTurb) {
      const isTurb = state.risingStyle === 'turbidity';
      btnTurb.classList.toggle('active', isTurb);
      btnTurb.setAttribute('aria-pressed', String(isTurb));
    }
  }

  function updateSparklineCursor(dateStr, heightM) {
    if (!sparklineCursor || !state.data?.hydrometry?.history_90d?.length) return;
    const hist = state.data.hydrometry.history_90d;
    const idx = dateStr ? hist.findIndex((d) => d.date === dateStr) : -1;
    if (idx < 0) {
      sparklineCursor.line.style.display = 'none';
      sparklineCursor.dot.style.display = 'none';
      return;
    }
    const x = sparklineCursor.xOf(idx);
    const y = sparklineCursor.yOf(Number.isFinite(heightM) ? heightM : hist[idx].valor);
    sparklineCursor.line.setAttribute('x1', x.toFixed(1));
    sparklineCursor.line.setAttribute('x2', x.toFixed(1));
    sparklineCursor.line.style.display = '';
    sparklineCursor.dot.setAttribute('cx', x.toFixed(1));
    sparklineCursor.dot.setAttribute('cy', y.toFixed(1));
    sparklineCursor.dot.style.display = '';
  }

  function refreshRisingCanvasOnly() {
    if (!isLiveRisingActive()) return;
    risingCtrl.renderAtHeight(state.risingHeightM, { style: state.risingStyle });
    if (risingLeafletLayer && map.hasLayer(risingLeafletLayer)) {
      risingLeafletLayer.setOpacity(Math.min(1, state.opacity * 0.94));
    }
    updateRisingBarUI();
    updateSparklineCursor(state.risingDate, state.risingHeightM);
    updateRelief();
  }

  async function initRisingSurface(data) {
    const meta = data?.hydro_dynamic?.rising_surface;
    if (!meta?.url) {
      updateRisingBarUI();
      return;
    }
    if (state.followLatest || !Number.isFinite(state.risingHeightM)) {
      state.risingHeightM = data.hydrometry?.latest?.height_m ?? meta.latest_height_m;
      state.risingDate = data.hydrometry?.latest?.date ?? null;
    }
    updateRisingBarUI();
    try {
      if (!risingCtrl) {
        const mod = await import('./rising_water.mjs');
        if (data !== state.data) return;
        risingCtrl = mod.createRisingWaterController({
          onReady: () => {
            if (data !== state.data) return;
            if (!Number.isFinite(state.risingHeightM)) {
              state.risingHeightM = state.data?.hydrometry?.latest?.height_m ?? meta.latest_height_m;
            }
            risingCtrl.renderAtHeight(state.risingHeightM, { style: state.risingStyle });
            renderSatelliteLayers();
          },
        });
      }
      if (risingCtrl) {
        await risingCtrl.loadSurface(meta, data.generated_at_utc);
      }
    } catch (err) {
      console.warn('No se pudo inicializar el visor de agua en avance:', err);
    }
  }

  // Load the user-supplied emblem if present. A missing local asset does not
  // break the deployed HUD; the favicon is registered only after it loads.
  const emblem = document.getElementById('brandEmblem');
  emblem.addEventListener('load', () => {
    emblem.classList.remove('hidden');
    const favicon = document.createElement('link');
    favicon.rel = 'icon';
    favicon.type = 'image/jpeg';
    favicon.href = emblem.src;
    document.head.appendChild(favicon);
  }, { once: true });
  emblem.src = 'archeoscope_origins_emblem_final_1798638349800.jpg';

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

  map.createPane('waterEstimatedPane');
  map.getPane('waterEstimatedPane').style.zIndex = 275;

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

  // Optional 3D view: same selected observation, independent camera and DEM.
  let reliefView = null;
  let preferHybrid = true;
  let textureOpacity = 0.18;
  function hybridAvailable(scene) {
    return Boolean(scene?.files?.hybrid_permanent_png && scene.files.hybrid_flood_png);
  }
  function useHybrid(scene) {
    return Boolean(reliefView && preferHybrid && hybridAvailable(scene));
  }
  document.getElementById('hybridEnabled').addEventListener('change', event => {
    preferHybrid = event.target.checked;
    renderSatelliteLayers();
  });
  document.getElementById('textureSlider').addEventListener('input', event => {
    textureOpacity = Number(event.target.value) / 100;
    document.getElementById('textureValue').textContent = event.target.value + '%';
    updateRelief();
  });
  let reliefLoading = false;
  const reliefButton = document.getElementById('btnRelief');
  const reliefMap = document.getElementById('reliefMap');
  const reliefLabel = document.getElementById('reliefToggleLabel');
  const reliefWarning = document.getElementById('reliefWarning');

  function setReliefWarning(message = '') {
    reliefWarning.textContent = message;
    reliefWarning.classList.toggle('hidden', !message);
  }
  function activeHydroDynamic(scene) {
    if (!scene || state.sceneIndex !== 0) return null;
    const entry = state.data?.hydro_dynamic?.by_sensor?.[state.sensor];
    if (!entry || entry.mode === 'aligned' || !entry.estimated_png) return null;
    if (entry.snapshot_id && scene.snapshot_id && entry.snapshot_id !== scene.snapshot_id) return null;
    return entry;
  }

  function updateRelief() {
    if (!reliefView) return;
    const scene = sceneList()[state.sceneIndex];
    const hd = activeHydroDynamic(scene);
    const liveRising = isLiveRisingActive();
    if (liveRising) {
      risingCtrl.renderAtHeight(state.risingHeightM, { style: state.risingStyle });
    }
    reliefView.sync({
      hybrid: useHybrid(scene), textureOpacity,
      scene, bounds: state.data?.aoi?.leaflet_bounds, mode: state.mode,
      opacity: state.opacity, showFlood: state.showFlood, showPermanent: state.showPermanent,
      showReceded: state.showReceded, showUnknown: state.showUnknown,
      showEstimated: state.showEstimated, hydroDynamic: hd,
      risingActive: liveRising, risingCanvas: liveRising ? risingCtrl.canvas : null,
      showLandmarks: state.showLandmarks, landmarks: LANDMARKS,
      version: state.data?.generated_at_utc,
    });
    const source = state.sensor === 'sentinel2' ? 'Sentinel-2' : 'Sentinel-1';
    const estTag = liveRising
      ? ` · Agua proyectada ${fmtNum(state.risingHeightM)} m`
      : hd && state.showEstimated
        ? ` · + ${hd.mode === 'recession' ? 'retracción' : 'expansión'} est. a ${fmtNum(hd.target_height_m)} m (${fmtSigned(hd.delta_m)})`
        : '';
    document.getElementById('reliefSceneLabel').textContent = scene
      ? (useHybrid(scene) ? 'Híbrido HD · ' : '') + source + ' · ' + fmtLocalTime(scene.current.datetime) + ' ARG' +
        estTag + (useHybrid(scene) ? ' · Esri sin fecha única verificada' : '')
      : 'Relieve DEM · sin pasada satelital válida';
    const captionNote = document.getElementById('reliefCaptionNote');
    if (captionNote) {
      const hasWater = Boolean(scene && (state.showFlood || state.showPermanent));
      if (liveRising || (hd && state.showEstimated)) {
        captionNote.textContent =
          'Cobertura estimada sobre el relieve · NDTI histórico y humedad probable (NDMI).';
      } else {
        captionNote.textContent = hasWater
          ? 'Animación superficial ilustrativa dentro del agua observada (no mide velocidad real) · Elevaciones de referencia.'
          : 'Clic derecho + arrastrar para rotar e inclinar · Elevaciones de referencia; no representa altura actual del agua.';
      }
    }
  }
  function displayRelief(active) {
    reliefMap.classList.toggle('is-active', active);
    reliefMap.inert = !active;
    reliefMap.setAttribute('aria-hidden', String(!active));
    const leafletContainer = map.getContainer();
    leafletContainer.inert = active;
    leafletContainer.setAttribute('aria-hidden', String(active));
    document.getElementById('reliefSettings').classList.toggle('hidden', !active);
    document.getElementById('reliefCaption').classList.toggle('hidden', !active);
    document.getElementById('reliefModeNote').classList.toggle('hidden', !active);
    document.body.classList.toggle('relief-active', active);
    renderSatelliteLayers();
    reliefButton.setAttribute('aria-pressed', String(active));
    reliefLabel.textContent = active ? 'Volver a 2D' : 'Relieve 3D';
    reliefButton.title = active ? 'Volver al mapa 2D y al comparador' : 'Ver el terreno en tres dimensiones';
  }
  function closeRelief() {
    if (!reliefView) return;
    const camera = reliefView.camera();
    reliefView.close();
    reliefView = null;
    displayRelief(false);
    setReliefWarning();
    map.setView([camera.lat, camera.lng], Math.min(17, Math.max(11, camera.zoom)), { animate: false });
    requestAnimationFrame(applySwipeClip);
  }
  reliefButton.addEventListener('click', async () => {
    if (reliefView) { closeRelief(); return; }
    if (reliefLoading) return;
    reliefLoading = true;
    reliefButton.disabled = true;
    reliefLabel.textContent = 'Cargando 3D…';
    setReliefWarning();
    try {
      const { createReliefView } = await import('./relief.mjs');
      const center = map.getCenter();
      reliefView = await createReliefView({
        container: reliefMap, camera: { lat: center.lat, lng: center.lng, zoom: map.getZoom() },
        exaggeration: Number(document.getElementById('reliefExaggeration').value),
        onWarning: setReliefWarning,
      });
      displayRelief(true);
      reliefView.resize();
    } catch (err) {
      reliefView?.close();
      reliefView = null;
      displayRelief(false);
      setReliefWarning('Relieve 3D no disponible. El mapa 2D sigue operativo.');
      console.warn('Error iniciando relieve 3D:', err);
    } finally {
      reliefLoading = false;
      reliefButton.disabled = false;
    }
  });
  document.getElementById('reliefExaggeration').addEventListener('change', event => {
    reliefView?.setExaggeration(Number(event.target.value));
  });
  window.addEventListener('resize', () => { reliefView?.resize(); });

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

  function fmtLocalTime(value) {
    const d = new Date(value);
    return value && Number.isFinite(d.getTime()) ? new Intl.DateTimeFormat('es-AR', {
      timeZone: 'America/Argentina/Buenos_Aires', day: '2-digit', month: '2-digit',
      year: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
    }).format(d) : '—';
  }

  function scenesFor(data, sensor) {
    const history = data?.satellite_history?.[sensor];
    const latest = data?.satellites?.[sensor];
    return history?.length ? history : latest ? [latest] : [];
  }

  function sceneList() {
    return scenesFor(state.data, state.sensor);
  }

  function hasRgbPair(scene) {
    return Boolean(scene?.files?.current_rgb_png && scene?.files?.baseline_rgb_png);
  }

  function initialSatelliteSelection(data) {
    const optical = scenesFor(data, 'sentinel2');
    if (data.hydro_dynamic?.rising_surface?.url && optical.length) {
      return { sensor: 'sentinel2', sceneIndex: 0 };
    }
    const rgbIndex = optical.findIndex(hasRgbPair);
    if (rgbIndex >= 0) return { sensor: 'sentinel2', sceneIndex: rgbIndex };
    // Don't hide a valid radar or mask-only comparison when RGB is unavailable.
    const sensor = [data?.recommended_sensor, 'sentinel1', 'sentinel2']
      .find(candidate => candidate && scenesFor(data, candidate).length);
    return { sensor: sensor || null, sceneIndex: 0 };
  }

  function updateScenePicker() {
    const select = document.getElementById('sceneSelect');
    select.replaceChildren();
    sceneList().forEach((scene, i) => {
      const option = document.createElement('option');
      option.value = String(i);
      option.textContent = fmtLocalTime(scene.current.datetime) + (i === 0 ? ' · última disponible' : '');
      select.appendChild(option);
    });
    select.value = String(state.sceneIndex);
  }

  // Render Hydrometry HUD
  function renderHydrometry(data) {
    const h = data.hydrometry;
    const latest = h.latest;
    const th = h.thresholds;

    document.getElementById('heightValue').textContent = fmtNum(latest.height_m);
    document.getElementById('cotaIgnValue').textContent = `${fmtNum(latest.cota_ign_m)} m IGN`;
    document.getElementById('ceroIgnHint').textContent = `Cero escala: ${fmtNum(h.cero_ign_m, 3)} m IGN`;
    const observationDate = latest.timestart ? new Date(latest.timestart) : null;
    const observationValid = observationDate && Number.isFinite(observationDate.getTime());
    const observationLabel = observationValid ? fmtLocalTime(latest.timestart) : fmtShortDate(latest.date);
    document.getElementById('hydroTimestamp').textContent = `INA: ${observationLabel} (ARG)`;
    const freshnessNote = document.getElementById('hydroFreshnessNote');
    const ageHours = observationValid ? (Date.now() - observationDate) / 3600000 : NaN;
    const stale = !Number.isFinite(ageHours) || ageHours < 0 || ageHours >= 24 || data.hydrometry_status === 'retained';
    freshnessNote.classList.toggle('hidden', !stale);
    freshnessNote.querySelector('.freshness-text').textContent =
      (Number.isFinite(ageHours) && ageHours >= 0 ? `Observación de hace ${Math.floor(ageHours)} h. ` : 'Fecha sin verificar. ') +
      (data.hydrometry_status === 'retained' ? 'Falló la actualización INA; se conserva el último dato disponible. ' : '') +
      'No es una lectura en tiempo real.';
    const stageBadge = document.getElementById('stageBadge');
    stageBadge.textContent = 'INA · ' + (STAGE_LABELS[latest.stage] || latest.stage);
    stageBadge.className = `stage-badge stage-${latest.stage}`;

    // Mobile toggle pill summary
    document.getElementById('toggleSummary').textContent =
      `INA ${fmtNum(latest.height_m)} m · ${STAGE_LABELS[latest.stage] || ''}`;

    // Trend badge
    const trendEl = document.getElementById('trendPill');
    if (latest.trend === 'ascenso') {
      trendEl.textContent = '↑ En ascenso';
      trendEl.className = 'trend-pill trend-up';
    } else if (latest.trend === 'descenso') {
      trendEl.textContent = '↓ En descenso';
      trendEl.className = 'trend-pill trend-down';
    } else if (latest.trend === 'estacionario' && latest.delta_24h_m != null) {
      trendEl.textContent = '→ Estacionario';
      trendEl.className = 'trend-pill trend-flat';
    } else {
      trendEl.textContent = 'Sin comparación diaria';
      trendEl.className = 'trend-pill trend-flat';
    }

    document.getElementById('deltaSub').textContent =
      `1 día: ${fmtSigned(latest.delta_24h_m)} · 3 días: ${fmtSigned(latest.delta_72h_m)}`;

    // Progress bar (0m .. 6.5m)
    const pct = Math.max(0, Math.min(100, (latest.height_m / 6.5) * 100));
    document.getElementById('thresholdFill').style.width = `${pct.toFixed(1)}%`;

    const genDate = data.generated_at_utc ? data.generated_at_utc.replace('T', ' ').replace('Z', ' UTC') : '—';
    document.getElementById('generatedAtText').textContent = `Reporte generado: ${genDate}`;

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
    const minV = Math.floor(Math.min(...vals, thresholds.aguas_bajas_m) - 0.4);
    const maxV = Math.ceil(Math.max(...vals, thresholds.evacuacion_m + 0.5));

    const xOf = (idx) => padL + (daysBetween(history[0].date, history[idx].date) / Math.max(1, daysBetween(history[0].date, history.at(-1).date))) * plotW;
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

    // Break the line when an observation is absent; no invented daily samples.
    const path = history.map((d, i) => {
      const command = i === 0 || daysBetween(history[i - 1].date, d.date) !== 1 ? 'M' : 'L';
      return `${command} ${xOf(i).toFixed(1)},${yOf(d.valor).toFixed(1)}`;
    }).join(' ');
    addEl('path', { d: path, fill: 'none', stroke: '#38bdf8', 'stroke-width': 2, 'stroke-linejoin': 'round' });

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

    // Interactive cursor synced with rising-water playback
    const cursorLine = addEl('line', {
      x1: xOf(lastIdx), x2: xOf(lastIdx), y1: padT, y2: padT + plotH,
      stroke: '#f3d5a5', 'stroke-width': 1.4, opacity: 0.9,
    });
    const cursorDot = addEl('circle', {
      cx: xOf(lastIdx), cy: yOf(history[lastIdx].valor), r: 4.2,
      fill: '#d2a15e', stroke: '#0b111b', 'stroke-width': 1.5,
    });
    cursorLine.style.display = 'none';
    cursorDot.style.display = 'none';
    sparklineCursor = { line: cursorLine, dot: cursorDot, xOf, yOf };
    if (isLiveRisingActive()) updateSparklineCursor(state.risingDate, state.risingHeightM);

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
    if (risingLeafletLayer && map.hasLayer(risingLeafletLayer)) {
      map.removeLayer(risingLeafletLayer);
    }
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
    if (state.overlays.estimated) {
      const eImg = state.overlays.estimated.getElement();
      if (eImg) eImg.style.clipPath = `inset(0 0 0 ${leftPct.toFixed(2)}%)`;
    }

    document.getElementById('swipeDivider').style.left = `${cutX}px`;
  }

  function renderSatelliteLayers() {
    clearOverlays();
    const data = state.data;
    if (!data) return;

    const bounds = data.aoi.leaflet_bounds;
    if (!isLiveRisingActive()) stopRisingPlayback();
    updateRisingBarUI();
    updateSparklineCursor(isLiveRisingActive() ? state.risingDate : null, state.risingHeightM);
    const sat = sceneList()[state.sceneIndex];
    updateScenePicker();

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
      document.getElementById('satLagBadge').textContent = 'Sin pasada válida';
      updateRelief();
      return;
    }

    noSatNotice.classList.add('hidden');
    satControlsWrap.classList.remove('hidden');

    // Update sensor buttons active state
    document.getElementById('btnSensorS1').classList.toggle('active', state.sensor === 'sentinel1');
    document.getElementById('btnSensorS2').classList.toggle('active', state.sensor === 'sentinel2');

    // Mode availability per sensor
    const canSwipe = state.sensor === 'sentinel2' && hasRgbPair(sat);
    const canSar = state.sensor === 'sentinel1' && sat.files?.sar_vv_png;
    document.getElementById('btnModeSwipe').disabled = !canSwipe;
    document.getElementById('btnModeSar').disabled = !canSar;

    const preferred = state.preferredModes[state.sensor];
    state.mode = preferred === 'swipe' && canSwipe && !isLiveRisingActive() ? 'swipe' : preferred === 'sar' && canSar ? 'sar' : 'mask';

    document.querySelectorAll('.mode-chip').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.mode === state.mode);
    });

    // Update satellite lag badge & honesty box
    const captureTime = Date.parse(sat.current.datetime);
    const ageDays = Math.floor((Date.now() - captureTime) / 86400000);
    const lagLabel = !Number.isFinite(ageDays) || ageDays < 0 ? 'Fecha sin verificar' : ageDays === 0 ? 'Hace <1 día' : `Hace ${ageDays} d`;
    document.getElementById('satLagBadge').textContent = lagLabel;
    const captureHeight = sat.current.river_height_at_capture_m;
    const deltaH = Number.isFinite(captureHeight) ? data.hydrometry.latest.height_m - captureHeight : null;
    const deltaMsg = deltaH == null
      ? 'Sin lectura diaria del INA para esa fecha.'
      : `<span class="pass-delta-warn">Diferencia con archivo INA (${fmtShortDate(data.hydrometry.latest.date)}): ${fmtSigned(deltaH)}.</span>`;

    const cloudNote =
      state.sensor === 'sentinel2'
        ? ` · Nubes en recorte: ${fmtNum(sat.current.aoi_cloud_pct, 1)}%`
        : ` · Radar todo tiempo (órbita ${sat.orbit?.relative_orbit ?? '—'})`;

    document.getElementById('satPassDetail').innerHTML =
      `<strong>Pasada:</strong> ${fmtLocalTime(sat.current.datetime)} ARG (INA día: <strong>${fmtNum(sat.current.river_height_at_capture_m)} m</strong>${cloudNote})<br>` +
      `<strong>Referencia normal:</strong> ${fmtLocalTime(sat.baseline.datetime)} ARG (INA día: ${fmtNum(sat.baseline.river_height_at_capture_m)} m)<br>` +
      deltaMsg + (data.satellite_status?.[state.sensor] === "failed" || data.satellite_status?.[state.sensor] === "no_usable_scene" ? "<br>Se conserva una pasada previa: sin nueva comparación válida." : "");

    // Area metrics
    const m = sat.metrics || {};
    document.getElementById('areaBase').textContent = `${fmtNum(m.baseline_water_km2, 1)} km²`;
    document.getElementById('areaCurr').textContent = `${fmtNum(m.current_water_km2, 1)} km²`;
    document.getElementById('areaNew').textContent = `+${fmtNum(m.new_flood_km2, 1)} km²`;
    document.getElementById('coverageNote').textContent = Number.isFinite(m.valid_comparison_pct)
      ? `Cobertura comparable: ${fmtNum(m.valid_comparison_pct, 1)}% · cambio neto: ${fmtSigned(m.net_change_km2).replace(' m', ' km²')} · no extrapolado.`
      : 'Cobertura comparable no registrada en esta escena.';

    // Phase 2: Hydro-dynamic estimated expansion/recession card & toggle
    const hd = activeHydroDynamic(sat);
    const hdCard = document.getElementById('hydroDynamicCard');
    const rowEst = document.getElementById('rowEstimated');
    if (hd) {
      const isRec = hd.mode === 'recession';
      const actionWord = isRec ? 'Retracción estimada' : 'Expansión estimada';
      const refDay = fmtDayMonth(hd.reference_scene_date || sat.current.date);
      const areaSign = isRec ? '−' : '+';
      hdCard.classList.remove('hidden');
      hdCard.classList.toggle('hd-recession', isRec);
      rowEst.classList.remove('hidden');
      const swEst = rowEst.querySelector('.swatch-estimated');
      if (swEst) swEst.classList.toggle('is-recession', isRec);

      document.getElementById('hdAreaBadge').textContent = `${areaSign}${fmtNum(hd.estimated_area_km2, 1)} km² est.`;
      document.getElementById('hdTitle').textContent =
        `${actionWord} a ${fmtNum(hd.target_height_m)} m (${fmtSigned(hd.delta_m)} desde pasada del ${refDay})`;
      document.getElementById('lblEstimated').textContent =
        `${actionWord} a ${fmtNum(hd.target_height_m)} m (${fmtSigned(hd.delta_m)})`;

      const val = data.hydro_dynamic?.atlas?.validation;
      const valTxt = val
        ? ` · Validación atlas: IoU agua ${fmtNum(val.total_water_iou * 100, 0)}% (F1 exp. ${fmtNum(val.expansion_f1 * 100, 0)}%)`
        : '';
      const brkTxt = hd.bracket_low_m != null && hd.bracket_high_m != null
        ? `Escalones atlas ${fmtNum(hd.bracket_low_m)}–${fmtNum(hd.bracket_high_m)} m`
        : 'Atlas empírico Sentinel-2';
      const capTxt = hd.extrapolated_capped
        ? ` · Tope empírico en ${fmtNum(hd.atlas_max_m)} m (sin extrapolar más arriba).`
        : '';
      const histTxt = hd.uses_historical_2016
        ? ' Incluye pasadas de crecida 2016 (morfología/defensas pueden variar).'
        : '';
      document.getElementById('hdDetail').textContent =
        `${brkTxt} + DEM GLO-30 + conectividad hidráulica${valTxt}.${capTxt}${histTxt} Separado de los km² observados.`;

      const chkEst = document.getElementById('chkEstimated');
      chkEst.disabled = false;
      chkEst.checked = state.showEstimated;
    } else {
      hdCard.classList.add('hidden');
      rowEst.classList.add('hidden');
    }
    // The RGB view intentionally only draws the new-water mask, so the
    // unmodified RGB is still readable. Retain the other toggles for mask/SAR.
    const hybrid = useHybrid(sat);
    document.getElementById('hybridControls').classList.toggle('hidden', !reliefView);
    document.getElementById('hybridEnabled').disabled = !hybridAvailable(sat);
    document.getElementById('hybridEnabled').checked = hybrid;
    document.getElementById('standardModes').classList.toggle('hidden', hybrid);
    document.getElementById('textureRow').classList.toggle('hidden', !hybrid || !sat.files.current_rgb_png);
    document.getElementById('hybridInfo').textContent = !hybridAvailable(sat)
      ? 'Esta pasada aún no tiene texturas híbridas.'
      : !hybrid ? '' : 'Esri · mosaico de fechas variables sin fecha local verificada. ' +
        (sat.files.current_rgb_png ? 'Agua RGB de la pasada con tinte ocre en la expansión.' : 'Radar · tonos ilustrativos de agua.') +
        ' El color no mide turbidez.';
    document.getElementById('satControlsWrap').classList.toggle('hybrid-active', hybrid);
    const rgbMode = !hybrid && state.mode === 'swipe';
    document.getElementById('chkFlood').disabled = isLiveRisingActive();
    document.getElementById('chkFlood').checked = !isLiveRisingActive() && state.showFlood;
    for (const [id, fileKey, enabled] of [
      ['chkPermanent', 'permanent_png', state.showPermanent],
      ['chkReceded', 'receded_png', state.showReceded],
      ['chkUnknown', 'unknown_png', state.showUnknown],
    ]) {
      const checkbox = document.getElementById(id);
      checkbox.disabled = isLiveRisingActive() || rgbMode || !sat.files?.[fileKey];
      checkbox.checked = !checkbox.disabled && enabled;
    }
    document.getElementById('rgbLayerNote').classList.toggle('hidden', !rgbMode);

    // Add overlays based on mode
    const cacheBust = `?v=${encodeURIComponent(data.generated_at_utc || '')}`;
    const liveRising = isLiveRisingActive();

    if (risingCtrl?.isReady() && state.sceneIndex === 0 && !state.preferSwipeOverRising) {
      rowEst.classList.remove('hidden');
      document.getElementById('chkEstimated').disabled = false;
      document.getElementById('chkEstimated').checked = state.showEstimated;
      document.getElementById('lblEstimated').textContent = 'Agua estimada · tono oscuro para humedad probable (NDMI)';
      if (hybrid) document.getElementById('hybridInfo').textContent =
        'Agua estimada sobre mosaico Esri. Color según NDTI histórico interpolado.';
      hdCard.classList.add('hidden');
    }
    if (liveRising) {
      if (reliefView) {
        updateRelief();
        return;
      }
      // Single unified literal water surface advancing/receding over the clean satellite basemap
      // (zero pink hatch, zero stacked conflicting masks).
      risingCtrl.renderAtHeight(state.risingHeightM, { style: state.risingStyle });
      const cLayer = ensureRisingLeafletLayer();
      if (cLayer) {
        cLayer.setBounds(bounds);
        cLayer.addTo(map);
        cLayer.setOpacity(Math.min(1, state.opacity * 0.94));
      }
      if (state.mode === 'sar' && canSar) {
        state.overlays.sar = L.imageOverlay(sat.files.sar_vv_png + cacheBust, bounds, {
          opacity: 0.92,
          pane: 'satRgbCurrPane',
        }).addTo(map);
      }
      updateRisingBarUI();
      updateRelief();
      return;
    }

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
      if (state.showEstimated && hd?.estimated_png) {
        state.overlays.estimated = L.imageOverlay(hd.estimated_png + cacheBust, bounds, {
          opacity: Math.min(1, state.opacity * 0.92),
          pane: 'waterEstimatedPane',
        }).addTo(map);
        state.overlays.estimated.once('load', applySwipeClip);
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
      addWaterMasks(sat, bounds, cacheBust, state.opacity * 0.72, hd);
    } else {
      // Mask mode
      addWaterMasks(sat, bounds, cacheBust, state.opacity, hd);
    }
    updateRelief();
  }

  function addWaterMasks(sat, bounds, cacheBust, op, hd) {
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
    if (state.showEstimated && hd?.estimated_png) {
      state.overlays.estimated = L.imageOverlay(hd.estimated_png + cacheBust, bounds, {
        opacity: Math.min(1, state.opacity * 0.92),
        pane: 'waterEstimatedPane',
      }).addTo(map);
    }
    if (state.showUnknown && sat.files.unknown_png) {
      state.overlays.unknown = L.imageOverlay(sat.files.unknown_png + cacheBust, bounds, { opacity: op, pane: 'waterFloodPane' }).addTo(map);
    }
    if (state.showReceded && sat.files.receded_png) {
      state.overlays.receded = L.imageOverlay(sat.files.receded_png + cacheBust, bounds, {
        opacity: op,
        pane: 'waterFloodPane',
      }).addTo(map);
    }
  }

  function updateSensorButtons(data) {
    const s1 = scenesFor(data, 'sentinel1')[0];
    const s2 = scenesFor(data, 'sentinel2')[0];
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
    if (!scenesFor(state.data, 'sentinel1').length) return;
    state.sensor = 'sentinel1';
    state.sceneIndex = 0;
    renderSatelliteLayers();
  });

  document.getElementById('btnSensorS2').addEventListener('click', () => {
    if (!scenesFor(state.data, 'sentinel2').length) return;
    state.sensor = 'sentinel2';
    state.sceneIndex = 0;
    renderSatelliteLayers();
  });

  document.querySelectorAll('.mode-chip').forEach((btn) => {
    btn.addEventListener('click', () => {
      if (btn.disabled) return;
      state.preferredModes[state.sensor] = btn.dataset.mode;
      if (btn.dataset.mode === 'swipe') {
        stopRisingPlayback();
        state.preferSwipeOverRising = true;
      } else {
        state.preferSwipeOverRising = false;
      }
      if (state.data?.hydrometry?.latest?.stage === 'aguas_bajas') {
        state.showReceded = true;
        document.getElementById('chkReceded').checked = true;
      }

      renderSatelliteLayers();
    });
  });

  document.getElementById('sceneSelect').addEventListener('change', (e) => {
    state.sceneIndex = Number(e.target.value);
    renderSatelliteLayers();
  });
  document.getElementById('chkUnknown').addEventListener('change', (e) => {
    state.showUnknown = e.target.checked;
    renderSatelliteLayers();
  });

  document.getElementById('chkEstimated').addEventListener('change', (e) => {
    state.showEstimated = e.target.checked;
    renderSatelliteLayers();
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
    updateRelief();
  });

  document.getElementById('opacitySlider').addEventListener('input', (e) => {
    const val = Number(e.target.value);
    state.opacity = val / 100;
    document.getElementById('opacityValue').textContent = `${val}%`;
    const eff = state.mode === 'swipe' ? state.opacity * 0.65 : state.mode === 'sar' ? state.opacity * 0.72 : state.opacity;
    ['permanent', 'flood', 'receded', 'unknown'].forEach((k) => {
      if (state.overlays[k]) state.overlays[k].setOpacity(eff);
    });
    if (state.overlays.estimated) state.overlays.estimated.setOpacity(Math.min(1, state.opacity * 0.92));
    if (risingLeafletLayer && map.hasLayer(risingLeafletLayer)) {
      risingLeafletLayer.setOpacity(Math.min(1, state.opacity * 0.94));
    }
    updateRelief();
  });

  // Rising Water timeline bar controls (measurement-by-measurement playback + slider + turbidity)
  const risingSliderEl = document.getElementById('risingSlider');
  if (risingSliderEl) {
    risingSliderEl.addEventListener('input', (e) => {
      stopRisingPlayback();
      const val = Number(e.target.value);
      state.risingHeightM = val;
      // Only exact gauge readings can be labelled as measurements.
      const hist = state.data?.hydrometry?.history_90d || [];
      let matchedDate = null;
      for (let i = hist.length - 1; i >= 0; i--) {
        if (hist[i].valor === val) {
          matchedDate = hist[i].date;
          break;
        }
      }
      state.risingDate = matchedDate;
      state.followLatest = val === state.data.hydrometry.latest.height_m;
      if (!state.showEstimated || state.preferSwipeOverRising) {
        state.showEstimated = true;
        state.preferSwipeOverRising = false;
        const chk = document.getElementById('chkEstimated');
        if (chk) chk.checked = true;
        renderSatelliteLayers();
      } else {
        refreshRisingCanvasOnly();
      }
    });
  }

  const btnRisingPlay = document.getElementById('btnRisingPlay');
  if (btnRisingPlay) {
    btnRisingPlay.addEventListener('click', () => {
      if (state.risingPlaying) {
        stopRisingPlayback();
        updateRisingBarUI();
        return;
      }
      const hist = state.data?.hydrometry?.history_90d || [];
      if (!hist.length || !risingCtrl?.isReady()) return;
      if (!state.showEstimated || state.preferSwipeOverRising) {
        state.showEstimated = true;
        state.preferSwipeOverRising = false;
        const chk = document.getElementById('chkEstimated');
        if (chk) chk.checked = true;
        renderSatelliteLayers();
      }
      // Start from the lowest point (or start of the 90d rise) and walk day-by-day up to today
      let minIdx = 0;
      for (let i = 1; i < hist.length; i++) {
        if (hist[i].valor < hist[minIdx].valor) minIdx = i;
      }
      // If the minimum is near the very end (river falling), walk full 90d
      const startIdx = minIdx < hist.length - 8 ? minIdx : 0;
      const steps = hist.slice(startIdx);
      state.risingPlaying = true;
      state.risingPlayIdx = 0;
      btnRisingPlay.classList.add('is-playing');
      const icon = document.getElementById('risingPlayIcon');
      const txt = document.getElementById('risingPlayText');
      if (icon) icon.textContent = '⏸';
      if (txt) txt.textContent = 'Pausar';

      const advance = () => {
        const pt = steps[state.risingPlayIdx];
        if (!pt) {
          stopRisingPlayback();
          return;
        }
        state.risingHeightM = pt.valor;
        state.risingDate = pt.date;
        state.followLatest = pt.date === state.data.hydrometry.latest.date;
        state.risingPlayIdx++;
        if (state.risingPlayIdx >= steps.length) {
          stopRisingPlayback();
        }
        refreshRisingCanvasOnly();
      };
      state.risingPlayTimer = setInterval(advance, 160);
      advance();
    });
  }

  const btnRisingToday = document.getElementById('btnRisingToday');
  if (btnRisingToday) {
    btnRisingToday.addEventListener('click', () => {
      stopRisingPlayback();
      const latest = state.data?.hydrometry?.latest;
      if (!latest) return;
      state.risingHeightM = latest.height_m;
      state.followLatest = true;
      state.risingDate = latest.date;
      if (!state.showEstimated || state.preferSwipeOverRising) {
        state.showEstimated = true;
        state.preferSwipeOverRising = false;
        const chk = document.getElementById('chkEstimated');
        if (chk) chk.checked = true;
        renderSatelliteLayers();
      } else {
        refreshRisingCanvasOnly();
      }
    });
  }

  const btnRisingTurbidity = document.getElementById('btnRisingTurbidity');
  if (btnRisingTurbidity) {
    btnRisingTurbidity.addEventListener('click', () => {
      state.risingStyle = state.risingStyle === 'turbidity' ? 'natural' : 'turbidity';
      if (!state.showEstimated || state.preferSwipeOverRising) {
        state.showEstimated = true;
        state.preferSwipeOverRising = false;
        renderSatelliteLayers();
      } else {
        refreshRisingCanvasOnly();
      }
    });
  }

  document.querySelectorAll('[data-basemap]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const target = btn.dataset.basemap;
      if (reliefView) closeRelief();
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
    if (reliefView) reliefView.reset({ lat: DEFAULT_CENTER[0], lng: DEFAULT_CENTER[1], zoom: DEFAULT_ZOOM });
    else map.setView(DEFAULT_CENTER, DEFAULT_ZOOM, { animate: true });
  });

  // Persistent HUD drawer toggle
  const toggleBtn = document.getElementById('panelToggleBtn');
  const hudPanel = document.getElementById('hudPanel');
  toggleBtn.addEventListener('click', () => {
    const collapsed = hudPanel.classList.toggle('collapsed');
    toggleBtn.setAttribute('aria-expanded', String(!collapsed));
    hudPanel.inert = collapsed;
    hudPanel.setAttribute('aria-hidden', String(collapsed));
    toggleBtn.classList.toggle('is-collapsed', collapsed);
    document.body.classList.toggle('panel-collapsed', collapsed);
    toggleBtn.querySelector('.toggle-chevron').textContent = collapsed ? '›' : '‹';
    document.getElementById('panelToggleLabel').textContent = collapsed ? 'Mostrar panel' : 'Ocultar panel';
    toggleBtn.title = collapsed ? 'Mostrar panel lateral' : 'Ocultar panel lateral';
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
      updateSensorButtons(data);

      Object.assign(state, initialSatelliteSelection(data));

      if (data.hydrometry?.latest?.stage === 'aguas_bajas') {
        state.showReceded = true;
        document.getElementById('chkReceded').checked = true;
      }

      renderSatelliteLayers();
      initRisingSurface(data);
    } catch (err) {
      console.error('Error cargando datos del río Paraná:', err);
      document.getElementById('stageBadge').textContent = 'Error de carga';
      document.getElementById('hydroTimestamp').textContent = 'No se pudo cargar data/parana_status.json';
    }
  }

  boot();
  setInterval(() => { if (state.data) renderHydrometry(state.data); }, 60000);
  setInterval(async () => {
    try {
      const response = await fetch(`data/parana_status.json?t=${Date.now()}`, { cache: 'no-store' });
      if (!response.ok) return;
      const next = await response.json();
      if (!state.data || Date.parse(next.generated_at_utc) > Date.parse(state.data.generated_at_utc)) {
        // Follow new captures when viewing the latest scene. Keep an explicitly
        // selected historical scene if it is still in the retained archive.
        const selected = state.sceneIndex > 0 ? sceneList()[state.sceneIndex]?.snapshot_id : null;
        stopRisingPlayback();
        risingCtrl = null;
        state.data = next;
        if (!sceneList().length) {
          Object.assign(state, initialSatelliteSelection(next));
        } else {
          state.sceneIndex = selected ? Math.max(0, sceneList().findIndex(item => item.snapshot_id === selected)) : 0;
        }
        renderHydrometry(next);
        updateSensorButtons(next);
        renderSatelliteLayers();
        initRisingSurface(next);
      }
    } catch (err) { console.warn('No se pudo renovar el reporte:', err); }
  }, 10 * 60 * 1000);
})();

