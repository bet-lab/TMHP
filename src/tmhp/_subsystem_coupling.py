"""How the heat-pump boilers couple the subsystems given to their ``stc``, ``pv`` and ``uv`` arguments.

:class:`~tmhp.AirSourceHeatPumpBoiler`, :class:`~tmhp.GroundSourceHeatPumpBoiler` and
:class:`~tmhp.WaterSourceHeatPumpBoiler` take a subsystem the same way, through the functions here: they check it
at construction (:func:`coupled_subsystems`), step it before the tank solve (:func:`step_subsystems`), add its
columns to the row (:func:`assemble_subsystem_results`) and its exergy after the run (:func:`subsystem_exergy`).
The protocol a subsystem follows is :class:`tmhp.dynamic_context.Subsystem`.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from .dynamic_context import SUBSYSTEM_METHODS, SubsystemExergy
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


def missing_subsystem_methods(subsystem: object) -> list[str]:
    """The methods of :data:`~tmhp.dynamic_context.SUBSYSTEM_METHODS` that *subsystem* does not have."""
    return [name for name in SUBSYSTEM_METHODS if not callable(getattr(subsystem, name, None))]


def coupled_subsystems(model: str, alternatives: Mapping[str, str], **given: Any) -> dict[str, Any]:
    """The given subsystems by argument, in the order ``stc``, ``pv``, ``uv``, leaving out those that are None.

    *model* names the class in the message; *alternatives* is the boiler's entry of
    :data:`SUBSYSTEM_ALTERNATIVES`. A subsystem without the protocol's methods raises TypeError naming the methods
    it lacks and what to use instead.
    """
    subsystems: dict[str, Any] = {}
    for role in SUBSYSTEM_ROLES:
        subsystem = given.get(role)
        if subsystem is None:
            continue
        missing = missing_subsystem_methods(subsystem)
        if missing:
            lacks = " and no ".join(f"{name}()" for name in missing)
            raise TypeError(
                f"{model}({role}=...) takes a subsystem with the methods "
                f"{' and '.join(f'{name}()' for name in SUBSYSTEM_METHODS)} (tmhp.dynamic_context.Subsystem); "
                f"the {type(subsystem).__name__} given has no {lacks}. {alternatives[role]}"
            )
        subsystems[role] = subsystem
    return subsystems


def activation_flags(stc: Any, hour_of_day: float) -> dict[str, bool]:
    """``{"stc": stc.is_preheat_on(hour_of_day)}`` when *stc* has that method, else ``{}``."""
    is_preheat_on = getattr(stc, "is_preheat_on", None)
    if is_preheat_on is None:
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

    None when no subsystem has ``calc_exergy`` or each returns None. The sum starts from 0.0, so a model adds it
    to its balance as the subsystems gave it.
    """
    given = False
    X_tot_add: Any = 0.0
    X_in_tank_add: Any = 0.0
    X_out_tank_add: Any = 0.0
    for subsystem in subsystems.values():
        calc_exergy = getattr(subsystem, "calc_exergy", None)
        if calc_exergy is None:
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
    if not given:
        return None
    return SubsystemExergy(columns={}, X_tot_add=X_tot_add, X_in_tank_add=X_in_tank_add, X_out_tank_add=X_out_tank_add)
