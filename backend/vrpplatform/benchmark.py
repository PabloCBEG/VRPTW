"""
Scenario benchmarking: run several algorithms (and problem types) on the same records.

    python -m vrpplatform.benchmark --presets A B C D --time-limit 10 --out results.json

Every run is reproducible from (scenario seed, problem type, algorithm, time limit, solver seed).
OR-Tools runs are time-limited, so their results can vary slightly with machine speed.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time

from .model import OptimizationConfig, ProblemType, ScenarioData
from .problems import build_problem
from .scenarios import PRESETS, preset
from .service import SolverUnavailable, solve_problem
from .solvers import REGISTRY, load_all

COMPARABILITY_NOTE = (
    "CVRP and VRPTW optimise different models: CVRP ignores time windows, service times and shifts, "
    "so its distance is a lower bound for the same records rather than a competing plan. Compare the "
    "two directly only on the same records and the same objective, and read VRPTW's extra distance "
    "as the cost of meeting the delivery windows.")


def run(data: ScenarioData, problem_types: list[ProblemType], algorithms: list[str] | None,
        time_limit: float = 10.0, objective: str = "distance") -> list[dict]:
    load_all()
    rows = []
    for pt in problem_types:
        cfg = OptimizationConfig(problem_type=pt, time_limit_s=time_limit, objective=objective)
        prob = build_problem(data, cfg)
        algs = algorithms or [k for k, s in REGISTRY.items() if pt in s.supports]
        for a in algs:
            row = {"scenario": data.name, "problem_type": pt.value, "algorithm": a,
                   "label": REGISTRY[a].label if a in REGISTRY else a}
            try:
                prob.config.algorithm = a
                sol = solve_problem(prob, a)
                row.update(status=sol.status.value, solution_id=sol.solution_id, **sol.metrics.model_dump(),
                           warnings=sol.warnings)
            except SolverUnavailable as e:
                row.update(status="unsupported", detail=str(e))
            rows.append(row)
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--presets", nargs="+", default=list(PRESETS))
    ap.add_argument("--algorithms", nargs="*")
    ap.add_argument("--time-limit", type=float, default=10.0)
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    all_rows = []
    for key in args.presets:
        data, cfg = preset(key)
        pts = [cfg.problem_type]
        if key in ("A", "B"):
            pts = [ProblemType.CVRP, ProblemType.VRPTW] if key == "A" else [ProblemType.VRPTW]
        if key in ("C", "D"):
            pts = [ProblemType.MDVRP, ProblemType.MDVRPTW]
        print(f"== {PRESETS[key]['title']}", file=sys.stderr)
        rows = run(data, pts, args.algorithms, args.time_limit)
        for r in rows:
            r["preset"] = key
            if r["status"] == "unsupported":
                print(f"  {r['problem_type']:8s} {r['algorithm']:18s} unsupported", file=sys.stderr)
            else:
                print(f"  {r['problem_type']:8s} {r['algorithm']:18s} {r['status']:9s} veh {r['vehicles_used']:2d} "
                      f"km {r['total_distance'] / 1000:7.1f} h {r['total_duration'] / 3600:5.1f} "
                      f"unserved {r['unserved_customers']:3d} tw_viol {r['time_window_violations']} "
                      f"t {r['execution_time_s']:.2f}s", file=sys.stderr)
        all_rows += rows
    out = {"generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "time_limit_s": args.time_limit,
           "machine": platform.platform(), "note": COMPARABILITY_NOTE, "results": all_rows}
    if args.out:
        with open(args.out, "w") as f:
            json.dump(out, f, indent=1, default=str)
    return out


if __name__ == "__main__":
    main()
