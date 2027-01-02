"""The cut-off temperatures quoted in ``concepts/shared/thermostat.rst`` (#228) and the first day's run.

The thermostat page quotes the *envelope stop* of the boilers (``T_cond_max`` less the tank
heat-exchanger approach at the nameplate duty) and where a run with ``min_on_time_s=1800`` stops with
either ``condensing_limit_control``; the first dynamic simulation quotes the thermostat band its R32
machine runs in and the times of its starts. Each number is computed here from the models and has to
appear in the page at the printed precision, so a change of ``T_cond_max``, of the heat-exchanger
conductance or of the in-step stop moves the page and the test together.
"""

from __future__ import annotations

import re
import warnings
from pathlib import Path

import numpy as np
import pytest
from scripts.data._common import run_page

import tmhp
from tests._docs_figures import quotes, sentence
from tmhp.compressor_envelope import condensing_tank_cutout

DOCS = Path(__file__).resolve().parents[1] / "docs/source"
PAGE = DOCS / "concepts/shared/thermostat.rst"
FIRST_DAY = DOCS / "getting-started/first-dynamic-simulation.rst"

STEPS_S = (60.0, 300.0, 600.0)
#: the page's run: 2 h from 50 degC, no draw, 7 degC outdoor air, 30 min minimum run time
HOURS, T_INIT_C, T_OUTDOOR_C, MIN_ON_S = 2, 50.0, 7.0, 1800.0
#: how far below the envelope stop the tank temperature of a run may end, as quoted in the page [K]
PEAK_TOL_K = 0.03
#: how far from the temperature the page quotes for the end of the default charge a run may peak [K]
CHARGE_TOL_K = 0.1


