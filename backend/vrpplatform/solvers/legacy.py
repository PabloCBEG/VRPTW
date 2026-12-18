"""
Adapters that run the original repository algorithms unchanged inside the platform.

* cvrp/CVRP_04.py  (CVRP repository): route-first / cluster-second. Improve one open tour of the
  pending customers with VND (swap + insertion) or swap Local Search, then fill one vehicle along
  the tour until the next customer does not fit the capacity; repeat.
* VRPTW_00.py      (VRPTW repository): the same engine (imported from CVRP_04), but a vehicle is
  filled while the next customer meets its time window, the depot closing time and capacity.

The adapters only translate the unified model into the arrays those functions expect
(index 0 = depot, 1..n = customers, road matrices instead of Euclidean ones) and translate the
routes back. The legacy code is single-depot with one vehicle capacity, so the adapters refuse
multi-depot or mixed-capacity scenarios instead of silently changing the algorithm.
"""

from __future__ import annotations

import contextlib
import io
import os
import sys
import threading
from pathlib import Path

import numpy as np

from ..model import ProblemType
from ..problems import OptimizationProblem
from .base import Solver, SolverResult, register

os.environ.setdefault("MPLBACKEND", "Agg")
LEGACY_ROOT = Path(os.environ.get("VRP_LEGACY_DIR", Path(__file__).resolve().parents[3]))
_LOCK = threading.Lock()                     # the legacy modules keep convergence data in globals


def _stub_matplotlib():
    """The original scripts import matplotlib.pyplot at module level but only plot in their CLI
    entry points. Slim deployments (vercel.json) leave matplotlib out, so give the import a
    placeholder module; the solver functions never touch it."""
    try:
        import matplotlib.pyplot  # noqa: F401
    except ImportError:
        import types
        mpl = types.ModuleType("matplotlib")
        mpl.pyplot = types.ModuleType("matplotlib.pyplot")
        sys.modules["matplotlib"] = mpl
        sys.modules["matplotlib.pyplot"] = mpl.pyplot


def _import_legacy():
    _stub_matplotlib()
    for p in (LEGACY_ROOT, LEGACY_ROOT / "cvrp"):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))
    import CVRP_04  # noqa: F401
    import VRPTW_00  # noqa: F401
    return sys.modules["CVRP_04"], sys.modules["VRPTW_00"]


def _sub_problem(prob: OptimizationProblem):
    depot_id = prob.data.vehicles[0].depot_id
    d = prob.depot_loc(depot_id)
    locs = [d] + [prob.customer_loc(k) for k in range(prob.n_customers)]
    D = prob.distance[np.ix_(locs, locs)]
    T = prob.travel_time[np.ix_(locs, locs)]
    pts = [prob.depot_by_id[depot_id]] + list(prob.data.customers)
    dict_xy = {i: (p.longitude, p.latitude) for i, p in enumerate(pts)}
    return D, T, dict_xy


def _clear_globals(cvrp_mod):
    cvrp_mod.current_distance_array.clear()
    cvrp_mod.u_array_for_plotting.clear()


class _Legacy(Solver):
    family = "legacy"
    single_depot_only = True
    homogeneous_fleet_only = True
    method = "ls"

    def _assign(self, prob, routes) -> SolverResult:
        seqs = {}
        vehicles = prob.data.vehicles
        for v, r in zip(vehicles, routes):
            seq = [c - 1 for c in r if c != 0]
            if seq:
                seqs[v.vehicle_id] = seq
        return SolverResult(seqs)


class LegacyCVRP(_Legacy):
    supports = {ProblemType.CVRP}
    origin = "CVRP repository, cvrp/CVRP_04.py (_cvrp_solver)"

    def __init__(self, method):
        self.method = method
        self.key = f"legacy_cvrp_{method}"
        self.label = f"Legacy CVRP route-first ({'VND' if method == 'vnd' else 'Local Search'})"

    def solve(self, prob: OptimizationProblem) -> SolverResult:
        cvrp_mod, _ = _import_legacy()
        D, _, dict_xy = _sub_problem(prob)
        demand = [0] + [c.demand for c in prob.data.customers]
        veh = prob.data.vehicles
        improve = cvrp_mod.vnd_for_cvrp if self.method == "vnd" else cvrp_mod.local_search_for_cvrp
        with _LOCK, contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            _clear_globals(cvrp_mod)
            routes, _ = cvrp_mod._cvrp_solver(improve, list(range(len(demand))), dict_xy, D,
                                              len(veh), veh[0].capacity, demand)
            _clear_globals(cvrp_mod)
        return self._assign(prob, routes)


class LegacyVRPTW(_Legacy):
    supports = {ProblemType.VRPTW}
    origin = "VRPTW repository, VRPTW_00.py (_vrptw_solver)"

    def __init__(self, method):
        self.method = method
        self.key = f"legacy_vrptw_{method}"
        self.label = f"Legacy VRPTW route-first ({'VND' if method == 'vnd' else 'Local Search'})"

    def solve(self, prob: OptimizationProblem) -> SolverResult:
        cvrp_mod, vrptw_mod = _import_legacy()
        D, T, dict_xy = _sub_problem(prob)
        veh = prob.data.vehicles
        t0, t_end = prob.shift(veh[0])
        ready, due = [0.0], [float(t_end - t0)]
        for k, c in enumerate(prob.data.customers):
            lo, hi = prob.window(k)
            ready.append(float(max(0, lo - t0)))
            due.append(float(min(hi, t_end) - t0))
        service = [0.0] + [float(c.service_duration) for c in prob.data.customers]
        demand = [0] + [c.demand for c in prob.data.customers]
        improve = vrptw_mod.vnd_for_vrptw if self.method == "vnd" else vrptw_mod.local_search_for_vrptw
        with _LOCK, contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            _clear_globals(cvrp_mod)
            routes, _, _ = vrptw_mod._vrptw_solver(improve, list(range(len(demand))), dict_xy, D, len(veh),
                                                   service, due, readytime=ready, demand=demand,
                                                   capacity=veh[0].capacity, time_matrix=T)
            _clear_globals(cvrp_mod)
        return self._assign(prob, routes)


for _m in ("ls", "vnd"):
    register(LegacyCVRP(_m))
    register(LegacyVRPTW(_m))
