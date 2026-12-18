"""API smoke tests (in-memory SQLite)."""

import io

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from vrpplatform.api import app
    return TestClient(app)


def test_meta(client):
    m = client.get("/api/meta").json()
    keys = {p["key"] for p in m["problem_types"]}
    assert {"cvrp", "vrptw", "mdvrp", "mdvrptw", "hfvrp"} <= keys
    assert m["road_network"]["nodes"] > 50000


def test_solve_preset_and_fetch(client):
    p = client.get("/api/scenarios/presets/B").json()
    cfg = p["config"] | {"algorithm": "ortools", "time_limit_s": 2}
    sol = client.post("/api/solve", json={"scenario": p["scenario"], "config": cfg}).json()
    assert sol["status"] == "feasible"
    assert all(r["route_geometry"] for r in sol["routes"])
    again = client.get(f"/api/solutions/{sol['solution_id']}").json()
    assert again["routes"][0]["route_geometry"] == sol["routes"][0]["route_geometry"]


def test_unsupported_algorithm_is_422(client):
    p = client.get("/api/scenarios/presets/C").json()
    cfg = p["config"] | {"algorithm": "legacy_vrptw_ls"}
    r = client.post("/api/solve", json={"scenario": p["scenario"], "config": cfg})
    assert r.status_code == 422


def test_compare_cvrp_vrptw(client):
    p = client.get("/api/scenarios/presets/A").json()
    r = client.post("/api/compare", json={"scenario": p["scenario"], "problem_types": ["cvrp", "vrptw"],
                                          "algorithms": ["nearest_neighbor", "ortools"], "time_limit_s": 1}).json()
    assert len(r["results"]) == 4 and "different models" in r["note"]


def test_import_csv_with_geocoding(client):
    csv = ("customer_id;address;latitude;longitude;demand;earliest_delivery;latest_delivery\n"
           "X1;Calle Sierpes 48;;;5;09:00;12:00\n"
           "X2;;37.3826;-5.9963;3;;\n")
    r = client.post("/api/import/customers", files={"file": ("c.csv", io.BytesIO(csv.encode()), "text/csv")}).json()
    assert not r["errors"]
    c1, c2 = r["customers"]
    assert "Sierpes" in c1["address"] and c1["earliest_delivery"] == 9 * 3600
    assert c2["latitude"] == pytest.approx(37.3826)


def test_validate_locations(client):
    r = client.post("/api/validate-locations", json={"points": [
        {"id": "ok", "latitude": 37.3891, "longitude": -5.9845},
        {"id": "madrid", "latitude": 40.4168, "longitude": -3.7038}]}).json()
    assert r["results"][0]["ok"] and not r["results"][1]["ok"]


def test_scenario_store_and_nearby(client):
    p = client.get("/api/scenarios/presets/A").json()
    sid = client.post("/api/scenarios", json={"scenario": p["scenario"]}).json()["id"]
    d = p["scenario"]["depots"][0]
    near = client.get(f"/api/scenarios/{sid}/nearby", params={"lat": d["latitude"], "lon": d["longitude"],
                                                             "radius_m": 50}).json()
    assert near[0]["id"] == d["depot_id"]