def _quiet(factory, *args, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return factory(*args, **kwargs)


def _text(page: Path = PAGE) -> str:
    """The page with its line wrapping and markup quotes removed."""
    return re.sub(r"\s+", " ", page.read_text(encoding="utf-8")).replace("``", "")


def _r32_ashpb(**kwargs):
    return tmhp.AirSourceHeatPumpBoiler(ref="R32", **kwargs)


FAMILIES = {
    "GSHPB": tmhp.GroundSourceHeatPumpBoiler,
    "WSHPB": tmhp.WaterSourceHeatPumpBoiler,
    "ASHPB R32": _r32_ashpb,
}


def test_the_bounds_of_the_band_are_the_ones_the_boilers_end_up_with():
    """The default bounds of each family, and those the condensing limit of R32 leaves them."""
    air, source = "ASHPB", ("GSHPB", "WSHPB")
    models = {
        air: tmhp.AirSourceHeatPumpBoiler,
        "GSHPB": tmhp.GroundSourceHeatPumpBoiler,
        "WSHPB": tmhp.WaterSourceHeatPumpBoiler,
    }
    low, high, low_s, high_s, r32_low, r32_high, r32_low_s, r32_high_s = sentence(
        PAGE.read_text(encoding="utf-8"),
        "An ASHPB asks for {} and {} °C as its lower and upper bounds, a GSHPB and a WSHPB for {} and {} °C. The "
        "condensing limit of a refrigerant can lower them: with R32 the bounds are {} and {} °C on the ASHPB, {} and "
        "{} °C on the other two.",
    )
    for names, ref, shown in (
        ((air,), None, (low, high)),
        (source, None, (low_s, high_s)),
        ((air,), "R32", (r32_low, r32_high)),
        (source, "R32", (r32_low_s, r32_high_s)),
    ):
        for name in names:
            boiler = _quiet(models[name], **({"ref": ref} if ref else {}))
            for cell, bound in zip(shown, (boiler.T_tank_w_lower_bound, boiler.T_tank_w_upper_bound), strict=True):
                quotes(cell, bound, f"{name} {ref or 'default'}, bound of the band")


def test_the_quoted_envelope_stops_are_the_models():
    """Each stop is tied to its refrigerant's limit in the page's own sentence, so swapped values fail."""
    text = _text()
    models = {name: _quiet(f) for name, f in FAMILIES.items()}
    for name, model in models.items():
        k = float(model.hp_capacity) / float(model.K_tank_hx)
        assert f"{k:.2f} K" in text, f"{name}: heat-exchanger approach {k:.2f} K is not on the page"
        assert model.condensing_limit_control == "reduce_duty", name
    r290, r32 = models["GSHPB"], models["ASHPB R32"]
    assert models["WSHPB"].ref == r290.ref == "R290" and r32.ref == "R32"
    stop290, stop32 = condensing_tank_cutout(r290), condensing_tank_cutout(r32)
    assert condensing_tank_cutout(models["WSHPB"]) == pytest.approx(stop290)
    assert f"{stop290:.2f} °C for the default R290 boilers (T_cond_max {float(r290.T_cond_max):g} °C)" in text
    assert f"{stop32:.2f} °C for an R32 ASHPB ({float(r32.T_cond_max):g} °C)" in text
    # the run sentence pairs them again
    assert f'With "stop" they stop at {stop290:.2f} °C and {stop32:.2f} °C' in text
    # the R290 default upper set point lies below the stop, so it is not capped
    for name in ("GSHPB", "WSHPB"):
        requested = models[name].T_tank_w_setpoints_requested[1]
        assert float(models[name].T_tank_w_upper_bound) == float(requested) < stop290, name
        assert f"the default {float(requested):g} °C of the R290 GSHPB and WSHPB lies below it" in text
    assert 'That is the default, condensing_limit_control="reduce_duty".' in text


def _the_run(name: str, dt: float, control: str) -> tuple[object, float, float]:
    """The page's run: the model, the highest tank temperature and the one at the end of the step that stops."""
    model = _quiet(FAMILIES[name], min_on_time_s=MIN_ON_S, condensing_limit_control=control)
    n = int(HOURS * 3600 / dt)
    df = _quiet(model.analyze_dynamic, n * dt, dt, T_INIT_C, np.zeros(n), np.full(n, T_OUTDOOR_C))
    assert (df["failure_reason"] == "none").all()
    stopped = df["hp_stop_reason"] == "condensing_limit"
    assert stopped.sum() == 1
    tank = df["T_tank_w [°C]"]
    return model, float(tank.max()), float(tank[stopped].iloc[0])


def test_the_minimum_run_time_ends_where_the_page_says_the_charge_ends():
    """The default control: every family and step within the page's tolerance of the temperature it quotes."""
    pattern = r"the default R290 GSHPB and WSHPB within ([\d.]+) K of ([\d.]+) °C, an R32 ASHPB within ([\d.]+) K of "
    match = re.search(pattern + r"([\d.]+) °C\.", _text())
    assert match is not None
    tol290, end290, tol32, end32 = map(float, match.groups())
    assert tol290 == tol32 == CHARGE_TOL_K
    for name, end in (("GSHPB", end290), ("WSHPB", end290), ("ASHPB R32", end32)):
        for dt in STEPS_S:
            model, peak, at_stop = _the_run(name, dt, "reduce_duty")
            assert peak > condensing_tank_cutout(model) + 1.0, (name, dt, peak)
            assert peak == pytest.approx(end, abs=CHARGE_TOL_K), (name, dt, peak)
            assert at_stop == pytest.approx(end, abs=CHARGE_TOL_K), (name, dt, at_stop)


@pytest.mark.parametrize("name", list(FAMILIES))
@pytest.mark.parametrize("dt", STEPS_S)
def test_a_minimum_run_time_stops_at_the_quoted_envelope_stop(name, dt):
    """The same run with ``"stop"``: one condensing-limit stop, at the cut-out, whatever the step."""
    model, peak, at_stop = _the_run(name, dt, "stop")
    stop = condensing_tank_cutout(model)
    # The run ends at the envelope stop, from below and within the tolerance the page quotes (the 65 degC
    # set point of GSHPB/WSHPB lies below the stop, so their minimum run carries the tank up to it).
    assert stop - PEAK_TOL_K <= peak <= stop + 1e-6, (name, dt, peak, stop)
    # the step that stops the compressor ends at the stop too
    assert stop - PEAK_TOL_K <= at_stop <= stop + 1e-6, (name, dt, at_stop, stop)


def test_the_page_quotes_the_run_it_was_measured_on():
    text = _text()
    assert "min_on_time_s=1800" in text
    assert "60, 300 and 600 s steps" in text
    source = tmhp.GroundSourceHeatPumpBoiler().Ts
    assert source == tmhp.WaterSourceHeatPumpBoiler().Ts
    assert (
        f"a {HOURS} h run from {T_INIT_C:g} °C with no draw ({T_OUTDOOR_C:g} °C outdoor air for the ASHPB, ground and "
        f"source water at the default {source:g} °C)"
    ) in text
    assert f"the tank peaking within {PEAK_TOL_K:.2f} K below the stop" in text


def test_the_figure_caption_band_is_the_capped_band_of_the_r32_machine():
    """The first day's run builds ``AirSourceHeatPumpBoiler(ref="R32")``: the 60-65 degC default band is capped."""
    model = _quiet(_r32_ashpb)
    lower, upper = model.T_tank_w_setpoints_requested
    text = _text(FIRST_DAY)
    capped = f"{model.T_tank_w_lower_bound:.0f}–{model.T_tank_w_upper_bound:.0f} °C"
    assert f"caps the default {lower:g}–{upper:g} °C thermostat band at {capped}" in text


def test_the_first_days_starts_are_the_runs() -> None:
    """The page reads its own run: the first charge, where the limit takes over, the wall loss and the later starts."""
    names = _quiet(run_page, "getting-started/first-dynamic-simulation.rst", "T_tank_w_init_C       = 50.0")
    df, dt_s, boiler = names["df"].reset_index(drop=True), names["dt_s"], names["ashpb"]
    first, second, third = np.flatnonzero(df["hp_starts [-]"])
    clock = [f"{minute // 60}:{minute % 60:02d}" for minute in (int(start) * dt_s // 60 for start in (second, third))]
    run, tank, on_limit = df["runtime_fraction [-]"], df["T_tank_w [°C]"], df["reduced_duty_fraction [-]"]
    charge = run.iloc[first:second].sum() * dt_s / 60
    text = _text(FIRST_DAY)
    assert f"starts at once and stops {charge:.1f} minutes later at {boiler.T_tank_w_upper_bound:.0f} °C" in text
    assert f"loses only about {round(df.loc[run == 0, 'Q_tank_loss [W]'].mean(), -1):.0f} W through its wall" in text
    lower = f"{boiler.T_tank_w_lower_bound:.0f} °C"
    assert f"It takes until {clock[0]} to cool to {lower}, where the second run of the day begins." in text
    assert f"The third and last starts at {clock[1]}." in text
    # Where the duty begins to fall: inside the first step that runs on the limit for a part of it.
    at = int(np.flatnonzero(on_limit)[0])
    assert 0.0 < on_limit[at] < run[at] == 1.0
    knee = f"{tank[at - 1] + (1.0 - on_limit[at]) * (tank[at - 1] - tank[at - 2]):.0f}"
    nameplate = f"{boiler.hp_capacity / 1000:.0f} kW"
    assert f"Above about {knee} °C the condensing limit leaves less than the full {nameplate}" in text
    assert f"while the compressor heats the tank above {knee} °C" in text
    held = df["capacity_binding"].notna()
    assert set(df.loc[held, "capacity_binding"]) == {"condensing_temperature"}
    assert (held == ((run > 0) & (tank > float(knee)))).all()
