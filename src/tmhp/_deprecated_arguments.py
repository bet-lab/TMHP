"""Constructor arguments the models still accept under older names, and arguments without effect.

Each model lists its older argument names here with the argument to use instead.
:func:`warn_deprecated_arguments` raises one :class:`DeprecationWarning` for each
older name a caller passes, and the API reference renders the same list as the
model's "Deprecated arguments" table, so the two cannot drift apart. The model
keeps mapping the older value onto the current argument as before.

Each model also lists the arguments it accepts and no calculation uses
(:data:`ARGUMENTS_WITHOUT_EFFECT`). Their default is None, so that a value the
caller gives can be told from the default: :func:`resolve_arguments_without_effect`
raises one :class:`DeprecationWarning` for each one given and returns their
values, the value given or, where none is, the one the model took before
(:attr:`ArgumentWithoutEffect.stored`). The model's docstring lists these
arguments under *Arguments without effect*.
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


def _alias(name: str, *use: str, note: str = "") -> DeprecatedArgument:
    return DeprecatedArgument(name, use, note)


#: What a caller moving from a conductance [W/K] to its rating-point LMTD [K] needs to know.
_CONDUCTANCE_NOTE = (
    "The replacement is a rating-point LMTD [K], and the conductance is UA = hp_capacity / LMTD. "
    "A conductance given is still used as given."
)


def _conductance(name: str, *use: str, note: str = _CONDUCTANCE_NOTE) -> DeprecatedArgument:
    """An older conductance argument [W/K], replaced by the rating-point LMTD of the same exchanger."""
    return _alias(name, *use, note=note)


_DISPLACEMENT = _alias("V_disp_cmp", "V_cmp_ref")


def _rated_airflow(name: str, use: str) -> DeprecatedArgument:
    """An older name of a fan's rated airflow, which wins over the current argument when both are given."""
    return _alias(name, use, note="When both are given, the older name wins.")


_DP_COMMON = _alias(
    "dp_common",
    "dp_aux_ref",
    "dp_aux_exponent",
    note="A nonzero value is taken as dp_aux_ref, the auxiliary loss at ground_flow_ref_lpm, which scales with "
    "the flow by dp_aux_exponent; a nonzero dp_aux_ref as well is refused.",
)
_GROUND_FLOW = tuple(
    _alias(name, use, note=note)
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
        _conductance("UA_tank_hx", "LMTD_tank_hx_rated"),
        _conductance("UA_ou_rated", "LMTD_ou_rated"),
        _conductance("UA_tank", "LMTD_tank_hx_rated"),
        _conductance("UA_cond_design", "LMTD_tank_hx_rated"),
        _conductance("UA_evap_design", "LMTD_ou_rated"),
        _alias("dV_ou_fan_a_design", "dV_fan_a_rated"),
        _alias("dP_ou_fan_design", "dP_fan_rated"),
        _alias("A_cross_ou", "A_cross"),
        _alias("eta_ou_fan_design", "eta_fan_rated"),
        _alias("vsd_coeffs_ou", "vsd_coeffs"),
        _rated_airflow("dV_fan_a_ref", "dV_fan_a_rated"),
    ),
    "ASHP": (
        _DISPLACEMENT,
        *(
            _conductance(
                name,
                "LMTD_ou_cond_rated",
                "LMTD_ou_evap_rated",
                note=_CONDUCTANCE_NOTE + " A value for one role of the outdoor coil serves both roles.",
            )
            for name in ("UA_ou_rated", "UA_cond_rated", "UA_cond_design")
        ),
        _conductance("UA_ou_evap_rated", "LMTD_ou_evap_rated"),
        *(_conductance(name, "LMTD_iu_rated") for name in ("UA_iu_rated", "UA_evap_rated", "UA_evap_design")),
        _alias("n_cond", "n_ou"),
        _alias("n_evap", "n_iu"),
        _alias("dV_ou_fan_a_design", "dV_ou_fan_a_rated"),
        _alias("dP_ou_fan_design", "dP_ou_fan_rated"),
        _alias("eta_ou_fan_design", "eta_ou_fan_rated"),
        _alias("dV_iu_fan_a_design", "dV_iu_fan_a_rated"),
        _alias("dP_iu_fan_design", "dP_iu_fan_rated"),
        _alias("eta_iu_fan_design", "eta_iu_fan_rated"),
        _rated_airflow("dV_ou_fan_a_ref", "dV_ou_fan_a_rated"),
        _rated_airflow("dV_iu_fan_a_ref", "dV_iu_fan_a_rated"),
    ),
    "GSHP": (
        _DISPLACEMENT,
        *(
            _conductance(
                name,
                "LMTD_ground_cond_rated",
                "LMTD_iu_rated",
                note="These belong to the ground and the indoor heat exchanger in both modes; "
                "the older names followed the condenser and evaporator roles. " + _CONDUCTANCE_NOTE,
            )
            for name in ("UA_cond", "UA_evap", "UA_cond_design", "UA_evap_design")
        ),
        _conductance(
            "UA_ground_rated",
            "LMTD_ground_cond_rated",
            "LMTD_ground_evap_rated",
            note=_CONDUCTANCE_NOTE + " A value for one role of the ground heat exchanger serves both roles.",
        ),
        _conductance("UA_ground_evap_rated", "LMTD_ground_evap_rated"),
        _conductance(
            "ground_hx_ua_per_capacity",
            "LMTD_ground_cond_rated",
            "LMTD_ground_evap_rated",
            note="Give 1 / ground_hx_ua_per_capacity [K] as the LMTD; it then serves both roles.",
        ),
        _conductance("UA_iu_rated", "LMTD_iu_rated"),
        _alias("dV_iu_fan_a_design", "dV_iu_fan_a_rated"),
        _alias("dP_iu_fan_design", "dP_iu_fan_rated"),
        _alias("eta_iu_fan_design", "eta_iu_fan_rated"),
        _rated_airflow("dV_iu_fan_a_ref", "dV_iu_fan_a_rated"),
        *_GROUND_FLOW,
        _DP_COMMON,
    ),
    "GSHPB": (
        _alias("refrigerant", "ref"),
        _DISPLACEMENT,
        _conductance("UA_tank_hx", "LMTD_tank_hx_rated"),
        _conductance("UA_ground", "LMTD_ground_rated"),
        _conductance("UA_tank", "LMTD_tank_hx_rated"),
        _conductance("UA_cond_design", "LMTD_tank_hx_rated"),
        _conductance("UA_evap_design", "LMTD_ground_rated"),
        *_GROUND_FLOW,
        _DP_COMMON,
    ),
    "WSHPB": (
        _alias("refrigerant", "ref"),
        _DISPLACEMENT,
        _conductance("UA_tank_hx", "LMTD_tank_hx_rated"),
        _conductance("UA_water", "LMTD_water_rated"),
        _conductance("UA_tank", "LMTD_tank_hx_rated"),
        _conductance("UA_cond_design", "LMTD_tank_hx_rated"),
        _conductance("UA_evap_design", "LMTD_water_rated"),
    ),
}


