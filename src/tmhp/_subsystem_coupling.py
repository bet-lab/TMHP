"""How the heat-pump boilers couple the subsystems given to their ``stc``, ``pv`` and ``uv`` arguments.

:class:`~tmhp.AirSourceHeatPumpBoiler`, :class:`~tmhp.GroundSourceHeatPumpBoiler` and
:class:`~tmhp.WaterSourceHeatPumpBoiler` take a subsystem the same way, through the functions here: they check it
at construction (:func:`coupled_subsystems`), step it before the tank solve (:func:`step_subsystems`), add its
columns to the row (:func:`assemble_subsystem_results`) and its exergy after the run (:func:`subsystem_exergy`).
The protocol a subsystem follows is :class:`tmhp.dynamic_context.Subsystem`.
"""

from __future__ import annotations

import inspect
import sys
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from .dynamic_context import SUBSYSTEM_METHODS, Subsystem, SubsystemExergy
from .subsystems import add_uv_power_to_e_tot

if TYPE_CHECKING:
    import pandas as pd

    from .dynamic_context import ControlState, StepContext

#: The boiler arguments that take a subsystem, in the order the model steps them.
SUBSYSTEM_ROLES: tuple[str, ...] = ("stc", "pv", "uv")

_UV_ALTERNATIVE = "A UV lamp is a tmhp.subsystems.UVLamp."
_ASHPB_STC = ("ASHPB_STC_preheat", "ASHPB_STC_tank")
_GSHPB_STC = ("GSHPB_STC_preheat", "GSHPB_STC_tank", "GSHPB_STC_ground", "GSHPB_STC_routed")


def _either(names: tuple[str, ...]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} or {names[-1]}"


#: What a boiler's refusal names in place of a subsystem it cannot step, by boiler and argument.
SUBSYSTEM_ALTERNATIVES: dict[str, dict[str, str]] = {
    "ASHPB": {
        "stc": f"To model a solar thermal collector with this heat pump, use {_either(_ASHPB_STC)}.",
        "pv": "To model a photovoltaic system with this heat pump, use ASHPB_PV_ESS.",
        "uv": _UV_ALTERNATIVE,
    },
    "GSHPB": {
        "stc": f"To model a solar thermal collector with this heat pump, use {_either(_GSHPB_STC)}.",
        "pv": "To model a photovoltaic system with this heat pump, use GSHPB_PV_ESS.",
        "uv": _UV_ALTERNATIVE,
    },
    "WSHPB": {
        "stc": (
            "The water-source boiler has no solar thermal variant; the air-source and ground-source boilers have "
            f"them: {_either(_ASHPB_STC + _GSHPB_STC)}."
        ),
        "pv": (
            "The water-source boiler has no photovoltaic variant; the air-source and ground-source boilers have "
            "them: ASHPB_PV_ESS or GSHPB_PV_ESS."
        ),
        "uv": _UV_ALTERNATIVE,
    },
}


#: What each method of the protocol is called with, in order.
SUBSYSTEM_CALLS: dict[str, str] = {
    "step": "ctx, ctrl, dt, T_tank_w_in_K",
    "assemble_results": "ctx, ctrl, step_state, T_solved_K",
}


def missing_subsystem_methods(subsystem: object) -> list[str]:
    """The methods of :data:`~tmhp.dynamic_context.SUBSYSTEM_METHODS` that *subsystem* does not have.

    A method it inherits unimplemented from :class:`~tmhp.dynamic_context.Subsystem` itself counts as missing.
    """
    missing = []
    for name in SUBSYSTEM_METHODS:
        method = getattr(subsystem, name, None)
        if not callable(method) or getattr(method, "__func__", None) is getattr(Subsystem, name):
            missing.append(name)
    return missing


def _returns_no_dict(method: Any) -> bool:
    """Whether calling *method* gives a coroutine or a generator in place of a value.

    A callable object is judged by its ``__call__``.
    """
    targets = [method]
    if not (inspect.isfunction(method) or inspect.ismethod(method)):
        call = inspect.getattr_static(type(method), "__call__", None)
        if call is not None:
            targets.append(call)
    return any(
        inspect.iscoroutinefunction(target) or inspect.isasyncgenfunction(target) or inspect.isgeneratorfunction(target)
        for target in targets
    )


def asynchronous_subsystem_methods(subsystem: object) -> list[str]:
    """The methods of the protocol that are asynchronous or generators: a call of them returns no dict."""
    return [name for name in SUBSYSTEM_METHODS if _returns_no_dict(getattr(subsystem, name))]


def _signature(method: Any) -> inspect.Signature:
    """The signature of *method*, its annotations left unevaluated (from Python 3.14 they are evaluated lazily, and
    a name imported only for type checking would raise NameError)."""
    if sys.version_info >= (3, 14):
        import annotationlib

        return inspect.signature(method, annotation_format=annotationlib.Format.STRING)
    return inspect.signature(method)


def misfit_subsystem_methods(subsystem: object) -> list[str]:
    """The methods of the protocol that cannot be called with the four positional arguments a step passes them.

    A method whose signature cannot be read (a builtin, for instance) is not checked.
    """
    misfits = []
    for name in SUBSYSTEM_METHODS:
        try:
            signature = _signature(getattr(subsystem, name))
        except (TypeError, ValueError):
            continue
        try:
            signature.bind(*(None,) * len(SUBSYSTEM_CALLS[name].split(", ")))
        except TypeError:
            misfits.append(name)
    return misfits


