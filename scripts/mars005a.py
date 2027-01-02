"""MARS-005A · Rigid (4-DOF) digitization & projection of Erol Torun's D&M Pyramid reconstruction
(Hancock p. 211 / p. 209) onto Mars Express HRSC 12.5 m orthoimage & 50 m DEM.

Follows pre-registered benchmarks/mars005/protocol.md strictly:
- 4-DOF rigid similarity registration (translation, rotation, uniform scale — preserves all Torun angles)
- Primary fit on the 3 unmistakable physical corners (Apex, V4 SW corner, V3 SE corner) + sensitivity 4-point fit (+ V1 North nose)
- Direct HRSC DEM elevation-ridge & slope-break correlation along Torun's 5 radial ridges and 5 base edges
  tested against all 360 rigid rotations (0..359 deg) of the exact same pentagon
- Exact 1-to-1 bearing comparison of Torun's digitized front 3 edges against Face (summit & teardrop), City Square, Tholus
- Direct recalibration of CLM-12 equidistance using the actual Face 'teardrop' feature on HRSC 12.5 m.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image
from scipy import ndimage as nd

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"
OUT = BENCH / "mars005"
OUT.mkdir(parents=True, exist_ok=True)

HRSC_SCALE = 1185.42760773333
HRSC_SHA256 = "1ff3bac8af184551238869ec0125916c7d7941cce9829925a1cfcc182006f0e1"
DIAM_MARS_EQ_KM = 6792.0
ARCMIN_19_5_KM = (19.5 / 60.0) * (2.0 * np.pi * 3396.19 / 360.0)
POLAR_1_360_KM = 6752.4 / 360.0


def latlon_to_hrsc_ij(lat: float, lon: float) -> tuple[float, float]:
    j = 478.8 + (lon + 10.0) * HRSC_SCALE * np.cos(np.radians(lat))
    i = 51627.3 - lat * HRSC_SCALE
    return float(i), float(j)


def hrsc_ij_to_latlon(i: float, j: float) -> dict[str, float]:
    lat = (51627.3 - i) / HRSC_SCALE
    lon = (j - 478.8) / (HRSC_SCALE * np.cos(np.radians(lat))) - 10.0
    return {"lat": float(lat), "lon": float(lon)}


def spherical_geometry(a: dict[str, float], b: dict[str, float]) -> dict[str, float]:
    lat1, lat2 = np.radians([a["lat"], b["lat"]])
    dl = np.radians(b["lon"] - a["lon"])
    hav = np.sin((lat2 - lat1) / 2.0) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dl / 2.0) ** 2
    km = float(DIAM_MARS_EQ_KM * np.arcsin(np.sqrt(np.clip(hav, 0.0, 1.0))))
    brg = float(
        np.degrees(
            np.arctan2(
                np.sin(dl) * np.cos(lat2),
                np.cos(lat1) * np.sin(lat2) - np.sin(lat1) * np.cos(lat2) * np.cos(dl),
            )
        )
        % 360.0
    )
    return {"km": km, "bearing": brg}


def ang_diff_signed(a: float, b: float) -> float:
    return float((a - b + 180.0) % 360.0 - 180.0)


def ang_diff_abs(a: float, b: float) -> float:
    return abs(ang_diff_signed(a, b))


def fit_similarity_2d(src_xy: np.ndarray, dst_xy: np.ndarray) -> dict:
    """Exact closed-form 4-DOF 2D rigid similarity transform (Umeyama/Kabsch, no reflection, no shear)."""
    src_mean = src_xy.mean(axis=0)
    dst_mean = dst_xy.mean(axis=0)
    X = src_xy - src_mean
    Y = dst_xy - dst_mean
    # Solve min || s * R * X_i - Y_i ||^2 where R is 2x2 rotation
    # Let a = s*cos(th), b = s*sin(th); x' = a*x - b*y, y' = b*x + a*y
    denom = float(np.sum(X[:, 0] ** 2 + X[:, 1] ** 2))
    a = float(np.sum(X[:, 0] * Y[:, 0] + X[:, 1] * Y[:, 1]) / denom)
    b = float(np.sum(X[:, 0] * Y[:, 1] - X[:, 1] * Y[:, 0]) / denom)
    scale = float(np.hypot(a, b))
    rot_rad = float(np.arctan2(b, a))
    R = np.array([[np.cos(rot_rad), -np.sin(rot_rad)], [np.sin(rot_rad), np.cos(rot_rad)]])
    t = dst_mean - scale * (src_mean @ R.T)
    pred = scale * (src_xy @ R.T) + t
    residuals = np.linalg.norm(pred - dst_xy, axis=1)
    return {
        "scale": scale,
        "rotation_deg": float(np.degrees(rot_rad)),
        "translation": t.tolist(),
        "R": R,
        "t": t,
        "rms": float(np.sqrt(np.mean(residuals ** 2))),
        "per_point_err": residuals.tolist(),
    }


def apply_sim(pts_xy: np.ndarray, sim: dict) -> np.ndarray:
    return sim["scale"] * (pts_xy @ sim["R"].T) + sim["t"]


def line_profile_score(grid: np.ndarray, p0_ij: tuple[float, float], p1_ij: tuple[float, float], n_samples: int = 80) -> float:
    ts = np.linspace(0.08, 0.92, n_samples)
    ii = p0_ij[0] + ts * (p1_ij[0] - p0_ij[0])
    jj = p0_ij[1] + ts * (p1_ij[1] - p0_ij[1])
    vals = nd.map_coordinates(grid, [ii, jj], order=1, mode="nearest")
    return float(np.mean(vals))


def compute_internal_angles(nodes: dict[str, np.ndarray]) -> dict[str, float]:
    """Compute Torun's labeled angles from p.211 directly from digitized/projected coordinates."""
    def vec(p, q):
        return q - p

    def angle_between(u, v):
        c = np.dot(u, v) / (np.linalg.norm(u) * np.linalg.norm(v))
        return float(np.degrees(np.arccos(np.clip(c, -1.0, 1.0))))

    O = nodes["Apex"]
    V1, V2, V3, V4, V5 = nodes["V1_North"], nodes["V2_East"], nodes["V3_SE"], nodes["V4_SW"], nodes["V5_NW"]
    return {
        "angle_A_V1_O_V2_deg": round(angle_between(vec(O, V1), vec(O, V2)), 2),       # Torun: 60° (pi/3)
        "angle_left_V1_O_V5_deg": round(angle_between(vec(O, V1), vec(O, V5)), 2),    # Torun: 60° (pi/3)
        "angle_B_V5_O_V2_deg": round(angle_between(vec(O, V5), vec(O, V2)), 2),       # Torun: 120° (2pi/3)
        "angle_C_V2_O_V3_deg": round(angle_between(vec(O, V2), vec(O, V3)), 2),       # Torun: ~84.8°
        "angle_D_V4_O_V5_deg": round(angle_between(vec(O, V4), vec(O, V5)), 2),       # Torun: ~84.8°
        "angle_E_V4_O_V3_deg": round(angle_between(vec(O, V4), vec(O, V3)), 2),       # Torun: ~70.4°
        "angle_F_V1_V2_V3_deg": round(angle_between(vec(V2, V1), vec(V2, V3)), 2),    # Torun: outer E corner
        "angle_G_V5_V4_O_deg": round(angle_between(vec(V4, V5), vec(V4, O)), 2),      # Torun: SW left
        "angle_H_O_V4_V3_deg": round(angle_between(vec(V4, O), vec(V4, V3)), 2),      # Torun: SW base
    }


