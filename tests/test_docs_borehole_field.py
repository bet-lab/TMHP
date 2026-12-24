"""The borehole-field How-to runs as written, and every number it prints or states is the model's.

``docs/source/tutorials/borehole-field.rst`` reads the default field, describes one, catches a field that is
too small and compares three fields over four weeks. A ``print(...)`` line that ends in a comment states what
it prints (a trailing ``[unit]`` is not part of it); the prose and the two tables quote the rest. Each figure is
compared here with what the code gives, so a change to the sizing rule, the field defaults, the warning or the
ground response turns this red.
"""

from __future__ import annotations

import inspect
import json
import math
import re
import sys
import warnings
from typing import Any

import pandas as pd
import pytest

from tmhp import GroundSourceHeatPump, GroundSourceHeatPumpBoiler
from tmhp._source_boiler import BOREHOLE_DEPTH_DEFAULT_M, BOREHOLE_LOAD_DESIGN_W_PER_M, BOREHOLE_LOAD_WARN_W_PER_M
from tmhp.ground_defaults import (
    BOREHOLE_DEFAULT_DEPTH,
    BOREHOLE_DESIGN_LINEAR_LOAD,
    BOREHOLE_MAX_LINEAR_LOAD,
    RATED_SOURCE_HEAT_FRACTION,
)

from ._docs_figures import NUMBER, quotes, sentence, states, table, value
from .test_docs_examples import REPO_ROOT, _find_block, _rst_python_blocks

PAGE = REPO_ROOT / "docs/source/tutorials/borehole-field.rst"
TEXT = PAGE.read_text(encoding="utf-8")
DRAWINGS = [REPO_ROOT / f"docs/source/_drawings/borehole-field{form}.svg" for form in ("", "-narrow")]
BLOCKS = _rst_python_blocks(PAGE)
MODELS = (GroundSourceHeatPumpBoiler, GroundSourceHeatPump)
#: The message of the 80 W/m check of a boiler field.
OVERLOADED = r"the rated source-side heat \(.*\) is .* W per metre of the .* m field, above .* W/m"


def _drawn(svg: str) -> dict[str, float]:
    """The lengths [m] a drawing of the field writes beside their arguments."""
    found = re.findall(r'<tspan class="dw-code dw-strong">(\w+)</tspan><tspan[^>]*>([\d.]+) (mm|m)</tspan>', svg)
    lengths = {name: float(number) * (0.001 if unit == "mm" else 1.0) for name, number, unit in found}
    assert {name: float(n) * (0.001 if u == "mm" else 1.0) for name, n, u in reversed(found)} == lengths
    return lengths


def _rated_load(model: Any) -> float:
    """Rated source-side heat per metre of borehole [W/m]."""
    return RATED_SOURCE_HEAT_FRACTION * model.hp_capacity / model.total_borehole_length


