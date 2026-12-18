"""
Cross-check the built-in road graph against an OSRM server (optional).

    docker compose --profile osrm up -d osrm          # Andalucía extract, first start takes a while
    python -m vrpplatform.geo.osrm --preset A --url http://localhost:5000

The solver never depends on OSRM: it uses the OSM graph in data/sevilla/roadgraph.npz so results
are reproducible offline. This tool reports how far the two engines' distance and duration
matrices differ for a scenario (different speed models make durations differ more than distances).
"""

from __future__ import annotations

import argparse

import numpy as np


def osrm_table(url: str, lonlat: list[tuple[float, float]], client=None) -> tuple[np.ndarray, np.ndarray]:
    import httpx
    coords = ";".join(f"{x:.6f},{y:.6f}" for x, y in lonlat)
    get = (client or httpx).get
    r = get(f"{url.rstrip('/')}/table/v1/driving/{coords}", params={"annotations": "distance,duration"}, timeout=60)
    r.raise_for_status()
    j = r.json()
    if j.get("code") != "Ok":
        raise RuntimeError(f"OSRM error: {j.get('code')} {j.get('message', '')}")
    return np.asarray(j["distances"], dtype=float), np.asarray(j["durations"], dtype=float)


def compare(D_ours, T_ours, D_osrm, T_osrm) -> dict:
    off = ~np.eye(len(D_ours), dtype=bool)
    rd = np.abs(D_ours[off] - D_osrm[off]) / np.maximum(D_osrm[off], 1)
    rt = np.abs(T_ours[off] - T_osrm[off]) / np.maximum(T_osrm[off], 1)
    return {"pairs": int(off.sum()),
            "distance_rel_diff_median": float(np.median(rd)), "distance_rel_diff_p90": float(np.quantile(rd, 0.9)),
            "duration_rel_diff_median": float(np.median(rt)), "duration_rel_diff_p90": float(np.quantile(rt, 0.9)),
            "total_distance_ratio": float(D_ours[off].sum() / max(D_osrm[off].sum(), 1))}


def main(argv=None):
    from ..model import OptimizationConfig
    from ..problems import build_problem
    from ..scenarios import preset

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--preset", default="A")
    ap.add_argument("--url", default="http://localhost:5000")
    a = ap.parse_args(argv)
    data, cfg = preset(a.preset)
    prob = build_problem(data, OptimizationConfig(problem_type=cfg.problem_type))
    pts = [(d.longitude, d.latitude) for d in data.depots] + [(c.longitude, c.latitude) for c in data.customers]
    D, T = osrm_table(a.url, pts)
    for k, v in compare(prob.distance, prob.travel_time, D, T).items():
        print(f"{k:28s} {v:.3f}" if isinstance(v, float) else f"{k:28s} {v}")


if __name__ == "__main__":
    main()
