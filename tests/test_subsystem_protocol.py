"""The subsystem protocol of the three heat-pump boilers (:class:`tmhp.dynamic_context.Subsystem`).

Each boiler takes a subsystem for ``stc``, ``pv`` or ``uv`` the same way: it refuses at construction one without
the protocol's methods, naming the methods it lacks and what to use instead; it steps one that has them once in
every step, with the irradiance schedules when it is an ``stc`` or a ``pv``; it adds the heat and the power the
subsystem reports to the tank water and its columns to the row; and after the run it adds the subsystem's exergy
terms to the balance.
"""

from __future__ import annotations

import re
import sys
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
#: The exergy terms of :class:`ExergyHeater`: its input to the system, and what it carries into and out of the tank.
X_HEATER, X_HEATER_IN_TANK, X_HEATER_OUT_TANK, X_HEATER_NATURAL = 10.0, 7.0, 2.0, 3.0

#: The variants each refusal names, by boiler and argument, written out here so that a variant dropped from a
#: refusal, or one added to the package but not named, fails.
VARIANTS = {
    "ASHPB": {"stc": ["ASHPB_STC_preheat", "ASHPB_STC_tank"], "pv": ["ASHPB_PV_ESS"], "uv": []},
    "GSHPB": {
        "stc": ["GSHPB_STC_preheat", "GSHPB_STC_tank", "GSHPB_STC_ground", "GSHPB_STC_routed"],
        "pv": ["GSHPB_PV_ESS"],
        "uv": [],
    },
    "WSHPB": {
        "stc": [
            "ASHPB_STC_preheat",
            "ASHPB_STC_tank",
            "GSHPB_STC_preheat",
            "GSHPB_STC_tank",
            "GSHPB_STC_ground",
            "GSHPB_STC_routed",
        ],
        "pv": ["ASHPB_PV_ESS", "GSHPB_PV_ESS"],
        "uv": [],
    },
}
#: The class each variant extends.
VARIANT_BASES = {"ASHPB_": AirSourceHeatPumpBoiler, "GSHPB_": GroundSourceHeatPumpBoiler}
PROTOCOL = (
    "takes a subsystem with the methods step(ctx, ctrl, dt, T_tank_w_in_K) and "
    "assemble_results(ctx, ctrl, step_state, T_solved_K) (tmhp.dynamic_context.Subsystem)"
)


class Heater:
    """A subsystem of the protocol that gives the tank a fixed heat and power and records what each step gave it."""

    def __init__(self) -> None:
        self.steps: list[tuple[float, float, dict]] = []

    def step(self, ctx, ctrl, dt, T_tank_w_in_K):
        self.steps.append((ctx.I_DN, ctx.I_dH, dict(ctx.activation_flags)))
        return {"Q_contribution": Q_HEATER, "E_subsystem": E_HEATER, "T_tank_w_in_override_K": None}

    def assemble_results(self, ctx, ctrl, step_state, T_solved_K):
        return {"Q_heater [W]": step_state["Q_contribution"] + step_state["E_subsystem"]}


class SunHeater(Heater):
    """The heater with a heat that follows the irradiance of the step."""

    def step(self, ctx, ctrl, dt, T_tank_w_in_K):
        return {**super().step(ctx, ctrl, dt, T_tank_w_in_K), "Q_contribution": ctx.I_DN + 0.5 * ctx.I_dH}


class ExergyHeater(Heater):
    """The same heater with exergy terms of its own: an input to the system, and flows into and out of the tank."""

    def calc_exergy(self, df, T0_K):
        return SubsystemExergy(
            columns={"X_heater [W]": pd.Series(X_HEATER, index=df.index)},
            X_tot_add=X_HEATER,
            X_in_tank_add=X_HEATER_IN_TANK,
            X_out_tank_add=X_HEATER_OUT_TANK,
            X_natural_add=X_HEATER_NATURAL,
        )


class InertHeater(Heater):
    """The heater with the optional names bound to values that cannot be called: the model leaves them alone."""

    is_preheat_on = True
    calc_exergy = True


