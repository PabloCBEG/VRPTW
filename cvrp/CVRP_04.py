# Building CVRP solver using metaheuristics from scratch.

import argparse
import sys
from functools import lru_cache
from pathlib import Path
from time import time

import numpy as np
import matplotlib.pyplot as plt

vehicle_cost = 100
avgspeed = 1

DEFAULT_DATA_FILE = Path(__file__).resolve().parent / "Datos.txt"

def read_txt_file(filename):
    """
    Read a Solomon-format instance (header, vehicle block, customer table).
    Returns veh_num, capacity and one list per customer column.
    """
    custnum     = []
    coordx      = []
    coordy      = []
    demand      = []
    readytime   = []
    duedate     = []
    servicetime = []
    veh_num = capacity = None

    # Line 4 holds the number of vehicles and the capacity; customer rows start at line 9.
    with open(filename, 'r') as file:
        for count, line in enumerate(file):
            elements = line.split()
            if count == 4:
                veh_num = int(elements[0])
                capacity = int(elements[1])
            elif count >= 9 and elements:  # skip blank lines in the data section
                custnum.append(     int     (elements[0]))  # Customer number
                coordx.append(      float   (elements[1]))  # X coordinate of each customer
                coordy.append(      float   (elements[2]))  # Y coordinate of each customer
                demand.append(      int     (elements[3]))  # Demand of each customer
                readytime.append(   float   (elements[4]))  # Ready time of each customer (won't be using it for CVRP)
                duedate.append(     float   (elements[5]))  # Due date of each customer (won't be using it for CVRP)
                servicetime.append( float   (elements[6]))  # Service time of each customer

    if veh_num is None or not custnum:
        raise ValueError(f"{filename}: missing vehicle block or customer data")
    # Routes use customer numbers as list indices (demand[c], dist_matrix[c]), so they must be 0..n-1.
    if custnum != list(range(len(custnum))):
        raise ValueError(f"{filename}: customer numbers must be consecutive starting at 0 (depot)")

    return veh_num, capacity, custnum, coordx, coordy, demand, readytime, duedate, servicetime

# Vamos a usar la distancia Euclidea entre dos ciudades
def distance_euclidean_AB(A, B):
    return ((A[0] - B[0])**2 + (A[1] - B[1])**2) ** 0.5

# Funcion para calcular la distancia entre dos ciudades
def distance(city1, city2):
    # Aqui es donde cambio el tipo de distancia que quiero usar. En este fichero solo tenemos disponible la euclidea
    return distance_euclidean_AB(city1, city2)

# Funcion para calcular la distancia total de una ruta
def total_distance(route, diction):
    total = 0
    for i in range(len(route) - 1):
        total += distance(diction[route[i]], diction[route[i+1]])
    return total

# We are meant to change this objective function according to CVRP optimization objectives
def objective_function(solution, diction):
    return total_distance(solution, diction)

def calculate_distance_matrix(coordinates):
    """
    Euclidean distance matrix between all pairs of coordinates (vectorised).
    """
    coords = np.asarray(coordinates, dtype=float)
    diff = coords[:, None, :] - coords[None, :, :]
    return np.sqrt((diff ** 2).sum(axis=-1))

def calculate_distance(coordinates, i, j):
    """
    Calculate the Euclidean distance between two points.
    """
    x1, y1 = coordinates[i]
    x2, y2 = coordinates[j]
    return np.sqrt((x1 - x2) ** 2 + (y1 - y2) ** 2)

def _matrix_from_dict(dict_xy):
    return calculate_distance_matrix([dict_xy[k] for k in range(len(dict_xy))])

def plot_problem(dic_customers: dict):
    customers = list(dic_customers.keys()) # List of customers to visit
    X = [dic_customers[customer][0] for customer in customers] # List of X coordenates
    Y = [dic_customers[customer][1] for customer in customers] # List of Y coordenates
    X.append(X[0]) # Initial position X
    Y.append(Y[0]) # Initial position Y
    plt.plot(X,Y,'o')
    for customer in customers:
        plt.annotate(customer, (dic_customers[customer][0]+0.01, dic_customers[customer][1]))

