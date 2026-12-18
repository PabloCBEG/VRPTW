"""The refactored VRPTW_00.py on the original Solomon R101 files."""

import contextlib
import io
import sys

from conftest import ROOT

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "cvrp"))
import VRPTW_00 as v  # noqa: E402


def _solve(fname, method):
    vn, cap, cn, x, y, dem, rt, dd, st = v.read_txt_file(ROOT / fname)
    dxy = {cn[i]: (x[i], y[i]) for i in range(len(cn))}
    D = v.calculate_distance_matrix(list(zip(x, y)))
    fn = v.vrptw_solver_vnd if method == "vnd" else v.vrptw_solver_ls
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        routes, times, waits = fn(list(range(len(cn))), dxy, D, vn, st, dd, readytime=rt, demand=dem, capacity=cap)
    return (D, rt, dd, st, dem, cap, vn), routes, times


def test_routes_feasible_on_r101():
    for method in ("ls", "vnd"):
        (D, rt, dd, st, dem, cap, vn), routes, times = _solve("Datos01.txt", method)
        assert len(routes) <= vn
        seen = set()
        for r, ts in zip(routes, times):
            assert r[0] == 0 and r[-1] == 0 and len(r) > 2          # no empty [0, 0] routes
            t, load = 0.0, 0
            for prev, c, start in zip(r, r[1:-1], ts):
                arrival = t + D[prev, c]
                s = max(arrival, rt[c])
                assert abs(s - start) <= 0.5
                assert s <= dd[c]
                t = s + st[c]
                load += dem[c]
                assert c not in seen
                seen.add(c)
            assert t + D[r[-2], 0] <= dd[0]
            assert load <= cap


def test_no_infinite_empty_routes_when_nothing_fits():
    # a fleet of 3 on R101's 100 customers cannot serve everyone; the solver must stop cleanly
    vn, cap, cn, x, y, dem, rt, dd, st = v.read_txt_file(ROOT / "Datos.txt")
    dxy = {cn[i]: (x[i], y[i]) for i in range(len(cn))}
    D = v.calculate_distance_matrix(list(zip(x, y)))
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        routes, _, _ = v.vrptw_solver_ls(list(range(len(cn))), dxy, D, 3, st, dd, readytime=rt, demand=dem,
                                         capacity=cap)
    assert 0 < len(routes) <= 3 and all(len(r) > 2 for r in routes)


def test_engine_is_shared_with_cvrp():
    import CVRP_04
    assert v.read_txt_file is CVRP_04.read_txt_file
    assert v.shared is CVRP_04
