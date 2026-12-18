# REST API

Interactive OpenAPI documentation is served at `/docs` (Swagger UI) and `/openapi.json`.
All times are seconds after midnight, distances metres, durations seconds.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | liveness |
| GET | `/api/meta` | problem types, algorithms and what they support, road-network info, comparability note |
| GET | `/api/depots` | verified Sevilla depot catalogue with evidence |
| GET | `/api/geocode?q=` | address search (offline Overture index; Nominatim fallback if `VRP_NOMINATIM_URL` set) |
| GET | `/api/reverse?lat=&lon=` | nearest address point |
| POST | `/api/validate-locations` | `{points:[{id,latitude,longitude}]}` → coverage and distance to the nearest drivable road |
| GET | `/api/geo/roads?bbox=w,s,e,n` | road edges as GeoJSON (offline basemap) |
| GET | `/api/geo/buildings?bbox=w,s,e,n` | building footprints with heights (if built) |
| GET | `/api/scenarios/presets` | reference scenarios A–D |
| GET | `/api/scenarios/presets/{key}` | `{scenario, config}` for a preset |
| POST | `/api/scenarios/generate` | generate a scenario (`GeneratorParams`) |
| POST | `/api/scenarios` | store a scenario → `{id}` |
| GET | `/api/scenarios`, `/api/scenarios/{id}` | list / fetch stored scenarios |
| GET | `/api/scenarios/{id}/nearby?lat=&lon=&radius_m=` | depots/customers within a radius (PostGIS `ST_DWithin` when available) |
| POST | `/api/import/customers` | multipart CSV/XLSX upload → customers (addresses geocoded) |
| POST | `/api/solve` | `{scenario, config}` → `Solution` (stored) |
| POST | `/api/compare` | run several algorithms × problem types on the same records |
| GET | `/api/solutions`, `/api/solutions/{id}` | stored solutions |
| GET | `/api/benchmarks` | stored comparison runs |

## Example

```bash
curl -s localhost:8000/api/scenarios/presets/B > b.json
jq '{scenario: .scenario, config: (.config + {algorithm: "ortools", time_limit_s: 5})}' b.json \
  | curl -s -X POST localhost:8000/api/solve -H 'content-type: application/json' -d @- \
  | jq '{status, metrics: .metrics | {total_distance, vehicles_used, unserved_customers}}'
```

## Solution format (abridged)

```json
{
  "solution_id": "a1b2c3", "problem_type": "vrptw", "algorithm": "ortools",
  "status": "feasible | partial | infeasible | no_solution | proven_infeasible | optimal",
  "status_detail": "All customers served and all constraints met.",
  "optimality_note": "Heuristic result: no optimality guarantee.",
  "routes": [{
    "vehicle_id": "CTM-SEVILLA-V01", "depot_id": "CTM-SEVILLA",
    "ordered_customers": ["C010", "C009"],
    "stops": [{"customer_id": "C010", "arrival": 43180, "service_start": 43200, "departure": 43500,
               "waiting": 20, "load_after": 17, "earliest": 32400, "latest": 43200, "lateness": 0}],
    "route_geometry": [[-5.9368, 37.3787], "..."], "leg_offsets": [0, 211, 380],
    "total_distance": 30512.4, "estimated_duration": 14820, "waiting_time": 9420,
    "total_demand": 116, "vehicle_utilization": 0.97, "time_window_violations": 0,
    "feasibility_status": "feasible", "violations": []
  }],
  "unserved": [], "unserved_reasons": {},
  "metrics": {"total_distance": 70123.0, "vehicles_used": 3, "fleet_utilization": 0.89, "...": "..."}
}
```

`route_geometry` is the exact road path (depot → stops → depot); `leg_offsets[i]` is where leg *i*
starts. Its length equals `total_distance` (tested), and the simulator animates vans along it.