def plot_solution(solution: list, dic_customers: dict):
    for route in solution:
        X = [dic_customers[customer][0] for customer in route]
        Y = [dic_customers[customer][1] for customer in route]
        X.append(X[0])
        Y.append(Y[0])
        plt.plot(X,Y)

# Funcion para intercambiar dos ciudades en una ruta
def swap(route, i, j):
    route[i], route[j] = route[j], route[i]

# Funcion para generar una vecindad SWAP a partir de una ruta
# (reference implementation; the solvers use the vectorised _swap_positions below)
def neighbourhood_swap(current_solution):
    neighbourhood = []
    for i in range(len(current_solution)):
        for j in range(i+1, len(current_solution)):
            new_route = current_solution.copy()
            swap(new_route, i, j)
            neighbourhood.append(new_route)
    return neighbourhood

# Funcion para generar una vecindad INSERTION a partir de una ruta
# (reference implementation; the solvers use the vectorised _insertion_positions below)
def neighbourhood_insertion(current_solution):
    neighbourhood = []
    for i in range(len(current_solution)):
        for j in range(len(current_solution)):
            if i != j:
                neighbour = current_solution[:]
                neighbour.remove(current_solution[i])
                neighbour.insert(j, current_solution[i])
                neighbourhood.append(neighbour)
    return neighbourhood

# Vectorised neighbourhoods: each row k is a permutation of positions 0..n-1 such that
# route[rows[k]] is the k-th neighbour, in exactly the order the list versions above generate them.
@lru_cache(maxsize=4)
def _swap_positions(n):
    i, j = np.triu_indices(n, k=1)
    rows = np.tile(np.arange(n), (len(i), 1))
    k = np.arange(len(i))
    rows[k, i] = j
    rows[k, j] = i
    return rows

@lru_cache(maxsize=4)
def _insertion_positions(n):
    i, j = np.nonzero(~np.eye(n, dtype=bool))       # (i, j) pairs, i != j, row-major order
    i, j = i[:, None], j[:, None]
    p = np.arange(n)[None, :]
    q = np.where(p < j, p, p - 1)                    # position in the list without element i
    rows = np.where(q < i, q, q + 1)                 # back to a position in the original list
    return np.where(p == j, i, rows)                 # element i lands at position j

def _best_neighbour(route, dist_matrix, positions):
    """
    Evaluate a whole neighbourhood at once and return (best neighbour, its length).
    Lengths are accumulated left to right (cumsum), like total_distance, and argmin keeps
    the first minimum, like min(), so the selected neighbour is the same.
    """
    route = np.asarray(route)
    if len(route) < 2:
        return route.tolist(), 0.0
    candidates = route[positions(len(route))]
    lengths = np.cumsum(dist_matrix[candidates[:, :-1], candidates[:, 1:]], axis=1)[:, -1]
    k = int(np.argmin(lengths))
    return candidates[k].tolist(), float(lengths[k])

def _route_length(route, dist_matrix):
    route = np.asarray(route)
    if len(route) < 2:
        return 0.0
    return float(np.cumsum(dist_matrix[route[:-1], route[1:]])[-1])

available_neigbourhoods = [_swap_positions, _insertion_positions]
umax = len(available_neigbourhoods)                 # swap (1) e insertion (2)

current_distance_array = []
color_plot_array = ['r', 'g', 'b', 'k', 'y', 'c', 'm']
u_array_for_plotting = []
label_list_for_plotting = ['Swap neighbourhood', 'Insertion neighbourhood','Last found solution']

