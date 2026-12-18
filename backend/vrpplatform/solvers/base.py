"""Common solver interface and registry."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from ..model import ProblemType
from ..problems import OptimizationProblem


@dataclass
class SolverResult:
    sequences: dict[str, list[int]]          # vehicle_id -> ordered customer indices
    proven_optimal: bool = False
    found: bool = True
    warnings: list[str] = field(default_factory=list)
    info: dict = field(default_factory=dict)


class Solver(ABC):
    key: str = ""
    label: str = ""
    family: str = ""                         # "baseline" | "legacy" | "ortools"
    origin: str = ""                         # where the algorithm comes from
    supports: set[ProblemType] = set()
    single_depot_only: bool = False
    homogeneous_fleet_only: bool = False

    def check(self, prob: OptimizationProblem) -> list[str]:
        errs = []
        if prob.problem_type not in self.supports:
            errs.append(f"{self.label} does not support {prob.problem_type.value.upper()}")
        if self.single_depot_only and len({v.depot_id for v in prob.data.vehicles}) > 1:
            errs.append(f"{self.label} supports a single depot only")
        if self.homogeneous_fleet_only and len({v.capacity for v in prob.data.vehicles}) > 1:
            errs.append(f"{self.label} needs vehicles with the same capacity")
        return errs

    @abstractmethod
    def solve(self, prob: OptimizationProblem) -> SolverResult: ...

    def describe(self) -> dict:
        return {"key": self.key, "label": self.label, "family": self.family, "origin": self.origin,
                "supports": sorted(p.value for p in self.supports),
                "single_depot_only": self.single_depot_only,
                "homogeneous_fleet_only": self.homogeneous_fleet_only}


REGISTRY: dict[str, Solver] = {}


def register(solver: Solver) -> Solver:
    REGISTRY[solver.key] = solver
    return solver
