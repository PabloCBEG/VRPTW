"""
Reproducible Sevilla scenarios.

Customer *locations and addresses are real* (sampled from the Overture Maps address points of
Sevilla city with a fixed seed); their demand, service time, priority and time windows are
*synthetic* and every generated customer carries synthetic=True. Depots come from the verified
catalog in data/sevilla/depots.json.
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

import numpy as np
from pydantic import BaseModel, Field

from .model import Customer, Depot, OptimizationConfig, ProblemType, ScenarioData, Vehicle

DATA = Path(os.environ.get("VRP_DATA_DIR", Path(__file__).resolve().parents[2] / "data" / "sevilla"))
CITY_BBOX = (-6.03, 37.34, -5.92, 37.43)          # Sevilla municipality core
H = 3600


@lru_cache(maxsize=1)
def depot_catalog() -> list[Depot]:
    raw = json.loads((DATA / "depots.json").read_text())
    return [Depot(**d) for d in raw["depots"]]


def catalog_about() -> str:
    return json.loads((DATA / "depots.json").read_text())["about"]


class GeneratorParams(BaseModel):
    name: str = "generated"
    depot_ids: list[str] = Field(default_factory=lambda: ["CTM-SEVILLA"])
    vehicles_per_depot: int = Field(default=5, ge=1, le=50)
    vehicle_capacity: int = Field(default=120, ge=1)
    customers: int = Field(default=20, ge=1, le=400)
    demand_min: int = Field(default=5, ge=0)
    demand_max: int = Field(default=30, ge=1)
    service_min_s: int = Field(default=180, ge=0)
    service_max_s: int = Field(default=480, ge=0)
    time_windows: bool = True
    window_share: float = Field(default=0.8, ge=0, le=1, description="share of customers with a window")
    maximum_distance_km: float | None = None
    maximum_duration_h: float | None = None
    shift_start_h: float = 8.0
    shift_end_h: float = 18.0
    seed: int = 42
    bbox: tuple[float, float, float, float] = CITY_BBOX


WINDOWS = [(9 * H, 12 * H), (10 * H, 13 * H), (12 * H, 15 * H), (14 * H, 17 * H), (9 * H, 11 * H),
           (15 * H, 18 * H)]


def generate(p: GeneratorParams) -> ScenarioData:
    from .geo.geocode import get_index

    rng = np.random.default_rng(p.seed)
    cat = {d.depot_id: d for d in depot_catalog()}
    depots = []
    for did in p.depot_ids:
        if did not in cat:
            raise ValueError(f"unknown depot {did}")
        depots.append(cat[did].model_copy(update={"opening_time": int(p.shift_start_h * H),
                                                  "closing_time": int(p.shift_end_h * H)}))
    vehicles = [Vehicle(vehicle_id=f"{d.depot_id}-V{i + 1:02d}", depot_id=d.depot_id, capacity=p.vehicle_capacity,
                        maximum_distance=p.maximum_distance_km * 1000 if p.maximum_distance_km else None,
                        maximum_duration=int(p.maximum_duration_h * H) if p.maximum_duration_h else None)
                for d in depots for i in range(p.vehicles_per_depot)]
    idx = get_index()
    rows = idx.sample(p.customers, rng, p.bbox)
    customers = []
    for n, i in enumerate(rows):
        lo = hi = None
        if p.time_windows and rng.random() < p.window_share:
            lo, hi = WINDOWS[int(rng.integers(len(WINDOWS)))]
        customers.append(Customer(
            customer_id=f"C{n + 1:03d}", name=f"Customer {n + 1} (synthetic demand)", address=idx._label(i),
            latitude=float(idx.lat[i]), longitude=float(idx.lon[i]),
            demand=int(rng.integers(p.demand_min, p.demand_max + 1)),
            service_duration=int(rng.integers(p.service_min_s, p.service_max_s + 1)),
            priority=int(rng.choice([1, 1, 1, 2, 3])), earliest_delivery=lo, latest_delivery=hi, synthetic=True))
    desc = (f"{len(depots)} depot(s), {len(vehicles)} vehicles of capacity {p.vehicle_capacity}, "
            f"{len(customers)} customers at real Sevilla addresses with synthetic demand"
            f"{' and time windows' if p.time_windows else ''} (seed {p.seed}).")
    return ScenarioData(name=p.name, description=desc, depots=depots, vehicles=vehicles, customers=customers)


# The four reference scenarios of the brief. A and B share the same records, so CVRP and VRPTW
# are compared on identical customers and vehicles.
PRESETS: dict[str, dict] = {
    "A": {"title": "Scenario A: 1 depot, 5 vehicles, 20 customers (CVRP)",
          "params": GeneratorParams(name="Scenario A", depot_ids=["CTM-SEVILLA"], vehicles_per_depot=5,
                                    customers=20, seed=101),
          "problem_type": ProblemType.CVRP},
    "B": {"title": "Scenario B: 1 depot, 5 vehicles, 20 customers (VRPTW, same records as A)",
          "params": GeneratorParams(name="Scenario B", depot_ids=["CTM-SEVILLA"], vehicles_per_depot=5,
                                    customers=20, seed=101),
          "problem_type": ProblemType.VRPTW},
    "C": {"title": "Scenario C: 2 depots, 10 vehicles, 50 customers (multi-depot)",
          "params": GeneratorParams(name="Scenario C", depot_ids=["CTM-SEVILLA", "ZAL-BATAN"],
                                    vehicles_per_depot=5, customers=50, seed=202),
          "problem_type": ProblemType.MDVRPTW},
    "D": {"title": "Scenario D: 3 depots, 15 vehicles, 100 customers (scalability)",
          "params": GeneratorParams(name="Scenario D", depot_ids=["CTM-SEVILLA", "ZAL-BATAN", "PI-STORE"],
                                    vehicles_per_depot=5, customers=100, seed=303),
          "problem_type": ProblemType.MDVRPTW},
}


def preset(key: str) -> tuple[ScenarioData, OptimizationConfig]:
    p = PRESETS[key]
    data = generate(p["params"])
    data.description = p["title"] + ". " + data.description
    return data, OptimizationConfig(problem_type=p["problem_type"])