def _quiet(cls: type, **kwargs: Any) -> Any:
    """A model built without showing its sizing warnings (a test that is about one asserts it)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return cls(**kwargs)


def _same_output(expected: str, printed: str, what: str) -> None:
    """``printed`` is ``expected`` word for word; a figure is a rounding of the printed number."""
    words, got = expected.split(), printed.split()
    assert len(words) == len(got), f"{what}: the page says {expected!r}, the code prints {printed!r}"
    for word, out in zip(words, got, strict=True):
        if re.fullmatch(NUMBER, word):
            quotes(word, value(out), what)
        else:
            assert word == out, f"{what}: the page says {expected!r}, the code prints {printed!r}"


def _run(marker: str) -> dict[str, Any]:
    """Run the block containing ``marker``; each commented ``print`` line must print what its comment says."""
    code = _find_block(BLOCKS, marker)
    printed: list[tuple[int, str]] = []

    def record(*args: object, sep: str = " ", **_: object) -> None:
        printed.append((sys._getframe(1).f_lineno, sep.join(str(arg) for arg in args)))

    namespace: dict[str, Any] = {"print": record}
    exec(compile(code, str(PAGE), "exec"), namespace)
    stated = {
        number: re.sub(r"\s*\[[^\]]*\]$", "", line.split("#", 1)[1].strip())
        for number, line in enumerate(code.splitlines(), start=1)
        if line.lstrip().startswith("print(") and "#" in line
    }
    commented = [(number, out) for number, out in printed if number in stated]
    assert sorted(number for number, _ in commented) == sorted(stated), (marker, stated, printed)
    for number, out in commented:
        _same_output(stated[number], out, f"{marker!r}, line {number}")
    return namespace


def test_ground_source_space_conditioning_takes_the_same_field_arguments() -> None:
    """Intro: the same names and the same 80 W/m check; 100 m boreholes against the boiler's 200 m."""
    check, gshp_depth, gshpb_depth = sentence(
        TEXT,
        "takes the same field arguments with the same names and units, and makes the same {} W/m check; its "
        "default boreholes are {} m deep instead of {} m.",
    )
    states(check, BOREHOLE_MAX_LINEAR_LOAD, "the GSHP check")
    states(check, BOREHOLE_LOAD_WARN_W_PER_M, "the GSHPB check")
    states(gshp_depth, GroundSourceHeatPump().H_b, "GSHP default depth")
    states(gshp_depth, BOREHOLE_DEFAULT_DEPTH, "GSHP default depth")
    states(gshpb_depth, GroundSourceHeatPumpBoiler().H_b, "GSHPB default depth")
    # The check itself: a 4 kW GSHP (3000 W from the ground) on 37.5 m carries 80 W/m and passes; on 37 m it warns.
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        at_limit = GroundSourceHeatPump(N_1=1, N_2=1, H_b=37.5)
    assert at_limit.q_bhe_rated == pytest.approx(value(check))
    with pytest.warns(UserWarning, match="borefield is small for the capacity"):
        GroundSourceHeatPump(N_1=1, N_2=1, H_b=37.0)


def test_the_default_field_and_its_sizing_rule() -> None:
    namespace = _run("model = GroundSourceHeatPumpBoiler()")
    model = namespace["model"]
    assert (model.hp_capacity, model.ref) == (8000.0, "R290")  # "8 kW, R290"
    assert "# 8 kW, R290, no field arguments" in _find_block(BLOCKS, "model = GroundSourceHeatPumpBoiler()")

    depth, design = sentence(
        TEXT,
        "The count of boreholes is the smallest number of {} m boreholes that keeps that heat at or below {} W per "
        "metre of borehole.",
    )
    states(depth, BOREHOLE_DEPTH_DEFAULT_M, "default depth")
    states(design, BOREHOLE_DESIGN_LINEAR_LOAD, "design load")
    states(design, BOREHOLE_LOAD_DESIGN_W_PER_M, "design load")
    fraction, cop = sentence(
        TEXT, "The rated source-side heat is ``{} × hp_capacity``, the heat a machine with a COP of {} takes"
    )
    states(fraction, RATED_SOURCE_HEAT_FRACTION, "source-side share")
    states(fraction, 1.0 - 1.0 / value(cop), "source-side share at that COP")

    capacity, heat, length, load = sentence(TEXT, "The {} kW default takes {} W from one {} m borehole, {} W/m.")
    states(capacity, model.hp_capacity / 1000.0, "default capacity")
    states(heat, RATED_SOURCE_HEAT_FRACTION * model.hp_capacity, "rated source-side heat")
    assert model.n_boreholes == 1
    states(length, model.H_b, "default depth")
    states(load, _rated_load(model), "rated load")

    # "One borehole serves up to 13.3 kW. At 14 kW the model needs 2 boreholes and builds a 2 × 1 field, at 30 kW it
    # needs 3 and builds 2 × 2, and at 100 kW it needs 8 and builds 3 × 3: the field is a full grid, so it can have
    # more boreholes than the count."
    (one,) = sentence(TEXT, "One borehole serves up to {} kW.")
    largest = BOREHOLE_DESIGN_LINEAR_LOAD * BOREHOLE_DEPTH_DEFAULT_M / RATED_SOURCE_HEAT_FRACTION
    states(one, largest / 1000.0, "largest capacity on one borehole")
    assert GroundSourceHeatPumpBoiler(hp_capacity=math.floor(largest)).n_boreholes == 1
    assert GroundSourceHeatPumpBoiler(hp_capacity=math.ceil(largest)).n_boreholes == 2
    figures = sentence(
        TEXT,
        "At {} kW the model needs {} boreholes and builds a {} × {} field, at {} kW it needs {} and builds {} × {}, "
        "and at {} kW it needs {} and builds {} × {}: the field is a full grid, so it can have more boreholes than "
        "the count.",
    )
    spare = False
    for kw, needed, n_1, n_2 in (figures[0:4], figures[4:8], figures[8:12]):
        sized = GroundSourceHeatPumpBoiler(hp_capacity=value(kw) * 1000.0)
        assert (sized.N_1, sized.N_2, sized.H_b) == (value(n_1), value(n_2), BOREHOLE_DEPTH_DEFAULT_M), kw
        assert _rated_load(sized) <= BOREHOLE_DESIGN_LINEAR_LOAD
        count = math.ceil(RATED_SOURCE_HEAT_FRACTION * value(kw) * 1000.0 / BOREHOLE_DESIGN_LINEAR_LOAD / 200.0)
        states(needed, count, f"boreholes {kw} kW needs")
        assert value(n_1) == math.ceil(math.sqrt(count))  # N_1: the square root of the count rounded up
        assert value(n_2) == math.ceil(count / value(n_1))  # N_2: the fewest rows that hold the count
        assert sized.n_boreholes == value(n_1) * value(n_2) >= count  # a full grid
        spare = spare or sized.n_boreholes > count
    assert spare  # "it can have more boreholes than the count"


