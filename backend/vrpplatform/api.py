"""
Unified REST API.  Run:  uvicorn vrpplatform.api:app --reload   (docs at /docs)
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import benchmark as bench
from .geo.geocode import geocode, get_index
from .geo.roadgraph import get_graph
from .model import Customer, OptimizationConfig, ProblemType, ScenarioData, Solution
from .problems import build_problem
from .scenarios import PRESETS, GeneratorParams, catalog_about, depot_catalog, generate, preset
from .service import SolverUnavailable, solve_problem, solvers_for
from .solvers import REGISTRY, load_all
from .store import get_store

app = FastAPI(title="Sevilla Logistics Optimization Platform",
              description="Unified CVRP / VRPTW / multi-depot routing on the real Sevilla road network.",
              version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("VRP_CORS", "*").split(","),
                   allow_methods=["*"], allow_headers=["*"])
DATA = Path(os.environ.get("VRP_DATA_DIR", Path(__file__).resolve().parents[2] / "data" / "sevilla"))


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/meta")
def meta():
    load_all()
    g = get_graph()
    manifest = json.loads((DATA / "MANIFEST.json").read_text()) if (DATA / "MANIFEST.json").exists() else {}
    return {
        "problem_types": [{"key": p.value, "solvers": solvers_for(p)} for p in ProblemType],
        "algorithms": [s.describe() for s in REGISTRY.values()],
        "road_network": {"bbox": g.bbox, "nodes": g.n, "edges": int(len(g.edge_u)),
                         "speed_factor": g.speed_factor, "source": manifest.get("source"),
                         "release": manifest.get("release")},
        "buildings_available": (DATA / "buildings.json.gz").exists(),
        "storage": "postgis" if get_store().postgis else "sqlite",
        "comparability_note": bench.COMPARABILITY_NOTE,
    }


# ------------------------------------------------------------------ geography
@app.get("/api/depots")
def depots():
    return {"about": catalog_about(), "depots": [d.model_dump() for d in depot_catalog()]}


@app.get("/api/geocode")
def api_geocode(q: str = Query(min_length=3), limit: int = 5):
    return {"query": q, "results": geocode(q, limit)}


@app.get("/api/reverse")
def api_reverse(lat: float, lon: float):
    hit = get_index().reverse(lat, lon)
    if not hit:
        raise HTTPException(404, "no address nearby")
    return hit


class LocationCheck(BaseModel):
    points: list[dict] = Field(description="[{id, latitude, longitude}]")


@app.post("/api/validate-locations")
def validate_locations(body: LocationCheck):
    g = get_graph()
    out = []
    for p in body.points:
        lat, lon = float(p["latitude"]), float(p["longitude"])
        inside = g.contains(lon, lat)
        res = {"id": p.get("id"), "inside_coverage": inside}
        if inside:
            s = g.snap(lon, lat)
            res.update(snap_distance_m=round(s.distance_m, 1), snapped=s.snapped_lonlat,
                       ok=s.distance_m <= 250,
                       message="ok" if s.distance_m <= 250 else "more than 250 m from a drivable road")
        else:
            res.update(ok=False, message="outside the Sevilla road-network coverage")
        out.append(res)
    return {"results": out, "all_ok": all(r["ok"] for r in out)}


@app.get("/api/geo/roads")
def roads(bbox: str = Query(description="w,s,e,n"), limit: int = 40000):
    w, s, e, n = map(float, bbox.split(","))
    return get_graph().roads_geojson((w, s, e, n), limit=limit)


@lru_cache(maxsize=1)
def _buildings():
    import numpy as np
    with gzip.open(DATA / "buildings.json.gz", "rt") as f:
        feats = json.load(f)
    cx = np.array([f[1][0][0] for f in feats])
    cy = np.array([f[1][0][1] for f in feats])
    return feats, cx, cy


@app.get("/api/geo/buildings")
def buildings(bbox: str, limit: int = Query(30000, le=120000)):
    import numpy as np
    if not (DATA / "buildings.json.gz").exists():
        raise HTTPException(404, "buildings not built; run python -m vrpplatform.data.build_sevilla --only buildings")
    w, s, e, n = map(float, bbox.split(","))
    feats, cx, cy = _buildings()
    sel = np.flatnonzero((cx >= w) & (cx <= e) & (cy >= s) & (cy <= n))[:limit]
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"height": feats[i][0]},
         "geometry": {"type": "Polygon", "coordinates": [feats[i][1]]}} for i in sel]}


# ------------------------------------------------------------------ scenarios
@app.get("/api/scenarios/presets")
def presets():
    return [{"key": k, "title": v["title"], "problem_type": v["problem_type"].value,
             "params": v["params"].model_dump()} for k, v in PRESETS.items()]


@app.get("/api/scenarios/presets/{key}")
def get_preset(key: str):
    if key not in PRESETS:
        raise HTTPException(404, "unknown preset")
    data, cfg = preset(key)
    return {"scenario": data.model_dump(), "config": cfg.model_dump()}


@app.post("/api/scenarios/generate")
def api_generate(params: GeneratorParams):
    try:
        return generate(params).model_dump()
    except ValueError as e:
        raise HTTPException(422, str(e))


class SaveScenario(BaseModel):
    scenario: ScenarioData
    config: Optional[OptimizationConfig] = None


@app.post("/api/scenarios")
def save_scenario(body: SaveScenario):
    sid = get_store().save_scenario(body.scenario.model_dump(), body.config.model_dump() if body.config else None)
    return {"id": sid}


@app.get("/api/scenarios")
def list_scenarios():
    return get_store().list_scenarios()


@app.get("/api/scenarios/{sid}")
def get_scenario(sid: str):
    sc = get_store().get_scenario(sid)
    if not sc:
        raise HTTPException(404, "not found")
    return sc


@app.get("/api/scenarios/{sid}/nearby")
def nearby(sid: str, lat: float, lon: float, radius_m: float = 1000):
    return get_store().nearby(sid, lat, lon, radius_m)


@app.post("/api/import/customers")
async def import_customers(file: UploadFile = File(...)):
    """CSV or XLSX with columns: customer_id, address, latitude, longitude, demand, service_duration
    (s or min with 'min' header), priority, earliest_delivery, latest_delivery (HH:MM). Rows without
    coordinates are geocoded from the address."""
    raw = await file.read()
    if file.filename and file.filename.lower().endswith((".xlsx", ".xlsm")):
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        ws = wb.active
        it = ws.iter_rows(values_only=True)
        header = [str(h).strip().lower() if h is not None else "" for h in next(it)]
        rows = [dict(zip(header, r)) for r in it if any(v is not None for v in r)]
    else:
        text = raw.decode("utf-8-sig")
        dialect = csv.Sniffer().sniff(text.splitlines()[0], delimiters=",;\t")
        rows = [{k.strip().lower(): v for k, v in r.items()} for r in csv.DictReader(io.StringIO(text), dialect=dialect)]
    customers, errors = [], []
    for n, r in enumerate(rows, start=2):
        try:
            customers.append(_row_to_customer(r, n))
        except ValueError as e:
            errors.append(f"row {n}: {e}")
    return {"customers": [c.model_dump() for c in customers], "errors": errors}


def _hm(v) -> Optional[int]:
    if v in (None, ""):
        return None
    if hasattr(v, "hour"):
        return v.hour * 3600 + v.minute * 60
    s = str(v).strip()
    if ":" in s:
        h, m = s.split(":")[:2]
        return int(h) * 3600 + int(m) * 60
    return int(float(s))


def _row_to_customer(r: dict, n: int) -> Customer:
    lat, lon = r.get("latitude") or r.get("lat"), r.get("longitude") or r.get("lon") or r.get("lng")
    address = str(r.get("address") or "").strip()
    if lat in (None, "") or lon in (None, ""):
        if not address:
            raise ValueError("needs coordinates or an address")
        hits = geocode(address, 1)
        if not hits:
            raise ValueError(f"address not found: {address}")
        lat, lon, address = hits[0]["latitude"], hits[0]["longitude"], hits[0]["label"]
    svc = r.get("service_duration")
    if svc in (None, "") and r.get("service_min") not in (None, ""):
        svc = float(r["service_min"]) * 60
    return Customer(customer_id=str(r.get("customer_id") or f"R{n}"), name=str(r.get("name") or ""),
                    address=address, latitude=float(lat), longitude=float(lon), demand=int(float(r.get("demand") or 0)),
                    service_duration=int(float(svc)) if svc not in (None, "") else 300,
                    priority=int(float(r.get("priority") or 1)),
                    earliest_delivery=_hm(r.get("earliest_delivery")), latest_delivery=_hm(r.get("latest_delivery")))


# ------------------------------------------------------------------ optimisation
class SolveRequest(BaseModel):
    scenario: ScenarioData
    config: OptimizationConfig
    scenario_id: Optional[str] = None
    save: bool = True


@app.post("/api/solve", response_model=Solution)
def api_solve(req: SolveRequest):
    try:
        prob = build_problem(req.scenario, req.config)
        sol = solve_problem(prob, req.config.algorithm)
    except SolverUnavailable as e:
        raise HTTPException(422, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))
    if req.save:
        get_store().save_solution(sol.model_dump(mode="json"), req.scenario_id)
    return sol


class CompareRequest(BaseModel):
    scenario: ScenarioData
    problem_types: list[ProblemType] = [ProblemType.CVRP, ProblemType.VRPTW]
    algorithms: Optional[list[str]] = None
    time_limit_s: float = Field(default=5.0, gt=0, le=120)
    objective: str = "distance"


@app.post("/api/compare")
def api_compare(req: CompareRequest):
    try:
        rows = bench.run(req.scenario, req.problem_types, req.algorithms, req.time_limit_s, req.objective)
    except ValueError as e:
        raise HTTPException(422, str(e))
    bid = get_store().save_benchmark(req.model_dump(mode="json"), rows)
    return {"benchmark_id": bid, "note": bench.COMPARABILITY_NOTE, "results": rows}


@app.get("/api/benchmarks")
def list_benchmarks():
    return get_store().list_benchmarks()


@app.get("/api/solutions")
def list_solutions(scenario_id: Optional[str] = None):
    return get_store().list_solutions(scenario_id)


@app.get("/api/solutions/{sid}")
def get_solution(sid: str):
    s = get_store().get_solution(sid)
    if not s:
        raise HTTPException(404, "not found")
    return s


# ------------------------------------------------------------------ frontend (production build)
_DIST = Path(os.environ.get("VRP_FRONTEND_DIST", Path(__file__).resolve().parents[2] / "frontend" / "dist"))
if _DIST.exists():
    app.mount("/assets", StaticFiles(directory=_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = _DIST / path
        return FileResponse(f if path and f.is_file() else _DIST / "index.html")
