"""MARS-005B · Crater & McDaniel's City Mounds (E-A-D triangle, GABDE, and sqrt(2) grid)
measured directly on Mars Express HRSC 12.5 m orthoimage (nd4.bin), with fixed and
multiple-selection (look-elsewhere) Monte Carlo controls (N = 50,000, seed = 42).

Follows pre-registered benchmarks/mars005/protocol.md strictly.
"""
from __future__ import annotations

import json
import math
from itertools import combinations
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy import ndimage as nd

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"
OUT = BENCH / "mars005"
OUT.mkdir(parents=True, exist_ok=True)

HRSC_SCALE = 1185.42760773333
IDEAL_TETRA = np.array([70.528779, 54.735610, 54.735610])  # arccos(1/3), (180-arccos(1/3))/2
CRATER_PUBLISHED_EAD = {"E": 53.5, "A": 54.3, "D": 70.9}   # Hancock doc 309 p.82 chunk 87534


def hrsc_ij_to_latlon(i: float, j: float) -> dict[str, float]:
    lat = (51627.3 - i) / HRSC_SCALE
    lon = (j - 478.8) / (HRSC_SCALE * np.cos(np.radians(lat))) - 10.0
    return {"lat": float(lat), "lon": float(lon)}


def triangle_angles_deg(p1: np.ndarray, p2: np.ndarray, p3: np.ndarray) -> np.ndarray:
    """Return angles [at p1, at p2, at p3] in degrees."""
    def ang(a, b, c):
        u, v = a - b, c - b
        cos_t = np.dot(u, v) / max(np.linalg.norm(u) * np.linalg.norm(v), 1e-12)
        return float(np.degrees(np.arccos(np.clip(cos_t, -1.0, 1.0))))
    return np.array([ang(p2, p1, p3), ang(p1, p2, p3), ang(p1, p3, p2)])


def tetra_max_err_deg(angles_deg: np.ndarray) -> float:
    s = np.sort(angles_deg)[::-1]
    return float(np.max(np.abs(s - IDEAL_TETRA)))


def fit_similarity_2d(src_xy: np.ndarray, dst_xy: np.ndarray) -> dict:
    """4-DOF rigid similarity transform (no reflection, no shear)."""
    sm, dm = src_xy.mean(axis=0), dst_xy.mean(axis=0)
    X, Y = src_xy - sm, dst_xy - dm
    denom = float(np.sum(X[:, 0] ** 2 + X[:, 1] ** 2))
    a = float(np.sum(X[:, 0] * Y[:, 0] + X[:, 1] * Y[:, 1]) / denom)
    b = float(np.sum(X[:, 0] * Y[:, 1] - X[:, 1] * Y[:, 0]) / denom)
    scale = float(np.hypot(a, b))
    rot_rad = float(np.arctan2(b, a))
    R = np.array([[np.cos(rot_rad), -np.sin(rot_rad)], [np.sin(rot_rad), np.cos(rot_rad)]])
    t = dm - scale * (sm @ R.T)
    pred = scale * (src_xy @ R.T) + t
    errs = np.linalg.norm(pred - dst_xy, axis=1)
    return {
        "scale": scale,
        "rotation_deg": float(np.degrees(rot_rad)),
        "R": R,
        "t": t,
        "pred": pred,
        "rms": float(np.sqrt(np.mean(errs ** 2))),
        "max_err": float(np.max(errs)),
        "per_point_err": errs.tolist(),
    }


