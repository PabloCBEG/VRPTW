# Benchmarks

Generated 2026-12-18T16:08:34Z with `python -m vrpplatform.benchmark --presets A B C D --time-limit 10` on a 4-vCPU cloud container (Linux-6.18.44-fc-v2836-x86_64-with-glibc2.39). Road-network distances and travel times (Sevilla OSM graph, speed factor 0.75), objective = total distance. OR-Tools runs are time-limited, so their figures can vary slightly between machines; the other algorithms are deterministic.

> CVRP and VRPTW optimise different models: CVRP ignores time windows, service times and shifts, so its distance is a lower bound for the same records rather than a competing plan. Compare the two directly only on the same records and the same objective, and read VRPTW's extra distance as the cost of meeting the delivery windows.

Scenario B uses the same records as A, so its rows equal A's VRPTW rows. Legacy solvers are single-depot only and are not run on C and D.


## Scenario A

| Model | Algorithm | Status | Distance (km) | Travel (h) | Route time (h) | Waiting (h) | Vehicles | Unserved | TW violations | Time (s) |
|---|---|---|---|---|---|---|---|---|---|---|
| CVRP | Nearest-neighbour baseline | feasible | 77.3 | 2.3 | 2.3 | 0.0 | 3 | 0 | 0 | 0.00 |
| CVRP | Legacy CVRP route-first (Local Search) | feasible | 80.2 | 2.4 | 2.4 | 0.0 | 3 | 0 | 0 | 0.26 |
| CVRP | Legacy CVRP route-first (VND) | feasible | 79.3 | 2.3 | 2.3 | 0.0 | 3 | 0 | 0 | 0.00 |
| CVRP | OR-Tools (Guided Local Search) | feasible | 59.5 | 2.0 | 2.0 | 0.0 | 3 | 0 | 0 | 10.07 |
| CVRP | OR-Tools (Tabu Search) | feasible | 60.1 | 1.9 | 1.9 | 0.0 | 3 | 0 | 0 | 0.21 |
| CVRP | OR-Tools (Simulated Annealing) | feasible | 65.3 | 2.0 | 2.0 | 0.0 | 3 | 0 | 0 | 10.00 |
| VRPTW | Nearest-neighbour baseline | feasible | 109.8 | 3.1 | 5.6 | 0.7 | 3 | 0 | 0 | 0.00 |
| VRPTW | Legacy VRPTW route-first (Local Search) | partial | 71.0 | 1.8 | 4.6 | 1.9 | 5 | 9 | 0 | 0.00 |
| VRPTW | Legacy VRPTW route-first (VND) | partial | 57.5 | 1.7 | 7.8 | 5.4 | 5 | 11 | 0 | 0.01 |
| VRPTW | OR-Tools (Guided Local Search) | feasible | 70.1 | 2.1 | 9.8 | 5.9 | 3 | 0 | 0 | 10.00 |
| VRPTW | OR-Tools (Tabu Search) | feasible | 70.8 | 2.2 | 12.6 | 8.6 | 3 | 0 | 0 | 4.87 |
| VRPTW | OR-Tools (Simulated Annealing) | feasible | 75.3 | 2.3 | 12.2 | 8.1 | 3 | 0 | 0 | 10.00 |

## Scenario B

| Model | Algorithm | Status | Distance (km) | Travel (h) | Route time (h) | Waiting (h) | Vehicles | Unserved | TW violations | Time (s) |
|---|---|---|---|---|---|---|---|---|---|---|
| VRPTW | Nearest-neighbour baseline | feasible | 109.8 | 3.1 | 5.6 | 0.7 | 3 | 0 | 0 | 0.00 |
| VRPTW | Legacy VRPTW route-first (Local Search) | partial | 71.0 | 1.8 | 4.6 | 1.9 | 5 | 9 | 0 | 0.00 |
| VRPTW | Legacy VRPTW route-first (VND) | partial | 57.5 | 1.7 | 7.8 | 5.4 | 5 | 11 | 0 | 0.01 |
| VRPTW | OR-Tools (Guided Local Search) | feasible | 70.1 | 2.1 | 9.8 | 5.9 | 3 | 0 | 0 | 10.00 |
| VRPTW | OR-Tools (Tabu Search) | feasible | 70.8 | 2.2 | 12.6 | 8.6 | 3 | 0 | 0 | 4.82 |
| VRPTW | OR-Tools (Simulated Annealing) | feasible | 75.3 | 2.3 | 12.2 | 8.1 | 3 | 0 | 0 | 10.00 |

## Scenario C

