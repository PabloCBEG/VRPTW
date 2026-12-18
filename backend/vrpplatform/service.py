"""High-level entry points used by the API, the benchmark runner and the tests."""

from __future__ import annotations

from .evaluate import Timer, assemble_solution, validate_solution
from .model import OptimizationConfig, ProblemType, ScenarioData, Solution
from .problems import OptimizationProblem, build_problem
from .solvers import REGISTRY, load_all


class SolverUnavailable(ValueError):
    pass


def solvers_for(problem_type: ProblemType) -> list[dict]:
    load_all()
    return [s.describe() for s in REGISTRY.values() if problem_type in s.supports]


def solve_problem(prob: OptimizationProblem, algorithm: str, graph=None) -> Solution:
    load_all()
    if algorithm not in REGISTRY:
        raise SolverUnavailable(f"unknown algorithm '{algorithm}'; available: {sorted(REGISTRY)}")
    solver = REGISTRY[algorithm]
    errs = solver.check(prob)
    if errs:
        raise SolverUnavailable("; ".join(errs))
    with Timer() as t:
        res = solver.solve(prob)
    if graph is None and prob.preds is not None:
        from .geo.roadgraph import get_graph
        graph = get_graph()
    sol = assemble_solution(prob, res.sequences, solver.key, solver.label, t.elapsed, graph,
                            proven_optimal=res.proven_optimal, solver_found=res.found,
                            extra_warnings=res.warnings)
    issues = validate_solution(prob, sol)
    if issues:
        sol.warnings.extend(f"validation: {i}" for i in issues)
    return sol


def solve(data: ScenarioData, config: OptimizationConfig, graph=None) -> Solution:
    prob = build_problem(data, config, graph)
    return solve_problem(prob, config.algorithm, graph)