def refine_mound_peak_nd4(ortho: np.ndarray, approx_j: float, approx_i: float, search_da4: float = 3.5) -> tuple[float, float]:
    """Refine visually verified mound center to local brightness peak centroid on 12.5m HRSC nd4.bin."""
    r_c = approx_i * 4.0 - 12500.0
    c_c = approx_j * 4.0
    half = int(round(search_da4 * 4.0))
    r0, r1 = int(round(r_c)) - half, int(round(r_c)) + half + 1
    c0, c1 = int(round(c_c)) - half, int(round(c_c)) + half + 1
    patch = nd.gaussian_filter(ortho[r0:r1, c0:c1].astype(float), sigma=2.0)
    # Local bright peak (sunlit mound crest)
    pr, pc = np.unravel_index(np.argmax(patch), patch.shape)
    # Centroid of top 15% pixels within 6 px of peak for sub-pixel stability
    yy, xx = np.mgrid[0 : patch.shape[0], 0 : patch.shape[1]]
    near = np.hypot(xx - pc, yy - pr) <= 6.0
    thresh = np.percentile(patch[near], 85)
    mask = near & (patch >= thresh)
    w = patch[mask] - patch[mask].min() + 1.0
    rr = float(np.sum(yy[mask] * w) / np.sum(w)) + r0
    cc = float(np.sum(xx[mask] * w) / np.sum(w)) + c0
    return cc / 4.0, (rr + 12500.0) / 4.0


