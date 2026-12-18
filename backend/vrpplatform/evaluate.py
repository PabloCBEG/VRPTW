"""
Shared route evaluation, solution assembly and independent validation.

Every solver only returns *sequences* (vehicle -> ordered customer indices). This module
re-simulates them against the original records, so metrics, feasibility flags and geometries are
computed the same way for every algorithm and cannot be misreported by a solver.
"""

from __future__ import annotations

import time
import uuid

import numpy as np

from .model import Metrics, ObjectiveFunction, RouteSolution, Solution, SolutionStatus, Stop
from .problems import OptimizationProblem

GEOMETRY_TOLERANCE_M = 1.0


def simulate_route(prob: OptimizationProblem, vehicle, seq: list[int]) -> RouteSolution:
    """Timing, load and constraint check of one vehicle's customer sequence."""
    D, T = prob.distance, prob.travel_time
    customers = prob.data.customers
    dloc = prob.depot_loc(vehicle.depot_id)
    tw = prob.has_time_windows
    shift_start, shift_end = prob.shift(vehicle)
    depart = _best_departure(prob, vehicle, seq) if tw else 0
    t = depart
    prev = dloc
    load = dist = travel = service = waiting = 0
    stops, violations = [], []
    tw_viol = 0
    for k in seq:
        c = customers[k]
        loc = prob.customer_loc(k)
        dist += D[prev, loc]
        travel += T[prev, loc]
        arrival = t + T[prev, loc]
        lo, hi = prob.window(k) if tw else (None, None)
        start = max(arrival, lo) if tw else arrival
        wait = start - arrival
        lateness = max(0.0, start - hi) if tw else 0.0
        if lateness > 0.5:
            tw_viol += 1
            violations.append(f"{c.customer_id}: service starts {fmt_hm(start)} after window end {fmt_hm(hi)}")
        svc = c.service_duration if tw else 0
        load += c.demand
        waiting += wait
        service += svc
        stops.append(Stop(customer_id=c.customer_id, arrival=round(arrival), service_start=round(start),
                          departure=round(start + svc), waiting=round(wait), load_after=load,
                          earliest=lo if tw and c.earliest_delivery is not None else None,
                          latest=hi if tw and c.latest_delivery is not None else None,
                          lateness=round(lateness)))
        t = start + svc
        prev = loc
    if seq:
        dist += D[prev, dloc]
        travel += T[prev, dloc]
        t += T[prev, dloc]
    end = t
    duration = (end - depart) if tw else travel
    if load > vehicle.capacity:
        violations.append(f"load {load} exceeds capacity {vehicle.capacity}")
    if vehicle.maximum_distance and dist > vehicle.maximum_distance + 1e-6:
        violations.append(f"distance {dist:.0f} m exceeds maximum {vehicle.maximum_distance:.0f} m")
    if vehicle.maximum_duration and duration > vehicle.maximum_duration + 0.5:
        violations.append(f"duration {duration:.0f} s exceeds maximum {vehicle.maximum_duration} s")
    if tw and seq and end > shift_end + 0.5:
        violations.append(f"returns at {fmt_hm(end)} after shift end {fmt_hm(shift_end)}")
    cost = (vehicle.operating_cost if seq else 0.0) + vehicle.cost_per_km * dist / 1000
    return RouteSolution(
        vehicle_id=vehicle.vehicle_id, depot_id=vehicle.depot_id,
        ordered_customers=[customers[k].customer_id for k in seq], stops=stops,
        total_distance=round(float(dist), 1), estimated_duration=round(float(duration)),
        travel_time=round(float(travel)), service_time=round(float(service)), total_demand=int(load),
        waiting_time=round(float(waiting)), start_time=round(depart), end_time=round(float(end)),
        vehicle_capacity=vehicle.capacity,
        vehicle_utilization=round(load / vehicle.capacity, 4) if vehicle.capacity else 0.0,
        time_window_violations=tw_viol,
        feasibility_status="infeasible" if violations else "feasible",
        violations=violations, cost=round(float(cost), 2),
    )


def _best_departure(prob: OptimizationProblem, vehicle, seq: list[int]) -> float:
    """
    Latest departure from the depot that removes avoidable waiting without delaying any stop
    past its window: delta = min(W_total, min_i(W_<=i + latest_i - start_i)) where W_<=i is the
    waiting accumulated up to stop i when leaving at the shift start (forward time slack).
    """
    s, _ = prob.shift(vehicle)
    T = prob.travel_time
    t, prev = float(s), prob.depot_loc(vehicle.depot_id)
    w_cum, bound = 0.0, float("inf")
    for k in seq:
        loc = prob.customer_loc(k)
        arr = t + T[prev, loc]
        lo, hi = prob.window(k)
        start = max(arr, lo)
        w_cum += start - arr
        bound = min(bound, w_cum + hi - start)
        t = start + prob.data.customers[k].service_duration
        prev = loc
    delta = max(0.0, min(w_cum, bound))
    return s + delta