def test_a_described_field_and_the_argument_table() -> None:
    namespace = _run("hp_capacity=12_000")
    model = namespace["model"]
    assert (model.N_1, model.N_2) == (3, 1)  # "three boreholes in a row"

    fold = TEXT[TEXT.index("The thermal arguments and their defaults") : TEXT.index("Once you give any of")]
    rows = table(re.sub(r"^   ", "", fold, flags=re.MULTILINE), "Thermal arguments of the field")
    assert rows.pop("Argument") == ["Default", "Meaning"]
    signatures = {cls: inspect.signature(cls).parameters for cls in MODELS}
    defaults = {label.strip("`"): default.split()[0] for label, (default, _meaning) in rows.items()}
    # The lengths stand in the drawing, in m or mm.
    for path in DRAWINGS:
        lengths = _drawn(path.read_text(encoding="utf-8"))
        assert set(lengths) == {"B", "D_b", "H_b", "r_b", "D_s", "r_out", "r_in"}, path.name
        assert lengths.pop("H_b") == GroundSourceHeatPumpBoiler().H_b
        assert f"GSHP: {GroundSourceHeatPump().H_b:g} m" in path.read_text(encoding="utf-8")
        for cls in MODELS:
            assert signatures[cls]["H_b"].default is None, cls.__name__
            for name, length in lengths.items():
                assert signatures[cls][name].default == pytest.approx(length), (path.name, cls.__name__, name)
    for name, default in defaults.items():
        for cls in MODELS:
            if default == "computed":
                assert signatures[cls][name].default is None, (cls.__name__, name)
            else:
                states(default, signatures[cls][name].default, f"{cls.__name__}.{name}")
    # Every field argument of the example is in the table or in the drawing.
    block = _find_block(BLOCKS, "hp_capacity=12_000")
    given = set(re.findall(r"^\s+(\w+)=", block, flags=re.MULTILINE)) - {"hp_capacity"}
    listed = {*defaults, "N_1", "N_2", *_drawn(DRAWINGS[0].read_text(encoding="utf-8"))}
    assert given <= listed, given - listed

    # "a side you leave out has 1 borehole, and a depth you leave out is 200 m."
    side, depth = sentence(TEXT, "a side you leave out has {} borehole, and a depth you leave out is {} m.")
    one_side = GroundSourceHeatPumpBoiler(N_1=2)
    assert value(side) == one_side.N_2
    states(depth, one_side.H_b, "depth left out")
    given_depth, length = sentence(TEXT, "``GroundSourceHeatPumpBoiler(H_b={})`` is one {} m borehole at any capacity.")
    for capacity in (4_000.0, 8_000.0, 30_000.0):
        sized = _quiet(GroundSourceHeatPumpBoiler, H_b=value(given_depth), hp_capacity=capacity)
        assert (sized.n_boreholes, sized.H_b) == (1, value(length)), capacity


