"""tmhp — Thermodynamic Models for Heat Pumps: a general-purpose, physics-based heat pump modeling library.

When installed as a standalone package (``uv pip install -e .``),
import as::

    from tmhp import AirSourceHeatPumpBoiler

The public names are those in ``__all__`` and the module paths
``tmhp.<module>`` and ``tmhp.<module>.<name>``. The names of the support
modules that ``tmhp.<name>`` also used to answer (:mod:`tmhp._deprecated_names`)
still do, with a :class:`DeprecationWarning`.
"""

import importlib as _importlib
import types as _types
import typing as _typing
import warnings as _warnings

# Importing the package loads the support modules, so that ``tmhp.<module>`` works without a further import.
from . import (  # noqa: F401
    calc_util,
    constants,
    dhw,
    dynamic_context,
    enex_functions,
    heat_transfer,
    refrigerant,
    subsystems,
    thermodynamics,
    visualization,
    weather,
)
from ._deprecated_names import DEPRECATED_NAMES as _DEPRECATED_NAMES
from ._deprecated_names import deprecated_name_message as _deprecated_name_message
from .air_source_heat_pump import AirSourceHeatPump
from .air_source_heat_pump_boiler import AirSourceHeatPumpBoiler
from .ashpb_pv_ess import ASHPB_PV_ESS
from .ashpb_stc_preheat import ASHPB_STC_preheat
from .ashpb_stc_tank import ASHPB_STC_tank
from .compressor_calibration import CompressorCalibration, calibrate_compressor
from .compressor_efficiency import CompressorMapScale
from .compressor_envelope import check_pr_envelope
from .defrost import DefrostModel
from .ground_source_heat_pump import GroundSourceHeatPump
from .ground_source_heat_pump_boiler import GroundSourceHeatPumpBoiler
from .gshp_empirical import GroundSourceHeatPumpEmpirical
from .gshpb_pv_ess import GSHPB_PV_ESS
from .gshpb_stc_ground import GSHPB_STC_ground
from .gshpb_stc_preheat import GSHPB_STC_preheat
from .gshpb_stc_routed import GSHPB_STC_routed, default_solar_router
from .gshpb_stc_tank import GSHPB_STC_tank
from .operating_limits import OperatingLimitWarning, summarize_operating_limits
from .standard_conditions import StandardCondition
from .water_source_heat_pump_boiler import WaterSourceHeatPumpBoiler

__all__ = [
    "check_pr_envelope",
    "calibrate_compressor",
    "CompressorCalibration",
    "CompressorMapScale",
    "AirSourceHeatPump",
    "AirSourceHeatPumpBoiler",
    "ASHPB_PV_ESS",
    "ASHPB_STC_preheat",
    "ASHPB_STC_tank",
    "DefrostModel",
    "GroundSourceHeatPump",
    "GroundSourceHeatPumpBoiler",
    "GroundSourceHeatPumpEmpirical",
    "GSHPB_PV_ESS",
    "GSHPB_STC_ground",
    "GSHPB_STC_preheat",
    "GSHPB_STC_routed",
    "GSHPB_STC_tank",
    "OperatingLimitWarning",
    "StandardCondition",
    "WaterSourceHeatPumpBoiler",
    "default_solar_router",
    "summarize_operating_limits",
]


if _typing.TYPE_CHECKING:
    # A ``__getattr__`` would make every misspelt name ``Any`` to a type checker; it reads the names themselves.
    from .calc_util import *  # noqa: F403
    from .constants import *  # noqa: F403
    from .dhw import *  # noqa: F403
    from .dynamic_context import *  # noqa: F403
    from .enex_functions import *  # noqa: F403
    from .heat_transfer import *  # noqa: F403
    from .refrigerant import *  # noqa: F403
    from .subsystems import *  # noqa: F403
    from .thermodynamics import *  # noqa: F403
    from .visualization import *  # noqa: F403
    from .weather import *  # noqa: F403
else:

    def __getattr__(name: str) -> object:
        """Answer a deprecated top-level name with the object of its own module and a :class:`DeprecationWarning`."""
        module = _DEPRECATED_NAMES.get(name)
        if module is None:
            raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
        _warnings.warn(_deprecated_name_message(name), DeprecationWarning, stacklevel=2)
        return getattr(_importlib.import_module(f".{module}", __name__), name)


def __dir__() -> list[str]:
    """The public names: ``__all__``, the public modules loaded so far, and the module's own dunder names."""
    prefix = f"{__name__}."
    modules = {
        name
        for name, value in globals().items()
        if isinstance(value, _types.ModuleType) and value.__name__.startswith(prefix) and not name.startswith("_")
    }
    return sorted({*__all__, *modules, *(name for name in globals() if name.startswith("__"))})
