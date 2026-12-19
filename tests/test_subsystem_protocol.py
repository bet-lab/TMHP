"""The subsystem protocol of the three heat-pump boilers (:class:`tmhp.dynamic_context.Subsystem`).

Each boiler takes a subsystem for ``stc``, ``pv`` or ``uv`` the same way: it refuses at construction one without
the protocol's methods, naming the methods it lacks and what to use instead; it steps one that has them once in
every step, with the irradiance schedules when it is an ``stc`` or a ``pv``; it adds the heat and the power the
subsystem reports to the tank water and its columns to the row; and after the run it adds the subsystem's exergy
terms to the balance.
"""

from __future__ import annotations

import re
import warnings

import numpy as np
import pandas as pd
import pytest

import tmhp
from tmhp import AirSourceHeatPumpBoiler, GroundSourceHeatPumpBoiler, WaterSourceHeatPumpBoiler
from tmhp import calc_util as cu
from tmhp._subsystem_coupling import SUBSYSTEM_ALTERNATIVES, SUBSYSTEM_ROLES
from tmhp.dynamic_context import Subsystem, SubsystemExergy
from tmhp.subsystems import PhotovoltaicSystem, SolarThermalCollector, UVLamp

MODELS = {"ASHPB": AirSourceHeatPumpBoiler, "GSHPB": GroundSourceHeatPumpBoiler, "WSHPB": WaterSourceHeatPumpBoiler}

N, DT = 4, 3600.0
I_DN = np.array([0.0, 400.0, 600.0, 0.0])
I_dH = np.array([0.0, 100.0, 150.0, 0.0])
Q_HEATER, E_HEATER = 300.0, 100.0
X_HEATER = 10.0


class Heater:
    """A subsystem of the protocol that gives the tank a fixed heat and power and records what each step gave it."""

    def __init__(self) -> None:
        self.steps: list[tuple[float, float, dict]] = []

    def step(self, ctx, ctrl, dt, T_tank_w_in_K):
        self.steps.append((ctx.I_DN, ctx.I_dH, dict(ctx.activation_flags)))
        return {"Q_contribution": Q_HEATER, "E_subsystem": E_HEATER, "T_tank_w_in_override_K": None}

    def assemble_results(self, ctx, ctrl, step_state, T_solved_K):
        return {"Q_heater [W]": step_state["Q_contribution"] + step_state["E_subsystem"]}


class ExergyHeater(Heater):
    """The same heater with an exergy input of its own."""

    def calc_exergy(self, df, T0_K):
        return SubsystemExergy(columns={"X_heater [W]": pd.Series(X_HEATER, index=df.index)}, X_tot_add=X_HEATER)


class StepOnly:
    def step(self, ctx, ctrl, dt, T_tank_w_in_K):
        return {"Q_contribution": 0.0, "E_subsystem": 0.0, "T_tank_w_in_override_K": None}


