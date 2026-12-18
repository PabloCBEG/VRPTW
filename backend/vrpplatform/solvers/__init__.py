"""Solver registry. Importing a solver module registers it."""

from .base import REGISTRY, Solver, SolverResult, register  # noqa: F401

_loaded = False


def load_all():
    global _loaded
    if _loaded:
        return
    from . import baseline, legacy  # noqa: F401
    try:
        from . import ortools_solver  # noqa: F401
    except ImportError:                       # OR-Tools is optional
        pass
    _loaded = True