| Model | Algorithm | Status | Distance (km) | Travel (h) | Route time (h) | Waiting (h) | Vehicles | Unserved | TW violations | Time (s) |
|---|---|---|---|---|---|---|---|---|---|---|
| MDVRP | Nearest-neighbour baseline | feasible | 175.6 | 5.2 | 5.2 | 0.0 | 8 | 0 | 0 | 0.00 |
| MDVRP | OR-Tools (Guided Local Search) | feasible | 128.1 | 4.1 | 4.1 | 0.0 | 8 | 0 | 0 | 10.00 |
| MDVRP | OR-Tools (Tabu Search) | feasible | 129.4 | 4.1 | 4.1 | 0.0 | 8 | 0 | 0 | 10.00 |
| MDVRP | OR-Tools (Simulated Annealing) | feasible | 135.8 | 4.3 | 4.3 | 0.0 | 8 | 0 | 0 | 10.00 |
| MDVRPTW | Nearest-neighbour baseline | feasible | 266.6 | 7.6 | 12.9 | 1.0 | 8 | 0 | 0 | 0.00 |
| MDVRPTW | OR-Tools (Guided Local Search) | feasible | 133.7 | 4.3 | 16.8 | 8.2 | 8 | 0 | 0 | 10.01 |
| MDVRPTW | OR-Tools (Tabu Search) | feasible | 137.6 | 4.4 | 19.5 | 10.7 | 8 | 0 | 0 | 0.56 |
| MDVRPTW | OR-Tools (Simulated Annealing) | feasible | 137.1 | 4.3 | 21.7 | 13.1 | 8 | 0 | 0 | 10.00 |

## Scenario D

| Model | Algorithm | Status | Distance (km) | Travel (h) | Route time (h) | Waiting (h) | Vehicles | Unserved | TW violations | Time (s) |
|---|---|---|---|---|---|---|---|---|---|---|
| MDVRP | Nearest-neighbour baseline | partial | 253.0 | 8.2 | 8.2 | 0.0 | 15 | 1 | 0 | 0.00 |
| MDVRP | OR-Tools (Guided Local Search) | feasible | 237.0 | 7.9 | 7.9 | 0.0 | 15 | 0 | 0 | 10.00 |
| MDVRP | OR-Tools (Tabu Search) | feasible | 251.3 | 8.1 | 8.1 | 0.0 | 15 | 0 | 0 | 10.00 |
| MDVRP | OR-Tools (Simulated Annealing) | feasible | 265.5 | 8.5 | 8.5 | 0.0 | 15 | 0 | 0 | 10.00 |
| MDVRPTW | Nearest-neighbour baseline | partial | 507.8 | 14.4 | 23.6 | 0.0 | 15 | 1 | 0 | 0.00 |
| MDVRPTW | OR-Tools (Guided Local Search) | partial | 246.2 | 8.2 | 39.6 | 22.4 | 15 | 1 | 0 | 10.01 |
| MDVRPTW | OR-Tools (Tabu Search) | feasible | 270.3 | 8.9 | 41.8 | 23.7 | 15 | 0 | 0 | 10.00 |
| MDVRPTW | OR-Tools (Simulated Annealing) | partial | 276.1 | 9.0 | 34.1 | 16.0 | 15 | 1 | 0 | 10.01 |

## Reading the results

* **OR-Tools vs. baseline.** OR-Tools GLS cuts distance by 23% (A, CVRP), 36% (B, VRPTW) and 27% / 50% (C, MDVRP / MDVRPTW) against nearest neighbour.
* **Legacy route-first heuristics.** The original CVRP code is close to the baseline on A (80.2 / 79.3 km vs 77.3 km): improving one tour and cutting it greedily does not plan the clusters. The original VRPTW rule stops filling a vehicle at the first customer that misses its window, so on B it uses the whole fleet and leaves 9 (LS) or 11 (VND) customers unserved. Its lower distance is therefore not comparable. These are properties of the original algorithm, kept on purpose; see AUDIT.md.
* **CVRP vs VRPTW on the same records (A vs B).** Windows raise the best distance from 59.5 km to 70.1 km and route time from 2.0 h to 9.8 h, because vans wait for windows. Minimising distance accepts long waits; the `duration` objective trades distance for shorter days.
* **Scenario D is tight** (demand close to fleet capacity). Within 10 s, GLS and SA leave one customer unserved, while Tabu Search serves everyone. The platform reports those customers as *not served within the solver's limits*, not as infeasible. A longer time limit usually closes the gap.
* No result is claimed optimal: none of these methods proves optimality.

## Original VRPTW code on Solomon R101 (Euclidean, before and after the fixes)

| Instance | Method | Before: routes / served | After: routes / served | After: time |
|---|---|---|---|---|
| Datos01 (20) | LS | 25 (21 empty) / 11 | 16 / 20 | 0.01 s |
| Datos01 (20) | VND | 25 (20 empty) / 13 | 15 / 20 | 0.01 s |
| Datos (100) | LS | 25 / 82 (times computed from the wrong predecessor) | 25 / 37 | 5.1 s (was 59.6 s) |
| Datos (100) | VND | not run (list-based, slow) | 25 / 40 | 13.2 s |

"After" waits for ready times and enforces capacity, which the original ignored. That makes R101 (tight windows) much harder for the route-first rule, so fewer customers fit in 25 vehicles. The new routes are feasible (tested); the old ones were not checked against ready times.
