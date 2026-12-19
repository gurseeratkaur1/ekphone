"""Independent EkPhone validation. The checker imports no scheduling code."""

from .specialist import independent_checker

check = independent_checker  # name the backend imports

__all__ = ["check", "independent_checker"]
