"""
Google OR-Tools routing solver (new). One model builder covers every problem type; only the
dimensions added differ:

    capacity dimension      all types (per-vehicle capacities, so heterogeneous fleets work)
    distance dimension      when a vehicle has maximum_distance
    time dimension          VRPTW / MDVRPTW: transit = travel + service, slack = waiting,
                            customer windows, vehicle shift as start/end windows
    duration limit          maximum_duration (time dimension span, or travel-time dimension)
    start/end per vehicle   multi-depot (every vehicle starts and ends at its own depot)
    disjunctions            each customer may be dropped at penalty x priority

OR-Tools' local search does not prove optimality, so results are reported as heuristic.
"""

from __future__ import annotations

import numpy as np

from ..model import ObjectiveFunction, ProblemType
from ..problems import OptimizationProblem
from .base import Solver, SolverResult, register

METAHEURISTICS = {
    "gls": "GUIDED_LOCAL_SEARCH",
    "tabu": "TABU_SEARCH",
    "sa": "SIMULATED_ANNEALING",
    "greedy": "GREEDY_DESCENT",
}


class ORToolsSolver(Solver):
    family = "ortools"
    supports = set(ProblemType)

    def __init__(self, meta: str):
        self.meta = meta
        self.key = "ortools" if meta == "gls" else f"ortools_{meta}"
        names = {"gls": "Guided Local Search", "tabu": "Tabu Search", "sa": "Simulated Annealing",
                 "greedy": "Greedy Descent"}
        self.label = f"OR-Tools ({names[meta]})"
        self.origin = "new (Google OR-Tools routing library)"

    def solve(self, prob: OptimizationProblem) -> SolverResult:
        from ortools.constraint_solver import pywrapcp, routing_enums_pb2

        data = prob.data
        vehicles = data.vehicles
        n_loc = prob.n_depots + prob.n_customers
        starts = [prob.depot_loc(v.depot_id) for v in vehicles]
        manager = pywrapcp.RoutingIndexManager(n_loc, len(vehicles), starts, starts)
        routing = pywrapcp.RoutingModel(manager)
        D = prob.distance.round().astype(int)
        T = prob.travel_time.round().astype(int)
        tw = prob.has_time_windows
        svc = [0] * prob.n_depots + [c.service_duration if tw else 0 for c in data.customers]
        demand = [0] * prob.n_depots + [c.demand for c in data.customers]

        def dist_cb(i, j):
            return int(D[manager.IndexToNode(i), manager.IndexToNode(j)])

        def time_cb(i, j):
            a, b = manager.IndexToNode(i), manager.IndexToNode(j)
            return int(T[a, b] + svc[a])

        def cost_cb_factory(v):
            per_m = v.cost_per_km / 1000.0

            def cb(i, j):        # cost in cents to keep integers
                return int(round(100 * per_m * D[manager.IndexToNode(i), manager.IndexToNode(j)]))
            return cb

        d_idx = routing.RegisterTransitCallback(dist_cb)
        t_idx = routing.RegisterTransitCallback(time_cb)
        objective = prob.config.objective
        keep = []
        if objective == ObjectiveFunction.DISTANCE:
            routing.SetArcCostEvaluatorOfAllVehicles(d_idx)
        elif objective == ObjectiveFunction.DURATION:
            routing.SetArcCostEvaluatorOfAllVehicles(t_idx)
        else:
            for vi, v in enumerate(vehicles):
                cb = cost_cb_factory(v)
                keep.append(cb)
                routing.SetArcCostEvaluatorOfVehicle(routing.RegisterTransitCallback(cb), vi)
                routing.SetFixedCostOfVehicle(int(round(100 * v.operating_cost)), vi)

        dem_idx = routing.RegisterUnaryTransitCallback(lambda i: demand[manager.IndexToNode(i)])
        routing.AddDimensionWithVehicleCapacity(dem_idx, 0, [v.capacity for v in vehicles], True, "Capacity")

        if any(v.maximum_distance for v in vehicles):
            Dc = np.ceil(prob.distance).astype(int)          # conservative: never exceed the limit
            dc_idx = routing.RegisterTransitCallback(
                lambda i, j: int(Dc[manager.IndexToNode(i), manager.IndexToNode(j)]))
            big = int(Dc.sum()) + 1
            routing.AddDimensionWithVehicleCapacity(
                dc_idx, 0, [int(v.maximum_distance) if v.maximum_distance else big for v in vehicles],
                True, "Distance")

        if tw:
            horizon = 48 * 3600
            routing.AddDimension(t_idx, horizon, horizon, False, "Time")
            time_dim = routing.GetDimensionOrDie("Time")
            for k in range(prob.n_customers):
                lo, hi = prob.window(k)
                time_dim.CumulVar(manager.NodeToIndex(prob.customer_loc(k))).SetRange(int(lo), int(hi))
            for vi, v in enumerate(vehicles):
                s, e = prob.shift(v)
                time_dim.CumulVar(routing.Start(vi)).SetRange(int(s), int(e))
                time_dim.CumulVar(routing.End(vi)).SetRange(int(s), int(e))
                if v.maximum_duration:
                    time_dim.SetSpanUpperBoundForVehicle(int(v.maximum_duration), vi)
                routing.AddVariableMinimizedByFinalizer(time_dim.CumulVar(routing.Start(vi)))
                routing.AddVariableMinimizedByFinalizer(time_dim.CumulVar(routing.End(vi)))
            if objective == ObjectiveFunction.DURATION:
                time_dim.SetSpanCostCoefficientForAllVehicles(1)
        elif any(v.maximum_duration for v in vehicles):
            routing.AddDimensionWithVehicleCapacity(
                t_idx, 0, [int(v.maximum_duration) if v.maximum_duration else 10 ** 9 for v in vehicles],
                True, "Travel")

        if prob.config.allow_unserved:
            for k, c in enumerate(data.customers):
                penalty = int(prob.config.unserved_penalty * c.priority)
                routing.AddDisjunction([manager.NodeToIndex(prob.customer_loc(k))], penalty)

        params = pywrapcp.DefaultRoutingSearchParameters()
        params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
        params.local_search_metaheuristic = getattr(routing_enums_pb2.LocalSearchMetaheuristic,
                                                    METAHEURISTICS[self.meta])
        tl = prob.config.time_limit_s
        params.time_limit.seconds = int(tl)
        params.time_limit.nanos = int((tl - int(tl)) * 1e9)
        params.log_search = False

        sol = routing.SolveWithParameters(params)
        status = routing.status()
        if sol is None:
            return SolverResult({}, found=False, info={"routing_status": int(status)})
        seqs = {}
        for vi, v in enumerate(vehicles):
            idx = routing.Start(vi)
            seq = []
            idx = sol.Value(routing.NextVar(idx))
            while not routing.IsEnd(idx):
                seq.append(manager.IndexToNode(idx) - prob.n_depots)
                idx = sol.Value(routing.NextVar(idx))
            if seq:
                seqs[v.vehicle_id] = seq
        return SolverResult(seqs, info={"routing_status": int(status), "objective": sol.ObjectiveValue()})


for _m in ("gls", "tabu", "sa"):
    register(ORToolsSolver(_m))