class StepOnly:
    def step(self, ctx, ctrl, dt, T_tank_w_in_K):
        return {"Q_contribution": 0.0, "E_subsystem": 0.0, "T_tank_w_in_override_K": None}


class ShortStep(Heater):
    """A subsystem whose ``step()`` takes two of the four arguments a step passes."""

    def step(self, ctx, ctrl):  # type: ignore[override]
        return super().step(ctx, ctrl, DT, 0.0)


class ShortAssemble(Heater):
    """A subsystem whose ``assemble_results()`` takes one of the four arguments a step passes."""

    def assemble_results(self, ctx):  # type: ignore[override]
        return {}


class AsyncStep(Heater):
    async def step(self, ctx, ctrl, dt, T_tank_w_in_K):  # type: ignore[override]
        return super().step(ctx, ctrl, dt, T_tank_w_in_K)


class GeneratorStep(Heater):
    def step(self, ctx, ctrl, dt, T_tank_w_in_K):  # type: ignore[override]
        yield super().step(ctx, ctrl, dt, T_tank_w_in_K)


class AsyncCall:
    async def __call__(self, ctx, ctrl, dt, T_tank_w_in_K):
        return {}


class AsyncCallStep(Heater):
    """``step`` is an object whose ``__call__`` is asynchronous."""

    step = AsyncCall()  # type: ignore[assignment]


class BuiltinStep(Heater):
    """``step`` is a builtin, whose signature cannot be read."""

    step = vars  # type: ignore[assignment]


class StepFromProtocol(Subsystem):
    """Implements ``assemble_results()`` and inherits ``step()`` unimplemented from the protocol."""

    def assemble_results(self, ctx, ctrl, step_state, T_solved_K):
        return {}


class AssembleFromProtocol(Subsystem):
    """Implements ``step()`` and inherits ``assemble_results()`` unimplemented from the protocol."""

    def step(self, ctx, ctrl, dt, T_tank_w_in_K):
        return {"Q_contribution": 0.0, "E_subsystem": 0.0, "T_tank_w_in_override_K": None}


class Preheater(Heater):
    """A heater with an ``is_preheat_on`` that records the hours it is asked about."""

    def __init__(self) -> None:
        super().__init__()
        self.hours: list[float] = []

    def is_preheat_on(self, hour_of_day: float) -> bool:
        self.hours.append(hour_of_day)
        return hour_of_day < 2.0


class Recorder:
    """A subsystem of the protocol that records the order of the calls in a shared list, with its own exergy."""

    def __init__(self, name: str, calls: list[str], X: float) -> None:
        self.name, self.calls, self.X = name, calls, X

    def step(self, ctx, ctrl, dt, T_tank_w_in_K):
        self.calls.append(f"step {self.name}")
        return {"Q_contribution": Q_HEATER, "E_subsystem": 0.0, "T_tank_w_in_override_K": None}

    def assemble_results(self, ctx, ctrl, step_state, T_solved_K):
        self.calls.append(f"assemble {self.name}")
        return {}

    def calc_exergy(self, df, T0_K):
        return SubsystemExergy(columns={}, X_tot_add=self.X)


