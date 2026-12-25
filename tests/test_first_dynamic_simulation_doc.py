"""The cut-off temperatures quoted in ``concepts/shared/thermostat.rst`` (#228) and the first day's run.

The thermostat page quotes the *envelope stop* of the boilers (``T_cond_max`` less the tank
heat-exchanger approach) and where a run with ``min_on_time_s=1800`` stops; the first dynamic
simulation quotes the thermostat band its R32 machine runs in and the times of its two starts.
Each number is computed here from the models and has to appear in the page at the printed
precision, so a change of ``T_cond_max``, of the heat-exchanger conductance or of the in-step stop
moves the page and the test together.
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
#: the page's run: 2 h from 50 degC, no draw, 7 degC source, 30 min minimum run time
HOURS, T_INIT_C, T_SOURCE_C, MIN_ON_S = 2, 50.0, 7.0, 1800.0
#: how far below the envelope stop the tank temperature of a run may end, as quoted in the page [K]
PEAK_TOL_K = 0.03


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
    r290, r32 = models["GSHPB"], models["ASHPB R32"]
    assert models["WSHPB"].ref == r290.ref == "R290" and r32.ref == "R32"
    stop290, stop32 = condensing_tank_cutout(r290), condensing_tank_cutout(r32)
    assert condensing_tank_cutout(models["WSHPB"]) == pytest.approx(stop290)
    assert f"{stop290:.2f} °C for the default R290 boilers (T_cond_max {float(r290.T_cond_max):g} °C)" in text
    assert f"{stop32:.2f} °C for an R32 ASHPB ({float(r32.T_cond_max):g} °C)" in text
    # the run sentence pairs them again
    assert f"the default R290 GSHPB and WSHPB at {stop290:.2f} °C, an R32 ASHPB at {stop32:.2f} °C" in text
    # the R290 default upper set point lies below the stop, so it is not capped
    for name in ("GSHPB", "WSHPB"):
        requested = models[name].T_tank_w_setpoints_requested[1]
        assert float(models[name].T_tank_w_upper_bound) == float(requested) < stop290, name
        assert f"the default {float(requested):g} °C of the R290 GSHPB and WSHPB lies below it" in text
    assert 'With the default condensing_limit_control="stop", a requested upper set point' in text


@pytest.mark.parametrize("name", list(FAMILIES))
@pytest.mark.parametrize("dt", STEPS_S)
def test_a_minimum_run_time_stops_at_the_quoted_envelope_stop(name, dt):
    """2 h from 50 degC with ``min_on_time_s=1800``: one condensing-limit stop, at the cut-out, whatever the step."""
    model = _quiet(FAMILIES[name], min_on_time_s=MIN_ON_S)
    stop = condensing_tank_cutout(model)
    n = int(HOURS * 3600 / dt)
    df = _quiet(model.analyze_dynamic, n * dt, dt, T_INIT_C, np.zeros(n), np.full(n, T_SOURCE_C))
    assert (df["failure_reason"] == "none").all()
    assert (df["hp_stop_reason"] == "condensing_limit").sum() == 1
    # The run ends at the envelope stop, from below and within the tolerance the page quotes (the 65 degC
    # set point of GSHPB/WSHPB lies below the stop, so their minimum run carries the tank up to it).
    peak = float(df["T_tank_w [°C]"].max())
    assert stop - PEAK_TOL_K <= peak <= stop + 1e-6, (name, dt, peak, stop)
    # the step that stops the compressor ends at the stop too
    at_stop = float(df.loc[df["hp_stop_reason"] == "condensing_limit", "T_tank_w [°C]"].iloc[0])
    assert stop - PEAK_TOL_K <= at_stop <= stop + 1e-6, (name, dt, at_stop, stop)


def test_the_page_quotes_the_run_it_was_measured_on():
    text = _text()
    assert "min_on_time_s=1800" in text
    assert "60, 300 and 600 s steps" in text
    assert f"a {HOURS} h run from {T_INIT_C:g} °C with no draw and a {T_SOURCE_C:g} °C source" in text
    assert f"within {PEAK_TOL_K:.2f} K below the stop" in text


def test_the_figure_caption_band_is_the_capped_band_of_the_r32_machine():
    """The first day's run builds ``AirSourceHeatPumpBoiler(ref="R32")``: the 60-65 degC default band is capped."""
    model = _quiet(_r32_ashpb)
    lower, upper = model.T_tank_w_setpoints_requested
    text = _text(FIRST_DAY)
    capped = f"{model.T_tank_w_lower_bound:.0f}–{model.T_tank_w_upper_bound:.0f} °C"
    assert f"caps the default {lower:g}–{upper:g} °C thermostat band at {capped}" in text


def test_the_first_days_two_starts_are_the_runs() -> None:
    """The page reads its own run: how long the first charge takes, the wall loss and when the second one starts."""
    names = _quiet(run_page, "getting-started/first-dynamic-simulation.rst", "T_tank_w_init_C       = 50.0")
    df, dt_s = names["df"], names["dt_s"]
    first, second = np.flatnonzero(df["hp_starts [-]"])
    minutes = int(second) * dt_s // 60
    charge = df["runtime_fraction [-]"].iloc[first:second].sum() * dt_s / 60
    off = df["runtime_fraction [-]"] == 0
    text = _text(FIRST_DAY)
    assert (
        f"starts at once and stops {charge:.1f} minutes later at {names['ashpb'].T_tank_w_upper_bound:.0f} °C" in text
    )
    assert f"loses only about {round(df.loc[off, 'Q_tank_loss [W]'].mean(), -1):.0f} W through its wall" in text
    assert f"It takes until {minutes // 60}:{minutes % 60:02d} to cool to" in text
    held = df.loc[df["capacity_binding"].notna(), "capacity_binding"]
    last_steps = [int(np.flatnonzero(~off & (df.index < second))[-1]), int(np.flatnonzero(~off)[-1])]
    assert set(held) == {"condensing_temperature"} and set(last_steps) <= set(held.index)
    assert "Here it is condensing_temperature at the end of both runs" in text
