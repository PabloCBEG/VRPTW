"""
OptimizationProblem: scenario records + matrices + the constraint set of one problem type.

CVRP and VRPTW share the records and matrices but not the mathematics:

    constraint                      CVRP  HFVRP  MDVRP  VRPTW  MDVRPTW
    vehicle capacity                 x      x      x      x       x
    heterogeneous capacities                x      x      x       x
    several depots                                 x              x
    max route distance / duration    x      x      x      x       x
    customer time windows                                 x       x
    service durations count in time                       x       x
    vehicle working hours (shift)                         x       x
    waiting when early                                    x       x

For capacity-only problems service times and windows are carried in the records (so the same
data can be re-used for VRPTW) but they are not constraints, and a route has no clock.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .model import OptimizationConfig, ProblemType, ScenarioData

TIME_WINDOW_TYPES = {ProblemType.VRPTW, ProblemType.MDVRPTW}
MULTI_DEPOT_TYPES = {ProblemType.MDVRP, ProblemType.MDVRPTW}


@dataclass
class OptimizationProblem:
    data: ScenarioData
    config: OptimizationConfig
    distance: np.ndarray                  # metres, shape (L, L); locations = depots then customers
    travel_time: np.ndarray               # seconds
    routing_source: str
    snap_distance_m: list[float] = field(default_factory=list)
    preds: list | None = None             # Dijkstra predecessor rows (road routing only)
    graph_nodes: list[int] | None = None
    warnings: list[str] = field(default_factory=list)

    # ------------------------------------------------------------- indexing
    @property
    def problem_type(self) -> ProblemType:
        return self.config.problem_type

    @property
    def n_depots(self) -> int:
        return len(self.data.depots)

    @property
    def n_customers(self) -> int:
        return len(self.data.customers)

    def depot_loc(self, depot_id: str) -> int:
        return self._depot_index[depot_id]

    def customer_loc(self, k: int) -> int:
        return self.n_depots + k

    def __post_init__(self):
        self._depot_index = {d.depot_id: i for i, d in enumerate(self.data.depots)}
        self.depot_by_id = {d.depot_id: d for d in self.data.depots}

    # ------------------------------------------------------------- constraints
    @property
    def has_time_windows(self) -> bool:
        return self.problem_type in TIME_WINDOW_TYPES

    @property
    def multi_depot_allowed(self) -> bool:
        return self.problem_type in MULTI_DEPOT_TYPES

    def shift(self, vehicle) -> tuple[int, int]:
        d = self.depot_by_id[vehicle.depot_id]
        start = vehicle.shift_start if vehicle.shift_start is not None else d.opening_time
        end = vehicle.shift_end if vehicle.shift_end is not None else d.closing_time
        return start, end

    def window(self, k: int, vehicle=None) -> tuple[int, int]:
        """Service-start window of customer k (VRPTW); open windows default to the shift."""
        c = self.data.customers[k]
        lo = c.earliest_delivery if c.earliest_delivery is not None else 0
        hi = c.latest_delivery if c.latest_delivery is not None else 48 * 3600
        return lo, hi

    def check_problem_type(self):
        """Reject records that the chosen mathematical model cannot represent."""
        errs = []
        if len(self.data.depots) > 1 and not self.multi_depot_allowed:
            used = {v.depot_id for v in self.data.vehicles}
            if len(used) > 1:
                errs.append(f"{self.problem_type.value.upper()} is single-depot but vehicles start at "
                            f"{len(used)} depots; choose MDVRP or MDVRPTW")
        if self.problem_type in (ProblemType.CVRP, ProblemType.VRPTW):
            caps = {v.capacity for v in self.data.vehicles}
            if len(caps) > 1:
                self.warnings.append("Vehicles have different capacities: solved as a heterogeneous fleet.")
        return errs


def build_problem(data: ScenarioData, config: OptimizationConfig, graph=None) -> OptimizationProblem:
    """Snap every location to the road graph and compute road distance/time matrices."""
    locs = [(d.longitude, d.latitude) for d in data.depots] + \
           [(c.longitude, c.latitude) for c in data.customers]
    warnings = []
    if config.routing == "road":
        if graph is None:
            from .geo.roadgraph import get_graph
            graph = get_graph()
        outside = [i for i, (x, y) in enumerate(locs) if not graph.contains(x, y)]
        if outside:
            raise ValueError(f"{len(outside)} locations are outside the road network coverage "
                             f"(bbox {graph.bbox}); first: {locs[outside[0]]}")
        snaps = [graph.snap(x, y) for x, y in locs]
        far = [i for i, s in enumerate(snaps) if s.distance_m > 250]
        if far:
            warnings.append(f"{len(far)} locations are more than 250 m from the nearest drivable road; "
                            "check their coordinates")
        nodes = [s.node for s in snaps]
        D, T, preds = graph.matrices(nodes)
        T = np.round(T)                 # whole seconds: every solver and the evaluator see the same times
        prob = OptimizationProblem(data, config, D, T, "road network: OpenStreetMap via Overture Maps, "
                                   f"fastest path, speed factor {graph.speed_factor}",
                                   [s.distance_m for s in snaps], list(preds), nodes, warnings)
    else:
        from .geo.roadgraph import haversine_m
        xy = np.asarray(locs)
        D = haversine_m(xy[:, None, 0], xy[:, None, 1], xy[None, :, 0], xy[None, :, 1])
        speeds = [v.average_speed or 30.0 for v in data.vehicles] or [30.0]
        T = np.round(D / (float(np.mean(speeds)) / 3.6))
        prob = OptimizationProblem(data, config, D, T, "straight-line (haversine) distance: "
                                   "NOT road routing; for tests and benchmarks only", [0.0] * len(locs),
                                   None, None, ["Straight-line distances: routes do not follow roads."])
    errs = prob.check_problem_type()
    if errs:
        raise ValueError("; ".join(errs))
    return prob
