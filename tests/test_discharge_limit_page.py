"""What the docs say about the discharge-temperature limit against the catalogues.

``docs/source/concepts/shared/discharge-limit.rst`` and the scope page quote on
how many catalogue points the limit binds, how many of them are delivered
short and how many are off, and the COP bias of the scored points. The
figures are those of the committed ``validation/results`` (which
``tests/test_validation_results_current.py`` keeps the model's). The
catalogues run on the library defaults, whose suction is dry (#357). The same
section gives those points with ``x_suction_min=0.9``, solved here, and an
example of what the option changes.
"""

from __future__ import annotations

import dataclasses
import re
import warnings
from pathlib import Path

import pandas as pd
import pytest
from validation.parity.spec import load_all

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "validation" / "results"
SAMSUNG = "samsung_ehs_mono_ht_r32_14kw"


def _pct(value: float) -> str:
    """A signed percentage as the pages print it (a true minus sign)."""
    return f"{value:+.1f}".replace("-", "−")


def _flat(path: str) -> str:
    return re.sub(r"\s+", " ", (ROOT / "docs" / "source" / path).read_text())


@pytest.fixture(scope="module")
def points() -> pd.DataFrame:
    files = [path for path in sorted(RESULTS.glob("*.csv")) if path.name != "summary.csv"]
    frame = pd.concat([pd.read_csv(path) for path in files], ignore_index=True)
    frame = frame[(frame.model_class == "ASHPB") & (frame.status == "adopted")].reset_index(drop=True)
    frame["bias"] = (frame.cop_pred / frame.cop_target - 1.0) * 100.0
    return frame


def test_the_counts_of_short_and_off_points(points: pd.DataFrame) -> None:
    page = _flat("concepts/shared/discharge-limit.rst")
    short = points[points.capacity_binding.eq("discharge_temperature")]
    off = points[points.failure_reason.eq("discharge_temp_above_max")]
    assert not short.usable.any() and not off.usable.any()
    assert (short.failure_reason == "capacity_short").all()
    assert set(short.refrigerant) | set(off.refrigerant) == {"R32"}
    assert (
        f"The discharge-temperature limit binds on {len(short) + len(off)} of the {len(points)} catalogue points of "
        f"the scored ASHPB units, all of them R32. {len(short)} points are delivered short of their published duty "
        f'with ``capacity_binding`` ``"discharge_temperature"``, and {len(off)} are off with ``failure_reason`` '
        f'``"discharge_temp_above_max"``: the three Panasonic R32 units at −15 °C outdoors against 55 and 60 °C '
        "leaving water and at −7 °C against 60 °C, the smallest of them (WH-MXC09J3E8) also at −15 °C against 45 °C, "
        "and the Samsung 14 kW unit at −10 °C against 65 °C."
    ) in page
    scope = _flat("concepts/scope-and-limits.rst")
    assert (
        f"The limit binds on {len(short) + len(off)} of the {len(points)} air-to-water catalogue points of the "
        f"scored units, all R32: {len(short)} are delivered short and {len(off)} are off. None of them is scored"
    ) in scope
    samsung = off.slug == SAMSUNG
    points_off = {
        slug: set(zip(unit.t_source_C, unit.t_sink_C, strict=True)) for slug, unit in off[~samsung].groupby("slug")
    }
    common = {(-15.0, 55.0), (-15.0, 60.0), (-7.0, 60.0)}
    assert points_off == {
        "panasonic_wh_mxc09j3e8": common | {(-15.0, 45.0)},
        "panasonic_wh_mxc12j9e8": common,
        "panasonic_wh_mxc16j9e8": common,
    }
    assert list(zip(off[samsung].t_source_C, off[samsung].t_sink_C, strict=True)) == [(-10.0, 65.0)]
    # The harness checklist sends a contributor to the page that holds these counts.
    checklist = " ".join((ROOT / "validation" / "README.md").read_text(encoding="utf-8").split())
    assert "discharge-limit counts on `docs/source/concepts/shared/discharge-limit.rst`, until" in checklist


def test_the_cop_of_the_scored_points(points: pd.DataFrame) -> None:
    scored = points[points.usable]
    assert (
        f"None of these points is scored; the {len(scored)} scored points average {_pct(scored.bias.mean())} % "
        "COP bias against the catalogues."
    ) in _flat("concepts/shared/discharge-limit.rst")
    # No scored point runs above the limit, and every one has a dry suction.
    assert (scored.t_discharge_C <= 150.0 + 0.01).all()
    assert (scored.superheat_K > 0.0).all()


def test_the_published_duty_quoted_is_off(points: pd.DataFrame) -> None:
    (catalogue,) = load_all("panasonic_wh_mxc12j9e8")
    (point,) = [p for p in catalogue.points if (p.t_source_C, p.t_sink_C) == (-15, 60)]
    row = points[(points.slug == catalogue.slug) & (points.point_id == point.id)].iloc[0]
    assert row.failure_reason == "discharge_temp_above_max" and row.q_pred_kW == 0.0
    assert (
        f"For example, Panasonic lists {point.q_kW:g} kW at −15 °C outdoors and 60 °C leaving water "
        f"for its nominal {catalogue.nominal_capacity_kW:g} kW WH-MXC12J9E8, and the model leaves that point off."
    ) in _flat("concepts/shared/discharge-limit.rst")


