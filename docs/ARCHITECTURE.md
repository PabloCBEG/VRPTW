# Architecture

One application, three layers: the original algorithms (unchanged, as adapters), a shared Python
optimisation and geography core with a REST API, and a React dashboard with a 2D map and a 3D
simulator. Every layer uses the same records (depots, vehicles, customers) whatever the problem type.

```
            ┌──────────────────────────── frontend/ (React + TS + Tailwind) ─────────────────────────────┐
            │ Overview · Distribution Centers · Deliveries · Fleet · CVRP · VRPTW · 2D Map · 3D Simulator │
            │ · Algorithm Comparison · Performance Analytics                                             │
            │ MapLibre GL (2D/3D, terrain, extruded buildings) + three.js custom layer (animated vans)    │
            └────────────────────────────────────────────┬───────────────────────────────────────────────┘
                                                         │ JSON (OpenAPI at /docs)
┌──────────────────────────────────────── backend/vrpplatform (FastAPI) ──────────────────────────────────────┐
│ api.py ── service.py ── problems.py (OptimizationProblem: records + matrices + constraint set)             │
│                 │                 │                                                                        │
│                 │        evaluate.py  (re-simulates every route, metrics, validation, geometry, status)    │
│                 │                                                                                          │
│         solvers/ registry: baseline.py (nearest neighbour) · ortools_solver.py (GLS / Tabu / SA)           │
│                            legacy.py ──► cvrp/CVRP_04.py (_cvrp_solver)   VRPTW_00.py (_vrptw_solver)      │
│                                                    ▲ shared VND / LS engine ──┘                            │
│ geo/roadgraph.py (OSM graph, snapping, Dijkstra matrices, exact path geometry) · geo/geocode.py           │
│ scenarios.py (verified depot catalogue, presets A–D) · benchmark.py · store.py (SQLite or PostGIS)         │
└────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
           data/sevilla/: roadgraph.npz · addresses.parquet · depots.json · (buildings.json.gz)
           built by vrpplatform.data.build_sevilla from Overture Maps (OSM-derived), public S3, no key
```

## Key decisions

### ADR-1: one repository, both histories
The platform lives in the VRPTW repository. The CVRP repository is imported with `git subtree`
under `cvrp/`, keeping its full history and its own tests. VRPTW was chosen as host because VRPTW
generalises CVRP and its repository had no other content. Nothing is vendored twice.

### ADR-2: keep the legacy algorithms as they are and call them through adapters
`solvers/legacy.py` translates the unified model into the arrays `_cvrp_solver` and
`_vrptw_solver` expect (index 0 = depot, road distance matrix, road travel-time matrix) and back.
The legacy code is single-depot with one capacity; the adapters refuse other cases instead of
silently changing the algorithm. A test checks that the adapter returns exactly what a direct call
to `CVRP_04.cvrp_solver_ls` returns.

### ADR-3: share the engine, separate the mathematics
Both repositories are route-first/cluster-second with the same tour-improvement engine. The engine
now exists once (`cvrp/CVRP_04.py`); `VRPTW_00.py` imports it and keeps only its time-window fill
rule. In the platform, `problems.py` lists which constraints each problem type enforces. CVRP routes
have no clock; VRPTW routes have windows, service times, waiting and shifts. The same records feed
both, so switching problem type never changes the map, fleet, deliveries or simulator.

### ADR-4: solvers return sequences; one evaluator measures everything
Every solver returns `vehicle -> ordered customer indices`. `evaluate.py` re-simulates the routes
against the original records (start-time optimisation, waiting, lateness, load, distance, shift),
builds the geometry and decides the status. A solver therefore cannot misreport feasibility, and
all algorithms are compared with the same yardstick. Statuses separate:

* `feasible` / `optimal` (optimal is only used if a solver proves it; none of the current ones do),
* `partial`: routes are feasible but some customers are unserved. Each unserved customer gets a reason: **proven impossible** (demand above every capacity, or a window no dedicated vehicle can meet) or **not served within the solver's limits**,
* `infeasible`: a route breaks a hard constraint,
* `no_solution` / `proven_infeasible`: the solver returned nothing.

### ADR-5: road network built from OpenStreetMap via Overture Maps
Public OSRM/Overpass/Nominatim endpoints are rate-limited and unsuitable for reproducible
benchmarks. Overture Maps publishes OSM-derived road segments, addresses and buildings as GeoParquet
on anonymous S3, so `build_sevilla.py` fetches the Sevilla bounding box in seconds and builds:

* a directed drivable graph (motorway…service; footways, tracks, private and banned roads excluded),
  with OSM one-way restrictions and legal speed limits (Spanish urban defaults when missing),
  restricted to its largest strongly connected component (57,745 nodes, 75,314 edges),
* exact edge geometries with endpoints pinned to the junction coordinates, so a route's distance is
  exactly the length of the polyline drawn on the map (tested).

Matrices are fastest-path (time) Dijkstra results; the distance matrix is the length of that same
path. Travel time = length / (speed limit × 0.75 urban traffic factor, `VRP_SPEED_FACTOR`). OSRM is
available as an optional cross-check (`python -m vrpplatform.geo.osrm`, `docker compose --profile
osrm`), not as a dependency.

### ADR-6: depots are labelled by evidence level
`data/sevilla/depots.json` distinguishes verified distribution centres (Amazon SVQ1, confirmed by
Amazon), verified logistics facilities (Correos CTA, ZAL and container terminal of the Port of
Sevilla, Mercasevilla, Centro de Transporte de Mercancías), and industrial estates that only host
logistics firms (La Negrilla, El Pino, Store, Calonge, Carretera Amarilla, La Isla). Every entry
has evidence links; industrial estates are never presented as distribution centres. Users can add
custom depots by address or map click. Operating hours and fleets are simulation defaults.

### ADR-7: synthetic data is labelled
Generated customers use real Sevilla address points (Overture addresses) but synthetic demand,
service times, priorities and windows, and carry `synthetic: true`; the dashboard says so.

### ADR-8: storage
SQLAlchemy Core. SQLite by default (zero setup); PostgreSQL + PostGIS in Docker Compose, where
depots/customers are also stored as `geography(Point)` with a GiST index and the "nearby" query
runs `ST_DWithin`. Scenarios, solutions and benchmark runs are stored, so experiments can be
reloaded and reproduced.

### ADR-9: one map component for 2D, 3D and animation
`MapCanvas.tsx` renders depots, customers and the solver's `route_geometry` as GeoJSON. 3D mode
pitches the camera, enables AWS terrain tiles and extruded buildings (OpenFreeMap vector tiles
online, or Overture building heights from the local API offline). Vehicles are three.js models in
a MapLibre custom layer. `sim/animation.ts` moves a van along the route geometry only, leg by leg,
timed by the solver's arrival/departure times; a unit test checks that every animated position
lies on a segment of `route_geometry`.

## Data model

See `backend/vrpplatform/model.py`. Depot, Vehicle, Customer, ScenarioData (records),
OptimizationConfig (problem type, algorithm, objective, time limit), OptimizationProblem (records +
matrices + constraints, `problems.py`), RouteSolution, Metrics, Solution.

## Extending

* New problem type: add it to `ProblemType`, decide its constraints in `problems.py` and
  `evaluate.simulate_route`, add the matching OR-Tools dimensions.
* New algorithm: subclass `solvers.base.Solver`, declare `supports`, return sequences, `register()`.
  The evaluator, API, dashboard and benchmark pick it up automatically.
* New city: change `BBOX` in `build_sevilla.py`, rebuild data, write a depot catalogue.
