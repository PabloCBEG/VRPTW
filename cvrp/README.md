# CVRP
Basic CVRP solving algorithm implementing metaheuristics

## Usage

```
pip install -r requirements.txt
python CVRP_04.py                       # Local Search on Datos.txt (default)
python CVRP_04.py Datos01.txt --method vnd
python CVRP_04.py --no-plot             # print results only, no figures
```

The instance file uses the Solomon format (vehicle count and capacity on line 5,
customer table from line 10, depot = customer 0). Time-window columns are read but
not used.

## Tests

```
python -m unittest test_cvrp
```
