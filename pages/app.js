(() => {
  const DEFAULT_CENTER = [-31.7185, -60.5335];
  const DEFAULT_ZOOM = 13;
  const DEFAULT_3D_EXAGGERATION = 3;
  const WATER_OPACITY = 0.86;
  const TEXTURE_OPACITY = 0.18;

  const LANDMARKS = [
    { name: 'Paraná', coords: [-31.7305, -60.5135], cls: 'landmark-city' },
    { name: 'Isla Curupí', coords: [-31.7155, -60.5295], cls: 'landmark-water' },
    { name: 'Costanera Baja', coords: [-31.7192, -60.5175], cls: 'landmark-water' },
    { name: 'Parque Urquiza', coords: [-31.7245, -60.5330], cls: 'landmark-high' },
    { name: 'Bajada Grande', coords: [-31.7345, -60.5665], cls: 'landmark-water' },
    { name: 'Llanura Santa Fe', coords: [-31.6980, -60.5680], cls: 'landmark-water' },
    { name: 'Hospital San Roque', coords: [-31.7365, -60.5170], cls: 'landmark-high' },
  ];

  const ASSET_VERSION = '20261231b';
  const isMobileViewport = () => Boolean(window.matchMedia?.('(max-width: 900px)')?.matches);

  const INA_LIVE_SERIES_URL = 'https://alerta.ina.gob.ar/a5/obs/puntual/series/29/observaciones';

  const STAGE_LABELS = {
    evacuacion: 'Evacuación',
    alerta: 'Alerta',
    normal: 'Normal',
    aguas_bajas: 'Aguas bajas',
  };

  const state = {
    data: null,
    sensor: null,       // automatically chosen latest sensor ('sentinel1' | 'sentinel2')
    risingHeightM: null,
    risingDate: null,
    risingManual: false,
    risingPlaying: false,
    risingPlayTimer: null,
    risingPlayIdx: 0,
    liveInaSynced: false,
    overlays: {},
    aoiRect: null,
  };

  function toArgDateISO(isoTs) {
    const d = new Date(isoTs);
    if (!Number.isFinite(d.getTime())) return null;
    const parts = new Intl.DateTimeFormat('en-CA', {
      timeZone: 'America/Argentina/Buenos_Aires',
      year: 'numeric', month: '2-digit', day: '2-digit',
    }).formatToParts(d);
    const getP = (t) => parts.find((p) => p.type === t)?.value;
    return `${getP('year')}-${getP('month')}-${getP('day')}`;
  }

  // Merge fresh live readings from INA Alerta5 API (CORS: *) into loaded data so the
  // displayed height, 90d curve, Phase 2 card, and rising water layer always reflect today.
  function applyLiveInaObservations(data, rawObs) {
    const rows = Array.isArray(rawObs) ? rawObs : rawObs?.observaciones;
    if (!Array.isArray(rows) || !rows.length || !data?.hydrometry?.latest) return false;

    const nowMs = Date.now();
    const cleaned = [];
    for (const r of rows) {
      const fval = Number(r?.valor);
      const ts = r?.timestart;
      if (!Number.isFinite(fval) || fval < -2 || fval > 12 || !ts) continue;
      const tMs = Date.parse(ts);
      if (!Number.isFinite(tMs) || tMs > nowMs + 6 * 3600 * 1000) continue;
      const day = toArgDateISO(ts);
      if (!day) continue;
      cleaned.push({
        date: day,
        timestart: ts,
        timeupdate: r.timeupdate || '',
        valor: Math.round(fval * 100) / 100,
        tMs,
      });
    }
    if (!cleaned.length) return false;

    cleaned.sort((a, b) => (a.tMs - b.tMs) || a.timeupdate.localeCompare(b.timeupdate));
    const byDateMap = new Map();
    for (const item of cleaned) byDateMap.set(item.date, item);

    const freshLatest = cleaned[cleaned.length - 1];
    const currLatest = data.hydrometry.latest;
    const currMs = Date.parse(currLatest.timestart || `${currLatest.date}T03:00:00Z`) || 0;
    const isNewer = freshLatest.tMs > currMs
      || (freshLatest.date >= currLatest.date && Math.abs(freshLatest.valor - currLatest.valor) >= 0.005);

    const ceroIgn = Number(data.hydrometry.cero_ign_m ?? 9.432);
    const th = data.hydrometry.thresholds || {};

    // Merge fresh daily values into history_90d
    const histMap = new Map();
    for (const pt of (data.hydrometry.history_90d || [])) {
      histMap.set(pt.date, pt);
    }
    for (const [day, item] of byDateMap.entries()) {
      histMap.set(day, {
        date: day,
        valor: item.valor,
        cota_ign: Math.round((item.valor + ceroIgn) * 100) / 100,
      });
    }
    const mergedHist = [...histMap.values()].sort((a, b) => a.date.localeCompare(b.date));
    data.hydrometry.history_90d = mergedHist.slice(-90);

    if (!isNewer) return false;

    const valDaysAgo = (days) => {
      const target = new Date(`${freshLatest.date}T00:00:00Z`);
      target.setUTCDate(target.getUTCDate() - days);
      const iso = target.toISOString().slice(0, 10);
      return histMap.get(iso)?.valor ?? null;
    };
    const hNow = freshLatest.valor;
    const p1 = valDaysAgo(1);
    const p3 = valDaysAgo(3);
    const p7 = valDaysAgo(7);
    const d24 = p1 != null ? Math.round((hNow - p1) * 100) / 100 : currLatest.delta_24h_m;
    const d72 = p3 != null ? Math.round((hNow - p3) * 100) / 100 : currLatest.delta_72h_m;
    const d7d = p7 != null ? Math.round((hNow - p7) * 100) / 100 : currLatest.delta_7d_m;

    const trend = d24 != null
      ? (d24 > 0.015 ? 'ascenso' : d24 < -0.015 ? 'descenso' : 'estacionario')
      : currLatest.trend;
    const stage = hNow >= (th.evacuacion_m ?? 5.0) ? 'evacuacion'
      : hNow >= (th.alerta_m ?? 4.7) ? 'alerta'
      : hNow <= (th.aguas_bajas_m ?? 1.61) ? 'aguas_bajas' : 'normal';

    data.hydrometry.latest = {
      ...currLatest,
      height_m: hNow,
      cota_ign_m: Math.round((hNow + ceroIgn) * 100) / 100,
      date: freshLatest.date,
      timestart: freshLatest.timestart,
      timeupdate: freshLatest.timeupdate || currLatest.timeupdate,
      trend,
      stage,
      delta_24h_m: d24,
      delta_72h_m: d72,
      delta_7d_m: d7d,
    };
    data.hydrometry_status = 'live';

    // Keep Phase 2 metadata aligned with the live height
    if (data.hydro_dynamic?.rising_surface) {
      data.hydro_dynamic.rising_surface.latest_height_m = hNow;
      data.hydro_dynamic.rising_surface.latest_date = freshLatest.date;
    }
    if (data.hydro_dynamic?.by_sensor) {
      for (const entry of Object.values(data.hydro_dynamic.by_sensor)) {
        if (!entry || entry.reference_height_m == null) continue;
        entry.target_height_m = hNow;
        entry.target_date = freshLatest.date;
        entry.delta_m = Math.round((hNow - Number(entry.reference_height_m)) * 100) / 100;
      }
    }
    return true;
  }

  async function syncLiveInaHydrometry() {
    if (!state.data?.hydrometry?.latest) return;
    try {
      const now = new Date();
      const start = new Date(now.getTime() - 14 * 86400000).toISOString().slice(0, 10);
      const end = new Date(now.getTime() + 2 * 86400000).toISOString().slice(0, 10);
      const url = `${INA_LIVE_SERIES_URL}?timestart=${start}&timeend=${end}`;
      const resp = await fetch(url, { cache: 'no-store' });
      if (!resp.ok) return;
      const raw = await resp.json();
      const changed = applyLiveInaObservations(state.data, raw);
      state.liveInaSynced = true;
      if (changed) {
        if (!state.risingManual && !state.risingPlaying) {
          state.risingHeightM = state.data.hydrometry.latest.height_m;
          state.risingDate = state.data.hydrometry.latest.date;
        }
        renderHydrometry(state.data);
        renderSatelliteLayers();
        refreshRisingCanvasOnly();
      } else {
        updateRisingBarUI();
      }
    } catch (err) {
      console.warn('INA en vivo no disponible; se conserva reporte en caché:', err);
    }
  }

  // Real-time literal rising-water canvas controller (loaded lazily in browser)
  let risingCtrl = null;
  let risingLeafletLayer = null;
  let sparklineCursor = null;

  function risingMeta() {
    return state.data?.hydro_dynamic?.rising_surface || null;
  }

  function scenesFor(data, sensor) {
    const history = data?.satellite_history?.[sensor];
    const latest = data?.satellites?.[sensor];
    return history?.length ? history : latest ? [latest] : [];
  }

  // Always pick the newest satellite observation automatically (no manual sensor picker).
  function latestSatelliteSelection(data) {
    const s1 = scenesFor(data, 'sentinel1')[0] || null;
    const s2 = scenesFor(data, 'sentinel2')[0] || null;
    if (data?.recommended_sensor === 'sentinel1' && s1) return { sensor: 'sentinel1', scene: s1 };
    if (data?.recommended_sensor === 'sentinel2' && s2) return { sensor: 'sentinel2', scene: s2 };
    if (s1 && s2) {
      const t1 = Date.parse(s1.current?.datetime || '');
      const t2 = Date.parse(s2.current?.datetime || '');
      return t1 >= t2 ? { sensor: 'sentinel1', scene: s1 } : { sensor: 'sentinel2', scene: s2 };
    }
    if (s1) return { sensor: 'sentinel1', scene: s1 };
    if (s2) return { sensor: 'sentinel2', scene: s2 };
    return { sensor: null, scene: null };
  }

  // NDVI vegetation texture comes from the newest Sentinel-2 pass even when water uses Sentinel-1.
  function latestVegetationUrl(data) {
    const s2 = scenesFor(data, 'sentinel2');
    for (const item of s2) {
      if (item?.files?.vegetation_png) return item.files.vegetation_png;
    }
    return null;
  }

  function activeHydroDynamic(scene) {
    if (!scene || !state.sensor) return null;
    const entry = state.data?.hydro_dynamic?.by_sensor?.[state.sensor];
    if (!entry || entry.mode === 'aligned' || !entry.estimated_png) return null;
    if (entry.snapshot_id && scene.snapshot_id && entry.snapshot_id !== scene.snapshot_id) return null;
    return entry;
  }

  function isLiveRisingActive() {
    return Boolean(
      risingCtrl?.isReady()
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
    if (!meta || !state.data?.hydrometry?.latest || (reliefView && isMobileViewport())) {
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
    if (minTick) minTick.textContent = `${fmtNum(meta.min_m, 1)} m`;
    if (maxTick) maxTick.textContent = `${fmtNum(meta.max_m, 1)} m`;

    const hLbl = document.getElementById('risingHeightLabel');
    if (hLbl) hLbl.textContent = `${fmtNum(h, 2)} m`;

    const isToday = !state.risingManual && !state.risingPlaying && Math.abs(h - latest.height_m) < 0.015;
    const dLbl = document.getElementById('risingDateLabel');
    if (dLbl) {
      if (isToday) dLbl.textContent = `${fmtDayMonth(latest.date)} · ${state.liveInaSynced ? 'En vivo INA' : 'Hoy INA'}`;
      else if (state.risingDate) dLbl.textContent = `${fmtDayMonth(state.risingDate)} · INA`;
      else if (h > latest.height_m + 0.015) dLbl.textContent = `Proyección +${fmtNum(h - latest.height_m, 2)} m`;
      else dLbl.textContent = 'Cota proyectada';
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
    risingCtrl.renderAtHeight(state.risingHeightM, { style: 'natural' });
    if (risingLeafletLayer && map.hasLayer(risingLeafletLayer)) {
      risingLeafletLayer.setOpacity(WATER_OPACITY);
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
    if (!state.risingManual && !state.risingPlaying) {
      state.risingHeightM = data.hydrometry?.latest?.height_m ?? meta.latest_height_m;
      state.risingDate = data.hydrometry?.latest?.date ?? null;
    }
    updateRisingBarUI();
    try {
      if (!risingCtrl) {
        const loader = typeof window.__loadRisingWaterModule === 'function'
          ? window.__loadRisingWaterModule
          : () => import(`./rising_water.mjs?v=${ASSET_VERSION}`);
        const mod = await loader();
        risingCtrl = mod.createRisingWaterController({
          onReady: () => {
            if (!Number.isFinite(state.risingHeightM)) {
              state.risingHeightM = state.data?.hydrometry?.latest?.height_m ?? meta.latest_height_m;
            }
            risingCtrl.renderAtHeight(state.risingHeightM, { style: 'natural' });
            renderSatelliteLayers();
          },
        });
      }
      if (risingCtrl) {
        await risingCtrl.loadSurface(meta, data.generated_at_utc);
        if (risingCtrl.isReady()) {
          risingCtrl.renderAtHeight(state.risingHeightM, { style: 'natural' });
          renderSatelliteLayers();
        }
      }
    } catch (err) {
      console.warn('No se pudo inicializar el visor de agua en avance:', err);
    }
  }

  // Load brand emblem if present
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

  // Initialize Leaflet 2D map (Esri World Imagery basemap fixed, clean view)
  const map = L.map('map', {
    center: DEFAULT_CENTER,
    zoom: DEFAULT_ZOOM,
    zoomControl: false,
    minZoom: 11,
    maxZoom: 17,
  });
  L.control.zoom({ position: 'topright' }).addTo(map);

  map.createPane('waterPermPane');
  map.getPane('waterPermPane').style.zIndex = 260;

  map.createPane('waterFloodPane');
  map.getPane('waterFloodPane').style.zIndex = 270;

  map.createPane('waterEstimatedPane');
  map.getPane('waterEstimatedPane').style.zIndex = 275;

  L.tileLayer(
    'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
    { attribution: 'Esri World Imagery', maxZoom: 18 }
  ).addTo(map);

  // Geographic orientation landmarks (always on)
  const landmarkGroup = L.layerGroup().addTo(map);
  LANDMARKS.forEach((lm) => {
    const icon = L.divIcon({
      className: '',
      html: `<div class="landmark-chip ${lm.cls}">${lm.name}</div>`,
      iconSize: [0, 0],
    });
    L.marker(lm.coords, { icon, interactive: false }).addTo(landmarkGroup);
  });

  // 3D Terrain view: always uses hybrid HD + NDVI vegetation under hillshade + latest water
  let reliefView = null;
  let reliefLoading = false;
  const reliefButton = document.getElementById('btnRelief');
  const reliefMap = document.getElementById('reliefMap');
  const reliefLabel = document.getElementById('reliefToggleLabel');
  const reliefWarning = document.getElementById('reliefWarning');

  function setReliefWarning(message = '') {
    reliefWarning.textContent = message;
    reliefWarning.classList.toggle('hidden', !message);
  }

  function updateRelief() {
    if (!reliefView) return;
    const { scene } = latestSatelliteSelection(state.data);
    const hd = activeHydroDynamic(scene);
    const liveRising = isLiveRisingActive();
    if (liveRising) {
      risingCtrl.renderAtHeight(state.risingHeightM, { style: 'natural' });
    }
    const hybrid = Boolean(scene?.files?.hybrid_permanent_png && scene.files.hybrid_flood_png);
    const vegUrl = latestVegetationUrl(state.data);

    reliefView.sync({
      hybrid,
      textureOpacity: TEXTURE_OPACITY,
      scene,
      bounds: state.data?.aoi?.leaflet_bounds,
      mode: 'mask',
      opacity: WATER_OPACITY,
      showFlood: true,
      showPermanent: true,
      showReceded: false,
      showUnknown: false,
      showVegetation: true,
      vegetationUrl: vegUrl,
      showEstimated: true,
      hydroDynamic: hd,
      risingActive: liveRising,
      risingCanvas: liveRising ? risingCtrl.canvas : null,
      showLandmarks: true,
      landmarks: LANDMARKS,
      version: state.data?.generated_at_utc,
    });

    const source = state.sensor === 'sentinel2' ? 'Sentinel-2' : 'Sentinel-1';
    const levelTxt = liveRising
      ? `Agua proyectada ${fmtNum(state.risingHeightM)} m`
      : hd
        ? `Proyección ${fmtNum(hd.target_height_m)} m (${fmtSigned(hd.delta_m)})`
        : '';
    document.getElementById('reliefSceneLabel').textContent = scene
      ? `Relieve 3D · ${source} (${fmtDayMonth(scene.current.date)})` + (levelTxt ? ` · ${levelTxt}` : '')
      : 'Relieve 3D · sin pasada satelital válida';
    const captionNote = document.getElementById('reliefCaptionNote');
    if (captionNote) {
      captionNote.textContent =
        'Vegetación NDVI y agua literal proyectada (NDTI + NDMI + DEM) sobre relieve 3D · Elevaciones de referencia.';
    }
  }

  function displayRelief(active) {
    reliefMap.classList.toggle('is-active', active);
    reliefMap.inert = !active;
    reliefMap.setAttribute('aria-hidden', String(!active));
    const leafletContainer = map.getContainer();
    leafletContainer.inert = active;
    leafletContainer.setAttribute('aria-hidden', String(active));
    document.getElementById('reliefCaption').classList.toggle('hidden', !active || isMobileViewport());
    document.body.classList.toggle('relief-active', active);
    if (active && isMobileViewport()) stopRisingPlayback();
    renderSatelliteLayers();
    reliefButton.setAttribute('aria-pressed', String(active));
    reliefLabel.textContent = active ? 'Volver a 2D' : 'Relieve 3D';
    reliefButton.title = active ? 'Volver al mapa 2D' : 'Ver el terreno en tres dimensiones';
  }

  function closeRelief() {
    if (!reliefView) return;
    const camera = reliefView.camera();
    reliefView.close();
    reliefView = null;
    displayRelief(false);
    setReliefWarning();
    map.setView([camera.lat, camera.lng], Math.min(17, Math.max(11, camera.zoom)), { animate: false });
  }

  reliefButton.addEventListener('click', async () => {
    if (reliefView) { closeRelief(); return; }
    if (reliefLoading) return;
    reliefLoading = true;
    reliefButton.disabled = true;
    reliefLabel.textContent = 'Cargando 3D…';
    setReliefWarning();
    try {
      const { createReliefView } = await import(`./relief.mjs?v=${ASSET_VERSION}`);
      const center = map.getCenter();
      reliefView = await createReliefView({
        container: reliefMap,
        camera: { lat: center.lat, lng: center.lng, zoom: map.getZoom() },
        exaggeration: DEFAULT_3D_EXAGGERATION,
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

    document.getElementById('toggleSummary').textContent =
      `INA ${fmtNum(latest.height_m)} m · ${STAGE_LABELS[latest.stage] || ''}`;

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
    const minV = Math.floor(Math.min(...vals, thresholds.aguas_bajas_m ?? 1.61) - 0.4);
    const maxV = Math.ceil(Math.max(...vals, (thresholds.evacuacion_m ?? 5.0) + 0.5));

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

    [minV, (minV + maxV) / 2, maxV].forEach((v) => {
      const y = yOf(v);
      addEl('line', { x1: padL, x2: W - padR, y1: y, y2: y, stroke: 'rgba(148,163,184,0.16)', 'stroke-width': 1 });
      addEl('text', { x: padL - 4, y: y + 3, fill: '#94a3b8', 'font-size': 9.5, 'text-anchor': 'end', 'font-family': 'monospace' }, `${v.toFixed(0)}m`);
    });

    if (thresholds.alerta_m >= minV && thresholds.alerta_m <= maxV) {
      const yA = yOf(thresholds.alerta_m);
      addEl('line', { x1: padL, x2: W - padR, y1: yA, y2: yA, stroke: '#f59e0b', 'stroke-width': 1, 'stroke-dasharray': '3,3', opacity: 0.75 });
    }
    if (thresholds.evacuacion_m >= minV && thresholds.evacuacion_m <= maxV) {
      const yE = yOf(thresholds.evacuacion_m);
      addEl('line', { x1: padL, x2: W - padR, y1: yE, y2: yE, stroke: '#ef4444', 'stroke-width': 1, 'stroke-dasharray': '3,2', opacity: 0.85 });
    }

    const path = history.map((d, i) => {
      const command = i === 0 || daysBetween(history[i - 1].date, d.date) !== 1 ? 'M' : 'L';
      return `${command} ${xOf(i).toFixed(1)},${yOf(d.valor).toFixed(1)}`;
    }).join(' ');
    addEl('path', { d: path, fill: 'none', stroke: '#38bdf8', 'stroke-width': 2, 'stroke-linejoin': 'round' });

    const satDates = [];
    if (satellites?.sentinel1?.current?.date) satDates.push({ date: satellites.sentinel1.current.date });
    if (satellites?.sentinel2?.current?.date) satDates.push({ date: satellites.sentinel2.current.date });
    satDates.forEach((sd) => {
      const idx = history.findIndex((d) => d.date === sd.date);
      if (idx >= 0) {
        const x = xOf(idx);
        const y = yOf(history[idx].valor);
        addEl('line', { x1: x, x2: x, y1: padT, y2: padT + plotH, stroke: '#00e5ff', 'stroke-width': 1, 'stroke-dasharray': '2,2', opacity: 0.8 });
        addEl('circle', { cx: x, cy: y, r: 3.2, fill: '#00e5ff', stroke: '#0b111b', 'stroke-width': 1.2 });
      }
    });

    const lastIdx = history.length - 1;
    addEl('circle', { cx: xOf(lastIdx), cy: yOf(history[lastIdx].valor), r: 3.6, fill: '#f8fafc', stroke: '#ef4444', 'stroke-width': 1.5 });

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

    addEl('text', { x: padL, y: H - 3, fill: '#94a3b8', 'font-size': 9.5, 'font-family': 'monospace' }, fmtDayMonth(history[0].date));
    addEl('text', { x: W - padR, y: H - 3, fill: '#e2e8f0', 'font-size': 9.5, 'text-anchor': 'end', 'font-family': 'monospace' }, fmtDayMonth(history[lastIdx].date));
  }

  function clearOverlays() {
    Object.values(state.overlays).forEach((layer) => {
      if (layer && map.hasLayer(layer)) map.removeLayer(layer);
    });
    state.overlays = {};
    if (risingLeafletLayer && map.hasLayer(risingLeafletLayer)) {
      map.removeLayer(risingLeafletLayer);
    }
  }

  function renderSatelliteLayers() {
    clearOverlays();
    const data = state.data;
    if (!data) return;

    const bounds = data.aoi.leaflet_bounds;
    const picked = latestSatelliteSelection(data);
    state.sensor = picked.sensor;
    const sat = picked.scene;

    if (state.aoiRect && map.hasLayer(state.aoiRect)) map.removeLayer(state.aoiRect);
    state.aoiRect = L.rectangle(bounds, {
      color: 'rgba(210, 161, 94, 0.45)',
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
      updateRisingBarUI();
      updateRelief();
      return;
    }

    noSatNotice.classList.add('hidden');
    satControlsWrap.classList.remove('hidden');

    const captureTime = Date.parse(sat.current.datetime);
    const ageDays = Math.floor((Date.now() - captureTime) / 86400000);
    const sensorName = state.sensor === 'sentinel1' ? 'Sentinel-1 Radar' : 'Sentinel-2 Óptico';
    const lagLabel = !Number.isFinite(ageDays) || ageDays < 0
      ? sensorName
      : ageDays === 0 ? `${sensorName} · hoy` : `${sensorName} · hace ${ageDays} d`;
    document.getElementById('satLagBadge').textContent = lagLabel;

    const captureHeight = sat.current.river_height_at_capture_m;
    const deltaH = Number.isFinite(captureHeight) ? data.hydrometry.latest.height_m - captureHeight : null;
    const deltaMsg = deltaH == null
      ? 'Sin lectura diaria del INA para esa fecha.'
      : `<span class="pass-delta-warn">Variación hasta hoy (${fmtShortDate(data.hydrometry.latest.date)}): ${fmtSigned(deltaH)}.</span>`;

    const extraMeta = state.sensor === 'sentinel2'
      ? ` · Nubes: ${fmtNum(sat.current.aoi_cloud_pct, 1)}%`
      : ` · Órbita ${sat.orbit?.relative_orbit ?? '—'}`;

    document.getElementById('satPassDetail').innerHTML =
      `<strong>Última pasada (${sensorName}):</strong> ${fmtLocalTime(sat.current.datetime)} ARG ` +
      `(INA: <strong>${fmtNum(captureHeight)} m</strong>${extraMeta})<br>` +
      `<strong>Referencia normal:</strong> ${fmtShortDate(sat.baseline.date)} (${fmtNum(sat.baseline.river_height_at_capture_m)} m)<br>` +
      deltaMsg;

    const m = sat.metrics || {};
    document.getElementById('areaBase').textContent = `${fmtNum(m.baseline_water_km2, 1)} km²`;
    document.getElementById('areaCurr').textContent = `${fmtNum(m.current_water_km2, 1)} km²`;
    document.getElementById('areaNew').textContent = `+${fmtNum(m.new_flood_km2, 1)} km²`;
    document.getElementById('coverageNote').textContent = Number.isFinite(m.valid_comparison_pct)
      ? `Cobertura comparable: ${fmtNum(m.valid_comparison_pct, 1)}% · cambio neto observado: ${fmtSigned(m.net_change_km2).replace(' m', ' km²')}.`
      : '';

    const hd = activeHydroDynamic(sat);
    const hdCard = document.getElementById('hydroDynamicCard');
    if (hd) {
      const isRec = hd.mode === 'recession';
      const actionWord = isRec ? 'Retracción proyectada' : 'Avance proyectado';
      const refDay = fmtDayMonth(hd.reference_scene_date || sat.current.date);
      const areaSign = isRec ? '−' : '+';
      hdCard.classList.remove('hidden');
      hdCard.classList.toggle('hd-recession', isRec);
      document.getElementById('hdAreaBadge').textContent = `${areaSign}${fmtNum(hd.estimated_area_km2, 1)} km² est.`;
      document.getElementById('hdTitle').textContent =
        `${actionWord} a ${fmtNum(hd.target_height_m)} m (${fmtSigned(hd.delta_m)} desde pasada del ${refDay})`;

      const val = data.hydro_dynamic?.atlas?.validation;
      const valTxt = val ? ` · Validación atlas: precisión ${fmtNum(val.expansion_precision * 100, 0)}%` : '';
      const canopyTxt = hd.canopy_saturated_area_km2 > 0
        ? ` + ${fmtNum(hd.canopy_saturated_area_km2, 1)} km² bajo vegetación (NDMI)`
        : '';
      document.getElementById('hdDetail').textContent =
        `Atlas empírico Sentinel-2 + turbidez NDTI + DEM GLO-30${canopyTxt}${valTxt}.`;
    } else {
      hdCard.classList.add('hidden');
    }

    const cacheBust = `?v=${encodeURIComponent(data.generated_at_utc || '')}`;
    const liveRising = isLiveRisingActive();

    if (liveRising && !reliefView) {
      // Single unified literal water surface directly over crisp Esri imagery
      risingCtrl.renderAtHeight(state.risingHeightM, { style: 'natural' });
      const cLayer = ensureRisingLeafletLayer();
      if (cLayer) {
        cLayer.setBounds(bounds);
        cLayer.addTo(map);
        cLayer.setOpacity(WATER_OPACITY);
      }
      updateRisingBarUI();
      updateRelief();
      return;
    }

    // Fallback (before onset_surface loads or in headless/no-atlas mode): latest observed + literal Phase 2 PNG
    if (!reliefView) {
      const permKey = sat.files?.hybrid_permanent_png ? 'hybrid_permanent_png' : 'permanent_png';
      const floodKey = sat.files?.hybrid_flood_png ? 'hybrid_flood_png' : 'flood_png';
      if (sat.files?.[permKey]) {
        state.overlays.permanent = L.imageOverlay(sat.files[permKey] + cacheBust, bounds, {
          opacity: WATER_OPACITY,
          pane: 'waterPermPane',
        }).addTo(map);
      }
      if (sat.files?.[floodKey]) {
        state.overlays.flood = L.imageOverlay(sat.files[floodKey] + cacheBust, bounds, {
          opacity: WATER_OPACITY,
          pane: 'waterFloodPane',
        }).addTo(map);
      }
      if (hd?.estimated_png) {
        state.overlays.estimated = L.imageOverlay(hd.estimated_png + cacheBust, bounds, {
          opacity: WATER_OPACITY,
          pane: 'waterEstimatedPane',
        }).addTo(map);
      }
    }

    updateRisingBarUI();
    updateRelief();
  }

  // Rising Water timeline controls (measurement-by-measurement playback + slider + Today)
  const risingSliderEl = document.getElementById('risingSlider');
  if (risingSliderEl) {
    risingSliderEl.addEventListener('input', (e) => {
      stopRisingPlayback();
      const val = Number(e.target.value);
      state.risingHeightM = val;
      state.risingManual = true;
      const hist = state.data?.hydrometry?.history_90d || [];
      let matchedDate = null;
      for (let i = hist.length - 1; i >= 0; i--) {
        if (Math.abs(hist[i].valor - val) <= 0.015) {
          matchedDate = hist[i].date;
          break;
        }
      }
      state.risingDate = matchedDate;
      refreshRisingCanvasOnly();
    });
  }

  const btnRisingPlay = document.getElementById('btnRisingPlay');
  if (btnRisingPlay) {
    btnRisingPlay.addEventListener('click', () => {
      if (state.risingPlaying) {
        stopRisingPlayback();
        return;
      }
      const hist = state.data?.hydrometry?.history_90d || [];
      if (!hist.length || !risingCtrl?.isReady()) return;

      let minIdx = 0;
      for (let i = 1; i < hist.length; i++) {
        if (hist[i].valor < hist[minIdx].valor) minIdx = i;
      }
      const startIdx = minIdx < hist.length - 8 ? minIdx : 0;
      const steps = hist.slice(startIdx);
      state.risingPlaying = true;
      state.risingManual = true;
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
        refreshRisingCanvasOnly();
        state.risingPlayIdx++;
        if (state.risingPlayIdx >= steps.length) {
          stopRisingPlayback();
        }
      };
      advance();
      state.risingPlayTimer = setInterval(advance, 160);
    });
  }

  const btnRisingToday = document.getElementById('btnRisingToday');
  if (btnRisingToday) {
    btnRisingToday.addEventListener('click', () => {
      stopRisingPlayback();
      const latest = state.data?.hydrometry?.latest;
      if (!latest) return;
      state.risingHeightM = latest.height_m;
      state.risingDate = latest.date;
      state.risingManual = false;
      refreshRisingCanvasOnly();
    });
  }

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

  // Boot: load parana_status.json and always present the freshest data
  async function boot() {
    try {
      const resp = await fetch(`data/parana_status.json?t=${Date.now()}`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      state.data = data;

      renderHydrometry(data);
      renderSatelliteLayers();
      initRisingSurface(data);
      // Immediately fetch live INA / Prefectura reading (CORS-open) so height & water match Copernicus
      syncLiveInaHydrometry();
    } catch (err) {
      console.error('Error cargando datos del río Paraná:', err);
      document.getElementById('stageBadge').textContent = 'Error de carga';
      document.getElementById('hydroTimestamp').textContent = 'No se pudo cargar data/parana_status.json';
    }
  }

  boot();
  setInterval(() => { if (state.data) renderHydrometry(state.data); }, 60000);
  setInterval(() => { syncLiveInaHydrometry(); }, 5 * 60 * 1000);
  setInterval(async () => {
    try {
      const response = await fetch(`data/parana_status.json?t=${Date.now()}`, { cache: 'no-store' });
      if (!response.ok) return;
      const next = await response.json();
      if (!state.data || Date.parse(next.generated_at_utc) > Date.parse(state.data.generated_at_utc)) {
        state.data = next;
        renderHydrometry(next);
        renderSatelliteLayers();
        initRisingSurface(next);
        syncLiveInaHydrometry();
      }
    } catch (err) { console.warn('No se pudo renovar el reporte:', err); }
  }, 10 * 60 * 1000);
})();
