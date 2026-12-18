"""
Build the Sevilla geographic data used by the platform from Overture Maps (OSM-derived).

    python -m vrpplatform.data.build_sevilla            # download + build everything
    python -m vrpplatform.data.build_sevilla --skip-download   # rebuild from cached parquet

Sources (anonymous public S3, no API key):
    s3://overturemaps-us-west-2/release/<release>/theme=transportation/type=segment   roads
    s3://overturemaps-us-west-2/release/<release>/theme=addresses/type=address        geocoding
    s3://overturemaps-us-west-2/release/<release>/theme=buildings/type=building       3D buildings
    s3://overturemaps-us-west-2/release/<release>/theme=base/type=land_use            depot areas

Road segments in Overture's transportation theme come from OpenStreetMap (ODbL). The output is
a directed, drivable road graph with one-way restrictions, legal speed limits, and the exact
geometry of every edge, so route distances are sums of real geometry lengths.

Outputs (in data/sevilla/):
    roadgraph.npz          directed graph (CSR-ready arrays + edge geometry pool)
    addresses.parquet      street/number/postcode/locality/lon/lat for offline geocoding
    buildings.json.gz      footprints + heights for the offline 3D basemap (optional)
    MANIFEST.json          release, bbox, counts, licence and build time
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import time
from pathlib import Path

import numpy as np

RELEASE = "2026-12-16.0"
# Sevilla city and the inner metropolitan ring (Dos Hermanas, Alcalá, Aljarafe, La Rinconada).
BBOX = (-6.12, 37.24, -5.82, 37.50)
DATA_DIR = Path(__file__).resolve().parents[3] / "data" / "sevilla"
CACHE_DIR = DATA_DIR / ".cache"

DRIVABLE = {"motorway", "trunk", "primary", "secondary", "tertiary", "residential",
            "living_street", "unclassified", "service"}
# Default legal speeds (km/h) when OSM has no maxspeed. Spain's 2021 urban rule sets 30 km/h on
# single-lane urban streets and 50 km/h on multi-lane ones; interurban values follow the
# Reglamento General de Circulación.
DEFAULT_SPEED = {"motorway": 120, "trunk": 100, "primary": 50, "secondary": 50, "tertiary": 40,
                 "residential": 30, "living_street": 20, "unclassified": 40, "service": 20}
EARTH_R = 6371008.8


def _haversine(lon1, lat1, lon2, lat2):
    lon1, lat1, lon2, lat2 = map(np.radians, (lon1, lat1, lon2, lat2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_R * np.arcsin(np.sqrt(a))


def download(themes=("segment", "address", "building", "land_use")):
    import pyarrow.compute as pc
    import pyarrow.dataset as ds
    import pyarrow.fs as pafs
    import pyarrow.parquet as pq

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    fs = pafs.S3FileSystem(anonymous=True, region="us-west-2")
    w, s, e, n = BBOX
    spec = {
        "segment": ("transportation", ["id", "geometry", "class", "subclass", "connectors",
                                       "access_restrictions", "speed_limits", "names"]),
        "address": ("addresses", ["id", "geometry", "street", "number", "unit", "postcode",
                                  "address_levels", "country"]),
        "building": ("buildings", ["id", "geometry", "height", "num_floors", "class"]),
        "land_use": ("base", ["id", "geometry", "names", "class", "subtype", "sources"]),
    }
    for typ in themes:
        theme, cols = spec[typ]
        d = ds.dataset(f"overturemaps-us-west-2/release/{RELEASE}/theme={theme}/type={typ}/",
                       filesystem=fs, format="parquet")
        flt = ((pc.field(("bbox", "xmin")) < e) & (pc.field(("bbox", "xmax")) > w)
               & (pc.field(("bbox", "ymin")) < n) & (pc.field(("bbox", "ymax")) > s))
        if typ == "segment":
            flt = flt & (pc.field("subtype") == "road")
        if typ == "address":
            flt = flt & (pc.field("country") == "ES")
        t0 = time.time()
        tab = d.to_table(columns=[c for c in cols if c in d.schema.names], filter=flt)
        pq.write_table(tab, CACHE_DIR / f"{typ}.parquet")
        print(f"{typ}: {tab.num_rows} rows in {time.time() - t0:.1f}s")


# ---------------------------------------------------------------- road graph

def _motor_access(rules):
    """Return (drivable, forward_ok_ranges, backward_ok) for a segment's access_restrictions."""
    blocked_backward = []           # list of (a, b) linear ranges where backward travel is denied
    drivable = True
    if not rules:
        return True, blocked_backward
    motor = {None, "motor_vehicle", "vehicle", "car", "hgv"}

    def applies(rule):
        modes = (rule.get("when") or {}).get("mode")
        return modes is None or any(m in motor for m in modes)

    for r in rules:
        when = r.get("when") or {}
        if r.get("access_type") != "denied" or not applies(r):
            continue
        if when.get("vehicle") or when.get("during") or when.get("using") or when.get("recognized"):
            continue                # size/time-conditional bans are not modelled
        heading = when.get("heading")
        between = r.get("between") or [0.0, 1.0]
        if heading == "backward":
            blocked_backward.append(tuple(between))
        elif heading is None and between == [0.0, 1.0]:
            drivable = False
    if not drivable:
        # Destination access (e.g. "motor_vehicle allowed at_destination") keeps it usable for deliveries.
        for r in rules:
            when = r.get("when") or {}
            if r.get("access_type") in ("allowed", "designated") and applies(r) and \
                    (when.get("mode") or when.get("using")):
                drivable = True
    for r in rules:                 # access=private
        when = r.get("when") or {}
        if r.get("access_type") == "allowed" and (when.get("recognized") or []) == ["as_private"] \
                and not r.get("between"):
            drivable = False
    return drivable, blocked_backward


