# Phase 1: repository audit and comparison

Audited 2026-12-18, before any change to either codebase. Baselines were run on the original
code (VRPTW: hardcoded path patched only) on the Solomon R101 files shipped in both repositories.

## 1. What each repository contains

| | CVRP (`PabloCBEG/CVRP`, main @ 73b8632) | VRPTW (`PabloCBEG/VRPTW`, main @ 669a050) |
|---|---|---|
| Code | `CVRP_04.py` (340 lines), `test_cvrp.py` (6 unittest cases) | `VRPTW_00.py` (396 lines), no tests |
| Language / deps | Python 3, NumPy, matplotlib | Python 3, NumPy, matplotlib, pandas (unused) |
| State | Audited and optimised in an earlier PR (vectorised neighbourhoods, ~20x faster, validation, CLI, VND fix) | Untouched since 2024: hardcoded `C:\Users\Pablo\...` path, `flag = 1` toggle in `main()` |
| Data | `Datos.txt` (R101, 100 customers), `Datos01.txt` (20 customers) | Identical copies of the same two files |
| Input format | Solomon (vehicle count and capacity, then `id x y demand ready due service`) | Same reader, copy-pasted |
| Output | Routes, loads, cost, convergence + route plots | Routes, delivery times, cost, plots |
| Visualisation | matplotlib scatter/line plots on x/y | Same functions, copy-pasted |
| External APIs | None | None |

### Algorithm (both repositories)
Both are **route-first / cluster-second** heuristics with the same skeleton:

1. Keep one *open tour* of all pending customers (`[0, 1, ..., n]`, depot included).
2. Improve it with **VND** (swap neighbourhood, then insertion) or **best-improvement swap Local
   Search**, minimising Euclidean tour length.
3. Walk the improved tour and fill one vehicle until the next customer violates the problem's rule.
4. Remove the served customers and repeat with the next vehicle.

The only real difference is the rule in step 3:

| | CVRP rule | VRPTW rule (original) |
|---|---|---|
| Capacity | `load + demand <= capacity` | **not checked** |
| Time | none | `t + travel <= due[c]` and `t + travel + service + back <= due[depot]` |
| Ready time (earliest) | n/a | **ignored** (comment: "won't be using it") |
| Waiting | n/a | none (because ready times are ignored) |
| Travel time | n/a | `distance / avgspeed` with `avgspeed = 1` |

### Objective functions
* Tour improvement: Euclidean length of the open tour (`objective_function`).
* Reported cost (`total_cost`): route distance + 100 per vehicle.
* Neither minimises the number of vehicles explicitly; it is a by-product of the fill rule.

### Mathematical formulation
Neither repository contains an explicit model (no MILP, no constraint program). The implicit
models are CVRP (single depot, homogeneous fleet, capacity) and a partial VRPTW (latest times only,
no capacity, no waiting).

## 2. Baselines (original code)

| Instance | Method | Routes used | Served | Notes |
|---|---|---|---|---|
| CVRP Datos01 (20) | VND / LS | see CVRP audit | 20/20 | after PR 1: VND 533.92, 3 vehicles |
| CVRP Datos (100) | VND | 8 | 100/100 | 2053.46 (after VND fix), 2.4 s |
| VRPTW Datos01 (20) | LS | 25 (21 empty `[0, 0]`) | 11/20 | cost 2772.18, 0.03 s |
| VRPTW Datos01 (20) | VND | 25 (20 empty) | 13/20 | cost 2839.40, 0.06 s |
| VRPTW Datos (100) | LS | 25 | 82/100 | cost 4210.92, 59.6 s |

The CVRP figures come from `/mnt/project-files/cvrp/audit-report.md` (the earlier CVRP PR).

## 3. Defects found in VRPTW_00.py

| Severity | Finding |
|---|---|
| Critical | Hardcoded Windows path: crashes on any other machine. |
| Critical | The vehicle clock uses the predecessor *in the improved tour* (`new_route[i-1]`, which wraps to the last element for `i = 0` and skips over the depot), not the previous stop of the vehicle. Reported delivery times, and therefore feasibility, are wrong. |
| High | When the first pending customer does not fit a fresh vehicle, nothing is removed and the loop emits empty `[0, 0]` routes until the fleet is exhausted (21 of 25 routes on Datos01). |
| High | Ready times are ignored and capacity is never checked, so it is not a VRPTW. |
| High | The last route is not closed at the depot when the loop ends without a break. |
| High | Same VND defect the CVRP repository had (explores from the non-improving neighbour). |
| Medium | ~200 lines duplicated from CVRP_04.py (reader, distances, neighbourhoods, plots, LS). The list-based neighbourhoods are 20x slower than CVRP's vectorised ones (59.6 s vs ~1 s per run on 100 customers). |
| Low | Unused pandas import; invalid matplotlib colour `'p'`; dead code. |

## 4. Shared versus problem-specific components

**Shared (one implementation, used by both):**
* Data model: depots, vehicles, customers (with optional windows), scenarios.
* Geography: road graph, snapping, distance/time matrices, route geometries, geocoding.
* Tour-improvement engine: CVRP_04's vectorised swap/insertion neighbourhoods, VND and LS.
* Evaluation: route simulation, metrics, validation, solution format.
* Baseline and OR-Tools solvers (one model builder; constraints switched on per problem type).
* Persistence, API, dashboard, map and simulator.

**Problem-specific (kept separate):**
* The vehicle-fill rule (capacity vs capacity + time windows + depot closing time).
* The constraint set enforced by evaluation and by OR-Tools dimensions (see
  `backend/vrpplatform/problems.py`): CVRP routes have no clock; VRPTW routes have time, service,
  waiting and shifts.

## 5. What should be improved (and what was done)

| Item | Action in this branch |
|---|---|
| VRPTW defects in section 3 | Fixed in `VRPTW_00.py` (separate commit, documented) |
| Duplicated code | VRPTW_00.py now imports the engine from `cvrp/CVRP_04.py` |
| Euclidean distances on x/y | Road-network distance/time matrices for Sevilla (OSM) |
| Single depot / homogeneous fleet only | Kept as-is in the legacy code (adapters refuse other cases); OR-Tools and the baseline cover multi-depot and heterogeneous fleets |
| No optimality claims possible | Every solution states "heuristic, no optimality guarantee"; none of the solvers proves optimality |
| Route-first fill stops at the first infeasible customer | Kept (it is the original algorithm); documented as the main weakness of the legacy VRPTW heuristic (see benchmarks) |

## 6. How the two projects communicate

Both legacy solvers are called through adapters (`backend/vrpplatform/solvers/legacy.py`) that
translate the unified model into the arrays they expect (index 0 = depot, road matrices) and
translate routes back. Every solver returns only customer sequences; the shared evaluator
re-simulates them, so CVRP and VRPTW results are measured identically and on the same records.
See [ARCHITECTURE.md](ARCHITECTURE.md).
