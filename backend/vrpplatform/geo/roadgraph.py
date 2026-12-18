"""
Road-network routing on the Sevilla OSM graph (built by vrpplatform.data.build_sevilla).

* Points are snapped to the nearest node of the drivable, strongly connected graph.
* Matrices are fastest-path (travel time) many-to-many Dijkstra results; the distance matrix
  holds the length of that same fastest path, so time and distance describe one road path.
* path_geometry() returns the exact edge geometries of that path, so a route's reported
  distance is the length of the polyline that is drawn.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree

DEFAULT_GRAPH = Path(os.environ.get("VRP_DATA_DIR", Path(__file__).resolve().parents[3] / "data" / "sevilla")) / "roadgraph.npz"
EARTH_R = 6371008.8
# Urban traffic factor applied to legal speed limits to estimate real driving speeds
# (signals, junctions, congestion). 1.0 = drive at the limit.
DEFAULT_SPEED_FACTOR = float(os.environ.get("VRP_SPEED_FACTOR", "0.75"))


def haversine_m(lon1, lat1, lon2, lat2):
    lon1, lat1, lon2, lat2 = map(np.radians, (lon1, lat1, lon2, lat2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_R * np.arcsin(np.sqrt(a))


def polyline_length_m(coords) -> float:
    c = np.asarray(coords, dtype=float)
    if len(c) < 2:
        return 0.0
    return float(haversine_m(c[:-1, 0], c[:-1, 1], c[1:, 0], c[1:, 1]).sum())


@dataclass
class SnapResult:
    node: int
    snapped_lonlat: tuple[float, float]
    distance_m: float


class RoadGraph:
    def __init__(self, path: Path | str = DEFAULT_GRAPH, speed_factor: float = DEFAULT_SPEED_FACTOR):
        z = np.load(path, allow_pickle=False)
        self.path = Path(path)
        self.node_lonlat = z["node_lonlat"]
        self.edge_u, self.edge_v = z["edge_u"], z["edge_v"]
        self.edge_length = z["edge_length_m"]
        self.edge_speed = z["edge_speed_kmh"].astype(np.float64)
        self.edge_class = z["edge_class"]
        self.edge_name = z["edge_name"]
        self.classes = [str(c) for c in z["classes"]]
        self.geom_offsets, self.geom = z["geom_offsets"], z["geom_lonlat"]
        self.arc_edge, self.arc_dir = z["arc_edge"], z["arc_dir"]
        self.speed_factor = speed_factor
        self.n = len(self.node_lonlat)

        fwd = self.arc_dir > 0
        self.arc_u = np.where(fwd, self.edge_u[self.arc_edge], self.edge_v[self.arc_edge])
        self.arc_v = np.where(fwd, self.edge_v[self.arc_edge], self.edge_u[self.arc_edge])
        self.arc_len = self.edge_length[self.arc_edge]
        self.arc_time = self.arc_len / (self.edge_speed[self.arc_edge] * self.speed_factor / 3.6)

        # Parallel arcs between the same node pair: keep the fastest one.
        order = np.lexsort((self.arc_time, self.arc_v, self.arc_u))
        key = self.arc_u[order] * self.n + self.arc_v[order]
        first = np.ones(len(order), dtype=bool)
        first[1:] = key[1:] != key[:-1]
        self._best_arc = order[first]
        bu, bv = self.arc_u[self._best_arc], self.arc_v[self._best_arc]
        # (u, v) -> arc used by Dijkstra, to rebuild paths from predecessor arrays.
        self._arc_lookup = dict(zip((bu * self.n + bv).tolist(), self._best_arc.tolist()))
        self._time_csr = csr_matrix((self.arc_time[self._best_arc], (bu, bv)), shape=(self.n, self.n))

        lat0 = math.radians(float(np.mean(self.node_lonlat[:, 1])))
        self._kx = math.cos(lat0) * EARTH_R * math.pi / 180
        self._ky = EARTH_R * math.pi / 180
        self._tree = cKDTree(np.c_[self.node_lonlat[:, 0] * self._kx, self.node_lonlat[:, 1] * self._ky])

    # ------------------------------------------------------------ queries
    @cached_property
    def bbox(self):
        lo, la = self.node_lonlat[:, 0], self.node_lonlat[:, 1]
        return float(lo.min()), float(la.min()), float(lo.max()), float(la.max())

    def contains(self, lon: float, lat: float) -> bool:
        w, s, e, n = self.bbox
        return w <= lon <= e and s <= lat <= n

    def snap(self, lon: float, lat: float) -> SnapResult:
        d, i = self._tree.query([lon * self._kx, lat * self._ky])
        x, y = self.node_lonlat[i]
        return SnapResult(int(i), (float(x), float(y)), float(d))

    def matrices(self, nodes: list[int]) -> tuple[np.ndarray, np.ndarray, list[list[np.ndarray]]]:
        """
        Return (distance_m, time_s, preds) for the fastest road path between every ordered pair.
        preds[k] is Dijkstra's predecessor array from nodes[k] (used to rebuild geometries).
        """
        nodes = np.asarray(nodes, dtype=np.int64)
        uniq, inv = np.unique(nodes, return_inverse=True)
        tmat, pred = dijkstra(self._time_csr, directed=True, indices=uniq, return_predecessors=True)
        k = len(nodes)
        T = np.zeros((k, k))
        D = np.zeros((k, k))
        for a in range(k):
            ia = inv[a]
            for b in range(k):
                if a == b:
                    continue
                ib = inv[b]
                T[a, b] = tmat[ia, uniq[ib]]
                if not np.isfinite(T[a, b]):
                    raise ValueError(f"no road path between node {nodes[a]} and {nodes[b]}")
                D[a, b] = sum(self.arc_len[arc] for arc in self._path_arcs(pred[ia], uniq[ia], uniq[ib]))
        return D, T, pred[inv]

    def _path_arcs(self, pred_row, src, dst):
        arcs = []
        v = dst
        while v != src:
            u = pred_row[v]
            if u < 0:
                raise ValueError("unreachable")
            arcs.append(self._arc_lookup[int(u) * self.n + int(v)])
            v = u
        arcs.reverse()
        return arcs

    def arc_coords(self, arc: int) -> np.ndarray:
        e = self.arc_edge[arc]
        c = self.geom[self.geom_offsets[e]:self.geom_offsets[e + 1]]
        return c if self.arc_dir[arc] > 0 else c[::-1]

    def path_geometry(self, pred_row, src: int, dst: int) -> tuple[list[list[float]], float, float]:
        """Exact polyline [[lon, lat], ...], length (m) and time (s) of the fastest path."""
        if src == dst:
            x, y = self.node_lonlat[src]
            return [[float(x), float(y)]], 0.0, 0.0
        arcs = self._path_arcs(pred_row, src, dst)
        parts = [self.arc_coords(arcs[0])]
        parts += [self.arc_coords(a)[1:] for a in arcs[1:]]
        coords = np.concatenate(parts)
        return coords.tolist(), float(sum(self.arc_len[a] for a in arcs)), float(sum(self.arc_time[a] for a in arcs))

    def roads_geojson(self, bbox, min_class: str | None = None, limit: int = 60000):
        """Edges intersecting bbox as GeoJSON (for the offline basemap)."""
        w, s, e, n = bbox
        mid = self.geom_offsets[:-1]
        x, y = self.geom[mid, 0], self.geom[mid, 1]
        sel = np.flatnonzero((x >= w) & (x <= e) & (y >= s) & (y <= n))[:limit]
        feats = []
        for ei in sel:
            c = self.geom[self.geom_offsets[ei]:self.geom_offsets[ei + 1]]
            feats.append({"type": "Feature",
                          "properties": {"class": self.classes[self.edge_class[ei]],
                                         "name": str(self.edge_name[ei])},
                          "geometry": {"type": "LineString", "coordinates": np.round(c, 6).tolist()}})
        return {"type": "FeatureCollection", "features": feats}


_GRAPH: RoadGraph | None = None


def get_graph() -> RoadGraph:
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = RoadGraph()
    return _GRAPH