def test_a_field_too_small_for_the_machine_warns() -> None:
    limit, design = sentence(
        TEXT,
        "When the rated source-side heat is more than {} W per metre of borehole, it issues a ``UserWarning``. The "
        "default field never does, because it is sized for {} W/m.",
    )
    states(limit, BOREHOLE_LOAD_WARN_W_PER_M, "warning limit")
    states(design, BOREHOLE_LOAD_DESIGN_W_PER_M, "design load")
    # The limit is a "more than": 6000 W on 75 m is 80 W/m and passes, on 74.9 m it warns.
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        GroundSourceHeatPumpBoiler(N_1=1, N_2=1, H_b=75.0)
        for capacity in (3_000.0, 8_000.0, 14_000.0, 30_000.0, 100_000.0):
            GroundSourceHeatPumpBoiler(hp_capacity=capacity)  # the default field never warns
    with pytest.warns(UserWarning, match=OVERLOADED):
        GroundSourceHeatPumpBoiler(N_1=1, N_2=1, H_b=74.9)

    namespace = _run("small = GroundSourceHeatPumpBoiler(")
    small, caught = namespace["small"], namespace["caught"]
    assert (small.hp_capacity, small.n_boreholes, small.H_b) == (8000.0, 1, 60.0)  # "8 kW on one 60 m borehole"
    assert len(caught) == 1 and re.search(OVERLOADED, str(caught[0].message))
    found = re.search(
        r"is (\S+) W per metre of the (\S+) x (\S+) m field, above (\S+) W/m;.*sized for (\S+) W/m",
        str(caught[0].message),
    )
    assert found, caught[0].message
    quoted = sentence(
        TEXT,
        "The message gives the load, {} W per metre of the {} × {} m field, and two references: the warning limit of "
        "{} W/m and the {} W/m the default field is sized for.",
    )
    assert quoted == list(found.groups())


