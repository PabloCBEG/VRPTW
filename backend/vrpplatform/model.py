"""
Unified data model shared by every routing problem type (CVRP, VRPTW, multi-depot, ...).

The same Depot / Vehicle / Customer records feed every solver; the problem type only decides
which constraints are enforced (see problems.py). Units everywhere:
    distance  metres            time   seconds (time-of-day values are seconds after midnight)
    demand    integer units     cost   euros (or any currency; only ratios matter)
"""

from __future__ import annotations

from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator


class ProblemType(str, Enum):
    CVRP = "cvrp"
    VRPTW = "vrptw"
    MDVRP = "mdvrp"          # multi-depot CVRP (capacity only)
    MDVRPTW = "mdvrptw"      # multi-depot with time windows
    HFVRP = "hfvrp"          # heterogeneous-fleet CVRP (capacity only, per-vehicle capacities)


VerificationLevel = Literal[
    "verified_distribution_center",   # operating DC confirmed by an official/primary source
    "verified_logistics_facility",    # logistics facility confirmed publicly (port, market, freight centre)
    "industrial_area",                # industrial estate that contains logistics firms; not itself a DC
    "illustrative",                   # simulation depot, not a real facility
    "custom",                         # created by the user
]


class Depot(BaseModel):
    depot_id: str
    name: str
    address: str = ""
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    opening_time: int = Field(default=6 * 3600, ge=0, le=48 * 3600)
    closing_time: int = Field(default=22 * 3600, ge=0, le=48 * 3600)
    verification: VerificationLevel = "custom"
    evidence: list[str] = Field(default_factory=list, description="URLs / dataset ids backing the record")
    notes: str = ""

    @model_validator(mode="after")
    def _hours(self):
        if self.closing_time <= self.opening_time:
            raise ValueError(f"depot {self.depot_id}: closing_time must be after opening_time")
        return self


class Vehicle(BaseModel):
    vehicle_id: str
    depot_id: str
    capacity: int = Field(gt=0)
    vehicle_type: str = "van"
    maximum_distance: Optional[float] = Field(default=None, gt=0, description="metres per route")
    maximum_duration: Optional[int] = Field(default=None, gt=0, description="seconds per route")
    operating_cost: float = Field(default=100.0, ge=0, description="fixed cost per used vehicle")
    cost_per_km: float = Field(default=0.35, ge=0)
    average_speed: Optional[float] = Field(default=None, gt=0,
                                           description="km/h; only used when no road travel-time matrix exists")
    shift_start: Optional[int] = Field(default=None, ge=0, description="defaults to the depot opening time")
    shift_end: Optional[int] = Field(default=None, ge=0, description="defaults to the depot closing time")


class Customer(BaseModel):
    customer_id: str
    name: str = ""
    address: str = ""
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    demand: int = Field(ge=0)
    service_duration: int = Field(default=300, ge=0, description="seconds")
    priority: int = Field(default=1, ge=1, le=5, description="5 = most important; scales the drop penalty")
    earliest_delivery: Optional[int] = Field(default=None, ge=0)
    latest_delivery: Optional[int] = Field(default=None, ge=0)
    synthetic: bool = Field(default=False, description="True for generated demonstration data")

    @model_validator(mode="after")
    def _window(self):
        if (self.earliest_delivery is not None and self.latest_delivery is not None
                and self.latest_delivery < self.earliest_delivery):
            raise ValueError(f"customer {self.customer_id}: latest_delivery before earliest_delivery")
        return self


class ObjectiveFunction(str, Enum):
    DISTANCE = "distance"            # total road distance
    DURATION = "duration"            # total route time (travel + service + waiting)
    COST = "cost"                    # fixed vehicle cost + cost per km


class ScenarioData(BaseModel):
    """Delivery and fleet records, independent of any problem type."""
    name: str = "scenario"
    description: str = ""
    depots: list[Depot]
    vehicles: list[Vehicle]
    customers: list[Customer]

    @model_validator(mode="after")
    def _refs(self):
        ids = {d.depot_id for d in self.depots}
        if len(ids) != len(self.depots):
            raise ValueError("duplicate depot_id")
        if len({c.customer_id for c in self.customers}) != len(self.customers):
            raise ValueError("duplicate customer_id")
        if len({v.vehicle_id for v in self.vehicles}) != len(self.vehicles):
            raise ValueError("duplicate vehicle_id")
        for v in self.vehicles:
            if v.depot_id not in ids:
                raise ValueError(f"vehicle {v.vehicle_id} references unknown depot {v.depot_id}")
        return self


class OptimizationConfig(BaseModel):
    problem_type: ProblemType = ProblemType.CVRP
    algorithm: str = "ortools"
    objective: ObjectiveFunction = ObjectiveFunction.DISTANCE
    time_limit_s: float = Field(default=10.0, gt=0, le=600)
    seed: int = 0
    allow_unserved: bool = True
    unserved_penalty: float = Field(default=1_000_000.0, gt=0,
                                    description="objective penalty per dropped customer (x priority)")
    routing: Literal["road", "euclidean"] = "road"
    options: dict = Field(default_factory=dict, description="algorithm-specific options")


class Stop(BaseModel):
    customer_id: str
    arrival: int
    service_start: int
    departure: int
    waiting: int
    load_after: int
    earliest: Optional[int] = None
    latest: Optional[int] = None
    lateness: int = 0


class RouteSolution(BaseModel):
    vehicle_id: str
    depot_id: str
    ordered_customers: list[str]
    stops: list[Stop]
    route_geometry: list[list[float]] = Field(default_factory=list, description="[[lon, lat], ...]")
    leg_offsets: list[int] = Field(default_factory=list,
                                   description="index in route_geometry where each leg starts")
    total_distance: float
    estimated_duration: int
    travel_time: int
    service_time: int
    total_demand: int
    waiting_time: int
    start_time: int
    end_time: int
    vehicle_capacity: int
    vehicle_utilization: float
    time_window_violations: int
    feasibility_status: Literal["feasible", "infeasible"]
    violations: list[str] = Field(default_factory=list)
    cost: float


class SolutionStatus(str, Enum):
    OPTIMAL = "optimal"                  # proven optimal by the solver (rare; only exact methods)
    FEASIBLE = "feasible"                # all customers served, all constraints met
    PARTIAL = "partial"                  # feasible routes but some customers unserved
    INFEASIBLE = "infeasible"            # routes violate hard constraints
    NO_SOLUTION = "no_solution"          # solver found nothing within its limits
    PROVEN_INFEASIBLE = "proven_infeasible"  # instance cannot be satisfied (proved by a check)


class Metrics(BaseModel):
    total_distance: float
    total_travel_time: int
    total_duration: int
    total_waiting_time: int
    vehicles_used: int
    vehicles_available: int
    fleet_utilization: float
    average_deliveries_per_vehicle: float
    total_cost: float
    objective_value: float
    customers: int
    unserved_customers: int
    time_window_violations: int
    capacity_violations: int
    execution_time_s: float


class Solution(BaseModel):
    solution_id: str
    scenario_name: str
    problem_type: ProblemType
    algorithm: str
    algorithm_label: str
    status: SolutionStatus
    status_detail: str = ""
    routes: list[RouteSolution]
    unserved: list[str]
    unserved_reasons: dict[str, str] = Field(default_factory=dict)
    metrics: Metrics
    config: OptimizationConfig
    routing_source: str
    optimality_note: str = "Heuristic result: no optimality guarantee."
    warnings: list[str] = Field(default_factory=list)
