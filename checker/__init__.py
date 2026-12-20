"""Existing backend import paths for the T2 independent checker."""

from scheduling_engine.checker import check

independent_checker = check

__all__ = ["check", "independent_checker"]
