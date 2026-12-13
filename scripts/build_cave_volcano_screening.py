"""Build a provisional GeoJSON layer and browser map; does not acquire imagery."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCREENING_DIR = ROOT / "benchmarks" / "cave-volcano-screening"
SOURCE = SCREENING_DIR / "candidate_zones.json"
GEOJSON_OUT = SCREENING_DIR / "candidate_zones.geojson"
MAP_OUT = SCREENING_DIR / "candidate_zones_map.html"
EARTH_RADIUS_KM = 6371.0088


def _destination(lat: float, lon: float, distance_km: float, bearing_deg: float) -> list[float]:
    angular_distance = distance_km / EARTH_RADIUS_KM
    bearing = math.radians(bearing_deg)
    lat1 = math.radians(lat)
    lon1 = math.radians(lon)

    lat2 = math.asin(
        math.sin(lat1) * math.cos(angular_distance)
        + math.cos(lat1) * math.sin(angular_distance) * math.cos(bearing)
    )
    lon2 = lon1 + math.atan2(
        math.sin(bearing) * math.sin(angular_distance) * math.cos(lat1),
        math.cos(angular_distance) - math.sin(lat1) * math.sin(lat2),
    )
    normalized_lon = (math.degrees(lon2) + 540.0) % 360.0 - 180.0
    return [normalized_lon, math.degrees(lat2)]


def _zone_feature(zone: dict[str, Any]) -> dict[str, Any]:
    lat = float(zone["center"]["lat"])
    lon = float(zone["center"]["lon"])
    radius_km = float(zone["radius_km"])
    ring = [
        _destination(lat, lon, radius_km, bearing)
        for bearing in range(0, 360, 10)
    ]
    ring.append(ring[0])

    properties = {key: value for key, value in zone.items() if key != "center"}
    properties["center"] = [lon, lat]
    properties["geometry_note"] = "Provisional regional buffer; not a mapped cave or volcanic boundary."
    return {
        "type": "Feature",
        "id": zone["id"],
        "properties": properties,
        "geometry": {"type": "Polygon", "coordinates": [ring]},
    }


def build_geojson(catalog: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "FeatureCollection",
        "name": "ArcheoScope provisional cave-volcano screening zones",
        "metadata": {
            "status": catalog["status"],
            "scan_started": catalog["scan_started"],
            "selection_note": catalog["selection_note"],
            "disappearance_data": catalog["disappearance_data"],
        },
        "features": [_zone_feature(zone) for zone in catalog["zones"]],
    }


def build_map_html(geojson: dict[str, Any]) -> str:
    data = json.dumps(geojson, ensure_ascii=True, separators=(",", ":")).replace("<", "\\u003c")
    return """<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>ArcheoScope - shortlist cuevas y volcanes</title>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
  <style>
    html, body, #map { height: 100%; margin: 0; }
    .notice { position: absolute; z-index: 1000; top: 10px; left: 50px;
      max-width: 520px; padding: 8px 12px; background: white; border: 1px solid #777;
      border-radius: 4px; font: 14px/1.35 sans-serif; }
  </style>
</head>
<body>
  <div class="notice"><b>Shortlist provisional; no se ha ejecutado ningun barrido.</b><br>
  Los circulos son buffers regionales, no contornos de cuevas. Los registros de desapariciones
  no se usan para puntuar ubicaciones.</div>
  <div id="map"></div>
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
  <script>
    const zones = """ + data + """;
    const map = L.map('map').setView([20, 0], 2);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 18,
      attribution: '&copy; OpenStreetMap contributors'
    }).addTo(map);
    const colors = {cave_volcano: '#bd2d28', karst_control: '#2468a2'};
    const layer = L.geoJSON(zones, {
      style: feature => ({
        color: colors[feature.properties.phase] || '#555',
        fillColor: colors[feature.properties.phase] || '#555',
        fillOpacity: 0.18,
        weight: 2
      }),
      onEachFeature: (feature, item) => {
        const p = feature.properties;
        item.bindPopup(
          '<b>' + p.name + '</b><br>' + p.tier + ' | ' + p.phase +
          '<br>Radio provisional: ' + p.radius_km + ' km' +
          '<br>Cueva: ' + p.cave_system +
          '<br><br>' + p.selection_basis +
          '<br><br><i>' + p.remote_sensing_limits + '</i>'
        );
      }
    }).addTo(map);
    map.fitBounds(layer.getBounds().pad(0.12));
  </script>
</body>
</html>
"""


def main() -> None:
    catalog = json.loads(SOURCE.read_text(encoding="utf-8"))
    geojson = build_geojson(catalog)
    GEOJSON_OUT.write_text(json.dumps(geojson, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    MAP_OUT.write_text(build_map_html(geojson), encoding="utf-8")
    print(f"GeoJSON: {GEOJSON_OUT}")
    print(f"Map: {MAP_OUT}")
    print(f"Zones: {len(geojson['features'])}; scan_started={catalog['scan_started']}")


if __name__ == "__main__":
    main()
