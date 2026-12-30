"""Persist complete, date-labelled satellite comparisons across static deployments."""
import copy
import hashlib
import json
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

SENSORS = ("sentinel1", "sentinel2")
LIMIT = 8
ARG_TZ = ZoneInfo("America/Argentina/Buenos_Aires")


def load_archive(out_dir):
    path = out_dir / "parana_status.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    archive = {}
    for sensor in SENSORS:
        items = data.get("satellite_history", {}).get(sensor, [])
        archive[sensor] = [
            item for item in items if item.get("files") and all(
                (out_dir / file.removeprefix("data/")).is_file()
                for file in item["files"].values()
            )
        ]
    return archive


def preserve_snapshot(out_dir, tmp_dir, archive, sensor, meta):
    snapshot = copy.deepcopy(meta)
    key = hashlib.sha256(
        (meta["current"]["item_id"] + "|" + meta["baseline"]["item_id"]).encode()
    ).hexdigest()[:20]
    dest = out_dir / "scenes" / sensor / key
    files = snapshot["files"]
    if not files or not all((tmp_dir / Path(file).name).is_file() for file in files.values()):
        raise ValueError("Incomplete satellite comparison")
    # A complete comparison is immutable. Stage new files before publishing.
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not all((dest / Path(file).name).is_file() for file in files.values()):
        with tempfile.TemporaryDirectory(dir=dest.parent) as staging:
            staged = Path(staging) / "snapshot"
            staged.mkdir()
            for file in files.values():
                shutil.copy2(tmp_dir / Path(file).name, staged / Path(file).name)
            if dest.exists():
                shutil.rmtree(dest)
            staged.rename(dest)
    else:
        existing = next((item for item in archive[sensor] if item.get("snapshot_id") == key), None)
        if existing:
            return
    for name, file in files.items():
        target = dest / Path(file).name
        files[name] = "data/" + target.relative_to(out_dir).as_posix()
    snapshot["snapshot_id"] = key
    # One comparison per current scene; replace its baseline if reprocessed.
    archive[sensor] = [snapshot] + [
        old for old in archive[sensor] if old["current"]["item_id"] != meta["current"]["item_id"]
    ]


def refresh_archive(out_dir, archive, latest, by_date):
    for sensor, items in archive.items():
        items.sort(key=lambda item: item["current"]["datetime"], reverse=True)
        archive[sensor] = items[:LIMIT]
        for item in archive[sensor]:
            for phase in ("current", "baseline"):
                scene = item[phase]
                date = datetime.fromisoformat(scene["datetime"].replace("Z", "+00:00")).astimezone(ARG_TZ).date().isoformat()
                if date in by_date:
                    scene["river_height_at_capture_m"] = by_date[date]
                scene["river_height_date"] = date
            h = item["current"].get("river_height_at_capture_m")
            item["current"]["delta_vs_latest_m"] = round(latest["height_m"] - h, 2) if h is not None else None
        keep = {item["snapshot_id"] for item in archive[sensor]}
        folder = out_dir / "scenes" / sensor
        if folder.exists():
            for directory in folder.iterdir():
                if directory.is_dir() and directory.name not in keep:
                    shutil.rmtree(directory)
    return archive
