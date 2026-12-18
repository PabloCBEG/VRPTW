"""
Nearest-neighbour baseline (new; a reference point for every other algorithm).

Vehicles are filled one after another. From its current position a vehicle always moves to the
nearest (by travel time) pending customer that keeps the route feasible for the active problem
type: capacity always; plus time window, service time and shift end for VRPTW; plus maximum
route distance/duration when set. No improvement step is applied.
"""

from __future__ import annotations

from ..model import ProblemType
from ..problems import OptimizationProblem
from .base import Solver, SolverResult, register


class NearestNeighbour(Solver):
    key = "nearest_neighbor"
    label = "Nearest-neighbour baseline"
    family = "baseline"
    origin = "new (platform baseline)"
    supports = set(ProblemType)

    def solve(self, prob: OptimizationProblem) -> SolverResult:
        D, T = prob.distance, prob.travel_time
        tw = prob.has_time_windows
        cust = prob.data.customers
        pending = set(range(prob.n_customers))
        seqs: dict[str, list[int]] = {}
        for v in prob.data.vehicles:
            if not pending:
                break
            dloc = prob.depot_loc(v.depot_id)
            s, e = prob.shift(v)
            t = s if tw else 0.0
            pos, load, dist, seq = dloc, 0, 0.0, []
            while True:
                best, best_key, best_state = None, None, None
                for k in pending:
                    c = cust[k]
                    if load + c.demand > v.capacity:
                        continue
                    loc = prob.customer_loc(k)
                    arr = t + T[pos, loc]
                    if tw:
                        lo, hi = prob.window(k)
                        start = max(arr, lo)
                        if start > hi:
                            continue
                        done = start + c.service_duration
                        if done + T[loc, dloc] > e:
                            continue
                    else:
                        start = done = arr
                    nd = dist + D[pos, loc]
                    if v.maximum_distance and nd + D[loc, dloc] > v.maximum_distance:
                        continue
                    dur = (done + T[loc, dloc] - s) if tw else (done + T[loc, dloc])
                    if v.maximum_duration and dur > v.maximum_duration:
                        continue
                    key = (start - t, k) if tw else (T[pos, loc], k)
                    if best_key is None or key < best_key:
                        best, best_key, best_state = k, key, (done, nd)
                if best is None:
                    break
                seq.append(best)
                pending.discard(best)
                load += cust[best].demand
                t, dist = best_state
                pos = prob.customer_loc(best)
            if seq:
                seqs[v.vehicle_id] = seq
        return SolverResult(seqs)


register(NearestNeighbour())
