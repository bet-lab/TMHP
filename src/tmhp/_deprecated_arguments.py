"""Constructor arguments the models still accept under older names.

Each model lists its older argument names here with the argument to use instead.
:func:`warn_deprecated_arguments` raises one :class:`DeprecationWarning` for each
older name a caller passes, and the API reference renders the same list as the
model's "Deprecated arguments" table, so the two cannot drift apart. The model
keeps mapping the older value onto the current argument as before.
"""

from __future__ import annotations

import os
import sys
import warnings
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class DeprecatedArgument:
    """An older constructor argument and what replaces it."""

    #: The older argument name.
    name: str
    #: The current argument or arguments to use instead.
    use: tuple[str, ...]
    #: What else changed, for a caller moving to ``use`` (plain text, may be empty).
    note: str = ""
    #: Whether a shared helper the constructor calls raises the warning instead
    #: (the ground-loop flow and pump-loss helpers, which other callers use too).
    warned_elsewhere: bool = False


def _alias(name: str, *use: str, note: str = "", warned_elsewhere: bool = False) -> DeprecatedArgument:
    return DeprecatedArgument(name, use, note, warned_elsewhere)


_DISPLACEMENT = _alias("V_disp_cmp", "V_cmp_ref")
_DP_COMMON = _alias(
    "dp_common",
    "dp_aux_ref",
    "dp_aux_exponent",
    note="The value becomes dp_aux_ref, the auxiliary loss at ground_flow_ref_lpm, scaled with the flow by dp_aux_exponent.",
    warned_elsewhere=True,
)
_GROUND_FLOW = tuple(
    _alias(name, use, note=note, warned_elsewhere=True)
    for name, use, note in (
        ("dV_b_f_lpm", "ground_flow_ref_lpm", ""),
        ("ground_flow_min_ratio", "ground_flow_min_lpm", "Give the flow in L/min, not as a ratio."),
        ("ground_flow_max_ratio", "ground_flow_max_lpm", "Give the flow in L/min, not as a ratio."),
    )
)

#: The older constructor arguments of each model, keyed by its ``validate_ctor`` scope.
DEPRECATED_ARGUMENTS: dict[str, tuple[DeprecatedArgument, ...]] = {
    "ASHPB": (
        _DISPLACEMENT,
        _alias("UA_tank", "UA_tank_hx"),
        _alias("UA_cond_design", "UA_tank_hx"),
        _alias("UA_evap_design", "UA_ou_rated"),
        _alias("dV_ou_fan_a_design", "dV_fan_a_rated"),
        _alias("dP_ou_fan_design", "dP_fan_rated"),
        _alias("A_cross_ou", "A_cross"),
        _alias("eta_ou_fan_design", "eta_fan_rated"),
        _alias("vsd_coeffs_ou", "vsd_coeffs"),
    ),
    "ASHP": (
        _DISPLACEMENT,
        _alias("UA_cond_rated", "UA_ou_rated"),
        _alias("UA_evap_rated", "UA_iu_rated"),
        _alias("n_cond", "n_ou"),
        _alias("n_evap", "n_iu"),
        _alias("UA_cond_design", "UA_ou_rated"),
        _alias("UA_evap_design", "UA_iu_rated"),
        _alias("dV_ou_fan_a_design", "dV_ou_fan_a_rated"),
        _alias("dP_ou_fan_design", "dP_ou_fan_rated"),
        _alias("eta_ou_fan_design", "eta_ou_fan_rated"),
        _alias("dV_iu_fan_a_design", "dV_iu_fan_a_rated"),
        _alias("dP_iu_fan_design", "dP_iu_fan_rated"),
        _alias("eta_iu_fan_design", "eta_iu_fan_rated"),
    ),
    "GSHP": (
        _DISPLACEMENT,
        *(
            _alias(
                name,
                "UA_ground_rated",
                "UA_iu_rated",
                note="These belong to the ground and the indoor heat exchanger in both modes; "
                "the older names followed the condenser and evaporator roles.",
            )
            for name in ("UA_cond", "UA_evap", "UA_cond_design", "UA_evap_design")
        ),
        _alias("dV_iu_fan_a_design", "dV_iu_fan_a_rated"),
        _alias("dP_iu_fan_design", "dP_iu_fan_rated"),
        _alias("eta_iu_fan_design", "eta_iu_fan_rated"),
        *_GROUND_FLOW,
        _DP_COMMON,
    ),
    "GSHPB": (
        _alias("refrigerant", "ref"),
        _DISPLACEMENT,
        _alias("UA_tank", "UA_tank_hx"),
        _alias("UA_cond_design", "UA_tank_hx"),
        _alias("UA_evap_design", "UA_ground"),
        *_GROUND_FLOW,
        _DP_COMMON,
    ),
    "WSHPB": (
        _alias("refrigerant", "ref"),
        _DISPLACEMENT,
        _alias("UA_tank", "UA_tank_hx"),
        _alias("UA_cond_design", "UA_tank_hx"),
        _alias("UA_evap_design", "UA_water"),
    ),
}

_PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__)) + os.sep


def deprecation_message(model: str, argument: DeprecatedArgument) -> str:
    """The warning text for ``argument`` passed to the class ``model``."""
    message = f"{model}({argument.name}=...) is deprecated; use {' and '.join(argument.use)} instead."
    return f"{message} {argument.note}" if argument.note else message


def _stacklevel_outside_package() -> int:
    """The ``stacklevel`` that points a warning raised by our caller's caller at the first frame outside tmhp."""
    frame = sys._getframe(2)  # the constructor that called warn_deprecated_arguments
    level = 2
    while frame is not None and os.path.abspath(frame.f_code.co_filename).startswith(_PACKAGE_DIR):
        frame = frame.f_back
        level += 1
    return level


def warn_deprecated_arguments(scope: str, arguments: Mapping[str, Any]) -> None:
    """Raise a :class:`DeprecationWarning` for each older argument in ``arguments`` that is not ``None``.

    Call from the constructor with ``locals()``; the warning names the class of ``self`` and points at the
    caller's line outside the package (a subclass's constructor included).
    """
    model = type(arguments["self"]).__name__
    level = _stacklevel_outside_package()
    for argument in DEPRECATED_ARGUMENTS[scope]:
        if not argument.warned_elsewhere and arguments.get(argument.name) is not None:
            warnings.warn(deprecation_message(model, argument), DeprecationWarning, stacklevel=level)
