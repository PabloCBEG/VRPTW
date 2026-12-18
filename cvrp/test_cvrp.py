import contextlib
import io
import random
import unittest
from pathlib import Path

import numpy as np

import CVRP_04 as cvrp

DATA = Path(__file__).resolve().parent


def quiet(fn, *args):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return fn(*args)


class NeighbourhoodTests(unittest.TestCase):
    def test_vectorised_neighbourhoods_match_reference_order(self):
        for n in (2, 3, 7, 12):
            route = random.sample(range(50), n)
            for positions, reference in ((cvrp._swap_positions, cvrp.neighbourhood_swap),
                                         (cvrp._insertion_positions, cvrp.neighbourhood_insertion)):
                self.assertEqual(np.asarray(route)[positions(n)].tolist(), reference(route))

    def test_best_neighbour_matches_min_over_reference(self):
        rng = random.Random(1)
        coords = [(rng.randint(0, 100), rng.randint(0, 100)) for _ in range(15)]
        dict_xy = dict(enumerate(coords))
        dist = cvrp.calculate_distance_matrix(coords)
        route = list(range(15))
        rng.shuffle(route)
        for positions, reference in ((cvrp._swap_positions, cvrp.neighbourhood_swap),
                                     (cvrp._insertion_positions, cvrp.neighbourhood_insertion)):
            best, length = cvrp._best_neighbour(route, dist, positions)
            expected = min(reference(route), key=lambda r: cvrp.objective_function(r, dict_xy))
            self.assertEqual(best, expected)
            self.assertAlmostEqual(length, cvrp.objective_function(expected, dict_xy), places=9)


class VndTests(unittest.TestCase):
    def test_vnd_returns_local_optimum_for_every_neighbourhood(self):
        rng = random.Random(7)
        coords = [(rng.randint(0, 100), rng.randint(0, 100)) for _ in range(20)]
        dist = cvrp.calculate_distance_matrix(coords)
        route = list(range(20))
        rng.shuffle(route)
        best, length = quiet(cvrp.vnd_for_cvrp, route, dict(enumerate(coords)), dist)
        self.assertLessEqual(length, cvrp._route_length(route, dist))
        for positions in cvrp.available_neigbourhoods:
            _, neighbour_length = cvrp._best_neighbour(best, dist, positions)
            self.assertGreaterEqual(neighbour_length, length)


class SolverTests(unittest.TestCase):
    def load(self, name):
        veh, cap, cust, x, y, demand, *_ = cvrp.read_txt_file(DATA / name)
        dict_xy = {c: (x[i], y[i]) for i, c in enumerate(cust)}
        return veh, cap, cust, dict_xy, cvrp.calculate_distance_matrix(list(zip(x, y))), demand

    def check_solution(self, routes, loads, cust, cap, demand):
        served = [c for r in routes for c in r if c != 0]
        self.assertEqual(sorted(served), cust[1:])                  # every customer exactly once
        for r, load in zip(routes, loads):
            self.assertEqual((r[0], r[-1]), (0, 0))                 # every route starts/ends at depot
            self.assertEqual(sum(demand[c] for c in r), load)
            self.assertLessEqual(load, cap)

    def test_solvers_produce_feasible_routes(self):
        for name in ("Datos01.txt", "Datos.txt"):
            veh, cap, cust, dict_xy, dist, demand = self.load(name)
            solvers = [cvrp.cvrp_solver_ls] + ([cvrp.cvrp_solver_vnd] if name == "Datos01.txt" else [])
            for solver in solvers:
                routes, loads = quiet(solver, list(range(len(cust))), dict_xy, dist, veh, cap, demand)
                self.check_solution(routes, loads, cust, cap, demand)

    def test_oversized_demand_is_rejected(self):
        veh, cap, cust, dict_xy, dist, demand = self.load("Datos01.txt")
        demand = list(demand)
        demand[3] = cap + 1
        with self.assertRaises(ValueError):
            quiet(cvrp.cvrp_solver_ls, list(range(len(cust))), dict_xy, dist, veh, cap, demand)

    def test_vehicle_shortage_is_reported(self):
        veh, cap, cust, dict_xy, dist, demand = self.load("Datos01.txt")
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            routes, _ = cvrp.cvrp_solver_ls(list(range(len(cust))), dict_xy, dist, 1, cap, demand)
        self.assertEqual(len(routes), 1)
        self.assertIn("unserved customers", err.getvalue())


if __name__ == "__main__":
    unittest.main()