def _speed_at(limits, cls, a, b):
    mid = (a + b) / 2
    for lim in limits or []:
        if lim.get("when"):
            continue
        rng = lim.get("between") or [0.0, 1.0]
        ms = lim.get("max_speed")
        if ms and rng[0] <= mid <= rng[1]:
            v = float(ms["value"])
            return v * 1.609344 if ms.get("unit") == "mph" else v
    return float(DEFAULT_SPEED[cls])


def build_roadgraph():
    import pyarrow.parquet as pq
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import connected_components
    from shapely import wkb
    from shapely.ops import substring

    tab = pq.read_table(CACHE_DIR / "segment.parquet").to_pylist()
    node_index: dict[str, int] = {}
    node_xy: list[tuple[float, float]] = []
    eu, ev, elen, espeed, ecls, ename, egeom = [], [], [], [], [], [], []
    oneway_flags = []               # True when the reverse direction is forbidden
    classes = sorted(DRIVABLE)

    def node(cid, xy):
        if cid not in node_index:
            node_index[cid] = len(node_xy)
            node_xy.append(xy)
        return node_index[cid]

    for seg in tab:
        cls = seg["class"]
        if cls not in DRIVABLE:
            continue
        ok, blocked_back = _motor_access(seg["access_restrictions"])
        if not ok:
            continue
        line = wkb.loads(seg["geometry"])
        conns = sorted(seg["connectors"] or [], key=lambda c: c["at"])
        if len(conns) < 2:
            continue
        name = ((seg.get("names") or {}).get("primary") or "")[:60]
        for c0, c1 in zip(conns, conns[1:]):
            a, b = float(c0["at"]), float(c1["at"])
            if b - a <= 1e-9:
                continue
            piece = line if (a == 0.0 and b == 1.0) else substring(line, a, b, normalized=True)
            coords = np.asarray(piece.coords, dtype=float)
            if len(coords) < 2:
                continue
            u = node(c0["connector_id"], tuple(coords[0]))
            v = node(c1["connector_id"], tuple(coords[-1]))
            if u == v:
                continue
            # Connector positions are computed per segment and can differ by a few metres between
            # the segments that share a connector; pin both ends to the node so consecutive edges
            # join exactly and path length == polyline length.
            coords[0], coords[-1] = node_xy[u], node_xy[v]
            length = float(_haversine(coords[:-1, 0], coords[:-1, 1], coords[1:, 0], coords[1:, 1]).sum())
            back_blocked = any(lo <= (a + b) / 2 <= hi for lo, hi in blocked_back)
            eu.append(u); ev.append(v); elen.append(length)
            espeed.append(_speed_at(seg["speed_limits"], cls, a, b))
            ecls.append(classes.index(cls)); ename.append(name); egeom.append(coords)
            oneway_flags.append(back_blocked)

    n = len(node_xy)
    m = len(eu)
    eu, ev = np.array(eu), np.array(ev)
    oneway = np.array(oneway_flags)
    # Directed arcs: every edge forward; reverse arcs for two-way edges.
    rev = np.flatnonzero(~oneway)
    arc_edge = np.concatenate([np.arange(m), rev])
    arc_dir = np.concatenate([np.ones(m, np.int8), -np.ones(len(rev), np.int8)])
    arc_u = np.where(arc_dir > 0, eu[arc_edge], ev[arc_edge])
    arc_v = np.where(arc_dir > 0, ev[arc_edge], eu[arc_edge])

    # Keep the largest strongly connected component so every node can reach every other node.
    g = csr_matrix((np.ones(len(arc_u)), (arc_u, arc_v)), shape=(n, n))
    ncomp, labels = connected_components(g, directed=True, connection="strong")
    main = np.bincount(labels).argmax()
    keep_node = labels == main
    keep_arc = keep_node[arc_u] & keep_node[arc_v]
    new_id = -np.ones(n, dtype=np.int64)
    new_id[keep_node] = np.arange(keep_node.sum())
    used_edges = np.unique(arc_edge[keep_arc])
    edge_new = -np.ones(m, dtype=np.int64)
    edge_new[used_edges] = np.arange(len(used_edges))

    geom_offsets = [0]
    pool = []
    for e in used_edges:
        pool.append(egeom[e])
        geom_offsets.append(geom_offsets[-1] + len(egeom[e]))
    pool = np.concatenate(pool).astype(np.float64)

    out = dict(
        node_lonlat=np.asarray(node_xy, dtype=np.float64)[keep_node],
        edge_u=new_id[eu[used_edges]], edge_v=new_id[ev[used_edges]],
        edge_length_m=np.asarray(elen)[used_edges].astype(np.float64),
        edge_speed_kmh=np.asarray(espeed)[used_edges].astype(np.float32),
        edge_class=np.asarray(ecls, dtype=np.int8)[used_edges],
        edge_oneway=oneway[used_edges],
        edge_name=np.asarray(ename, dtype=object)[used_edges].astype("U60"),
        geom_offsets=np.asarray(geom_offsets, dtype=np.int64),
        geom_lonlat=pool,
        arc_edge=edge_new[arc_edge[keep_arc]], arc_dir=arc_dir[keep_arc],
        classes=np.asarray(classes),
    )
    np.savez_compressed(DATA_DIR / "roadgraph.npz", **out)
    stats = dict(nodes=int(keep_node.sum()), edges=int(len(used_edges)), arcs=int(keep_arc.sum()),
                 oneway_edges=int(oneway[used_edges].sum()), dropped_nodes=int(n - keep_node.sum()),
                 components=int(ncomp))
    print("roadgraph:", stats)
    return stats