def test_three_fields_over_four_weeks() -> None:
    """The comparison table, the sentences that read it, and what the runs must show for those sentences."""
    with pytest.warns(UserWarning, match=OVERLOADED):  # "one of 60 m, which is short enough to warn"
        namespace = _run("summary = {}")
    summary, dt_s, draw, in_use = (namespace[name] for name in ("summary", "dt_s", "draw", "in_use"))
    runs: dict[float, pd.DataFrame] = namespace["runs"]

    default, middle, small = sentence(
        TEXT,
        "for four weeks: the default {} m borehole, one of {} m and one of {} m, which is short enough to warn.",
    )
    states(default, GroundSourceHeatPumpBoiler().H_b, "default depth")
    assert GroundSourceHeatPumpBoiler().n_boreholes == 1
    assert sorted(runs) == sorted(value(depth) for depth in (default, middle, small))

    capacity, flow, hours = sentence(
        TEXT, "{} kW GSHPB, {} L/min of hot water for {} hours a day, four weeks in hourly"
    )
    states(capacity, GroundSourceHeatPumpBoiler().hp_capacity / 1000.0, "capacity")
    states(flow, draw.max() * 60000.0, "draw")
    assert dt_s == 3600 and len(draw) == 4 * 7 * 24  # four weeks in hourly steps
    daily = in_use.reshape(-1, 24).sum(axis=1)
    assert (daily == value(hours)).all()

    rows = table(TEXT, "8 kW GSHPB, 4 L/min of hot water")
    fields = rows.pop("Result")
    assert fields == list(summary), fields
    for result, cells in rows.items():
        for field, cell in zip(fields, cells, strict=True):
            quotes(cell, summary[field][result], f"{field}: {result}")

    by_depth = {float(re.search(r"(\d+) m$", field).group(1)): summary[field] for field in fields}
    for depth, run in runs.items():
        by_depth[depth] |= {
            "Wall after 1 week [°C]": run["T_bhe [°C]"].iloc[7 * 24 - 1],
            "Wall after 4 weeks [°C]": run["T_bhe [°C]"].iloc[-1],
            "Coldest loop fluid [°C]": run["T_bhe_f_in_running [°C]"].min(),
        }
    longest, half, shortest = (by_depth[d] for d in (200.0, 100.0, 60.0))
    # "The tank gets the same heat from every field", and nothing was cut short.
    for depth, run in runs.items():
        assert run["Q_dhw_unmet [W]"].sum() == pytest.approx(0.0, abs=1e-9), depth
        assert not (run["capacity_binding"] == "source_fluid_freezing").any(), depth
        assert by_depth[depth]["Heat to the tank [kWh]"] == pytest.approx(longest["Heat to the tank [kWh]"], rel=1e-9)
    more_half, more_short = sentence(
        TEXT, "The field changes the electricity: {} % more on 100 m and {} % more on 60 m than on 200 m."
    )
    quotes(more_half, (half["Electricity [kWh]"] / longest["Electricity [kWh]"] - 1.0) * 100.0, "100 m electricity")
    quotes(more_short, (shortest["Electricity [kWh]"] / longest["Electricity [kWh]"] - 1.0) * 100.0, "60 m electricity")

    (ground,) = sentence(TEXT, "starts at ``Ts`` ({} °C) and falls")
    Ts = GroundSourceHeatPumpBoiler().Ts
    states(ground, Ts, "undisturbed ground")
    for depth, values in by_depth.items():
        week_1 = Ts - values["Wall after 1 week [°C]"]
        weeks_2_to_4 = values["Wall after 1 week [°C]"] - values["Wall after 4 weeks [°C]"]
        assert week_1 > weeks_2_to_4 > 0, depth  # "fast at first and then more slowly"
    # "On a field half as long, each metre carries nearly twice the heat and the wall falls nearly twice as far
    # below Ts." The heat is the ground's over the four weeks; the electricity differs, so it is not exactly twice.
    per_metre = (runs[100.0]["Q_bhe [W]"].sum() / 100.0) / (runs[200.0]["Q_bhe [W]"].sum() / 200.0)
    assert 1.75 <= per_metre < 2.0, per_metre
    assert "each metre carries nearly twice the heat" in re.sub(r"\s+", " ", TEXT)
    ratio = (Ts - half["Wall after 4 weeks [°C]"]) / (Ts - longest["Wall after 4 weeks [°C]"])
    assert 1.75 <= ratio < 2.0, ratio
    # "The liquid loses twice on a short field: the wall is colder, and the drop from the wall to the liquid grows",
    # "so the COP falls".
    drops = []
    for depth in (200.0, 100.0, 60.0):
        run = runs[depth]
        on = run["runtime_fraction [-]"]
        drops.append(((run["T_bhe [°C]"] - run["T_bhe_f_out_running [°C]"]) * on).sum() / on.sum())
    assert drops[0] < drops[1] < drops[2], drops
    for result in ("Wall after 4 weeks [°C]", "Into the heat pump, running [°C]", "Coldest loop fluid [°C]", "COP [-]"):
        assert longest[result] > half[result] > shortest[result], result

    limit, glycol = sentence(TEXT, "``model.source_fluid.limit_C`` ({} °C for the default {} % ethylene glycol;")
    fluid = GroundSourceHeatPumpBoiler().source_fluid
    quotes(limit, fluid.limit_C, "operating limit of the default loop liquid")
    assert fluid.name == f"MEG-{glycol}%"
    assert shortest["Coldest loop fluid [°C]"] > fluid.limit_C

    # The chart shows the same three runs day by day.
    drawn = json.loads((REPO_ROOT / "docs/source/_static/data/figures/borehole-fields.json").read_text("utf-8"))
    wall, liquid = (panel["series"] for panel in drawn["panels"])
    for depth, on_wall, in_loop in zip(sorted(runs), wall, liquid, strict=True):
        assert on_wall["name"] == in_loop["name"] == f"{depth:.0f} m"
        assert on_wall["values"] == pytest.approx([Ts, *runs[depth]["T_bhe [°C]"].iloc[23::24]], abs=0.006)
        assert min(in_loop["values"]) == pytest.approx(by_depth[depth]["Coldest loop fluid [°C]"], abs=0.006)
    quoted = sentence(
        TEXT,
        "The wall falls from {} °C to {}, {} and {} °C, most of it in the first days. The coldest loop liquid reaches "
        "{}, {} and {} °C, above its limit of {} °C.",
    )
    ends = [by_depth[d]["Wall after 4 weeks [°C]"] for d in (200.0, 100.0, 60.0)]
    lows = [by_depth[d]["Coldest loop fluid [°C]"] for d in (200.0, 100.0, 60.0)]
    for figure, number in zip(quoted, [Ts, *ends, *lows, fluid.limit_C], strict=True):
        quotes(figure, number, "description of the chart")
