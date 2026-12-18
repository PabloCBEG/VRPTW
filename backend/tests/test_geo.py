"""Road network, matrices, geometry and geocoding."""

import numpy as np
from scipy.sparse.csgraph import connected_components

from vrpplatform.geo.roadgraph import haversine_m, polyline_length_m


def test_graph_is_strongly_connected(graph):
    n, _ = connected_components(graph._time_csr, directed=True, connection="strong")
    assert n == 1


def test_graph_has_one_way_streets(graph):
    # Sevilla's old town is full of one-way streets; they must survive the build.
    assert (graph.arc_dir < 0).sum() < len(graph.edge_u)          # not every edge has a reverse arc


def test_one_way_edges_have_no_reverse_arc(graph):
    oneway = np.load(graph.path)["edge_oneway"]
    rev_edges = set(graph.arc_edge[graph.arc_dir < 0].tolist())
    ow = np.flatnonzero(oneway)[:2000]
    assert not any(int(e) in rev_edges for e in ow)


def _points(graph, n=12, seed=3):
    rng = np.random.default_rng(seed)
    pts = [(-5.99 + rng.normal(0, 0.015), 37.39 + rng.normal(0, 0.015)) for _ in range(n)]
    return [graph.snap(x, y).node for x, y in pts]


def test_distance_matrix_matches_path_geometry(graph):
    nodes = _points(graph)
    D, T, P = graph.matrices(nodes)
    for a in range(len(nodes)):
        for b in range(len(nodes)):
            if a == b:
                continue
            coords, length, t = graph.path_geometry(P[a], nodes[a], nodes[b])
            assert abs(length - D[a, b]) < 1e-6
            assert abs(polyline_length_m(coords) - D[a, b]) < 0.5
            assert abs(t - T[a, b]) < 1e-6
            # the geometry really goes from a to b
            assert np.allclose(coords[0], graph.node_lonlat[nodes[a]])
            assert np.allclose(coords[-1], graph.node_lonlat[nodes[b]])


def test_travel_time_matrix_triangle_inequality(graph):
    nodes = _points(graph, 10, seed=7)
    _, T, _ = graph.matrices(nodes)
    k = len(nodes)
    for a in range(k):
        for b in range(k):
            for c in range(k):
                assert T[a, c] <= T[a, b] + T[b, c] + 1e-6


def test_road_distance_is_at_least_straight_line(graph):
    nodes = _points(graph, 10, seed=11)
    D, _, _ = graph.matrices(nodes)
    ll = graph.node_lonlat[nodes]
    for a in range(len(nodes)):
        for b in range(len(nodes)):
            straight = haversine_m(ll[a, 0], ll[a, 1], ll[b, 0], ll[b, 1])
            assert D[a, b] + 1e-6 >= straight


def test_matrix_is_asymmetric_somewhere(graph):
    # one-way streets make some A->B and B->A road distances differ
    nodes = _points(graph, 15, seed=5)
    D, _, _ = graph.matrices(nodes)
    assert np.abs(D - D.T).max() > 10


def test_geocode_finds_real_address():
    from vrpplatform.geo.geocode import geocode
    hits = geocode("Calle Sierpes 48 Sevilla")
    assert hits, "no result"
    h = hits[0]
    assert "Sierpes" in h["label"]
    # Calle Sierpes is in the old town, near Plaza Nueva / La Campana
    assert abs(h["latitude"] - 37.391) < 0.006 and abs(h["longitude"] + 5.995) < 0.006


def test_reverse_geocode_roundtrip():
    from vrpplatform.geo.geocode import get_index
    idx = get_index()
    i = 1234
    hit = idx.reverse(float(idx.lat[i]), float(idx.lon[i]))
    assert hit["distance_m"] < 1.0


def test_depot_catalog_labels_and_coverage(graph):
    from vrpplatform.scenarios import depot_catalog
    deps = depot_catalog()
    levels = {d.verification for d in deps}
    assert "verified_distribution_center" in levels and "industrial_area" in levels
    for d in deps:
        assert d.evidence, f"{d.depot_id} has no evidence"
        assert graph.contains(d.longitude, d.latitude)
        assert graph.snap(d.longitude, d.latitude).distance_m < 250
        if d.verification == "industrial_area":
            assert "not itself a distribution centre" in d.notes.lower()


def test_osrm_crosscheck_parsing():
    """The OSRM cross-check tool parses /table responses (OSRM itself is optional and not called)."""
    from vrpplatform.geo.osrm import compare, osrm_table

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"code": "Ok", "distances": [[0, 1000], [1100, 0]], "durations": [[0, 100], [120, 0]]}

    class Client:
        def get(self, url, params=None, timeout=None):
            assert "/table/v1/driving/-5.990000,37.380000;-5.980000,37.390000" in url
            return Resp()

    D, T = osrm_table("http://osrm", [(-5.99, 37.38), (-5.98, 37.39)], client=Client())
    r = compare(D * 1.1, T, D, T)
    assert abs(r["distance_rel_diff_median"] - 0.1) < 1e-9 and r["duration_rel_diff_median"] == 0
