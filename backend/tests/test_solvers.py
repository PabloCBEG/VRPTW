"""Feasibility, assignment and consistency of every solver on Sevilla scenarios."""

import numpy as np
import pytest

from vrpplatform.evaluate import validate_solution
from vrpplatform.model import (Customer, Depot, OptimizationConfig, ProblemType, ScenarioData, SolutionStatus,
                               Vehicle)
from vrpplatform.problems import build_problem
from vrpplatform.service import SolverUnavailable, solve_problem

FAST = dict(time_limit_s=2.0)


@pytest.fixture(scope="module")
def prob_cvrp(scenario_a):
    return build_problem(scenario_a, OptimizationConfig(problem_type=ProblemType.CVRP, **FAST))


@pytest.fixture(scope="module")
def prob_vrptw(scenario_a):
    return build_problem(scenario_a, OptimizationConfig(problem_type=ProblemType.VRPTW, **FAST))


def _check_common(prob, sol):
    assert validate_solution(prob, sol) == []
    served = [c for r in sol.routes for c in r.ordered_customers]
    assert sorted(served + sol.unserved) == sorted(c.customer_id for c in prob.data.customers)
    for r in sol.routes:
        assert r.total_demand <= r.vehicle_capacity
        assert r.route_geometry, "road routing must return geometry"
        depot = prob.graph_nodes[prob.depot_loc(r.depot_id)]
        assert np.allclose(r.route_geometry[0], prob.data and _node_ll(prob, depot), atol=1e-6)
        assert np.allclose(r.route_geometry[-1], _node_ll(prob, depot), atol=1e-6)


def _node_ll(prob, node):
    from vrpplatform.geo.roadgraph import get_graph
    return get_graph().node_lonlat[node]


@pytest.mark.parametrize("alg", ["nearest_neighbor", "ortools", "legacy_cvrp_ls", "legacy_cvrp_vnd"])
def test_cvrp_feasible(prob_cvrp, alg):
    sol = solve_problem(prob_cvrp, alg)
    _check_common(prob_cvrp, sol)
    assert sol.status == SolutionStatus.FEASIBLE
    assert sol.metrics.time_window_violations == 0     # CVRP has no windows to violate


@pytest.mark.parametrize("alg", ["nearest_neighbor", "ortools", "legacy_vrptw_ls", "legacy_vrptw_vnd"])
def test_vrptw_routes_respect_windows(prob_vrptw, alg):
    sol = solve_problem(prob_vrptw, alg)
    _check_common(prob_vrptw, sol)
    assert sol.status in (SolutionStatus.FEASIBLE, SolutionStatus.PARTIAL)
    for r in sol.routes:
        for s in r.stops:
            if s.latest is not None:
                assert s.service_start <= s.latest
            if s.earliest is not None:
                assert s.service_start >= s.earliest
            assert s.waiting >= 0
        assert r.end_time <= prob_vrptw.shift(prob_vrptw.data.vehicles[0])[1]


def test_ortools_serves_everyone_on_scenario_b(prob_vrptw):
    sol = solve_problem(prob_vrptw, "ortools")
    assert sol.status == SolutionStatus.FEASIBLE and not sol.unserved


def test_cvrp_and_vrptw_use_same_records(prob_cvrp, prob_vrptw):
    a = solve_problem(prob_cvrp, "ortools")
    b = solve_problem(prob_vrptw, "ortools")
    assert prob_cvrp.data is prob_vrptw.data
    assert np.array_equal(prob_cvrp.distance, prob_vrptw.distance)
    ids = {c.customer_id for c in prob_cvrp.data.customers}
    assert {c for r in a.routes for c in r.ordered_customers} | set(a.unserved) == ids
    assert {c for r in b.routes for c in r.ordered_customers} | set(b.unserved) == ids
    # time windows can only make the plan longer (same objective, same records)
    assert b.metrics.total_distance >= a.metrics.total_distance * 0.97


def test_multi_depot_vehicles_return_to_own_depot(scenario_c):
    prob = build_problem(scenario_c, OptimizationConfig(problem_type=ProblemType.MDVRPTW, **FAST))
    sol = solve_problem(prob, "ortools")
    _check_common(prob, sol)
    depots_used = {r.depot_id for r in sol.routes}
    assert depots_used == {"CTM-SEVILLA", "ZAL-BATAN"}
    veh = {v.vehicle_id: v.depot_id for v in scenario_c.vehicles}
    assert all(veh[r.vehicle_id] == r.depot_id for r in sol.routes)


def test_single_depot_type_rejects_multi_depot_fleet(scenario_c):
    with pytest.raises(ValueError, match="MDVRP"):
        build_problem(scenario_c, OptimizationConfig(problem_type=ProblemType.CVRP))


def test_legacy_rejects_multi_depot(scenario_c):
    prob = build_problem(scenario_c, OptimizationConfig(problem_type=ProblemType.MDVRP, **FAST))
    with pytest.raises(SolverUnavailable):
        solve_problem(prob, "legacy_cvrp_ls")