def vnd_for_cvrp(route, dict_xy, dist_matrix=None):
    if dist_matrix is None:
        dist_matrix = _matrix_from_dict(dict_xy)

    best_route = list(route)
    best_distance = _route_length(best_route, dist_matrix)

    # Standard VND: always explore from the best route found so far; on improvement go back
    # to the first neighbourhood, otherwise move on to the next one.
    u = 1                                                                           # u es el numero del vecindario en que estoy buscando
    while u <= umax:
        current_route, current_distance = _best_neighbour(best_route, dist_matrix, available_neigbourhoods[u-1])

        current_distance_array.append(round(current_distance,2))

        if current_distance < best_distance:
            best_route = current_route
            best_distance = current_distance
            u = 1
        else:
            u += 1

        u_array_for_plotting.append(u)

    print("Ruta obtenida a partir de los clientes restantes: ", best_route, "\n")

    return best_route, best_distance

def local_search_for_cvrp(initial_solution, dict_xy, dist_matrix=None):
    if dist_matrix is None:
        dist_matrix = _matrix_from_dict(dict_xy)

    current_solution = list(initial_solution)
    current_solution_value = _route_length(current_solution, dist_matrix)

    while True:
        new_solution, new_solution_value = _best_neighbour(current_solution, dist_matrix, _swap_positions)
        if new_solution_value < current_solution_value:
            current_solution_value = new_solution_value
            current_solution = new_solution
        else:
            break

    return current_solution, current_solution_value

def _cvrp_solver(improve, route, dict_xy, dist_matrix, veh_num, capacity, demand):
    """
    Route-first/cluster-second: improve the tour of the pending customers, then fill one
    vehicle along that tour until the next customer no longer fits; repeat.
    """
    oversized = [c for c in route if c != 0 and demand[c] > capacity]
    if oversized:
        raise ValueError(f"Customers {oversized} have a demand greater than the vehicle capacity ({capacity})")

    route = list(route)                             # do not mutate the caller's list
    num_points = dist_matrix.shape[0]
    visited = np.zeros(num_points, dtype=bool)
    visited[0] = True
    routes = []
    carga = np.zeros(veh_num, dtype=int)
    load_index = 0

    while not visited.all() and len(routes) < veh_num:
        new_route, _ = improve(route, dict_xy, dist_matrix)
        route_aux = [0]
        served = []

        print("Tamaño de la nueva ruta: ", len(new_route), "\n")

        for customer in new_route:
            if customer == 0:
                continue
            if carga[load_index] + demand[customer] > capacity:
                served = route_aux[1:]
                break
            route_aux.append(customer)
            carga[load_index] += demand[customer]
            visited[customer] = True
        route_aux.append(0)                         # every route returns to the depot

        load_index += 1
        routes.append(route_aux)

        # Remove visited clients from pending clients neighbourhood
        served = set(served)
        route = [c for c in route if c not in served]

    if not visited.all():
        pending = np.flatnonzero(~visited).tolist()
        print(f"WARNING: {veh_num} vehicles were not enough; unserved customers: {pending}", file=sys.stderr)

    return routes, carga

def cvrp_solver_vnd(route, dict_xy, dist_matrix, veh_num, capacity, demand):
    return _cvrp_solver(vnd_for_cvrp, route, dict_xy, dist_matrix, veh_num, capacity, demand)

def cvrp_solver_ls(route, dict_xy, dist_matrix, veh_num, capacity, demand):
    return _cvrp_solver(local_search_for_cvrp, route, dict_xy, dist_matrix, veh_num, capacity, demand)

def total_cost(routes, dist_matrix):
    cost = sum(_route_length(r, dist_matrix) for r in routes)
    return cost + len(routes) * vehicle_cost

def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="CVRP solver using VND or Local Search.")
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

    solver = cvrp_solver_vnd if args.method == "vnd" else cvrp_solver_ls
    routes, cargas = solver(initial_route, dict_xy, distanceMatrix, veh_num, capacity, demand)

    t2 = time()

    print("Vector de cargas: ", cargas, "\n")
    print("Routes:", routes, "\n")
    print("Total cost: ", total_cost(routes, distanceMatrix), "\n")
    print("Execution time: ",   t2 - t1, "\n")

    if args.no_plot:
        return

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
