"""
resp_metrics — Cycle-by-cycle respiratory metric computation.

This package computes ventilatory variables from flow (and optionally volume),
mechanical ventilation variables from airway pressure, and respiratory effort
indices from oesophageal, gastric and transdiaphragmatic pressures, using
inspiratory ("INSPI") and expiratory ("EXPI") comment annotations exported
from LabChart.

Key functions:
- cycles_from_comments: Identify respiratory cycles based on comment timestamps.
- series_per_cycle: Summarise an external time series (e.g. elastography) per cycle.
- ventilatory_from_cycles: Spontaneous-breathing ventilatory variables.
- mechanical_from_cycles: Mechanical-ventilation per-cycle variables (ventilatory + mechanical).
- effort_from_cycles: Respiratory effort indices from Pes/Pga/Pdi.
- compute_from_labchart: High-level one-call API.
- compute_maneuvers: MIP and twitch pressures in blocks without cycles.
"""

from importlib.metadata import PackageNotFoundError, version

from .api import compute_from_labchart
from .cycles import cycles_from_comments
from .effort import effort_from_cycles
from .maneuvers import compute_maneuvers, maneuvers_from_labchart
from .mechanical_vent import mechanical_from_cycles
from .protocol import assign_conditions
from .series import series_per_cycle
from .summary import summarize_cycles
from .templates import average_cycles
from .ventilatory import ventilatory_from_cycles

try:
    __version__ = version("resp_metrics")
except PackageNotFoundError:
    __version__ = "0.0.0+unknown"

__all__ = [
    "compute_maneuvers",
    "maneuvers_from_labchart",
    "series_per_cycle",
    "summarize_cycles",
    "assign_conditions",
    "average_cycles",
    "cycles_from_comments",
    "ventilatory_from_cycles",
    "effort_from_cycles",
    "mechanical_from_cycles",
    "compute_from_labchart",
    "__version__",
]