@dataclass(frozen=True)
class ArgumentWithoutEffect:
    """A constructor argument that no calculation uses."""

    #: The argument's name.
    name: str
    #: The value the model takes when the argument is not given (its default before it was deprecated): the
    #: constructor's checks run on it, and the model keeps it as an attribute where it kept one before.
    stored: float
    #: What the warning adds after "leave it out.", or "".
    note: str = ""


def _without_effect(**stored: float) -> tuple[ArgumentWithoutEffect, ...]:
    return tuple(ArgumentWithoutEffect(name, value) for name, value in stored.items())


#: The lowest suction quality of the former discharge-temperature control, which wetted the suction (issue #357).
#: Every model solves a dry suction now; 1.0, the quality of that suction, is what the constructor's check runs on.
_X_SUCTION_MIN = ArgumentWithoutEffect("x_suction_min", 1.0)


#: The arguments without effect of each model, keyed by its ``validate_ctor`` scope.
ARGUMENTS_WITHOUT_EFFECT: dict[str, tuple[ArgumentWithoutEffect, ...]] = {
    "ASHPB": (*_without_effect(dV_mix_w_out_max=0.0045), _X_SUCTION_MIN),
    "ASHP": (_X_SUCTION_MIN,),
    "GSHP": (*_without_effect(dt_s=3600), _X_SUCTION_MIN),
    "GSHPB": (*_without_effect(T0=0.0, dV_mix_w_out_max=0.0001), _X_SUCTION_MIN),
    "WSHPB": (
        *_without_effect(T0=0.0, dV_mix_w_out_max=0.0001, B=6.0, D_b=0),
        ArgumentWithoutEffect(
            "r_b", 0.08, note="Until it is removed it must still lie above r_out, and left out it is 0.08 m."
        ),
        *_without_effect(k_g=1.5, k_s=2.0, c_s=800, rho_s=2000, t_max_s=8760 * 3600),
        _X_SUCTION_MIN,
    ),
}

_PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__)) + os.sep


def deprecation_message(model: str, argument: DeprecatedArgument) -> str:
    """The warning text for ``argument`` passed to the class ``model``."""
    message = f"{model}({argument.name}=...) is deprecated; use {' and '.join(argument.use)} instead."
    return f"{message} {argument.note}" if argument.note else message


def without_effect_message(model: str, argument: ArgumentWithoutEffect) -> str:
    """The warning text for the argument without effect ``argument`` passed to the class ``model``."""
    message = f"{model}({argument.name}=...) has no effect and is deprecated; leave it out."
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
        if arguments.get(argument.name) is not None:
            warnings.warn(deprecation_message(model, argument), DeprecationWarning, stacklevel=level)


def with_stored_values(scope: str, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """A copy of ``arguments`` in which each argument without effect left as ``None`` has the value the model takes.

    The constructor validates this copy, so the checks on an argument without effect (its range, its order against
    another argument) refuse what they refused before its default became ``None``.
    """
    stored = {argument.name: argument.stored for argument in ARGUMENTS_WITHOUT_EFFECT[scope]}
    return {name: stored[name] if value is None and name in stored else value for name, value in arguments.items()}


def resolve_arguments_without_effect(scope: str, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """Warn for each argument without effect in ``arguments`` that is not ``None``; return the values to store.

    Call from the constructor with ``locals()``, like :func:`warn_deprecated_arguments`. The result maps each
    argument without effect of ``scope`` to the value given or, where it is ``None``, to the value the model
    stored before the argument was deprecated, so that the model's attributes do not change.
    """
    model = type(arguments["self"]).__name__
    level = _stacklevel_outside_package()
    values: dict[str, Any] = {}
    for argument in ARGUMENTS_WITHOUT_EFFECT[scope]:
        given = arguments.get(argument.name)
        if given is None:
            values[argument.name] = argument.stored
        else:
            warnings.warn(without_effect_message(model, argument), DeprecationWarning, stacklevel=level)
            values[argument.name] = given
    return values