def attach_geometry(prob: OptimizationProblem, route: RouteSolution, graph) -> None:
    """Concatenate the exact road path of every leg (depot -> c1 -> ... -> depot)."""
    if prob.preds is None or not route.ordered_customers:
        return
    idx = {c.customer_id: k for k, c in enumerate(prob.data.customers)}
    locs = [prob.depot_loc(route.depot_id)] + [prob.customer_loc(idx[c]) for c in route.ordered_customers] \
        + [prob.depot_loc(route.depot_id)]
    coords: list[list[float]] = []
    offsets = []
    total = 0.0
    for a, b in zip(locs, locs[1:]):
        pts, length, _ = graph.path_geometry(prob.preds[a], prob.graph_nodes[a], prob.graph_nodes[b])
        offsets.append(len(coords) if not coords else len(coords) - 1)
        coords.extend(pts if not coords else pts[1:])
        total += length
    route.route_geometry = [[round(x, 6), round(y, 6)] for x, y in coords]
    route.leg_offsets = offsets
    if abs(total - route.total_distance) > GEOMETRY_TOLERANCE_M:
        route.violations.append(f"geometry length {total:.1f} m differs from matrix distance "
                                f"{route.total_distance:.1f} m")


def presolve_infeasible(prob: OptimizationProblem) -> dict[int, str]:
    """Customers that no vehicle can ever serve (proved by direct checks, not by search)."""
    reasons: dict[int, str] = {}
    vehicles = prob.data.vehicles
    max_cap = max((v.capacity for v in vehicles), default=0)
    for k, c in enumerate(prob.data.customers):
        if c.demand > max_cap:
            reasons[k] = f"demand {c.demand} exceeds the largest vehicle capacity {max_cap}"
            continue
        if not prob.has_time_windows:
            continue
        lo, hi = prob.window(k)
        ok = False
        for v in vehicles:
            s, e = prob.shift(v)
            d = prob.depot_loc(v.depot_id)
            loc = prob.customer_loc(k)
            start = max(s + prob.travel_time[d, loc], lo)
            if start <= hi and start + c.service_duration + prob.travel_time[loc, d] <= e:
                ok = True
                break
        if not ok:
            reasons[k] = "time window cannot be met even by a dedicated vehicle driving directly from its depot"
    return reasons


def objective_value(prob: OptimizationProblem, routes: list[RouteSolution], n_unserved_weighted: float) -> float:
    obj = prob.config.objective
    if obj == ObjectiveFunction.DISTANCE:
        base = sum(r.total_distance for r in routes)
    elif obj == ObjectiveFunction.DURATION:
        base = sum(r.estimated_duration for r in routes)
    else:
        base = sum(r.cost for r in routes)
    return round(base + prob.config.unserved_penalty * n_unserved_weighted, 2)