def _build(scope: str, **kwargs):
    extra = {"t_max_s": N * DT} if scope == "GSHPB" else {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return MODELS[scope](**extra, **kwargs)


def _run(model, scope: str) -> pd.DataFrame:
    """Four hourly steps with no draw, from 50 °C, with irradiance."""
    extra = {"T_source_w_schedule": np.full(N, 10.0)} if scope == "WSHPB" else {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return model.analyze_dynamic(
            N * DT, DT, 50.0, np.zeros(N), np.full(N, 7.0), I_DN_schedule=I_DN, I_dH_schedule=I_dH, **extra
        )


def test_a_uv_lamp_follows_the_protocol_and_the_solar_engines_do_not() -> None:
    assert isinstance(UVLamp(), Subsystem)
    assert not isinstance(SolarThermalCollector(), Subsystem)
    assert not isinstance(PhotovoltaicSystem(), Subsystem)


@pytest.mark.parametrize("scope", MODELS)
@pytest.mark.parametrize("role", SUBSYSTEM_ROLES)
@pytest.mark.parametrize("part", [SolarThermalCollector, PhotovoltaicSystem, object], ids=lambda c: c.__name__)
def test_a_part_without_the_methods_is_refused_at_construction(scope, role, part) -> None:
    cls = MODELS[scope]
    with pytest.raises(TypeError) as refusal:
        _build(scope, **{role: part()})
    message = str(refusal.value)
    assert message.startswith(f"{cls.__name__}({role}=...) takes a subsystem with the methods step() and ")
    assert f"the {part.__name__} given has no step() and no assemble_results()." in message
    assert message.endswith(SUBSYSTEM_ALTERNATIVES[scope][role])
    for variant in re.findall(r"\b[AG]SHPB_\w+", message):
        assert isinstance(getattr(tmhp, variant), type), variant


@pytest.mark.parametrize("scope", MODELS)
def test_the_refusal_names_only_the_method_missing(scope) -> None:
    with pytest.raises(TypeError, match=r"the StepOnly given has no assemble_results\(\)\. A UV lamp"):
        _build(scope, uv=StepOnly())


@pytest.mark.parametrize("scope", MODELS)
def test_each_boiler_offers_the_variants_the_package_has(scope) -> None:
    """The variants the refusals name are the package's ``*_STC_*`` and ``*_PV_ESS`` classes, each once."""
    named = {variant for text in SUBSYSTEM_ALTERNATIVES[scope].values() for variant in re.findall(r"\b\w+_\w+", text)}
    prefix = {"ASHPB": ("ASHPB_",), "GSHPB": ("GSHPB_",), "WSHPB": ("ASHPB_", "GSHPB_")}[scope]
    variants = {name for name in tmhp.__all__ if name.startswith(prefix)}
    assert named == variants


@pytest.mark.parametrize("scope", MODELS)
@pytest.mark.parametrize("role", SUBSYSTEM_ROLES)
def test_each_boiler_steps_a_part_of_the_protocol_the_same_way(scope, role) -> None:
    heater = Heater()
    model = _build(scope, hp_on_schedule=[], **{role: heater})
    df = _run(model, scope)
    # Stepped once in every step, with the irradiance for an stc or a pv, and no activation flags (it has no
    # is_preheat_on).
    solar = role in ("stc", "pv")
    assert [(I_dn, I_dh) for I_dn, I_dh, _ in heater.steps] == list(
        zip(I_DN if solar else np.zeros(N), I_dH if solar else np.zeros(N), strict=True)
    )
    assert all(flags == {} for _, _, flags in heater.steps)
    # Its columns join the row.
    assert (df["Q_heater [W]"] == Q_HEATER + E_HEATER).all()
    # With the compressor off and no draw the tank gains the heat and the power the heater reports, less the
    # wall loss to the surroundings: C (T1 - T0) = dt (Q + E - UA (T1 - T_sur)).
    assert (df["E_cmp [W]"].fillna(0.0) == 0.0).all()
    C, UA, T_sur = model.C_tank, model.UA_tank_wall, model.T_sur_K
    T = cu.C2K(50.0)
    for T_row in cu.C2K(df["T_tank_w [°C]"].to_numpy()):
        T = (C * T + DT * (Q_HEATER + E_HEATER + UA * T_sur)) / (C + DT * UA)
        assert T_row == pytest.approx(T, abs=1e-6)


@pytest.mark.parametrize("scope", MODELS)
@pytest.mark.parametrize("role", SUBSYSTEM_ROLES)
def test_e_tot_counts_only_a_uv_lamp_power(scope, role) -> None:
    """``E_tot`` adds the ``E_uv [W]`` a ``uv`` subsystem reports; the power of a subsystem as ``stc`` or ``pv``
    joins the tank balance but not ``E_tot``."""
    lamp = UVLamp(lamp_watts=40.0, exposure_sec=1800.0, num_switching=1, period_sec=3600.0)
    df = _run(_build(scope, hp_on_schedule=[], **{role: lamp}), scope)
    assert (df["E_uv [W]"] == 20.0).all()
    assert (df["E_tot [W]"] == (20.0 if role == "uv" else 0.0) + _without_lamp(df, scope)).all()


def _without_lamp(df: pd.DataFrame, scope: str) -> pd.Series:
    """The electric draw of the heat pump itself: compressor and the outdoor fan or the source pump."""
    auxiliary = "E_ou_fan [W]" if scope == "ASHPB" else "E_pmp [W]"
    return df["E_cmp [W]"].fillna(0.0) + df[auxiliary].fillna(0.0)


@pytest.mark.parametrize("scope", MODELS)
def test_each_boiler_adds_a_parts_exergy_to_the_balance(scope) -> None:
    plain = _run(_build(scope, uv=Heater()), scope)
    with_exergy = _run(_build(scope, uv=ExergyHeater()), scope)
    assert "X_heater [W]" not in plain.columns
    assert (with_exergy["X_heater [W]"] == X_HEATER).all()
    pd.testing.assert_series_equal(with_exergy["X_tot [W]"], plain["X_tot [W]"] + X_HEATER, check_exact=False)
