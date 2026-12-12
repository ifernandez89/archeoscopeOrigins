"""Modern Infrastructure Exclusion Layer for ArcheoScope Origins.

Evaluates whether a candidate coordinate is confounded by modern human
infrastructure or recent land-use modification using three independent,
transparent evidence streams while ALWAYS preserving raw instrumental measurements:

1. Global 10 m Satellite Land-Cover & Urban Growth (Microsoft Planetary Computer):
   - ESA WorldCover 10 m (2021 v200): built-up (class 50), cropland (class 40),
     permanent water/canals (class 80).
   - Impact Observatory Annual LULC 10 m (2018 vs 2023): built area (class 7),
     crops (class 5), water (class 1), plus 2018->2023 built-up expansion to
     separate modern newly constructed areas from static ancient stonework.
   - Globally uniform and zero crowdsourcing bias across Egypt, Peru, Syria,
     Anatolia, and the Bolivian Altiplano.
2. Satellite anti-signals (raster-derived from Sentinel-2 & Sentinel-1):
   - Active irrigated vegetation in arid biomes (high core NDVI or sharp NDVI
     contrast indicating modern agriculture/parks/canals).
   - Rapid inter-annual surface change (large |delta_2025 - delta_2024| in SWIR
     or SAR backscatter, typical of active quarries, construction, or earthmoving).
3. Optional Vector context (local OSM elements or self-hosted Overpass endpoint):
   - Roads / highways, modern buildings (explicitly exempting tagged historic,
     archaeological_site, ruins, or ancient monuments), quarries, industrial/
     residential/commercial/farmland landuse, canals/drains, railways, power.

Never overwrites or hides raw satellite measurements: returns a transparent
contextual warning, modern_risk_score in [0, 1], and an adjusted priority score.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

logger = logging.getLogger(__name__)

# Optional caller-supplied Overpass endpoints (do not hit overpass-api.de by default)
OVERPASS_ENDPOINTS: Tuple[str, ...] = ()
_OVERPASS_LOCK = threading.Lock()
_LAST_OVERPASS_TS = 0.0

# Tags that indicate an archaeological/historic monument rather than modern buildings
HISTORIC_EXEMPT_KEYS = ("historic", "archaeological_site", "ruins")
HISTORIC_EXEMPT_TOURISM = {"attraction", "museum", "viewpoint"}

MODERN_HIGHWAY_VALUES = {
    "motorway", "trunk", "primary", "secondary", "tertiary",
    "unclassified", "residential", "service", "living_street",
    "motorway_link", "trunk_link", "primary_link", "secondary_link",
}
MODERN_LANDUSE_QUARRY = {"quarry", "landfill", "brownfield", "construction", "industrial"}
MODERN_LANDUSE_URBAN = {"residential", "commercial", "retail", "military", "cemetery"}
MODERN_LANDUSE_AGRI = {"farmland", "farmyard", "orchard", "vineyard", "greenhouse_horticulture", "meadow"}
MODERN_WATERWAY = {"canal", "drain", "ditch"}


@dataclass
class ModernExclusionResult:
    lat: float
    lon: float
    radius_m: float
    modern_risk_score: float
    is_modern_flagged: bool
    flags: List[str] = field(default_factory=list)
    osm_counts: Dict[str, int] = field(default_factory=dict)
    osm_status: str = "not_queried"
    lulc_diagnostics: Dict[str, Any] = field(default_factory=dict)
    satellite_anti_signals: Dict[str, Any] = field(default_factory=dict)
    warning: Optional[str] = None

    def adjust_score(self, raw_score: Optional[float], max_penalty: float = 0.75) -> Optional[float]:
        """Compute priority score adjusted for modern risk while preserving raw_score separately."""
        if raw_score is None or not math.isfinite(raw_score):
            return None
        factor = max(0.0, 1.0 - max_penalty * self.modern_risk_score)
        return round(float(raw_score) * factor, 6)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _is_exempt_historic(tags: Dict[str, Any]) -> bool:
    for key in HISTORIC_EXEMPT_KEYS:
        if tags.get(key):
            return True
    if tags.get("building") in {"ruins", "pyramid", "temple", "shrine"}:
        return True
    if tags.get("tourism") in HISTORIC_EXEMPT_TOURISM and not tags.get("highway"):
        return True
    return False


def classify_osm_elements(elements: List[Dict[str, Any]]) -> Dict[str, int]:
    """Count modern infrastructure categories while exempting mapped historic/archaeological sites."""
    counts = {
        "highways": 0,
        "modern_buildings": 0,
        "quarries_industrial": 0,
        "urban_landuse": 0,
        "farmland": 0,
        "canals_drains": 0,
        "rail_power_infra": 0,
        "exempt_historic": 0,
    }
    for el in elements:
        tags = el.get("tags") or {}
        if not tags:
            continue
        if _is_exempt_historic(tags):
            counts["exempt_historic"] += 1
            continue

        hw = tags.get("highway")
        if hw in MODERN_HIGHWAY_VALUES:
            counts["highways"] += 1
        elif hw == "track" and tags.get("surface") in {"asphalt", "paved", "concrete"}:
            counts["highways"] += 1

        if tags.get("building"):
            counts["modern_buildings"] += 1

        lu = tags.get("landuse")
        if lu in MODERN_LANDUSE_QUARRY or tags.get("man_made") in {"quarry", "works", "wastewater_plant", "silo", "storage_tank"}:
            counts["quarries_industrial"] += 1
        elif lu in MODERN_LANDUSE_URBAN:
            counts["urban_landuse"] += 1
        elif lu in MODERN_LANDUSE_AGRI:
            counts["farmland"] += 1

        if tags.get("waterway") in MODERN_WATERWAY:
            counts["canals_drains"] += 1

        if tags.get("railway") or tags.get("aeroway") or tags.get("power") in {"plant", "substation", "line", "tower"}:
            counts["rail_power_infra"] += 1

    return counts


class ModernInfrastructureExcluder:
    """Evaluates modern human confounding risk via 10 m LULC + satellite anti-signals + optional OSM."""

    def __init__(
        self,
        cache_dir: Optional[Path] = None,
        enable_osm: bool = False,
        osm_endpoints: Optional[Tuple[str, ...]] = None,
        osm_timeout_s: float = 12.0,
        flag_threshold: float = 0.45,
    ):
        self.cache_dir = Path(cache_dir) if cache_dir is not None else None
        self.enable_osm = enable_osm
        self.osm_endpoints = tuple(osm_endpoints) if osm_endpoints is not None else OVERPASS_ENDPOINTS
        self.osm_timeout_s = float(osm_timeout_s)
        self.flag_threshold = float(flag_threshold)

    def _cache_path(self, lat: float, lon: float, radius_m: float) -> Optional[Path]:
        if self.cache_dir is None:
            return None
        key = f"{lat:.5f}_{lon:.5f}_{int(round(radius_m))}"
        digest = hashlib.sha256(key.encode("utf8")).hexdigest()[:16]
        return self.cache_dir / f"osm_{digest}.json"

    def fetch_osm_elements(self, lat: float, lon: float, radius_m: float = 150.0) -> Tuple[List[Dict[str, Any]], str]:
        """Query Overpass API around (lat, lon) with local disk caching."""
        if not self.enable_osm:
            return [], "disabled"

        cpath = self._cache_path(lat, lon, radius_m)
        if cpath and cpath.exists():
            try:
                cached = json.loads(cpath.read_text(encoding="utf8"))
                return cached.get("elements", []), "cached"
            except Exception:
                pass

        r = int(round(radius_m))
        query = (
            f"[out:json][timeout:{int(self.osm_timeout_s)}];("
            f'way["highway"](around:{r},{lat:.6f},{lon:.6f});'
            f'way["building"](around:{r},{lat:.6f},{lon:.6f});'
            f'way["landuse"](around:{r},{lat:.6f},{lon:.6f});'
            f'relation["landuse"](around:{r},{lat:.6f},{lon:.6f});'
            f'way["waterway"~"canal|drain|ditch"](around:{r},{lat:.6f},{lon:.6f});'
            f'way["railway"](around:{r},{lat:.6f},{lon:.6f});'
            f'way["power"](around:{r},{lat:.6f},{lon:.6f});'
            f'node["man_made"~"works|quarry|storage_tank|silo"](around:{r},{lat:.6f},{lon:.6f});'
            f'way["man_made"~"works|quarry|storage_tank|silo"](around:{r},{lat:.6f},{lon:.6f});'
            ");out tags;"
        )

        global _LAST_OVERPASS_TS
        if not self.osm_endpoints:
            return [], "no_endpoint_configured"

        last_err = "unavailable"
        for endpoint in self.osm_endpoints:
            try:
                with _OVERPASS_LOCK:
                    wait = 0.55 - (time.monotonic() - _LAST_OVERPASS_TS)
                    if wait > 0:
                        time.sleep(wait)
                    resp = requests.post(endpoint, data={"data": query}, timeout=self.osm_timeout_s)
                    _LAST_OVERPASS_TS = time.monotonic()
                if resp.status_code == 200:
                    payload = resp.json()
                    if payload.get("error") or (payload.get("remark") and not payload.get("elements")):
                        last_err = f"api_error:{str(payload.get('error') or payload.get('remark'))[:80]}"
                        continue
                    elements = payload.get("elements", [])
                    if cpath:
                        cpath.parent.mkdir(parents=True, exist_ok=True)
                        cpath.write_text(
                            json.dumps({"lat": lat, "lon": lon, "radius_m": radius_m, "elements": elements}),
                            encoding="utf8",
                        )
                    return elements, "live_ok"
                last_err = f"http_{resp.status_code}"
            except Exception as exc:
                last_err = type(exc).__name__

        return [], f"error:{last_err}"

    def evaluate(
        self,
        lat: float,
        lon: float,
        radius_m: float = 150.0,
        satellite_features: Optional[Dict[str, Any]] = None,
        lulc_features: Optional[Dict[str, Any]] = None,
        osm_elements_override: Optional[List[Dict[str, Any]]] = None,
    ) -> ModernExclusionResult:
        """Compute modern confounding risk score from 10 m LULC + satellite anti-signals + optional OSM."""
        flags: List[str] = []
        risk = 0.0

        # 1. Global 10 m Satellite Land-Cover & 2018->2023 Urban Growth (ESA WorldCover + IO-LULC)
        lulc = lulc_features or {}
        lulc_diag: Dict[str, Any] = {}
        esa_built = lulc.get("esa_built_frac")
        io_built_23 = lulc.get("io_built_2023_frac")
        io_built_18 = lulc.get("io_built_2018_frac")
        esa_crop = lulc.get("esa_cropland_frac")
        io_crop_23 = lulc.get("io_crops_2023_frac")
        esa_water = lulc.get("esa_water_frac")
        io_water_23 = lulc.get("io_water_2023_frac")

        for k in (
            "esa_built_frac", "esa_cropland_frac", "esa_water_frac",
            "io_built_2018_frac", "io_built_2023_frac", "io_built_growth_frac",
            "io_crops_2023_frac", "io_water_2023_frac", "lulc_status",
        ):
            if k in lulc and lulc[k] is not None:
                lulc_diag[k] = round(float(lulc[k]), 4) if isinstance(lulc[k], (int, float)) else lulc[k]

        built_vals = [float(v) for v in (esa_built, io_built_23) if isinstance(v, (int, float)) and math.isfinite(v)]
        if built_vals:
            built_consensus = sum(built_vals) / len(built_vals)
            lulc_diag["built_consensus_frac"] = round(built_consensus, 4)
            if built_consensus >= 0.35 or max(built_vals) >= 0.55:
                risk += 0.55
                flags.append("lulc_dense_built_up")
            elif built_consensus >= 0.15 or max(built_vals) >= 0.30:
                risk += 0.30
                flags.append("lulc_moderate_built_up")

        if isinstance(io_built_23, (int, float)) and isinstance(io_built_18, (int, float)):
            if math.isfinite(io_built_23) and math.isfinite(io_built_18):
                built_growth = float(io_built_23) - float(io_built_18)
                lulc_diag["io_built_growth_frac"] = round(built_growth, 4)
                if built_growth >= 0.10:
                    risk += 0.65
                    flags.append("lulc_recent_construction_2018_2023")

        crop_vals = [float(v) for v in (esa_crop, io_crop_23) if isinstance(v, (int, float)) and math.isfinite(v)]
        if crop_vals:
            crop_max = max(crop_vals)
            lulc_diag["cropland_max_frac"] = round(crop_max, 4)
            if crop_max >= 0.25:
                risk += 0.55
                flags.append("lulc_modern_cropland")
            elif crop_max >= 0.10:
                risk += 0.30
                flags.append("lulc_partial_cropland")

        water_vals = [float(v) for v in (esa_water, io_water_23) if isinstance(v, (int, float)) and math.isfinite(v)]
        if water_vals:
            water_max = max(water_vals)
            lulc_diag["water_max_frac"] = round(water_max, 4)
            if water_max >= 0.15:
                risk += 0.45
                flags.append("lulc_modern_water_canal")

        # 2. Optional OpenStreetMap vector checks
        if osm_elements_override is not None:
            elements, osm_status = osm_elements_override, "override"
        else:
            elements, osm_status = self.fetch_osm_elements(lat, lon, radius_m=radius_m)

        counts = classify_osm_elements(elements)
        if counts["quarries_industrial"] > 0:
            risk += 0.65
            flags.append("osm_quarry_or_industrial")
        if counts["highways"] > 0:
            risk += 0.45 if counts["highways"] >= 2 else 0.35
            flags.append("osm_modern_highway")
        if counts["modern_buildings"] > 0:
            risk += 0.50 if counts["modern_buildings"] >= 3 else 0.30
            flags.append("osm_modern_buildings")
        if counts["urban_landuse"] > 0:
            risk += 0.45
            flags.append("osm_urban_landuse")
        if counts["farmland"] > 0:
            risk += 0.45
            flags.append("osm_modern_farmland")
        if counts["canals_drains"] > 0:
            risk += 0.40
            flags.append("osm_modern_canal_or_drain")
        if counts["rail_power_infra"] > 0:
            risk += 0.35
            flags.append("osm_rail_or_power")

        # 2. Satellite anti-signals (work even when OSM is sparse or offline)
        sat = satellite_features or {}
        sat_diag: Dict[str, Any] = {}

        # Active modern agriculture / irrigated vegetation in arid/semi-arid settings
        ndvi_core = sat.get("ndvi_core")
        ndvi_delta = sat.get("ndvi")
        if isinstance(ndvi_core, (int, float)) and math.isfinite(ndvi_core):
            sat_diag["ndvi_core"] = round(float(ndvi_core), 4)
            if ndvi_core >= 0.28:
                risk += 0.55
                flags.append("sat_active_vegetation_irrigation")
            elif ndvi_core >= 0.20:
                risk += 0.25
                flags.append("sat_moderate_vegetation")
        if isinstance(ndvi_delta, (int, float)) and math.isfinite(ndvi_delta):
            sat_diag["ndvi_delta"] = round(float(ndvi_delta), 4)
            if abs(ndvi_delta) >= 0.14:
                risk += 0.35
                flags.append("sat_sharp_vegetation_boundary")

        # Rapid inter-annual change (quarry excavation, new road, construction between 2024 and 2025)
        b11_24, b11_25 = sat.get("B11_2024"), sat.get("B11_2025")
        if all(isinstance(v, (int, float)) and math.isfinite(v) for v in (b11_24, b11_25)):
            b11_jump = abs(float(b11_25) - float(b11_24))
            sat_diag["b11_interannual_jump"] = round(b11_jump, 2)
            if b11_jump >= 350.0:
                risk += 0.40
                flags.append("sat_rapid_swir_earthmoving")

        vv_24, vv_25 = sat.get("sar_vv_db_2024"), sat.get("sar_vv_db_2025")
        if all(isinstance(v, (int, float)) and math.isfinite(v) for v in (vv_24, vv_25)):
            vv_jump = abs(float(vv_25) - float(vv_24))
            sat_diag["vv_interannual_jump_db"] = round(vv_jump, 3)
            if vv_jump >= 2.5:
                risk += 0.35
                flags.append("sat_rapid_sar_change")

        # If mapped historic monument is explicitly present without heavy modern quarry/farmland/canal, soften urban-road bleed
        if counts["exempt_historic"] > 0 and not any(
            f in flags for f in ("osm_quarry_or_industrial", "osm_modern_farmland", "osm_modern_canal_or_drain", "sat_active_vegetation_irrigation")
        ):
            risk *= 0.45
            flags.append("context_mapped_historic_site_present")

        risk = round(min(1.0, max(0.0, risk)), 4)
        flagged = risk >= self.flag_threshold
        warning = (
            f"Riesgo de confusor moderno ({risk:.2f}): {', '.join(flags)}"
            if flagged
            else None
        )

        return ModernExclusionResult(
            lat=lat,
            lon=lon,
            radius_m=radius_m,
            modern_risk_score=risk,
            is_modern_flagged=flagged,
            flags=flags,
            osm_counts=counts,
            osm_status=osm_status,
            lulc_diagnostics=lulc_diag,
            satellite_anti_signals=sat_diag,
            warning=warning,
        )