def _build(scope: str, **kwargs):
    extra = {"t_max_s": N * DT} if scope == "GSHPB" else {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return MODELS[scope](**extra, **kwargs)


def _run(model, scope: str, I_DN=I_DN, I_dH=I_dH) -> pd.DataFrame:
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
    assert message.startswith(
        f"{cls.__name__}({role}=...) {PROTOCOL}; the {part.__name__} given has no step() and no assemble_results(). "
    )
    assert message.endswith(SUBSYSTEM_ALTERNATIVES[scope][role])
    # The variants it names, in order and each once, are classes of the package that extend the boiler they name.
    named = re.findall(r"\b[AG]SHPB_\w+", message)
    assert named == VARIANTS[scope][role]
    for variant in named:
        assert issubclass(getattr(tmhp, variant), VARIANT_BASES[variant[:6]]), variant
    if role == "uv":
        assert message.endswith("A UV lamp is a tmhp.subsystems.UVLamp.")


def test_the_refusals_name_every_variant_the_package_has() -> None:
    named = {variant for roles in VARIANTS.values() for names in roles.values() for variant in names}
    assert named == {name for name in tmhp.__all__ if name.startswith(("ASHPB_", "GSHPB_"))}


@pytest.mark.parametrize("scope", MODELS)
def test_the_refusal_names_only_the_method_missing(scope) -> None:
    with pytest.raises(TypeError, match=r"the StepOnly given has no assemble_results\(\)\. A UV lamp"):
        _build(scope, uv=StepOnly())


@pytest.mark.parametrize("scope", MODELS)
@pytest.mark.parametrize(("part", "method"), [(ShortStep, "step"), (ShortAssemble, "assemble_results")])
def test_a_method_that_cannot_take_the_steps_arguments_is_refused(scope, part, method) -> None:
    cls = MODELS[scope]
    with pytest.raises(TypeError) as refusal:
        _build(scope, uv=part())
    assert str(refusal.value) == (
        f"{cls.__name__}(uv=...) {PROTOCOL}; the {method}() of the {part.__name__} given does not take those four "
        "arguments. A UV lamp is a tmhp.subsystems.UVLamp."
    )


@pytest.mark.parametrize("scope", MODELS)
@pytest.mark.parametrize("part", [AsyncStep, AsyncCallStep, GeneratorStep], ids=lambda c: c.__name__)
def test_an_asynchronous_or_generator_method_is_refused(scope, part) -> None:
    cls = MODELS[scope]
    with pytest.raises(TypeError) as refusal:
        _build(scope, uv=part())
    assert str(refusal.value) == (
        f"{cls.__name__}(uv=...) {PROTOCOL}; the step() of the {part.__name__} given is asynchronous or a generator, "
        "so a step gets no dict from it. A UV lamp is a tmhp.subsystems.UVLamp."
    )


#: A subsystem annotated with a name it does not import, as a module that imports it only for type checking is;
#: compiled without ``from __future__ import annotations``, so that Python 3.14 evaluates the annotations lazily.
ANNOTATED = """
class Annotated:
    def step(self, ctx: StepContext, ctrl, dt, T_tank_w_in_K):
        return {"Q_contribution": 0.0, "E_subsystem": 0.0, "T_tank_w_in_override_K": None}

    def assemble_results(self, ctx: StepContext, ctrl, step_state, T_solved_K):
        return {}
"""


@pytest.mark.skipif(sys.version_info < (3, 14), reason="annotations are evaluated lazily from Python 3.14")
@pytest.mark.parametrize("scope", MODELS)
def test_the_check_does_not_evaluate_the_annotations(scope) -> None:
    namespace: dict = {}
    exec(compile(ANNOTATED, "<subsystem>", "exec", dont_inherit=True), namespace)
    part = namespace["Annotated"]()
    assert _build(scope, uv=part)._subsystems["uv"] is part


@pytest.mark.parametrize("scope", MODELS)
@pytest.mark.parametrize(("part", "method"), [(StepFromProtocol, "step"), (AssembleFromProtocol, "assemble_results")])
def test_a_method_inherited_unimplemented_from_the_protocol_counts_as_missing(scope, part, method) -> None:
    with pytest.raises(TypeError, match=rf"the {part.__name__} given has no {method}\(\)\. A UV lamp"):
        _build(scope, uv=part())


@pytest.mark.parametrize("scope", MODELS)
def test_a_method_whose_signature_cannot_be_read_is_not_checked(scope) -> None:
    assert _build(scope, uv=BuiltinStep())._subsystems["uv"].step is vars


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


@pytest.mark.parametrize("role", ["stc", "pv"])
@pytest.mark.parametrize("scope", MODELS)
def test_irradiance_series_are_read_by_position_whatever_their_index(scope, role) -> None:
    """``decompose_ghi_to_poa`` returns ``dni`` and ``dhi`` on the time index of the weather data."""
    expected = _run(_build(scope, hp_on_schedule=[], **{role: SunHeater()}), scope)
    assert expected["Q_heater [W]"].nunique() > 1
    for index in (
        pd.date_range("2026-03-20 10:00", periods=N, freq="h", tz="Asia/Seoul"),
        pd.RangeIndex(24, 24 + N),
        pd.RangeIndex(N - 1, -1, -1),  # every label is the position of another step
    ):
        model = _build(scope, hp_on_schedule=[], **{role: SunHeater()})
        df = _run(model, scope, pd.Series(I_DN, index=index), pd.Series(I_dH, index=index))
        pd.testing.assert_frame_equal(df, expected)


@pytest.mark.parametrize("scope", MODELS)
def test_the_three_arguments_are_stepped_in_order_and_their_exergy_summed(scope) -> None:
    """``stc``, ``pv`` and ``uv`` at once: stepped and assembled in that order in every step, their heat added to
    the tank and their exergy inputs to ``X_tot``."""
    calls: list[str] = []
    parts = {role: Recorder(role, calls, X) for role, X in (("stc", 1.0), ("pv", 10.0), ("uv", 100.0))}
    model = _build(scope, hp_on_schedule=[], **parts)
    df = _run(model, scope)
    assert calls == ["step stc", "step pv", "step uv", "assemble stc", "assemble pv", "assemble uv"] * N
    C, UA, T_sur = model.C_tank, model.UA_tank_wall, model.T_sur_K
    T = cu.C2K(50.0)
    for T_row in cu.C2K(df["T_tank_w [°C]"].to_numpy()):
        T = (C * T + DT * (3 * Q_HEATER + UA * T_sur)) / (C + DT * UA)
        assert T_row == pytest.approx(T, abs=1e-6)
    plain = _run(_build(scope, hp_on_schedule=[], **{role: Recorder(role, [], 0.0) for role in parts}), scope)
    pd.testing.assert_series_equal(df["X_tot [W]"], plain["X_tot [W]"] + 111.0, check_exact=False)


class Feed:
    """A subsystem that records the temperatures each call receives and gives a fixed mains temperature, or none."""

    def __init__(self, T_override_K: float | None) -> None:
        self.T_override_K = T_override_K
        self.T_in_K: list[float] = []
        self.T_solved_K: list[float] = []

    def step(self, ctx, ctrl, dt, T_tank_w_in_K):
        self.T_in_K.append(T_tank_w_in_K)
        return {"Q_contribution": 0.0, "E_subsystem": 0.0, "T_tank_w_in_override_K": self.T_override_K}

    def assemble_results(self, ctx, ctrl, step_state, T_solved_K):
        self.T_solved_K.append(T_solved_K)
        return {}


@pytest.mark.parametrize("scope", MODELS)
def test_a_step_gets_the_mains_temperature_and_the_first_override_sets_it(scope) -> None:
    """With a draw, ``step()`` gets the mains water temperature (15 °C), ``assemble_results()`` the solved tank
    temperature, and the first subsystem that gives a mains temperature sets the water entering the tank."""
    draw = np.array([0.0, 1.0e-4, 1.0e-4, 0.0])

    def run(stc: Feed, pv: Feed) -> pd.DataFrame:
        extra = {"T_source_w_schedule": np.full(N, 10.0)} if scope == "WSHPB" else {}
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            model = _build(scope, hp_on_schedule=[], stc=stc, pv=pv)
            return model.analyze_dynamic(N * DT, DT, 50.0, draw, np.full(N, 7.0), **extra)

    first, second = Feed(cu.C2K(40.0)), Feed(cu.C2K(30.0))
    df = run(first, second)
    assert first.T_in_K == second.T_in_K == [pytest.approx(cu.C2K(15.0), abs=1e-12)] * N
    assert first.T_solved_K == pytest.approx(cu.C2K(df["T_tank_w [°C]"].to_numpy()), abs=1e-9)
    only_first = run(Feed(cu.C2K(40.0)), Feed(None))
    pd.testing.assert_frame_equal(df, only_first, check_exact=True)
    for other in (run(Feed(None), Feed(cu.C2K(30.0))), run(Feed(None), Feed(None))):
        assert not np.allclose(df["T_tank_w [°C]"], other["T_tank_w [°C]"])


@pytest.mark.parametrize("scope", MODELS)
def test_an_stc_with_is_preheat_on_sets_the_activation_flag(scope) -> None:
    heater = Preheater()
    _run(_build(scope, hp_on_schedule=[], stc=heater), scope)
    assert heater.hours == [0.0, 1.0, 2.0, 3.0]
    assert [flags for _, _, flags in heater.steps] == [{"stc": hour < 2.0} for hour in heater.hours]


@pytest.mark.parametrize("part", [ExergyHeater, PhotovoltaicSystem], ids=lambda c: c.__name__)
@pytest.mark.parametrize(
    "variant", ["ASHPB_STC_tank", "ASHPB_STC_preheat", "GSHPB_STC_tank", "GSHPB_STC_ground", "GSHPB_STC_routed"]
)
def test_a_solar_variant_keeps_a_pv_without_running_or_counting_it(variant, part) -> None:
    """The solar variants step their collector loop alone. A ``pv`` -- a part of the protocol or a
    ``PhotovoltaicSystem``, which the protocol refuses on a base boiler -- is accepted and kept as ``pv``, as
    before, and neither run nor counted in the exergy balance."""
    scope = variant[:5]
    given = part()
    model = _build_variant(variant, stc=SolarThermalCollector(A_stc=4.0), pv=given)
    with_part = _run(model, scope)
    without = _run(_build_variant(variant, stc=SolarThermalCollector(A_stc=4.0)), scope)
    assert model.pv is given
    assert model._subsystems == {}
    if isinstance(given, Heater):
        assert given.steps == []
    pd.testing.assert_frame_equal(with_part, without, check_exact=True)


def _build_variant(variant: str, **kwargs):
    extra = {"t_max_s": N * DT, "N_1": 1, "N_2": 1} if variant.startswith("GSHPB") else {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return getattr(tmhp, variant)(**extra, **kwargs)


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
    # Its electricity is bought with the boiler's own, and what it takes from nature joins the source's.
    for key, added in (("X_tot", X_HEATER), ("X_grid_fuel", X_HEATER), ("X_natural_in", X_HEATER_NATURAL)):
        pd.testing.assert_series_equal(with_exergy[f"{key} [W]"], plain[f"{key} [W]"] + added, check_exact=False)
    # The tank's exergy consumption gains what the part carries in less what it carries out.
    pd.testing.assert_series_equal(
        with_exergy["Xc_tank [W]"],
        plain["Xc_tank [W]"] + (X_HEATER_IN_TANK - X_HEATER_OUT_TANK),
        check_exact=False,
    )


@pytest.mark.parametrize("scope", MODELS)
def test_optional_names_that_cannot_be_called_are_left_alone(scope) -> None:
    """An ``is_preheat_on`` or a ``calc_exergy`` that is not a method gives no activation flag and no exergy."""
    heater = InertHeater()
    df = _run(_build(scope, hp_on_schedule=[], stc=heater), scope)
    assert len(heater.steps) == N
    assert all(flags == {} for _, _, flags in heater.steps)
    plain = _run(_build(scope, hp_on_schedule=[], stc=Heater()), scope)
    pd.testing.assert_frame_equal(df, plain, check_exact=True)


@pytest.mark.parametrize("role", SUBSYSTEM_ROLES)
def test_ashpb_step_passes_the_irradiance_of_its_inputs(role) -> None:
    """``step()`` hands every subsystem the ``I_DN`` and ``I_dH`` of its inputs, and 0 where they have none."""
    heater = Heater()
    model = _build("ASHPB", **{role: heater})
    inputs = {"n": 0, "current_time_s": 0.0, "T0": 7.0, "dV_mix_w_out": 0.0, "T_sup_w": 10.0, "T_sur": 20.0}
    state = model.make_initial_state(50.0)
    state, _ = model.step(state, {**inputs, "I_DN": 500.0, "I_dH": 120.0}, DT)
    model.step(state, {**inputs, "n": 1, "current_time_s": DT}, DT)
    assert [(I_dn, I_dh) for I_dn, I_dh, _ in heater.steps] == [(500.0, 120.0), (0.0, 0.0)]
