# Building VRPTW solver using metaheuristics from scratch.
#
# Route-first / cluster-second, like the CVRP solver: improve one open tour of the pending
# customers (VND or swap Local Search), then fill one vehicle along that tour while the next
# customer is still feasible. The only part that differs from CVRP is the feasibility rule
# used to fill a vehicle (time windows instead of capacity alone), so the tour-improvement
# engine, the instance reader and the plots are shared with cvrp/CVRP_04.py instead of being
# duplicated here.

import argparse
import sys
from pathlib import Path
from time import time

import numpy as np

_CVRP_DIR = Path(__file__).resolve().parent / "cvrp"
if str(_CVRP_DIR) not in sys.path:
    sys.path.insert(0, str(_CVRP_DIR))

import CVRP_04 as shared                                    # noqa: E402  (shared engine)
from CVRP_04 import (                                        # noqa: E402,F401  (re-exported)
    read_txt_file, distance, total_distance, objective_function,
    calculate_distance_matrix, calculate_distance, plot_problem, plot_solution,
    swap, neighbourhood_swap, neighbourhood_insertion, current_distance_array,
    u_array_for_plotting, color_plot_array,
)

vehicle_cost = 100
# avgspeed = 60
# for computation:
avgspeed = 1

DEFAULT_DATA_FILE = Path(__file__).resolve().parent / "Datos.txt"


def vnd_for_vrptw(route, dict_xy, dist_matrix=None):
    """Standard VND (swap, then insertion) over the open tour; shared with CVRP."""
    return shared.vnd_for_cvrp(route, dict_xy, dist_matrix)


def local_search_for_vrptw(initial_solution, dict_xy, dist_matrix=None):
    """Best-improvement swap Local Search over the open tour; shared with CVRP."""
    return shared.local_search_for_cvrp(initial_solution, dict_xy, dist_matrix)


def _vrptw_solver(improve, route, dict_xy, dist_matrix, veh_num, servicetime, duedate,
                  readytime=None, demand=None, capacity=None, time_matrix=None):
    """
    Fill vehicles one at a time along the improved tour of the pending customers.

    A customer c is appended to the current vehicle when, leaving the previous stop of
    *that vehicle* at time t:
        arrival  = t + travel(prev, c)
        start    = max(arrival, readytime[c])        (wait if the vehicle is early)
        start <= duedate[c]                          (latest service start)
        start + servicetime[c] + travel(c, 0) <= duedate[0]   (back before the depot closes)
        load + demand[c] <= capacity                 (only when demand/capacity are given)

    Travel time is time_matrix[i, j] when given, otherwise dist_matrix[i, j] / avgspeed.
    Returns (routes, deliverytimes, waitingtimes); every route starts and ends at the depot (0)
    and deliverytimes[k][i] is the service start time at the i-th customer of route k.
    """
    readytime = readytime if readytime is not None else [0.0] * dist_matrix.shape[0]
    if time_matrix is None:
        time_matrix = dist_matrix / avgspeed
    if demand is not None and capacity is not None:
        oversized = [c for c in route if c != 0 and demand[c] > capacity]
        if oversized:
            raise ValueError(f"Customers {oversized} have a demand greater than the vehicle capacity ({capacity})")

    route = list(route)                                     # do not mutate the caller's list
    num_points = dist_matrix.shape[0]
    visited = np.zeros(num_points, dtype=bool)
    visited[0] = True
    routes, deliverytimes, waitingtimes = [], [], []

    while not visited.all() and len(routes) < veh_num:
        new_route, _ = improve(route, dict_xy, dist_matrix)
        route_aux = [0]
        deliverytime = []
        waiting = 0.0
        t = 0.0
        load = 0

        for customer in new_route:
            if customer == 0:
                continue
            prev = route_aux[-1]
            arrival = t + time_matrix[prev, customer]
            start = max(arrival, readytime[customer])
            fits_load = demand is None or capacity is None or load + demand[customer] <= capacity
            if (fits_load and start <= duedate[customer]
                    and start + servicetime[customer] + time_matrix[customer, 0] <= duedate[0]):
                route_aux.append(customer)
                waiting += start - arrival
                t = start + servicetime[customer]
                if demand is not None:
                    load += demand[customer]
                visited[customer] = True
                deliverytime.append(int(round(start)))
            else:
                break
        route_aux.append(0)                                 # every route returns to the depot

        if len(route_aux) == 2:
            # Not even the first pending customer fits a fresh vehicle: no further vehicle can
            # help with this tour, so stop instead of producing empty [0, 0] routes.
            break

        routes.append(route_aux)
        deliverytimes.append(deliverytime)
        waitingtimes.append(round(float(waiting), 2))

        served = set(route_aux[1:-1])
        route = [c for c in route if c not in served]

    if not visited.all():
        pending = np.flatnonzero(~visited).tolist()
        print(f"WARNING: {len(routes)} of {veh_num} vehicles used; unserved customers: {pending}", file=sys.stderr)

    return routes, deliverytimes, waitingtimes


