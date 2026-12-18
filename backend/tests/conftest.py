import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("MPLBACKEND", "Agg")
os.environ.setdefault("DATABASE_URL", "sqlite://")      # in-memory DB for tests


@pytest.fixture(scope="session")
def graph():
    from vrpplatform.geo.roadgraph import get_graph
    return get_graph()


@pytest.fixture(scope="session")
def scenario_a():
    from vrpplatform.scenarios import preset
    return preset("A")[0]


@pytest.fixture(scope="session")
def scenario_c():
    from vrpplatform.scenarios import preset
    return preset("C")[0]