# ---------------------------------------------------------------- addresses

def build_addresses():
    import pyarrow as pa
    import pyarrow.parquet as pq
    from shapely import wkb

    tab = pq.read_table(CACHE_DIR / "address.parquet").to_pylist()
    rows = {"street": [], "number": [], "postcode": [], "locality": [], "lon": [], "lat": []}
    for r in tab:
        if not r.get("street"):
            continue
        p = wkb.loads(r["geometry"])
        levels = r.get("address_levels") or []
        locality = levels[-1]["value"] if levels else ""
        rows["street"].append(r["street"]); rows["number"].append(r.get("number") or "")
        rows["postcode"].append(r.get("postcode") or ""); rows["locality"].append(locality or "")
        rows["lon"].append(round(p.x, 6)); rows["lat"].append(round(p.y, 6))
    pq.write_table(pa.table(rows), DATA_DIR / "addresses.parquet", compression="zstd")
    print("addresses:", len(rows["street"]))
    return len(rows["street"])


# ---------------------------------------------------------------- buildings

def build_buildings():
    import pyarrow.parquet as pq
    from shapely import wkb

    tab = pq.read_table(CACHE_DIR / "building.parquet").to_pylist()
    feats = []
    for r in tab:
        g = wkb.loads(r["geometry"])
        if g.geom_type == "MultiPolygon":
            g = max(g.geoms, key=lambda p: p.area)
        if g.geom_type != "Polygon":
            continue
        g = g.simplify(0.00001)
        h = r.get("height") or ((r.get("num_floors") or 0) * 3.2) or 8.0
        ring = [[round(x, 6), round(y, 6)] for x, y in g.exterior.coords]
        feats.append([round(float(h), 1), ring])
    with gzip.open(DATA_DIR / "buildings.json.gz", "wt") as f:
        json.dump(feats, f, separators=(",", ":"))
    print("buildings:", len(feats))
    return len(feats)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skip-download", action="store_true")
    ap.add_argument("--only", choices=["roads", "addresses", "buildings"], action="append")
    args = ap.parse_args(argv)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    only = set(args.only or ["roads", "addresses", "buildings"])
    themes = [t for t, k in (("segment", "roads"), ("address", "addresses"), ("building", "buildings"))
              if k in only]
    if not args.skip_download:
        download(themes)
    manifest = {"source": "Overture Maps Foundation (OpenStreetMap-derived roads, ODbL)",
                "release": RELEASE, "bbox": BBOX, "built": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    mf = DATA_DIR / "MANIFEST.json"
    if mf.exists():
        manifest = {**json.loads(mf.read_text()), **manifest}
    if "roads" in only:
        manifest["roadgraph"] = build_roadgraph()
    if "addresses" in only:
        manifest["addresses"] = build_addresses()
    if "buildings" in only:
        manifest["buildings"] = build_buildings()
    mf.write_text(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
