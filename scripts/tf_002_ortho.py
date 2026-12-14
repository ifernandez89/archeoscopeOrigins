"""Request PNOA orthophotos for manual checks. Cache locally."""
import requests
import spatial_engine as se
from tf_002 import CACHE, OUT, SITE, CRS

if __name__ == "__main__":
    for feature in se.read_json(OUT/"review.geojson")["features"]:
        rank = feature["properties"]["rank"]
        lon, lat = feature["geometry"]["coordinates"]
        x, y = se.to_utm_centers({"p": [lat, lon]}, CRS)["p"]
        path = CACHE/SITE/f"ortho{rank}.jpg"
        params = dict(service="WMS", version="1.1.1", request="GetMap",
                      layers="OI.OrthoimageCoverage", styles="", srs=CRS,
                      bbox=f"{x-200},{y-200},{x+200},{y+200}",
                      width=512, height=512, format="image/jpeg")
        response = requests.get("https://www.ign.es/wms-inspire/pnoa-ma", params=params, timeout=25)
        if not response.content.startswith(b"\xff\xd8"):
            print(response.status_code, response.text[:300])
            break
        path.write_bytes(response.content)
        print(rank, flush=True)