def test_legacy_cvrp_adapter_matches_direct_call(prob_cvrp):
    """The adapter must return exactly what the original CVRP_04 function returns."""
    import contextlib, io
    from vrpplatform.solvers.legacy import _import_legacy, _sub_problem
    cv, _ = _import_legacy()
    D, _, dxy = _sub_problem(prob_cvrp)
    demand = [0] + [c.demand for c in prob_cvrp.data.customers]
    with contextlib.redirect_stdout(io.StringIO()):
        routes, _ = cv.cvrp_solver_ls(list(range(len(demand))), dxy, D, len(prob_cvrp.data.vehicles),
                                      prob_cvrp.data.vehicles[0].capacity, demand)
    sol = solve_problem(prob_cvrp, "legacy_cvrp_ls")
    ids = [c.customer_id for c in prob_cvrp.data.customers]
    expected = [[ids[c - 1] for c in r if c] for r in routes if len(r) > 2]
    assert [r.ordered_customers for r in sol.routes] == expected


def _tiny(demands, windows=None, capacity=10, n_veh=2):
    d = Depot(depot_id="D", name="CTM", latitude=37.37893, longitude=-5.937327,
              opening_time=8 * 3600, closing_time=18 * 3600)
    pts = [(37.3891, -5.9845), (37.3826, -5.9963), (37.3772, -5.9869), (37.3920, -5.9740)]
    cs = []
    for i, dem in enumerate(demands):
        lo, hi = (windows[i] if windows else (None, None))
        cs.append(Customer(customer_id=f"K{i}", latitude=pts[i][0], longitude=pts[i][1], demand=dem,
                           earliest_delivery=lo, latest_delivery=hi))
    vs = [Vehicle(vehicle_id=f"V{i}", depot_id="D", capacity=capacity) for i in range(n_veh)]
    return ScenarioData(name="tiny", depots=[d], vehicles=vs, customers=cs)


def test_oversized_demand_is_reported_as_proven_unserved():
    data = _tiny([5, 50, 3])
    prob = build_problem(data, OptimizationConfig(problem_type=ProblemType.CVRP, **FAST))
    sol = solve_problem(prob, "ortools")
    assert sol.status == SolutionStatus.PARTIAL
    assert sol.unserved == ["K1"]
    assert "exceeds the largest vehicle capacity" in sol.unserved_reasons["K1"]


def test_impossible_window_vs_solver_limit():
    # K0's window closes at 08:01 while the depot opens at 08:00 and the drive takes longer:
    # proven impossible. Fleet too small for the rest: unserved but *not* proven impossible.
    data = _tiny([6, 6, 6, 6], windows=[(0, 8 * 3600 + 60), (None, None), (None, None), (None, None)],
                 capacity=12, n_veh=1)
    prob = build_problem(data, OptimizationConfig(problem_type=ProblemType.VRPTW, **FAST))
    sol = solve_problem(prob, "ortools")
    assert "K0" in sol.unserved
    assert "cannot be met" in sol.unserved_reasons["K0"]
    others = [c for c in sol.unserved if c != "K0"]
    assert others and all("not proven infeasible" in sol.unserved_reasons[c] for c in others)


def test_capacity_violation_is_detected_by_evaluator():
    from vrpplatform.evaluate import assemble_solution
    data = _tiny([6, 6, 6])
    prob = build_problem(data, OptimizationConfig(problem_type=ProblemType.CVRP))
    sol = assemble_solution(prob, {"V0": [0, 1, 2]}, "manual", "manual", 0.0)
    assert sol.status == SolutionStatus.INFEASIBLE
    assert sol.metrics.capacity_violations == 1


def test_time_window_violation_is_detected_by_evaluator():
    from vrpplatform.evaluate import assemble_solution
    data = _tiny([1, 1], windows=[(8 * 3600, 8 * 3600 + 120), (None, None)])
    prob = build_problem(data, OptimizationConfig(problem_type=ProblemType.VRPTW))
    sol = assemble_solution(prob, {"V0": [1, 0]}, "manual", "manual", 0.0)
    assert sol.metrics.time_window_violations == 1
    assert sol.status == SolutionStatus.INFEASIBLE


def test_max_distance_respected():
    data = _tiny([1, 1, 1, 1], capacity=10, n_veh=4)
    for v in data.vehicles:
        v.maximum_distance = 9000
    prob = build_problem(data, OptimizationConfig(problem_type=ProblemType.CVRP, **FAST))
    sol = solve_problem(prob, "ortools")
    assert validate_solution(prob, sol) == []
    assert all(r.total_distance <= 9000 for r in sol.routes)


def test_heterogeneous_fleet():
    data = _tiny([8, 8, 3, 3], capacity=10, n_veh=2)
    data.vehicles[1].capacity = 20
    prob = build_problem(data, OptimizationConfig(problem_type=ProblemType.HFVRP, **FAST))
    sol = solve_problem(prob, "ortools")
    assert sol.status == SolutionStatus.FEASIBLE
    with pytest.raises(SolverUnavailable):
        solve_problem(build_problem(data, OptimizationConfig(problem_type=ProblemType.CVRP)), "legacy_cvrp_ls")