@pytest.mark.filterwarnings("ignore::tmhp.OperatingLimitWarning")
def test_the_points_with_the_suction_cooled(points: pd.DataFrame, monkeypatch: pytest.MonkeyPatch) -> None:
    """The points the limit binds on, run with ``x_suction_min=0.9`` as the harness runs a catalogue."""
    from validation.parity import run as parity_run

    bound = points[
        points.capacity_binding.eq("discharge_temperature") | points.failure_reason.eq("discharge_temp_above_max")
    ]
    # ``"stop"``: the cap of the set points then takes no steady solve, so the first one recorded is the scored one.
    settings = {"x_suction_min": 0.9, "condensing_limit_control": "stop"}
    solves: list[dict] = []
    solve = parity_run.AirSourceHeatPumpBoiler.analyze_steady

    def recorded(self, *args, **kwargs):
        row = solve(self, *args, **kwargs)
        solves.append(row)
        return row

    monkeypatch.setattr(parity_run.AirSourceHeatPumpBoiler, "analyze_steady", recorded)
    rows, quality = [], []
    for slug, group in bound.groupby("slug"):
        (catalogue,) = load_all(slug)
        for point in (p for p in catalogue.points if p.id in set(group.point_id)):
            solves.clear()
            rows.append(parity_run.run_catalog(dataclasses.replace(catalogue, points=(point,)), settings).iloc[0])
            assert solves[0]["discharge_control"] is True  # the scored solve; the capacity probe follows it
            quality.append(solves[0]["quality_ref_cmp_in [-]"])
    cooled = pd.DataFrame(rows).assign(quality=quality)
    met = cooled[cooled.usable]
    wet = met[met.quality < 1.0]
    error = (met.cop_pred.astype(float) / met.cop_target - 1.0) * 100.0
    assert (
        f"With ``x_suction_min=0.9``, {len(met)} of the {len(bound)} points deliver their published duty at a COP MAPE "
        f"of {error.abs().mean():.1f} % and a bias of {_pct(error.mean())} %: {len(met) - len(wet)} at a smaller "
        f"superheat and {len(wet)} with a wet suction, at a quality of {wet.quality.min():.3f} to "
        f"{wet.quality.max():.3f}. The Samsung point at 65 °C is still short, held by the condensing temperature."
    ) in _flat("concepts/shared/discharge-limit.rst")
    (short,) = cooled[~cooled.usable].itertuples()
    assert (short.slug, short.t_sink_C) == (SAMSUNG, 65) and short.capacity_binding == "condensing_temperature"


@pytest.mark.filterwarnings("ignore::tmhp.OperatingLimitWarning")
def test_the_example_of_the_option() -> None:
    """The table of the 15 kW R32 boiler against a 55 °C tank, by default and with ``x_suction_min=0.9``."""
    from tmhp import AirSourceHeatPumpBoiler

    source = (ROOT / "docs" / "source" / "concepts" / "shared" / "discharge-limit.rst").read_text(encoding="utf-8")
    table = source.split(":name: suction-cooling-example", 1)[1].split("The two COPs", 1)[0]
    cells = [re.sub(r"\s+", " ", cell).strip() for cell in re.split(r"\n   (?:\* - |  - )", table)][1:]
    header, *rows = [cells[i : i + 3] for i in range(0, len(cells), 3)]
    assert header == ["Outdoor", "Default (dry suction)", "``x_suction_min=0.9``"] and len(rows) == 4
    default, cooled = (
        AirSourceHeatPumpBoiler(ref="R32", hp_capacity=15000.0, **settings) for settings in ({}, {"x_suction_min": 0.9})
    )
    for outdoor, dry_cell, cooled_cell in rows:
        T0 = float(outdoor.removesuffix(" °C").replace("−", "-"))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            dry, wet = (m.analyze_steady(T_tank_w=55.0, T0=T0, Q_ref_tank=15000.0) for m in (default, cooled))
        if dry["Q_ref_tank [W]"] > 0.0:
            assert dry_cell == (
                f"{dry['Q_ref_tank [W]'] / 1000.0:.1f} kW, COP {dry['cop_sys [-]']:.2f}, "
                f"superheat {dry['dT_ref_superheat [K]']:.1f} K"
            )
        else:
            assert dry_cell == f'off, ``"{dry["failure_reason"]}"``'
        assert wet["discharge_control"] is True and wet["dT_ref_superheat [K]"] == 0.0
        assert cooled_cell == (
            f"{wet['Q_ref_tank [W]'] / 1000.0:.1f} kW, COP {wet['cop_sys [-]']:.2f}, "
            f"quality {wet['quality_ref_cmp_in [-]']:.3f}"
        )
    assert T0 == -20.0 and wet["capacity_binding"] == "pressure_ratio"