def coupled_subsystems(model: str, alternatives: Mapping[str, str], **given: Any) -> dict[str, Any]:
    """The given subsystems by argument, in the order ``stc``, ``pv``, ``uv``, leaving out those that are None.

    *model* names the class in the message; *alternatives* is the boiler's entry of
    :data:`SUBSYSTEM_ALTERNATIVES`. A subsystem without the protocol's methods, or with one that is asynchronous,
    a generator, or whose signature cannot take the arguments a step passes, raises TypeError naming those methods and what to
    use instead.
    """
    subsystems: dict[str, Any] = {}
    for role in SUBSYSTEM_ROLES:
        subsystem = given.get(role)
        if subsystem is None:
            continue
        protocol = (
            f"{model}({role}=...) takes a subsystem with the methods "
            f"{' and '.join(f'{name}({SUBSYSTEM_CALLS[name]})' for name in SUBSYSTEM_METHODS)} "
            "(tmhp.dynamic_context.Subsystem)"
        )
        missing = missing_subsystem_methods(subsystem)
        if missing:
            lacks = " and no ".join(f"{name}()" for name in missing)
            raise TypeError(f"{protocol}; the {type(subsystem).__name__} given has no {lacks}. {alternatives[role]}")
        asynchronous = asynchronous_subsystem_methods(subsystem)
        if asynchronous:
            which = " and ".join(f"{name}()" for name in asynchronous)
            verb = "is" if len(asynchronous) == 1 else "are"
            raise TypeError(
                f"{protocol}; the {which} of the {type(subsystem).__name__} given {verb} asynchronous or a "
                f"generator, so a step gets no dict from it. {alternatives[role]}"
            )
        misfits = misfit_subsystem_methods(subsystem)
        if misfits:
            cannot = " and ".join(f"{name}()" for name in misfits)
            verb = "does" if len(misfits) == 1 else "do"
            raise TypeError(
                f"{protocol}; the {cannot} of the {type(subsystem).__name__} given {verb} not take those four "
                f"arguments. {alternatives[role]}"
            )
        subsystems[role] = subsystem
    return subsystems


def activation_flags(stc: Any, hour_of_day: float) -> dict[str, bool]:
    """``{"stc": stc.is_preheat_on(hour_of_day)}`` when *stc* has that method, else ``{}``."""
    is_preheat_on = getattr(stc, "is_preheat_on", None)
    if not callable(is_preheat_on):
        return {}
    return {"stc": is_preheat_on(hour_of_day)}


def step_subsystems(
    subsystems: Mapping[str, Any],
    ctx: StepContext,
    ctrl: ControlState,
    dt: float,
    T_tank_w_in_K: float,
) -> dict[str, dict]:
    """The dict each subsystem's ``step()`` returns, by argument."""
    return {name: subsystem.step(ctx, ctrl, dt, T_tank_w_in_K) for name, subsystem in subsystems.items()}


def assemble_subsystem_results(
    subsystems: Mapping[str, Any],
    r: dict,
    ctx: StepContext,
    ctrl: ControlState,
    sub_states: Mapping[str, dict],
    T_solved_K: float,
) -> dict:
    """Add each subsystem's ``assemble_results()`` columns to the row *r* and the UV lamp's power to ``E_tot``."""
    for name, subsystem in subsystems.items():
        r.update(subsystem.assemble_results(ctx, ctrl, sub_states[name], T_solved_K))
    # E_tot is the whole electric draw: the lamp's step-average power joins the
    # compressor and the fan or pump (the cycle assembled E_tot before the
    # subsystems reported).
    if "uv" in subsystems:
        add_uv_power_to_e_tot(r)
    return r


def subsystem_exergy(subsystems: Mapping[str, Any], df: pd.DataFrame, T0_K: pd.Series) -> SubsystemExergy | None:
    """Add to *df* the columns of each subsystem's ``calc_exergy()``; the sum of its terms.

    None when no subsystem has a ``calc_exergy`` method or each returns None. The sum starts from 0.0, so a model
    adds it to its balance as the subsystems gave it.
    """
    given = False
    X_tot_add: Any = 0.0
    X_in_tank_add: Any = 0.0
    X_out_tank_add: Any = 0.0
    X_natural_add: Any = 0.0
    for subsystem in subsystems.values():
        calc_exergy = getattr(subsystem, "calc_exergy", None)
        if not callable(calc_exergy):
            continue
        result = calc_exergy(df, T0_K)
        if result is None:
            continue
        given = True
        for name, column in result.columns.items():
            df[name] = column
        X_tot_add = X_tot_add + result.X_tot_add
        X_in_tank_add = X_in_tank_add + result.X_in_tank_add
        X_out_tank_add = X_out_tank_add + result.X_out_tank_add
        X_natural_add = X_natural_add + result.X_natural_add
    if not given:
        return None
    return SubsystemExergy(
        columns={},
        X_tot_add=X_tot_add,
        X_in_tank_add=X_in_tank_add,
        X_out_tank_add=X_out_tank_add,
        X_natural_add=X_natural_add,
    )