def main() -> None:
    raw = (BENCH / "mars002/h3253_0000_da4.img").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == HRSC_SHA256
    dem = np.frombuffer(raw, dtype=">i2", offset=7 * 3172).reshape(7141, 1586).astype(float)
    dem[dem == -32768] = np.nan
    ortho = np.fromfile(BENCH / "mars002/nd4.bin", "uint8").reshape(3500, 6344)
    m4 = json.loads((BENCH / "mars004/results.json").read_text(encoding="utf-8"))

    # ── 1. Digitized Torun p.211 nodes (pixels in cropped p.211 guide: x right, y down) ──
    # Verified directly on cache/mars005_digitize/digitize_torun_dm.png (grid 50 px)
    torun_px = {
        "Apex": np.array([205.0, 258.0]),       # Central intersection of all 5 internal ridges
        "V1_North": np.array([231.0, 83.0]),    # Top "Flattened Buttress" apex
        "V2_East": np.array([359.0, 189.0]),    # Right corner (angle F)
        "V3_SE": np.array([279.0, 400.0]),      # Bottom-right corner of SW/S triangular face
        "V4_SW": np.array([105.0, 383.0]),      # Bottom-left corner (angles G, H)
        "V5_NW": np.array([85.0, 146.0]),       # Top-left corner (19.5° reference)
    }
    # Torun's dashed parallel line ("40.893°N" / "TAN 40.89=e/pi") in p.211:
    # runs from (35, 144) to (552, 151) -> clockwise tilt of +0.78 deg relative to image horizontal!
    parallel_tilt_deg = float(np.degrees(np.arctan2(151.0 - 144.0, 552.0 - 35.0)))

    # Physical landmark coordinates observed directly on HRSC 12.5m orthoimage (DA4 col j, row i):
    # Verified on cache/mars005_digitize/digitize_torun_dm.png right panel (North UP, 50m/DA4 px)
    hrsc_anchor_ji = {
        "Apex": np.array([897.0, 3732.0]),      # Sharp pyramidal central peak where bright SW face meets ridge
        "V4_SW": np.array([863.0, 3770.0]),     # Unmistakable sharp SW basal corner of bright triangular face
        "V3_SE": np.array([913.0, 3772.0]),     # Unmistakable sharp SE basal corner of bright triangular face
        "V1_North": np.array([901.0, 3684.0]),  # Northern elongated nose/buttress tip (for 4-pt sensitivity check)
    }

    # Primary pre-registered 3-point rigid similarity fit (Apex, V4_SW, V3_SE — the 3 sharpest physical corners!)
    keys_3 = ["Apex", "V4_SW", "V3_SE"]
    sim_3pt = fit_similarity_2d(
        np.array([torun_px[k] for k in keys_3]),
        np.array([hrsc_anchor_ji[k] for k in keys_3]),
    )
    # Sensitivity 4-point fit adding V1_North
    keys_4 = ["Apex", "V4_SW", "V3_SE", "V1_North"]
    sim_4pt = fit_similarity_2d(
        np.array([torun_px[k] for k in keys_4]),
        np.array([hrsc_anchor_ji[k] for k in keys_4]),
    )

    # Project all 6 Torun vertices onto HRSC DA4 (j, i) & (lat, lon) under both 3-pt and 4-pt rigid fits
    fits = {}
    for fname, sim in [("rigid_3pt_SW_face", sim_3pt), ("rigid_4pt_with_North", sim_4pt)]:
        proj_ji = {k: apply_sim(v[None, :], sim)[0] for k, v in torun_px.items()}
        proj_ll = {k: hrsc_ij_to_latlon(float(v[1]), float(v[0])) for k, v in proj_ji.items()}

        # Compute aspect ratio of Torun's projected polygon (bounding box along symmetry axis Apex->V1)
        poly_km = np.array([proj_ji[k] for k in ["V1_North", "V2_East", "V3_SE", "V4_SW", "V5_NW"]]) * 0.05
        # Symmetry axis unit vector (Apex -> V1)
        axis_v = proj_ji["V1_North"] - proj_ji["Apex"]
        axis_u = axis_v / np.linalg.norm(axis_v)
        perp_u = np.array([-axis_u[1], axis_u[0]])
        len_km = float(np.ptp(poly_km @ axis_u))
        wid_km = float(np.ptp(poly_km @ perp_u))

        # Exact geodesic bearings of Torun's 5 radial ridges from projected Apex
        ridge_brgs = {}
        for vk in ["V1_North", "V2_East", "V3_SE", "V4_SW", "V5_NW"]:
            g = spherical_geometry(proj_ll["Apex"], proj_ll[vk])
            ridge_brgs[vk] = {"bearing_deg": round(g["bearing"], 2), "length_km": round(g["km"], 3)}

        # Strict 1-to-1 bearing test against Face (summit & teardrop), City Square, Tholus
        face_summit = m4["landmarks"]["Face_targets"]["Face_S002_summit"]
        # Actual Face "teardrop" digitized on HRSC 12.5m east cheek/flank (DA4 row 3328, col 976)
        face_teardrop = hrsc_ij_to_latlon(3328.0, 976.0)
        city_sq = m4["landmarks"]["City_targets"]["CitySquare_HRSC_12m"]
        tholus = {"lat": m4["landmarks"]["Tholus"]["lat"], "lon": m4["landmarks"]["Tholus"]["lon"]}

        g_face = spherical_geometry(proj_ll["Apex"], face_summit)
        g_tear = spherical_geometry(proj_ll["Apex"], face_teardrop)
        g_city = spherical_geometry(proj_ll["Apex"], city_sq)
        g_thol = spherical_geometry(proj_ll["Apex"], tholus)

        one_to_one = {
            "V1_North_to_Face_summit": {
                "torun_ridge_deg": ridge_brgs["V1_North"]["bearing_deg"],
                "target_bearing_deg": round(g_face["bearing"], 2),
                "signed_err_deg": round(ang_diff_signed(ridge_brgs["V1_North"]["bearing_deg"], g_face["bearing"]), 2),
                "abs_err_deg": round(ang_diff_abs(ridge_brgs["V1_North"]["bearing_deg"], g_face["bearing"]), 2),
            },
            "V1_North_to_Face_teardrop": {
                "torun_ridge_deg": ridge_brgs["V1_North"]["bearing_deg"],
                "target_bearing_deg": round(g_tear["bearing"], 2),
                "signed_err_deg": round(ang_diff_signed(ridge_brgs["V1_North"]["bearing_deg"], g_tear["bearing"]), 2),
                "abs_err_deg": round(ang_diff_abs(ridge_brgs["V1_North"]["bearing_deg"], g_tear["bearing"]), 2),
            },
            "V5_NW_to_CitySquare": {
                "torun_ridge_deg": ridge_brgs["V5_NW"]["bearing_deg"],
                "target_bearing_deg": round(g_city["bearing"], 2),
                "signed_err_deg": round(ang_diff_signed(ridge_brgs["V5_NW"]["bearing_deg"], g_city["bearing"]), 2),
                "abs_err_deg": round(ang_diff_abs(ridge_brgs["V5_NW"]["bearing_deg"], g_city["bearing"]), 2),
            },
            "V2_East_to_Tholus": {
                "torun_ridge_deg": ridge_brgs["V2_East"]["bearing_deg"],
                "target_bearing_deg": round(g_thol["bearing"], 2),
                "signed_err_deg": round(ang_diff_signed(ridge_brgs["V2_East"]["bearing_deg"], g_thol["bearing"]), 2),
                "abs_err_deg": round(ang_diff_abs(ridge_brgs["V2_East"]["bearing_deg"], g_thol["bearing"]), 2),
            },
        }
        max_3edge_err = max(
            one_to_one["V1_North_to_Face_teardrop"]["abs_err_deg"],
            one_to_one["V5_NW_to_CitySquare"]["abs_err_deg"],
            one_to_one["V2_East_to_Tholus"]["abs_err_deg"],
        )

        fits[fname] = {
            "rms_m": round(sim["rms"] * 50.0, 1),
            "per_anchor_err_m": [round(e * 50.0, 1) for e in sim["per_point_err"]],
            "rotation_deg": round(sim["rotation_deg"], 2),
            "scale_m_per_px": round(sim["scale"] * 50.0, 3),
            "projected_vertices_da4_ji": {k: [round(float(v[0]), 2), round(float(v[1]), 2)] for k, v in proj_ji.items()},
            "projected_vertices_latlon": proj_ll,
            "polygon_length_km": round(len_km, 3),
            "polygon_width_km": round(wid_km, 3),
            "polygon_aspect_ratio": round(max(len_km, wid_km) / min(len_km, wid_km), 3),
            "internal_angles": compute_internal_angles(proj_ji),
            "ridge_bearings": ridge_brgs,
            "one_to_one_alignment": one_to_one,
            "max_3edge_err_to_targets_deg": round(max_3edge_err, 2),
            "cardinal_offset_V1_axis_deg": round(min(ridge_brgs["V1_North"]["bearing_deg"], 360.0 - ridge_brgs["V1_North"]["bearing_deg"]), 2),
        }

    # ── 2. Direct 3D Topographic Validation of Torun's 5 Ridges & 5 Base Edges on HRSC 50m DEM ──
    # Extract local HRSC 50m DEM patch around Apex (181x181 = 9x9 km)
    prim = fits["rigid_3pt_SW_face"]
    ap_j, ap_i = prim["projected_vertices_da4_ji"]["Apex"]
    half = 90
    ci, cj = int(round(ap_i)), int(round(ap_j))
    patch = dem[ci - half : ci + half + 1, cj - half : cj + half + 1]
    yy, xx = np.mgrid[-half : half + 1, -half : half + 1]
    dd = np.hypot(xx, yy) * 50.0
    base = float(np.median(patch[(dd >= 2200) & (dd <= 3500)]))
    rel = patch - base
    # Compute local ridge enhancement (negative tangential curvature / positive height residual over annulus)
    # and terrain gradient magnitude (slope) for base-edge break-of-slope scoring
    gy, gx = np.gradient(rel, 50.0)
    slope = np.hypot(gx, gy)
    # Normalize radial elevation relative to concentric ring mean so high ridges score > 0 and collapsed valleys < 0
    ring_bins = np.clip((dd / 100.0).astype(int), 0, 50)
    ring_norm = np.zeros_like(rel)
    for b in range(51):
        mask = ring_bins == b
        if mask.sum() > 5:
            mu = rel[mask].mean()
            sd = max(rel[mask].std(), 1.0)
            ring_norm[mask] = (rel[mask] - mu) / sd

    # Also compute per-edge and per-ridge score for Torun's exact projected polygon AND 360 rigid rotations!
    v_order = ["V1_North", "V2_East", "V3_SE", "V4_SW", "V5_NW"]
    ap_local = np.array([ap_i - (ci - half), ap_j - (cj - half)])  # (row, col)
    verts_local = {
        k: np.array([prim["projected_vertices_da4_ji"][k][1] - (ci - half), prim["projected_vertices_da4_ji"][k][0] - (cj - half)])
        for k in v_order
    }

    per_ridge_z = {}
    for k in v_order:
        # Score normalized ridge excess along Apex -> V_k
        per_ridge_z[k] = round(line_profile_score(ring_norm, tuple(ap_local), tuple(verts_local[k])), 3)

    per_base_edge_slope = {}
    for idx in range(5):
        k1, k2 = v_order[idx], v_order[(idx + 1) % 5]
        per_base_edge_slope[f"{k1}->{k2}"] = round(line_profile_score(slope, tuple(verts_local[k1]), tuple(verts_local[k2])), 4)

    # 360-degree rigid rotation test of Torun's entire 5-ridge & 5-edge skeleton around projected Apex
    rot_ridge_scores = []
    rot_base_scores = []
    for deg in range(360):
        th = np.radians(deg)
        c, s = np.cos(th), np.sin(th)
        R_rc = np.array([[c, -s], [s, c]])
        rv = {k: ap_local + (verts_local[k] - ap_local) @ R_rc.T for k in v_order}
        r_sc = np.mean([line_profile_score(ring_norm, tuple(ap_local), tuple(rv[k]), 45) for k in v_order])
        e_sc = np.mean([line_profile_score(slope, tuple(rv[v_order[i]]), tuple(rv[v_order[(i + 1) % 5]]), 45) for i in range(5)])
        rot_ridge_scores.append(float(r_sc))
        rot_base_scores.append(float(e_sc))

    rot_ridge_arr = np.array(rot_ridge_scores)
    rot_base_arr = np.array(rot_base_scores)
    # Also compute score of just the SW triangular face (V4->V3 base + V4 & V3 ridges) vs the NE collapsed half (V1, V2, V5)!
    sw_ridges_mean = float(np.mean([per_ridge_z["V3_SE"], per_ridge_z["V4_SW"]]))
    front3_ridges_mean = float(np.mean([per_ridge_z["V1_North"], per_ridge_z["V2_East"], per_ridge_z["V5_NW"]]))

    topo_validation = {
        "per_ridge_radial_excess_zscore": per_ridge_z,
        "sw_2_ridges_mean_z": round(sw_ridges_mean, 3),
        "front_3_ridges_mean_z": round(front3_ridges_mean, 3),
        "all_5_ridges_mean_z_at_0deg": round(float(rot_ridge_arr[0]), 3),
        "rotation_360_ridges_rank": int(1 + np.sum(rot_ridge_arr > rot_ridge_arr[0])),
        "rotation_360_ridges_p": round(float(np.mean(rot_ridge_arr >= rot_ridge_arr[0])), 4),
        "rotation_360_ridges_best_deg": int(np.argmax(rot_ridge_arr)),
        "per_base_edge_mean_slope": per_base_edge_slope,
        "all_5_base_edges_mean_slope_at_0deg": round(float(rot_base_arr[0]), 4),
        "rotation_360_base_rank": int(1 + np.sum(rot_base_arr > rot_base_arr[0])),
        "rotation_360_base_p": round(float(np.mean(rot_base_arr >= rot_base_arr[0])), 4),
        "note": "Positive ridge z-score means the line follows elevated terrain above its radial ring; negative means it crosses eroded lows/depressions.",
    }

    # ── 3. CLM-12 Recalibration using ACTUAL Face 'Teardrop' on HRSC 12.5m ──
    face_teardrop = hrsc_ij_to_latlon(3328.0, 976.0)
    city_sq = m4["landmarks"]["City_targets"]["CitySquare_HRSC_12m"]
    d_tear_city = spherical_geometry(face_teardrop, city_sq)["km"]
    d_tear_dm_apex = spherical_geometry(face_teardrop, prim["projected_vertices_latlon"]["Apex"])["km"]
    d_tear_dm_v1 = spherical_geometry(face_teardrop, prim["projected_vertices_latlon"]["V1_North"])["km"]
    teardrop_clm12 = {
        "face_teardrop_hrsc_12m": face_teardrop,
        "teardrop_to_CitySquare_km": round(d_tear_city, 3),
        "teardrop_to_Torun_DM_Apex_km": round(d_tear_dm_apex, 3),
        "teardrop_to_Torun_DM_V1_buttress_km": round(d_tear_dm_v1, 3),
        "claimed_19_5_arcmin_km": round(ARCMIN_19_5_KM, 3),
        "claimed_1_360_polar_diam_km": round(POLAR_1_360_KM, 3),
        "err_CitySquare_vs_19_5_arcmin_pct": round(100.0 * (d_tear_city - ARCMIN_19_5_KM) / ARCMIN_19_5_KM, 2),
        "err_DM_Apex_vs_19_5_arcmin_pct": round(100.0 * (d_tear_dm_apex - ARCMIN_19_5_KM) / ARCMIN_19_5_KM, 2),
        "err_DM_V1_buttress_vs_1_360_polar_pct": round(100.0 * (d_tear_dm_v1 - POLAR_1_360_KM) / POLAR_1_360_KM, 2),
        "equidistance_diff_km": round(abs(d_tear_dm_apex - d_tear_city), 3),
    }

    report = {
        "experiment": "MARS-005A",
        "source_diagram": "The Mars Mystery (doc 309), p. 211 (Erol Torun reconstructed D&M model)",
        "p211_parallel_line_tilt_deg": round(parallel_tilt_deg, 2),
        "torun_digitized_pixels_p211": {k: v.tolist() for k, v in torun_px.items()},
        "hrsc_12m_anchor_da4_ji": {k: v.tolist() for k, v in hrsc_anchor_ji.items()},
        "rigid_similarity_fits": fits,
        "hrsc_50m_dem_validation": topo_validation,
        "clm12_teardrop_recalibration": teardrop_clm12,
    }
    (OUT / "mars005a_torun.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    # ── 4. Publication Figure: Torun Overlay on HRSC 12.5m + 50m DEM + 360° Rotation Control ──
    fig, axs = plt.subplots(1, 3, figsize=(16.5, 5.5), layout="constrained")

    # Panel 1: Torun polygon overlaid directly on HRSC 12.5 m orthoimage!
    h_da4 = 65
    r0, r1 = int((ap_i - h_da4) * 4 - 12500), int((ap_i + h_da4) * 4 - 12500)
    c0, c1 = int((ap_j - h_da4) * 4), int((ap_j + h_da4) * 4)
    axs[0].imshow(ortho[r0:r1, c0:c1], cmap="gray", origin="upper", extent=[ap_j - h_da4, ap_j + h_da4, ap_i + h_da4, ap_i - h_da4])
    pji = prim["projected_vertices_da4_ji"]
    poly_x = [pji[k][0] for k in v_order + [v_order[0]]]
    poly_y = [pji[k][1] for k in v_order + [v_order[0]]]
    axs[0].plot(poly_x, poly_y, color="#38bdf8", lw=2.0, label="Pentágono Torun (ajuste rígido 3 pts)")
    for k in v_order:
        col = "#22c55e" if per_ridge_z[k] > 0.3 else "#ef4444"
        axs[0].plot([pji["Apex"][0], pji[k][0]], [pji["Apex"][1], pji[k][1]], color=col, lw=1.8)
        axs[0].text(pji[k][0] + 2, pji[k][1] - 2, f"{k.split('_')[0]}\n(z={per_ridge_z[k]:+.2f})", color="yellow", fontsize=7.5, weight="bold",
                    bbox=dict(fc="#0f172a", alpha=0.72, pad=1, ec="none"))
    # Also draw target rays from Torun's Apex!
    for lbl, t_key, col in [
        ("→ Cara (teardrop)", "V1_North_to_Face_teardrop", "#06b6d4"),
        ("→ City Sq", "V5_NW_to_CitySquare", "#a3e635"),
        ("→ Tholus", "V2_East_to_Tholus", "#facc15"),
    ]:
        brg = prim["one_to_one_alignment"][t_key]["target_bearing_deg"]
        rad = np.radians(brg)
        axs[0].plot([ap_j, ap_j + 60 * np.sin(rad)], [ap_i, ap_i - 60 * np.cos(rad)], ls="--", lw=1.3, color=col, label=f"{lbl} ({brg:.1f}°)")
    axs[0].set_xlim(ap_j - h_da4, ap_j + h_da4)
    axs[0].set_ylim(ap_i + h_da4, ap_i - h_da4)
    axs[0].set_title("MARS-005A · Torun (p. 211) sobre HRSC 12,5 m")
    axs[0].set_xlabel("Columna DA4 (50 m/px)")
    axs[0].set_ylabel("Fila DA4 (50 m/px)")
    axs[0].legend(loc="lower right", fontsize=6.8, framealpha=0.88)

    # Panel 2: Same Torun polygon on HRSC 50 m DEM ring-normalized excess (shows EXACTLY which ridges sit on high ground vs holes!)
    im = axs[1].imshow(ring_norm[half - h_da4 : half + h_da4 + 1, half - h_da4 : half + h_da4 + 1],
                       cmap="RdBu_r", vmin=-2.2, vmax=2.2, origin="upper",
                       extent=[ap_j - h_da4, ap_j + h_da4, ap_i + h_da4, ap_i - h_da4])
    axs[1].plot(poly_x, poly_y, color="black", lw=1.8)
    for k in v_order:
        axs[1].plot([pji["Apex"][0], pji[k][0]], [pji["Apex"][1], pji[k][1]], color="black", lw=1.5, ls="-")
    plt.colorbar(im, ax=axs[1], shrink=0.8, label="Exceso radial normalizado (z-score)")
    axs[1].set_title("Exceso topográfico HRSC 50 m bajo aristas de Torun")
    axs[1].set_xlabel("Columna DA4")

    # Panel 3: 360-degree rigid rotation test of Torun's 5-ridge skeleton on HRSC 50 m DEM
    degs = np.arange(360)
    axs[2].plot(degs, rot_ridge_arr, color="#dc2626", lw=1.8, label="Score 5 aristas radiales (z-score)")
    axs[2].axvline(0, color="#0284c7", ls="--", lw=1.8, label=f"Torun 0° (p={topo_validation['rotation_360_ridges_p']:.3f}, puesto {topo_validation['rotation_360_ridges_rank']}/360)")
    axs[2].axhline(0, color="#64748b", ls=":", lw=1.0)
    axs[2].set_xlabel("Rotación rígida del pentágono de Torun (°)")
    axs[2].set_ylabel("Exceso radial medio en DEM HRSC 50 m (z)")
    axs[2].set_title("Control de rotación 0°–359° sobre relieve real de D&M")
    axs[2].grid(alpha=0.3)
    axs[2].legend(fontsize=7.8, loc="best")

    fig.savefig(OUT / "mars005a_torun_overlay.png", dpi=150)
    plt.close(fig)

    print("=== MARS-005A COMPLETE ===")
    print("3-pt fit:", {k: prim[k] for k in ["rms_m", "rotation_deg", "polygon_length_km", "polygon_width_km", "polygon_aspect_ratio", "max_3edge_err_to_targets_deg", "cardinal_offset_V1_axis_deg"]})
    print("3-pt 1-to-1:", prim["one_to_one_alignment"])
    print("4-pt fit rms_m:", fits["rigid_4pt_with_North"]["rms_m"], "max_3edge_err:", fits["rigid_4pt_with_North"]["max_3edge_err_to_targets_deg"])
    print("Internal angles (Torun p.211):", prim["internal_angles"])
    print("HRSC 50m DEM validation:", topo_validation)
    print("CLM-12 Teardrop:", teardrop_clm12)


if __name__ == "__main__":
    main()
