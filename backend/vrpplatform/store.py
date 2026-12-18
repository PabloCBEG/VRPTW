"""
Persistence for scenarios, solutions and benchmark runs (SQLAlchemy Core).

DATABASE_URL defaults to a local SQLite file. With PostgreSQL + PostGIS
(postgresql+psycopg://...), every depot and customer is also written to a `locations` table with
a geography(Point) column and a GiST index, and nearby() runs ST_DWithin in the database.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from functools import lru_cache
from pathlib import Path

from sqlalchemy import (JSON, Column, Float, MetaData, String, Table, Text, create_engine, insert, select,
                        text)

# On Vercel only /tmp is writable (and it is per instance, so saved scenarios are not durable there).
_STATE = os.environ.get("VRP_STATE_DIR") or ("/tmp/vrp" if os.environ.get("VERCEL") else
                                              Path(__file__).resolve().parents[2] / "var")
DEFAULT_DB = f"sqlite:///{Path(_STATE) / 'platform.db'}"

meta = MetaData()
scenarios = Table("scenarios", meta,
                  Column("id", String(32), primary_key=True), Column("name", String(200)),
                  Column("description", Text), Column("data", JSON), Column("config", JSON),
                  Column("created", Float))
solutions = Table("solutions", meta,
                  Column("id", String(32), primary_key=True), Column("scenario_id", String(32), index=True),
                  Column("problem_type", String(16)), Column("algorithm", String(40)),
                  Column("status", String(24)), Column("metrics", JSON), Column("solution", JSON),
                  Column("created", Float))
benchmarks = Table("benchmarks", meta,
                   Column("id", String(32), primary_key=True), Column("request", JSON),
                   Column("results", JSON), Column("created", Float))


class Store:
    def __init__(self, url: str | None = None):
        url = url or os.environ.get("DATABASE_URL") or DEFAULT_DB
        if url.startswith("sqlite:///"):
            Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        if url.startswith("sqlite"):
            from sqlalchemy.pool import StaticPool
            kw = {"connect_args": {"check_same_thread": False}}
            if url in ("sqlite://", "sqlite:///:memory:"):
                kw["poolclass"] = StaticPool
            self.engine = create_engine(url, future=True, **kw)
        else:
            self.engine = create_engine(url, future=True)
        self.postgis = self.engine.dialect.name == "postgresql"
        meta.create_all(self.engine)
        if self.postgis:
            with self.engine.begin() as c:
                c.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
                c.execute(text("""CREATE TABLE IF NOT EXISTS locations (
                    scenario_id varchar(32), kind varchar(16), ref_id varchar(64), name text,
                    geom geography(Point, 4326))"""))
                c.execute(text("CREATE INDEX IF NOT EXISTS locations_geom ON locations USING gist (geom)"))

    # ---------------------------------------------------------------- scenarios
    def save_scenario(self, data: dict, config: dict | None = None) -> str:
        sid = uuid.uuid4().hex[:12]
        with self.engine.begin() as c:
            c.execute(insert(scenarios).values(id=sid, name=data.get("name", ""), description=data.get("description", ""),
                                               data=data, config=config or {}, created=time.time()))
            if self.postgis:
                rows = [{"s": sid, "k": "depot", "r": d["depot_id"], "n": d["name"], "x": d["longitude"],
                         "y": d["latitude"]} for d in data["depots"]]
                rows += [{"s": sid, "k": "customer", "r": d["customer_id"], "n": d.get("name", ""),
                          "x": d["longitude"], "y": d["latitude"]} for d in data["customers"]]
                c.execute(text("INSERT INTO locations VALUES (:s, :k, :r, :n, "
                               "ST_SetSRID(ST_MakePoint(:x, :y), 4326)::geography)"), rows)
        return sid

    def list_scenarios(self) -> list[dict]:
        with self.engine.connect() as c:
            rows = c.execute(select(scenarios.c.id, scenarios.c.name, scenarios.c.description, scenarios.c.created)
                             .order_by(scenarios.c.created.desc())).mappings().all()
        return [dict(r) for r in rows]

    def get_scenario(self, sid: str) -> dict | None:
        with self.engine.connect() as c:
            r = c.execute(select(scenarios).where(scenarios.c.id == sid)).mappings().first()
        return dict(r) if r else None

    def nearby(self, sid: str, lat: float, lon: float, radius_m: float) -> list[dict]:
        if self.postgis:
            with self.engine.connect() as c:
                rows = c.execute(text(
                    "SELECT kind, ref_id, name, ST_Distance(geom, ST_SetSRID(ST_MakePoint(:x,:y),4326)::geography) d "
                    "FROM locations WHERE scenario_id=:s AND "
                    "ST_DWithin(geom, ST_SetSRID(ST_MakePoint(:x,:y),4326)::geography, :r) ORDER BY d"),
                    {"s": sid, "x": lon, "y": lat, "r": radius_m}).all()
            return [{"kind": k, "id": i, "name": n, "distance_m": round(d, 1)} for k, i, n, d in rows]
        from .geo.roadgraph import haversine_m
        sc = self.get_scenario(sid)
        if not sc:
            return []
        out = []
        for kind, key, items in (("depot", "depot_id", sc["data"]["depots"]),
                                 ("customer", "customer_id", sc["data"]["customers"])):
            for it in items:
                d = float(haversine_m(lon, lat, it["longitude"], it["latitude"]))
                if d <= radius_m:
                    out.append({"kind": kind, "id": it[key], "name": it.get("name", ""), "distance_m": round(d, 1)})
        return sorted(out, key=lambda r: r["distance_m"])

    # ---------------------------------------------------------------- solutions
    def save_solution(self, sol: dict, scenario_id: str | None = None) -> str:
        with self.engine.begin() as c:
            c.execute(insert(solutions).values(id=sol["solution_id"], scenario_id=scenario_id,
                                               problem_type=sol["problem_type"], algorithm=sol["algorithm"],
                                               status=sol["status"], metrics=sol["metrics"], solution=sol,
                                               created=time.time()))
        return sol["solution_id"]

    def get_solution(self, sid: str) -> dict | None:
        with self.engine.connect() as c:
            r = c.execute(select(solutions.c.solution).where(solutions.c.id == sid)).first()
        return r[0] if r else None

    def list_solutions(self, scenario_id: str | None = None, limit: int = 100) -> list[dict]:
        q = select(solutions.c.id, solutions.c.scenario_id, solutions.c.problem_type, solutions.c.algorithm,
                   solutions.c.status, solutions.c.metrics, solutions.c.created).order_by(solutions.c.created.desc())
        if scenario_id:
            q = q.where(solutions.c.scenario_id == scenario_id)
        with self.engine.connect() as c:
            return [dict(r) for r in c.execute(q.limit(limit)).mappings().all()]

    # ---------------------------------------------------------------- benchmarks
    def save_benchmark(self, request: dict, results: list[dict]) -> str:
        bid = uuid.uuid4().hex[:12]
        with self.engine.begin() as c:
            c.execute(insert(benchmarks).values(id=bid, request=request, results=results, created=time.time()))
        return bid

    def list_benchmarks(self) -> list[dict]:
        with self.engine.connect() as c:
            rows = c.execute(select(benchmarks).order_by(benchmarks.c.created.desc()).limit(50)).mappings().all()
        return [dict(r) for r in rows]


@lru_cache(maxsize=1)
def get_store() -> Store:
    return Store()


def dumps(obj) -> str:
    return json.dumps(obj, default=str)