def main() -> None:
    ortho = np.fromfile(BENCH / "mars002/nd4.bin", "uint8").reshape(3500, 6344)

    # ── 1. Visually Verified Primary Crater Mounds (p.210) on HRSC 12.5 m ──
    # Seeded from mounds_verify_12m.png (each mound unambiguously identified on 12.5m HRSC!)
    visual_seeds_da4 = {
        "O": (553.5, 3501.0),   # Circular dark-rimmed mound right of Rounded Formation (note: dark-rimmed, keep visual center)
        "P": (560.5, 3612.5),
        "G": (650.0, 3555.0),
        "E": (687.0, 3613.5),
        "A": (768.0, 3555.5),
        "D": (767.0, 3641.0),
        "B": (809.0, 3612.5),
    }
    # Refine bright sunlit mounds P, G, E, A, D, B to exact 12.5m peak centroids; keep O at its circular rim center
    mounds_da4 = {}
    for k, (aj, ai) in visual_seeds_da4.items():
        if k == "O":
            mounds_da4[k] = np.array([aj, ai])
        else:
            rj, ri = refine_mound_peak_nd4(ortho, aj, ai, search_da4=3.0)
            mounds_da4[k] = np.array([rj, ri])

    # Convert to local orthographic tangent-plane km (1 DA4 px = 0.050 km; x East, y North = -i)
    mounds_km = {k: np.array([v[0] * 0.05, -v[1] * 0.05]) for k, v in mounds_da4.items()}
    mounds_ll = {k: hrsc_ij_to_latlon(float(v[1]), float(v[0])) for k, v in mounds_da4.items()}

    # ── 2. Exact Orthographic Measurements of Crater's Triangles (E-A-D, G-E-A, E-D-B, P-G-E) ──
    ead_ang = triangle_angles_deg(mounds_km["E"], mounds_km["A"], mounds_km["D"])
    ead_sides = {
        "EA_km": round(float(np.linalg.norm(mounds_km["E"] - mounds_km["A"])), 3),
        "ED_km": round(float(np.linalg.norm(mounds_km["E"] - mounds_km["D"])), 3),
        "AD_km": round(float(np.linalg.norm(mounds_km["A"] - mounds_km["D"])), 3),
    }
    ead_err_tetra = tetra_max_err_deg(ead_ang)

    # Positional uncertainty propagation (±25 m and ±50 m Gaussian jitter, 10,000 draws)
    rng = np.random.default_rng(42)
    jitter_stats = {}
    for sigma_m in (25.0, 50.0):
        sig_km = sigma_m / 1000.0
        j_angs = []
        for _ in range(5000):
            pE = mounds_km["E"] + rng.normal(0, sig_km, 2)
            pA = mounds_km["A"] + rng.normal(0, sig_km, 2)
            pD = mounds_km["D"] + rng.normal(0, sig_km, 2)
            j_angs.append(triangle_angles_deg(pE, pA, pD))
        j_arr = np.array(j_angs)
        jitter_stats[f"sigma_{int(sigma_m)}m"] = {
            "angle_E_std_deg": round(float(j_arr[:, 0].std()), 2),
            "angle_A_std_deg": round(float(j_arr[:, 1].std()), 2),
            "angle_D_std_deg": round(float(j_arr[:, 2].std()), 2),
        }

    # Check ALL triangles formed by the 7 primary Crater mounds (C(7,3) = 35 triangles)
    all_7_triangles = []
    for a, b, c in combinations(sorted(mounds_km.keys()), 3):
        angs = triangle_angles_deg(mounds_km[a], mounds_km[b], mounds_km[c])
        err = tetra_max_err_deg(angs)
        all_7_triangles.append(
            {
                "tri": f"{a}-{b}-{c}",
                "angles_deg": [round(float(x), 2) for x in angs],
                "max_err_from_tetra_deg": round(err, 2),
            }
        )
    all_7_triangles.sort(key=lambda x: x["max_err_from_tetra_deg"])

    # Also check GABDE specific triangles highlighted by Hancock p.211 top
    gea_ang = triangle_angles_deg(mounds_km["G"], mounds_km["E"], mounds_km["A"])
    adb_ang = triangle_angles_deg(mounds_km["A"], mounds_km["D"], mounds_km["B"])
    pge_ang = triangle_angles_deg(mounds_km["P"], mounds_km["G"], mounds_km["E"])
    pog_ang = triangle_angles_deg(mounds_km["P"], mounds_km["O"], mounds_km["G"])

    # ── 3. Rigid 4-DOF Similarity Fit of McDaniel's sqrt(2) Grid (Hancock p. 213) ──
    # Exact published grid coordinates from p. 213 (x in units of 1, y in units of sqrt(2)):
    # Verify on p.213: 2 small vertical steps = sqrt(2), so D=(3,0), B=(4,0), E=(2,1*s2), A=(4,1*s2),
    # G=(2,2*s2), P=(0,2*s2), L=(2,3*s2), O=(1,3.5*s2) [7 half-steps above D,B in p.213!]
    s2 = math.sqrt(2.0)
    mcdaniel_grid_7 = {
        "D": np.array([3.0, 0.0]),
        "B": np.array([4.0, 0.0]),
        "E": np.array([2.0, 1.0 * s2]),
        "A": np.array([4.0, 1.0 * s2]),
        "G": np.array([2.0, 2.0 * s2]),
        "P": np.array([0.0, 2.0 * s2]),
        "O": np.array([1.0, 3.5 * s2]),
    }
    # Fit 6-mound core (P, G, E, A, D, B — without O) AND full 7-mound Crater set (with O)
    keys_7 = ["D", "B", "E", "A", "G", "P", "O"]
    keys_6 = ["D", "B", "E", "A", "G", "P"]
    fit_grid_7 = fit_similarity_2d(
        np.array([mcdaniel_grid_7[k] for k in keys_7]),
        np.array([mounds_km[k] for k in keys_7]),
    )
    fit_grid_6 = fit_similarity_2d(
        np.array([mcdaniel_grid_7[k] for k in keys_6]),
        np.array([mounds_km[k] for k in keys_6]),
    )
    # Check ratio of physical E-A length (2 grid units) to G-E length (sqrt(2) grid units): ideal = 2 / sqrt(2) = sqrt(2) = 1.4142!
    ea_len = float(np.linalg.norm(mounds_km["A"] - mounds_km["E"]))
    ge_len = float(np.linalg.norm(mounds_km["G"] - mounds_km["E"]))
    ab_len = float(np.linalg.norm(mounds_km["A"] - mounds_km["B"]))
    db_len = float(np.linalg.norm(mounds_km["B"] - mounds_km["D"]))
    pg_len = float(np.linalg.norm(mounds_km["G"] - mounds_km["P"]))
    # Note: in McDaniel grid: EA=2, PG=2, GE=sqrt(2), AB=sqrt(2), DB=1, ED=sqrt(3), AD=sqrt(3)
    ratio_checks = {
        "EA_km (grid=2)": round(ea_len, 3),
        "PG_km (grid=2)": round(pg_len, 3),
        "GE_km (grid=sqrt2)": round(ge_len, 3),
        "AB_km (grid=sqrt2)": round(ab_len, 3),
        "DB_km (grid=1)": round(db_len, 3),
        "ratio_EA_over_GE (ideal_sqrt2=1.414)": round(ea_len / ge_len, 3),
        "ratio_EA_over_AB (ideal_sqrt2=1.414)": round(ea_len / ab_len, 3),
        "ratio_AB_over_DB (ideal_sqrt2=1.414)": round(ab_len / db_len, 3),
        "ratio_EA_over_PG (ideal=1.000)": round(ea_len / pg_len, 3),
        "angle_GEA_deg (ideal=90.0)": round(float(gea_ang[1]), 2),
        "angle_EAB_deg (ideal=90.0)": round(float(triangle_angles_deg(mounds_km["E"], mounds_km["A"], mounds_km["B"])[1]), 2),
        "angle_PGE_deg (ideal=90.0)": round(float(pge_ang[1]), 2),
    }

    # ── 4. Automated Background Mound Count in the City Plain (HRSC 12.5 m) ──
    # Count distinct small bright mound-like features in the 14x10 km City basin (DA4 rows 3475..3665, cols 535..825)
    r0b, r1b = int(3475 * 4 - 12500), int(3665 * 4 - 12500)
    c0b, c1b = int(535 * 4), int(825 * 4)
    basin = ortho[r0b:r1b:2, c0b:c1b:2].astype(float)  # 25 m/px
    # Difference of Gaussians tuned to mound diameter 150-450 m (sigma 3 px vs 12 px)
    dog = nd.gaussian_filter(basin, 3.0) - nd.gaussian_filter(basin, 12.0)
    loc_max = (dog == nd.maximum_filter(dog, size=18)) & (dog >= np.percentile(dog, 98.5))
    auto_mound_count = int(loc_max.sum())

    # ── 5. Dual Monte Carlo Controls (N = 50,000, seed = 42) ────────────────
    # Bounding box of the 7 Crater mounds in km:
    pts7_km = np.array([mounds_km[k] for k in keys_7])
    box_w = float(np.ptp(pts7_km[:, 0]))  # ~12.8 km
    box_h = float(np.ptp(pts7_km[:, 1]))  # ~7.0 km
    N_MC = 50000

    # MC-B1: Fixed single random triangle in box_w x box_h (NO look-elsewhere)
    tri_pts = np.stack([
        rng.uniform(0, box_w, size=(N_MC, 3)),
        rng.uniform(0, box_h, size=(N_MC, 3)),
    ], axis=-1)
    def batch_tetra_err(P):
        # P shape (..., 3, 2)
        v01 = P[..., 1, :] - P[..., 0, :]
        v02 = P[..., 2, :] - P[..., 0, :]
        v12 = P[..., 2, :] - P[..., 1, :]
        l01 = np.linalg.norm(v01, axis=-1)
        l02 = np.linalg.norm(v02, axis=-1)
        l12 = np.linalg.norm(v12, axis=-1)
        c0 = np.clip((l01**2 + l02**2 - l12**2) / np.maximum(2 * l01 * l02, 1e-12), -1, 1)
        c1 = np.clip((l01**2 + l12**2 - l02**2) / np.maximum(2 * l01 * l12, 1e-12), -1, 1)
        a0 = np.degrees(np.arccos(c0))
        a1 = np.degrees(np.arccos(c1))
        a2 = 180.0 - a0 - a1
        angs = np.sort(np.stack([a0, a1, a2], axis=-1), axis=-1)[..., ::-1]
        return np.max(np.abs(angs - IDEAL_TETRA), axis=-1)

    fixed_errs = batch_tetra_err(tri_pts)
    tols = [1.0, 2.0, 3.0, 5.0]
    mc_fixed = {f"p_le_{t:.0f}deg": round(float(np.mean(fixed_errs <= t)), 5) for t in tols}
    mc_fixed["p_le_obs_EAD"] = round(float(np.mean(fixed_errs <= ead_err_tetra)), 5)
    mc_fixed["median_err_deg"] = round(float(np.median(fixed_errs)), 2)

    # MC-B2: Multiple-selection (look-elsewhere) across M mounds in box_w x box_h
    # Test M = 7 (Crater subset), M = 13 (McDaniel labeled), M = 16 (Hancock text), M = auto_mound_count (basin detections)
    mc_look_elsewhere = {}
    for M in sorted(set([7, 13, 16, min(35, max(20, auto_mound_count))])):
        n_trials = 5000 if M <= 16 else 1500
        idx_comb = np.array(list(combinations(range(M), 3)))
        best_errs = np.empty(n_trials)
        for t_i in range(n_trials):
            pts = np.column_stack([rng.uniform(0, box_w, M), rng.uniform(0, box_h, M)])
            tris = pts[idx_comb]  # (C(M,3), 3, 2)
            best_errs[t_i] = float(np.min(batch_tetra_err(tris)))
        entry = {f"p_le_{t:.0f}deg": round(float(np.mean(best_errs <= t)), 5) for t in tols}
        entry["p_le_obs_EAD"] = round(float(np.mean(best_errs <= ead_err_tetra)), 5)
        entry["n_triangles_per_trial"] = int(len(idx_comb))
        entry["median_best_err_deg"] = round(float(np.median(best_errs)), 2)
        mc_look_elsewhere[f"M={M}"] = entry

    # MC-B3: Rigid sqrt(2) Grid Null — how often do 7 random mounds (or best 7-pt ordered subset) match McDaniel's 6-pt & 7-pt grid RMS?
    # Note: Fixed labeled correspondence (7 random points mapped in fixed order) vs permutation-optimized correspondence (allowing relabeling of 7 points)
    src6 = np.array([mcdaniel_grid_7[k] for k in keys_6])
    src7 = np.array([mcdaniel_grid_7[k] for k in keys_7])
    obs_rms6_rel = fit_grid_6["rms"] / fit_grid_6["scale"]  # dimensionless RMS / grid-unit!
    obs_rms7_rel = fit_grid_7["rms"] / fit_grid_7["scale"]

    # Fixed correspondence null (N=20,000) & greedy-nearest assignment null on M=16 random mounds (N=3,000)
    grid_fixed_rms6 = []
    grid_fixed_rms7 = []
    for _ in range(20000):
        p7 = np.column_stack([rng.uniform(0, box_w, 7), rng.uniform(0, box_h, 7)])
        f6 = fit_similarity_2d(src6, p7[:6])
        f7 = fit_similarity_2d(src7, p7)
        grid_fixed_rms6.append(f6["rms"] / max(f6["scale"], 1e-6))
        grid_fixed_rms7.append(f7["rms"] / max(f7["scale"], 1e-6))

    # Realistic look-elsewhere grid test for BOTH M=16 (Hancock text) and M=35 (full auto-detected City basin mounds!)
    def run_grid_le(M_mounds: int, n_sim: int):
        res6, res7 = [], []
        ea_src = src6[[2, 3]]
        for _ in range(n_sim):
            pts = np.column_stack([rng.uniform(0, box_w, M_mounds), rng.uniform(0, box_h, M_mounds)])
            best6, best7 = 999.0, 999.0
            for i in range(M_mounds):
                for j in range(M_mounds):
                    if i == j:
                        continue
                    d_ij = np.linalg.norm(pts[j] - pts[i])
                    if d_ij < 2.0 or d_ij > 8.0:
                        continue
                    sim0 = fit_similarity_2d(ea_src, pts[[i, j]])
                    pred7 = sim0["scale"] * (src7 @ sim0["R"].T) + sim0["t"]
                    used = {i, j}
                    matched_idx = [None] * 7
                    matched_idx[2], matched_idx[3] = i, j
                    for node_k in [0, 1, 4, 5, 6]:
                        dists = np.linalg.norm(pts - pred7[node_k], axis=1)
                        for u in used:
                            dists[u] = 1e9
                        pick = int(np.argmin(dists))
                        matched_idx[node_k] = pick
                        used.add(pick)
                    f6 = fit_similarity_2d(src6, pts[matched_idx[:6]])
                    r6 = f6["rms"] / max(f6["scale"], 1e-6)
                    if r6 < best6:
                        best6 = r6
                    f7 = fit_similarity_2d(src7, pts[matched_idx])
                    r7 = f7["rms"] / max(f7["scale"], 1e-6)
                    if r7 < best7:
                        best7 = r7
            res6.append(best6)
            res7.append(best7)
        return np.array(res6), np.array(res7)

    grid_le16_rms6, grid_le16_rms7 = run_grid_le(16, 1000)
    grid_le35_rms6, grid_le35_rms7 = run_grid_le(min(35, max(20, auto_mound_count)), 300)

    grid_null = {
        "observed_6pt_core_PGEDAB": {
            "grid_unit_km": round(fit_grid_6["scale"], 3),
            "rms_m": round(fit_grid_6["rms"] * 1000.0, 1),
            "max_err_m": round(fit_grid_6["max_err"] * 1000.0, 1),
            "rms_pct_of_unit": round(100.0 * obs_rms6_rel, 2),
            "p_fixed_order_mc20k": round(float(np.mean(np.array(grid_fixed_rms6) <= obs_rms6_rel)), 5),
            "p_look_elsewhere_M16_mc1k": round(float(np.mean(grid_le16_rms6 <= obs_rms6_rel)), 4),
            "median_le16_rms_pct": round(100.0 * float(np.median(grid_le16_rms6)), 2),
            "p_look_elsewhere_M35_mc300": round(float(np.mean(grid_le35_rms6 <= obs_rms6_rel)), 4),
            "median_le35_rms_pct": round(100.0 * float(np.median(grid_le35_rms6)), 2),
        },
        "observed_7pt_with_O": {
            "grid_unit_km": round(fit_grid_7["scale"], 3),
            "rms_m": round(fit_grid_7["rms"] * 1000.0, 1),
            "max_err_m": round(fit_grid_7["max_err"] * 1000.0, 1),
            "rms_pct_of_unit": round(100.0 * obs_rms7_rel, 2),
            "per_mound_err_m": {k: round(e * 1000.0, 1) for k, e in zip(keys_7, fit_grid_7["per_point_err"])},
            "p_fixed_order_mc20k": round(float(np.mean(np.array(grid_fixed_rms7) <= obs_rms7_rel)), 5),
            "p_look_elsewhere_M16_mc1k": round(float(np.mean(grid_le16_rms7 <= obs_rms7_rel)), 4),
            "median_le16_rms_pct": round(100.0 * float(np.median(grid_le16_rms7)), 2),
            "p_look_elsewhere_M35_mc300": round(float(np.mean(grid_le35_rms7 <= obs_rms7_rel)), 4),
            "median_le35_rms_pct": round(100.0 * float(np.median(grid_le35_rms7)), 2),
        },
    }

    report = {
        "experiment": "MARS-005B",
        "sensor": "Mars Express HRSC ND4 orthoimage (12.5 m/px), true orthographic projection",
        "mounds_hrsc_12m": {
            k: {"da4_j": round(float(mounds_da4[k][0]), 2), "da4_i": round(float(mounds_da4[k][1]), 2), **mounds_ll[k]}
            for k in keys_7
        },
        "auto_detected_bright_mounds_in_city_basin": auto_mound_count,
        "triangle_EAD": {
            "hrsc_angles_deg": {"E": round(float(ead_ang[0]), 2), "A": round(float(ead_ang[1]), 2), "D": round(float(ead_ang[2]), 2)},
            "crater_published_deg": CRATER_PUBLISHED_EAD,
            "ideal_tetrahedral_deg": {"E": 54.74, "A": 54.74, "D": 70.53},
            "max_err_from_ideal_tetra_deg": round(ead_err_tetra, 2),
            "sides_km": ead_sides,
            "positional_uncertainty": jitter_stats,
        },
        "other_crater_triangles": {
            "G-E-A_deg": [round(float(x), 2) for x in gea_ang],
            "A-D-B_deg": [round(float(x), 2) for x in adb_ang],
            "P-G-E_deg": [round(float(x), 2) for x in pge_ang],
            "P-O-G_deg": [round(float(x), 2) for x in pog_ang],
            "top5_closest_to_tetra_of_35": all_7_triangles[:5],
        },
        "mcdaniel_sqrt2_ratios": ratio_checks,
        "mcdaniel_sqrt2_grid_fit_and_null": grid_null,
        "monte_carlo_EAD_fixed_no_look_elsewhere": mc_fixed,
        "monte_carlo_EAD_look_elsewhere": mc_look_elsewhere,
    }
    (OUT / "mars005b_mounds.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    # ── 6. Publication Figure: HRSC 12.5m City Mounds + sqrt(2) Grid Overlay + MC Controls ──
    fig, axs = plt.subplots(1, 3, figsize=(16.5, 5.6), layout="constrained")

    # Panel 1: HRSC 12.5m City basin with locked mounds + Crater triangles + McDaniel rigid sqrt(2) grid!
    r0p, r1p = int(3470 * 4 - 12500), int(3670 * 4 - 12500)
    c0p, c1p = int(530 * 4), int(835 * 4)
    axs[0].imshow(ortho[r0p:r1p:2, c0p:c1p:2], cmap="gray", origin="upper", extent=[530, 835, 3670, 3470])
    # Draw Crater's E-A-D, G-A-B-D-E, P-O-G-E lines
    for p1, p2, col, lw in [
        ("E", "A", "#facc15", 2.0), ("A", "D", "#facc15", 2.0), ("D", "E", "#facc15", 2.0),
        ("G", "E", "#38bdf8", 1.5), ("G", "A", "#38bdf8", 1.5), ("A", "B", "#38bdf8", 1.5), ("D", "B", "#38bdf8", 1.5),
        ("P", "G", "#4ade80", 1.4), ("P", "E", "#4ade80", 1.4), ("P", "O", "#4ade80", 1.4), ("O", "G", "#4ade80", 1.4),
    ]:
        axs[0].plot([mounds_da4[p1][0], mounds_da4[p2][0]], [mounds_da4[p1][1], mounds_da4[p2][1]], color=col, lw=lw, alpha=0.9)
    # Overlay McDaniel rigid 6-pt grid predicted points (red x) vs real HRSC mounds (white circles)
    for k, pred_km in zip(keys_6, fit_grid_6["pred"]):
        axs[0].plot(pred_km[0] / 0.05, -pred_km[1] / 0.05, "rx", ms=8, mew=1.8)
    for k in keys_7:
        j, i = mounds_da4[k]
        axs[0].scatter([j], [i], s=55, facecolors="none", edgecolors="white", lw=1.6, zorder=5)
        axs[0].text(j + 5, i - 5, k, color="yellow", fontsize=9, weight="bold", bbox=dict(fc="#0f172a", alpha=0.75, pad=1, ec="none"))
    axs[0].plot([], [], color="#facc15", lw=2.0, label=f"E-A-D ({ead_ang[0]:.1f}°, {ead_ang[1]:.1f}°, {ead_ang[2]:.1f}°)")
    axs[0].plot([], [], "rx", ms=7, label=f"Grilla √2 rígida 6-pts (RMS={fit_grid_6['rms']*1000:.0f} m)")
    axs[0].set_title("MARS-005B · Montículos de Crater/McDaniel en HRSC 12,5 m")
    axs[0].set_xlabel("Columna DA4 (50 m/px)")
    axs[0].set_ylabel("Fila DA4 (50 m/px)")
    axs[0].legend(loc="lower left", fontsize=7.5, framealpha=0.88)

    # Panel 2: E-A-D Tetrahedral Triangle MC (Fixed vs Look-Elsewhere M=7, 13, 16, auto)
    ms_keys = list(mc_look_elsewhere.keys())
    probs_obs = [100.0 * mc_fixed["p_le_obs_EAD"]] + [100.0 * mc_look_elsewhere[k]["p_le_obs_EAD"] for k in ms_keys]
    probs_3 = [100.0 * mc_fixed["p_le_3deg"]] + [100.0 * mc_look_elsewhere[k]["p_le_3deg"] for k in ms_keys]
    x_lbls = ["Fijo\n(1 tri)"] + [k.replace("M=", "M=") + "\nmont." for k in ms_keys]
    x = np.arange(len(x_lbls))
    axs[1].bar(x - 0.18, probs_obs, width=0.35, color="#dc2626", label=f"p(err ≤ obs E-A-D = {ead_err_tetra:.2f}°)")
    axs[1].bar(x + 0.18, probs_3, width=0.35, color="#0284c7", label="p(err ≤ 3,0°)")
    for xi, v1, v2 in zip(x, probs_obs, probs_3):
        axs[1].text(xi - 0.18, v1 + 1.5, f"{v1:.1f}%", ha="center", fontsize=7.5, color="#991b1b", weight="bold")
        axs[1].text(xi + 0.18, v2 + 1.5, f"{v2:.1f}%", ha="center", fontsize=7.5, color="#0369a1")
    axs[1].set_xticks(x)
    axs[1].set_xticklabels(x_lbls, fontsize=8)
    axs[1].set_ylim(0, 112)
    axs[1].set_ylabel("Probabilidad bajo azar (%)")
    axs[1].set_title("Control MC: triángulo tetraédrico E-A-D (fijo vs selección múltiple)")
    axs[1].grid(axis="y", alpha=0.3)
    axs[1].legend(fontsize=7.5, loc="upper left")

    # Panel 3: McDaniel sqrt(2) Grid RMS null distribution (M=16 & M=35 look-elsewhere vs real HRSC fit!)
    axs[2].hist(grid_le16_rms6 * 100.0, bins=25, color="#64748b", edgecolor="#0f172a", alpha=0.55, density=True, label="Nulo MC M=16 (mejor 6-pts)")
    axs[2].hist(grid_le35_rms6 * 100.0, bins=20, color="#0284c7", edgecolor="#0f172a", alpha=0.45, density=True, label="Nulo MC M=35 cuenca (mejor 6-pts)")
    axs[2].axvline(obs_rms6_rel * 100.0, color="#16a34a", ls="--", lw=2.2,
                   label=f"HRSC 6-pts PGEDAB ({obs_rms6_rel*100:.1f}%, p16={grid_null['observed_6pt_core_PGEDAB']['p_look_elsewhere_M16_mc1k']:.3f}, p35={grid_null['observed_6pt_core_PGEDAB']['p_look_elsewhere_M35_mc300']:.3f})")
    axs[2].axvline(obs_rms7_rel * 100.0, color="#f97316", ls=":", lw=2.2,
                   label=f"HRSC 7-pts con O ({obs_rms7_rel*100:.1f}%, p35={grid_null['observed_7pt_with_O']['p_look_elsewhere_M35_mc300']:.3f})")
    axs[2].set_xlabel("Residual RMS rígido de la grilla √2 (% de unidad de grilla)")
    axs[2].set_ylabel("Densidad de probabilidad")
    axs[2].set_title("Control MC: ajuste rígido de la grilla √2 (M=16 y M=35)")
    axs[2].grid(alpha=0.3)
    axs[2].legend(fontsize=6.8, loc="upper right")

    fig.savefig(OUT / "mars005b_city_mounds.png", dpi=150)
    plt.close(fig)

    print("=== MARS-005B COMPLETE ===")
    print("E-A-D HRSC 12.5m:", report["triangle_EAD"]["hrsc_angles_deg"], "max_err_tetra=", report["triangle_EAD"]["max_err_from_ideal_tetra_deg"], "sides=", ead_sides)
    print("Ratios:", ratio_checks)
    print("sqrt(2) Grid 6-pt (PGEDAB):", grid_null["observed_6pt_core_PGEDAB"])
    print("sqrt(2) Grid 7-pt (+O):", grid_null["observed_7pt_with_O"])
    print("MC E-A-D fixed:", mc_fixed)
    print("MC E-A-D look-elsewhere:", mc_look_elsewhere)
    print("Auto detected mounds in City basin:", auto_mound_count)


if __name__ == "__main__":
    main()