def assemble_solution(prob: OptimizationProblem, sequences: dict[str, list[int]], algorithm: str,
                      label: str, elapsed: float, graph=None, proven_optimal: bool = False,
                      solver_found: bool = True, extra_warnings=None) -> Solution:
    vehicles = {v.vehicle_id: v for v in prob.data.vehicles}
    routes = [simulate_route(prob, vehicles[vid], seq) for vid, seq in sequences.items() if seq]
    if graph is not None:
        for r in routes:
            attach_geometry(prob, r, graph)
    for r in routes:
        if r.violations:
            r.feasibility_status = "infeasible"

    served = [k for seq in sequences.values() for k in seq]
    dup = {k for k in served if served.count(k) > 1}
    served_set = set(served)
    unserved_idx = [k for k in range(prob.n_customers) if k not in served_set]
    proven = presolve_infeasible(prob)
    customers = prob.data.customers
    unserved_reasons = {customers[k].customer_id: proven.get(k, "not served within the solver's limits "
                                                                "(not proven infeasible)")
                        for k in unserved_idx}
    warnings = list(prob.warnings) + list(extra_warnings or [])
    if dup:
        warnings.append(f"customers served more than once: {[customers[k].customer_id for k in dup]}")

    infeasible_routes = [r for r in routes if r.feasibility_status == "infeasible"]
    if not solver_found:
        status = SolutionStatus.PROVEN_INFEASIBLE if proven and len(proven) == prob.n_customers \
            else SolutionStatus.NO_SOLUTION
        detail = "The solver returned no solution within its limits."
    elif infeasible_routes or dup:
        status = SolutionStatus.INFEASIBLE
        detail = f"{len(infeasible_routes)} routes violate hard constraints."
    elif unserved_idx:
        status = SolutionStatus.PARTIAL
        n_proven = sum(1 for k in unserved_idx if k in proven)
        detail = (f"{len(unserved_idx)} customers unserved: {n_proven} proven impossible to serve, "
                  f"{len(unserved_idx) - n_proven} not served by this algorithm within its limits.")
    else:
        status = SolutionStatus.OPTIMAL if proven_optimal else SolutionStatus.FEASIBLE
        detail = "All customers served and all constraints met."

    weighted = sum(customers[k].priority for k in unserved_idx)
    total_dist = sum(r.total_distance for r in routes)
    cap_used = sum(r.total_demand for r in routes)
    cap_avail = sum(vehicles[r.vehicle_id].capacity for r in routes) or 1
    metrics = Metrics(
        total_distance=round(total_dist, 1),
        total_travel_time=sum(r.travel_time for r in routes),
        total_duration=sum(r.estimated_duration for r in routes),
        total_waiting_time=sum(r.waiting_time for r in routes),
        vehicles_used=len(routes), vehicles_available=len(vehicles),
        fleet_utilization=round(cap_used / cap_avail, 4),
        average_deliveries_per_vehicle=round(len(served_set) / len(routes), 2) if routes else 0.0,
        total_cost=round(sum(r.cost for r in routes), 2),
        objective_value=objective_value(prob, routes, weighted),
        customers=prob.n_customers, unserved_customers=len(unserved_idx),
        time_window_violations=sum(r.time_window_violations for r in routes),
        capacity_violations=sum(1 for r in routes if r.total_demand > r.vehicle_capacity),
        execution_time_s=round(elapsed, 3),
    )
    return Solution(
        solution_id=uuid.uuid4().hex[:12], scenario_name=prob.data.name, problem_type=prob.problem_type,
        algorithm=algorithm, algorithm_label=label, status=status, status_detail=detail, routes=routes,
        unserved=[customers[k].customer_id for k in unserved_idx], unserved_reasons=unserved_reasons,
        metrics=metrics, config=prob.config, routing_source=prob.routing_source,
        optimality_note=("Proven optimal by the solver." if status == SolutionStatus.OPTIMAL else
                         "Heuristic result: no optimality guarantee."),
        warnings=warnings,
    )


def validate_solution(prob: OptimizationProblem, sol: Solution) -> list[str]:
    """Independent checks used by tests and the API (empty list = valid)."""
    issues = []
    ids = [c.customer_id for c in prob.data.customers]
    seen = [c for r in sol.routes for c in r.ordered_customers]
    if len(seen) != len(set(seen)):
        issues.append("a customer appears in more than one route or twice in a route")
    missing = set(ids) - set(seen) - set(sol.unserved)
    if missing:
        issues.append(f"customers neither routed nor reported unserved: {sorted(missing)}")
    vehicles = {v.vehicle_id: v for v in prob.data.vehicles}
    if len({r.vehicle_id for r in sol.routes}) != len(sol.routes):
        issues.append("a vehicle has more than one route")
    for r in sol.routes:
        v = vehicles.get(r.vehicle_id)
        if v is None:
            issues.append(f"unknown vehicle {r.vehicle_id}")
            continue
        if v.depot_id != r.depot_id:
            issues.append(f"{r.vehicle_id} starts at {r.depot_id} but belongs to {v.depot_id}")
        if r.total_demand > v.capacity:
            issues.append(f"{r.vehicle_id} overloaded ({r.total_demand}/{v.capacity})")
        if sol.status in (SolutionStatus.FEASIBLE, SolutionStatus.OPTIMAL, SolutionStatus.PARTIAL) and \
                r.feasibility_status != "feasible":
            issues.append(f"{r.vehicle_id} reported feasible solution but route has violations: {r.violations}")
        if r.route_geometry:
            from .geo.roadgraph import polyline_length_m
            gl = polyline_length_m(r.route_geometry)
            # rounding coordinates to 6 decimals (~0.1 m) introduces tiny drift
            if abs(gl - r.total_distance) > max(5.0, 0.002 * r.total_distance):
                issues.append(f"{r.vehicle_id}: geometry length {gl:.0f} m != distance {r.total_distance:.0f} m")
    return issues


def fmt_hm(seconds) -> str:
    if seconds is None:
        return "--:--"
    s = int(round(seconds))
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}"


class Timer:
    def __enter__(self):
        self.t0 = time.perf_counter()
        return self

    def __exit__(self, *exc):
        self.elapsed = time.perf_counter() - self.t0