def vrptw_solver_vnd(route, dict_xy, dist_matrix, veh_num, servicetime, duedate, **kw):
    return _vrptw_solver(vnd_for_vrptw, route, dict_xy, dist_matrix, veh_num, servicetime, duedate, **kw)


def vrptw_solver_ls(route, dict_xy, dist_matrix, veh_num, servicetime, duedate, **kw):
    return _vrptw_solver(local_search_for_vrptw, route, dict_xy, dist_matrix, veh_num, servicetime, duedate, **kw)


def total_cost(routes, dist_matrix):
    cost = sum(shared._route_length(r, dist_matrix) for r in routes)
    return cost + len(routes) * vehicle_cost


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="VRPTW solver using VND or Local Search.")
    parser.add_argument("data_file", nargs="?", default=DEFAULT_DATA_FILE,
                        help="Solomon-format instance (default: Datos.txt next to this script)")
    parser.add_argument("--method", choices=["vnd", "ls"], default="ls",
                        help="improvement heuristic (default: ls)")
    parser.add_argument("--no-plot", action="store_true", help="skip the matplotlib figures")
    return parser.parse_args(argv)


# Main function
def main(argv=None):
    args = parse_args(argv)

    t1 = time()

    veh_num, capacity, custnum, coordx, coordy, demand, readytime, duedate, servicetime = read_txt_file(args.data_file)

    dict_xy = {custnum[i]: (coordx[i], coordy[i]) for i in range(len(custnum))}

    distanceMatrix = calculate_distance_matrix(list(zip(coordx, coordy)))

    initial_route = list(range(len(custnum)))

    solver = vrptw_solver_vnd if args.method == "vnd" else vrptw_solver_ls
    routes, deliverytimes, waitingtimes = solver(initial_route, dict_xy, distanceMatrix, veh_num,
                                                 servicetime, duedate, readytime=readytime,
                                                 demand=demand, capacity=capacity)

    t2 = time()

    print("Vector de tiempos de entrega: ", deliverytimes, "\n")
    print("Tiempos de espera por ruta: ", waitingtimes, "\n")
    print("Routes:", routes, "\n")
    print("Total cost: ", total_cost(routes, distanceMatrix), "\n")
    print("Execution time: ",   t2 - t1, "\n")

    if args.no_plot:
        return

    import matplotlib.pyplot as plt
    plt.figure(1)
    colors = [color_plot_array[u - 1] for u in u_array_for_plotting]
    plt.scatter(range(len(current_distance_array)), current_distance_array, c=colors)
    plt.title('Convergencia a la mejor solucion obtenida')
    plt.figure(2)
    plot_problem(dict_xy)
    plot_solution(routes, dict_xy)

    plt.show()


# Run the main function
if __name__ == '__main__':
    main()
