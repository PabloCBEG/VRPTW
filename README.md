# Sevilla Logistics Optimization Platform (CVRP + VRPTW)

One application that unifies the original **CVRP** and **VRPTW** solvers, runs them (and stronger
OR-Tools models) on the **real Sevilla road network**, and shows the resulting routes on an
interactive **2D map and 3D simulator** with animated delivery vans.

| | |
|---|---|
| Problem types | CVRP, VRPTW, multi-depot CVRP / VRPTW, heterogeneous fleet |
| Algorithms | nearest-neighbour baseline · original CVRP route-first (VND, Local Search) · original VRPTW route-first (VND, Local Search) · OR-Tools (Guided Local Search, Tabu Search, Simulated Annealing) |
| Geography | OpenStreetMap roads (via Overture Maps) with one-way streets and speed limits; 290k Sevilla address points for geocoding; verified depot catalogue |
| Stack | Python · FastAPI · NumPy/SciPy · OR-Tools · SQLite or PostgreSQL/PostGIS · React · TypeScript · Tailwind · MapLibre GL · three.js · Docker |

Documentation: [audit of the two original repositories](docs/AUDIT.md) ·
[architecture and decisions](docs/ARCHITECTURE.md) · [API](docs/API.md) ·
[benchmarks](docs/BENCHMARKS.md).

![3D simulator: multi-depot VRPTW routes on Sevilla's road network](docs/images/sim3d.jpg)

| 2D map | Algorithm comparison |
|---|---|
| ![2D map](docs/images/map2d.jpg) | ![Comparison](docs/images/compare.jpg) |

## Quick start

### Docker (dashboard + API + PostGIS)
```bash
docker compose up --build
# open http://localhost:8000          (API docs at http://localhost:8000/docs)
```
The image build downloads the 3D building footprints for the offline basemap from Overture Maps'
public S3 bucket (`--build-arg WITH_BUILDINGS=0` to skip).

### Local development
```bash
# backend (Python 3.11+)
cd backend
pip install -r requirements.txt
uvicorn vrpplatform.api:app --reload          # http://127.0.0.1:8000

# frontend (Node 20+), in another terminal
cd frontend
npm install
npm run dev                                   # http://127.0.0.1:5173 (proxies /api to :8000)
```
Without `DATABASE_URL`, results are stored in `var/platform.db` (SQLite).

### Tests
```bash
cd backend && python -m pytest                # platform: geography, solvers, API, legacy VRPTW
cd cvrp && python -m unittest test_cvrp       # original CVRP tests
cd frontend && npm test                       # simulator: vans stay on the solver's geometry
```

## Using the dashboard

1. **Overview**: load reference scenario A–D or generate one (customers at real Sevilla addresses
   with synthetic demand and windows, clearly labelled).
2. **Distribution Centers**: add catalogued sites (each labelled *verified distribution centre*,
   *verified logistics facility* or *industrial area*, with sources) or create a custom depot by
   address or map click; edit opening hours.
3. **Delivery Management**: edit demand, service time, priority and time windows; add by address
   (geocoded) or map click; import CSV/Excel; validate that every point is near a drivable road.
4. **Fleet Management**: capacities, max distance/duration, costs and shifts per vehicle.
5. **CVRP / 6. VRPTW Optimization**: choose the algorithm, objective and time limit, run the
   nearest-neighbour baseline and an optimiser, and compare them.
7. **2D Map / 8. 3D Simulator**: road-following routes, vehicle and depot selection, route
   highlighting, play/pause/restart, speed, follow a vehicle, single vehicle or full fleet,
   2D/3D switch. Choose the online basemap (OpenFreeMap vector tiles with 3D buildings) or the
   offline one (local OSM roads and Overture building heights).
9. **Algorithm Comparison**: every algorithm under CVRP and VRPTW on the same records.
10. **Performance Analytics**: utilisation, distance, time split and time-window slack per vehicle.

## Command line

```bash
python VRPTW_00.py Datos.txt --method vnd --no-plot            # original VRPTW solver (Solomon files)
python cvrp/CVRP_04.py cvrp/Datos.txt --method ls --no-plot    # original CVRP solver
cd backend
python -m vrpplatform.benchmark --presets A B C D --time-limit 10 --out results.json
python -m vrpplatform.data.build_sevilla                       # rebuild the Sevilla data
python -m vrpplatform.geo.osrm --preset A --url http://localhost:5000   # optional OSRM cross-check
```

## Repository layout
```
VRPTW_00.py, Datos*.txt     original VRPTW solver (now on the shared CVRP engine) and R101 data
cvrp/                       the CVRP repository (git subtree, full history and tests)
backend/vrpplatform/        unified model, problems, solvers, geography, evaluation, API
backend/tests/              pytest suite
frontend/                   React dashboard, 2D map, 3D simulator
data/sevilla/               road graph, address index, depot catalogue (+ buildings when built)
docs/                       audit, architecture, API, benchmarks
```

## Data sources and licences
Roads, addresses and buildings: © OpenStreetMap contributors (ODbL) and other Overture Maps
sources, release 2026-12-16.0. Online basemap: OpenFreeMap. Terrain: AWS Terrain Tiles
(Mapzen terrarium). Depot evidence links are in `data/sevilla/depots.json`.

No result is presented as optimal: none of the included solvers proves optimality.

## Deploying to Vercel

The repository deploys to Vercel as one project: `vercel.json` builds the React app into `frontend/dist/`
(the FastAPI app serves it, and its `/assets` mount is promoted to the CDN) and runs the FastAPI backend from `app.py` as a Python function with a slim
dependency set (`requirements.txt`: no PostGIS driver, pyarrow or matplotlib; the address index is
read from `data/sevilla/addresses.npz` and the original scripts get a placeholder `matplotlib`).

Limits of the serverless deployment: saved scenarios and solutions live in SQLite under `/tmp`, so
they disappear when an instance is recycled (set `DATABASE_URL` to a hosted PostgreSQL+PostGIS to
keep them); each solve must finish within the function's 120 s limit; the offline 3D building
layer is not shipped, so use the online basemap for buildings.
