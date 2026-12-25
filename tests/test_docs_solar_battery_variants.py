"""The solar and battery variants page: its table, its two examples and every number it states are the model's.

``docs/source/models/solar-and-battery.rst`` lists the variant classes, their inputs and the result keys they
add, and runs one clear day through an ``ASHPB_PV_ESS`` and a ``GSHPB_STC_routed``. The page's code blocks are
executed as a reader would run them, and each figure in its sentences is compared with the run.
"""

from __future__ import annotations

import contextlib
import inspect
import io
import re
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import tmhp
from tmhp import AirSourceHeatPumpBoiler, GroundSourceHeatPumpBoiler, default_solar_router
from tmhp.gshpb_stc_routed import _ROUTES
from tmhp.subsystems import EnergyStorageSystem, PhotovoltaicSystem, SolarThermalCollector, UVLamp

from ._docs_figures import flat, quotes, sentence, states
from ._expected_warnings import ENVELOPE_BELOW_SET_POINT
from .test_docs_examples import _find_block, _rst_python_blocks

pytestmark = pytest.mark.filterwarnings(ENVELOPE_BELOW_SET_POINT)

DOCS = Path(__file__).resolve().parents[1] / "docs" / "source"
PAGE = DOCS / "models" / "solar-and-battery.rst"
BASES = {"ASHPB": AirSourceHeatPumpBoiler, "GSHPB": GroundSourceHeatPumpBoiler}
J_PER_KWH = 3.6e6


def _page() -> str:
    return PAGE.read_text(encoding="utf-8")


def _section(page: str, title: str) -> str:
    """The text under ``title`` up to the next heading of any level."""
    lines = page.splitlines()
    start = next(i for i, line in enumerate(lines) if line == title and set(lines[i + 1]) <= set("=-"))
    end = next(
        (i for i in range(start + 2, len(lines) - 1) if lines[i + 1] and set(lines[i + 1]) <= set("=-") and lines[i]),
        len(lines),
    )
    return "\n".join(lines[start + 2 : end])


def _rows(text: str) -> list[list[str]]:
    """Cells of the first ``list-table`` in ``text`` (header row included), continuation lines joined."""
    body = text[text.index(".. list-table::") :].splitlines()[1:]
    rows: list[list[str]] = []
    for line in body:
        stripped = line.strip()
        if not stripped:
            continue
        if not line.startswith(" "):
            break
        if stripped.startswith("* - "):
            rows.append([stripped[4:]])
        elif stripped.startswith("- ") and rows:
            rows[-1].append(stripped[2:])
        elif rows:
            rows[-1][-1] += " " + stripped
    assert rows and len({len(row) for row in rows}) == 1, rows
    return rows


def _keys(cell: str) -> list[str]:
    """Result keys (``name [unit]``) quoted in a cell."""
    return re.findall(r"``([^`]+ \[[^\]]*\])``", cell)


def _run(model, day: dict, **overrides) -> pd.DataFrame:
    return model.analyze_dynamic(**{**day, **overrides})


def _kwh(df: pd.DataFrame, key: str, dt_s: float) -> float:
    return float(df[key].sum()) * dt_s / J_PER_KWH


@pytest.fixture(scope="module")
def examples() -> dict:
    """The page's three code blocks run in one namespace, as a reader runs them; each example's frame and output."""
    blocks = _rst_python_blocks(PAGE)
    assert len(blocks) == 3
    scope: dict = {}
    exec(_find_block(blocks, "day = dict("), scope)
    shared = dict(scope)
    out = {}
    for name, marker in (("pv", "ASHPB_PV_ESS(pv=pv"), ("routed", "GSHPB_STC_routed(stc=stc")):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            exec(_find_block(blocks, marker), scope)
        out[name] = (scope["df"], printed.getvalue().splitlines())
    return {"shared": shared, **out}


@pytest.fixture(scope="module")
def variant_runs(examples) -> dict:
    """Every variant with its default components on the page's day, and the two base boilers."""
    shared = examples["shared"]
    day, start = shared["day"], "2026-03-20"
    runs = {
        name: _run(cls(), day)
        for name, cls in (("ASHPB", AirSourceHeatPumpBoiler), ("GSHPB", GroundSourceHeatPumpBoiler))
    }
    for name in _variant_names():
        cls = getattr(tmhp, name)
        component = (
            {"pv": PhotovoltaicSystem(start_time=start)}
            if name.endswith("_PV_ESS")
            else {"stc": SolarThermalCollector(start_time=start)}
        )
        runs[name] = _run(cls(**component), day)
    return runs


def _variant_names() -> list[str]:
    return [name for name in tmhp.__all__ if re.fullmatch(r"(ASHPB|GSHPB)_(STC_\w+|PV_ESS)", name)]


# ---------------------------------------------------------------------------
# Where the page sits
# ---------------------------------------------------------------------------


def test_the_models_index_lists_and_links_the_page():
    index = (DOCS / "models" / "index.rst").read_text(encoding="utf-8")
    toctree = index.split(".. toctree::")[1].split()
    assert toctree[-1] == "solar-and-battery" and toctree[-2] == "gshp"
    families = index.split("Model families\n==============")[1]
    assert ":doc:`solar and battery variants <solar-and-battery>`" in families.split(".. figure::")[0]


def test_the_theory_pages_send_their_variant_sections_here():
    """The Composed variants section of each boiler theory page links this page for a worked day and the keys."""
    for name in ("ashpb", "gshpb"):
        theory = (DOCS / "concepts" / "models" / f"{name}.rst").read_text(encoding="utf-8")
        section = theory.split("\nComposed variants\n=================\n", 1)[1].split(".. tab-set::", 1)[0]
        assert ":doc:`/models/solar-and-battery`" in section, name
    ashpb = (DOCS / "concepts" / "models" / "ashpb.rst").read_text(encoding="utf-8")
    assert ":doc:`/tutorials/solar-preheat`" in ashpb.split("\nComposed variants\n", 1)[1].split(".. tab-set::", 1)[0]


def test_the_page_links_the_theory_the_how_to_and_the_api():
    page = _page()
    for link in (
        ":doc:`ASHPB theory </concepts/models/ashpb>`",
        ":doc:`GSHPB theory </concepts/models/gshpb>`",
        ":ref:`Preheat mains water with a solar collector <solar-preheat-example>`",
        ":doc:`/api/models/ashpb`",
        ":doc:`/api/models/gshpb`",
        ":doc:`/api/support/subsystems`",
        ":doc:`/results/result-keys`",
    ):
        assert link in flat(page), link
    for family in ("ashpb", "gshpb"):
        theory = (DOCS / "concepts" / "models" / f"{family}.rst").read_text(encoding="utf-8")
        assert "\nComposed variants\n=================\n" in theory
    subsystems = (DOCS / "concepts" / "shared" / "subsystems.rst").read_text(encoding="utf-8")
    assert "\nUV lamp\n-------\n" in subsystems
    assert "the UV lamp section of :doc:`/concepts/shared/subsystems`" in flat(page)


# ---------------------------------------------------------------------------
# The table of variants
# ---------------------------------------------------------------------------


def _variant_table() -> dict[str, list[str]]:
    header, *rows = _rows(_section(_page(), "Variants"))
    assert header == ["Variant", "Base", "What it adds", "Extra inputs", "Result keys it adds"]
    table = {}
    for cells in rows:
        (name,) = re.fullmatch(r":class:`~tmhp\.(\w+)`", cells[0]).groups()
        table[name] = cells[1:]
    return table


def test_the_table_lists_every_variant_with_its_base():
    table = _variant_table()
    assert sorted(table) == sorted(_variant_names())
    for name, (base, *_rest) in table.items():
        cls = getattr(tmhp, name)
        assert issubclass(cls, BASES[base]) and name.startswith(base + "_"), name


def test_the_extra_inputs_are_the_constructor_arguments_and_the_irradiance():
    for name, (_base, _adds, inputs, _keys_cell) in _variant_table().items():
        parameters = inspect.signature(getattr(tmhp, name).__init__).parameters
        named = re.findall(r"``(\w+)=``( \(optional\))?", inputs)
        assert named, name
        for argument, optional in named:
            default = parameters[argument].default
            assert (default is not inspect.Parameter.empty) == bool(optional), (name, argument)
        assert inputs.endswith("; irradiance"), name
    # "irradiance" is the two schedules: a variant built without them sees none.
    page = flat(_page())
    assert "the irradiance schedules ``I_DN_schedule`` and ``I_dH_schedule``" in page


def test_the_keys_each_variant_adds_are_its_own(variant_runs):
    """A key a row names is in that variant's rows and in no base boiler's; a collector key no row names is in
    every collector variant's rows; every PV and battery key is in both PV variants' rows."""
    page = _page()
    table = _variant_table()
    collector = [key for cells in _rows(_section(page, "Collector keys"))[1:] for key in _keys(cells[0])]
    pv_keys = [key for cells in _rows(_section(page, "PV and battery keys"))[1:] for key in _keys(cells[0])]
    named = {name: set(_keys(cells[3])) for name, cells in table.items()}
    specific = set().union(*named.values())
    assert specific <= set(collector)
    for name, (base, _adds, _inputs, keys_cell) in table.items():
        columns = set(variant_runs[name].columns)
        base_columns = set(variant_runs[base].columns)
        if name.endswith("_PV_ESS"):
            assert keys_cell == "`PV and battery keys`_" and not named[name]
            group = pv_keys
        else:
            assert keys_cell.endswith("`collector keys`_")
            group = collector
            for key in collector:
                assert (key in columns) == (key in named[name] or key not in specific), (name, key)
        for key in group:
            assert key not in base_columns, (name, key)
            if name.endswith("_PV_ESS"):
                assert key in columns, (name, key)


def test_the_preheat_variants_have_no_pump_and_the_pumps_count_in_e_tot(variant_runs):
    for name, df in variant_runs.items():
        if "_STC_" not in name:
            continue
        assert df["stc_active [-]"].astype(bool).any(), name
        pump = df["E_stc_pump [W]"]
        if name.endswith("_preheat"):
            assert (pump == 0).all(), name
        else:
            assert pump.max() > 0, name
        drive = "E_ou_fan [W]" if name.startswith("ASHPB") else "E_pmp [W]"
        assert df["E_tot [W]"].to_numpy() == pytest.approx((df["E_cmp [W]"] + df[drive] + pump).to_numpy()), name


def test_the_ground_variant_leaves_the_tank_and_the_router_never_feeds_both(variant_runs):
    assert "Q_solar_tank [W]" not in variant_runs["GSHPB_STC_ground"]
    assert variant_runs["GSHPB_STC_ground"]["Q_solar_ground [W]"].max() > 0
    routed = variant_runs["GSHPB_STC_routed"]
    assert ((routed["Q_solar_tank [W]"] == 0) | (routed["Q_solar_ground [W]"] == 0)).all()
    assert set(routed["solar_route [-]"]) <= set(_ROUTES)


def test_the_pv_variants_balance_the_load_and_discard_the_surplus(variant_runs):
    for name in ("ASHPB_PV_ESS", "GSHPB_PV_ESS"):
        df = variant_runs[name]
        assert df["E_tot [W]"].to_numpy() == pytest.approx((df["E_inv_out [W]"] + df["E_grid_import [W]"]).to_numpy())
        assert df["E_dump [W]"].max() > 0 and (df["E_dump [W]"] >= 0).all()
        grid = df["E_grid_import [W]"]
        importing = grid > 1e-3
        assert df["cop_grid [-]"][~importing].isna().all()
        expected = (df["Q_tank_w_out [W]"] / grid)[importing]
        assert df["cop_grid [-]"][importing].to_numpy() == pytest.approx(expected.to_numpy())


# ---------------------------------------------------------------------------
# Build a variant
# ---------------------------------------------------------------------------


def test_the_component_defaults_match_the_page():
    page = _page()
    stc, pv, ess = SolarThermalCollector(), PhotovoltaicSystem(), EnergyStorageSystem()
    (area,) = sentence(page, "is a {} m² flat-plate collector")
    states(area, stc.A_stc, "collector area")
    (area,) = sentence(page, "a {} m² array, both tilted")
    states(area, pv.A_pv, "array area")
    (tilt,) = sentence(page, "both tilted {}° and facing south")
    states(tilt, stc.stc_tilt, "collector tilt")
    states(tilt, pv.pv_tilt, "array tilt")
    assert stc.stc_azimuth == pv.pv_azimuth == 180.0  # south
    (capacity,) = sentence(page, "is a {} kWh battery that starts empty")
    states(capacity, ess.C_ess_max / J_PER_KWH, "battery capacity")
    assert ess.SOC_init == 0.0


def test_the_example_site_is_the_components_default_site(examples):
    site = examples["shared"]["site"]
    for component in (SolarThermalCollector(), PhotovoltaicSystem()):
        assert (site.latitude, site.longitude) == (component.latitude, component.longitude)
        assert component.utc_offset_h == 9.0  # Seoul's standard time
    assert str(site.tz) == "Asia/Seoul"


#: The collector variants whose clock window step 2 names, by the last part of the class name.
WINDOWED = ("preheat", "ground", "routed")
#: Step 2, whole: the site, ``start_time`` at second 0 and local midnight, and the clock of the window.
CLOCK_STEP = (
    "2. Set the site and the clock on the collector or the array. Without ``latitude``, ``longitude`` and "
    "``utc_offset_h`` the sun is placed for Seoul. ``start_time`` is the local time of simulation second 0: set it "
    "to the beginning of the first interval of your weather data, at local midnight. The clock window of the {}, "
    "{} and {} collectors (``preheat_start_hour`` to ``preheat_end_hour``) counts hours from second 0, not from "
    "``start_time``. 3. Pass the component"
)


def test_the_clock_window_counts_hours_from_second_zero_not_from_start_time():
    """Step 2: ``start_time`` places the sun at second 0, and the window of the named collectors counts hours from
    second 0, so a run must start at local midnight for the window's hours to be local hours.

    One step at second 0 of a run whose ``start_time`` is the middle of the default window (read from the code), in
    full sun: the default window, which holds that local hour but not hour 0 of the clock, bypasses the collector;
    a window over hour 0 that excludes the local hour runs it. Counting from ``start_time`` would give the reverse.
    The tank loops have no window and run in both.
    """
    stated = flat(CLOCK_STEP.format(*WINDOWED)) in flat(_page())
    assert stated, f"step 2 of 'Build a variant' is not, word for word: {flat(CLOCK_STEP.format(*WINDOWED))!r}"
    defaults = SolarThermalCollector()
    first, last = defaults.preheat_start_hour, defaults.preheat_end_hour
    local = (first + last) / 2.0  # the local hour of second 0: inside the default window
    assert 0.0 < first <= local < last and local == int(local)
    start_time = f"2026-03-20 {int(local):02d}:00"
    windows = {"default": {}, "over hour 0": {"preheat_start_hour": 0.0, "preheat_end_hour": first}}
    assert not SolarThermalCollector(**windows["over hour 0"]).is_preheat_on(local)

    def second_zero(name: str, start: str, **window) -> pd.Series:
        stc = SolarThermalCollector(start_time=start, **window)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            df = getattr(tmhp, name)(stc=stc).analyze_dynamic(
                simulation_period_sec=1200,
                dt_s=1200,
                T_tank_w_init_C=50.0,
                dhw_usage_schedule=np.array([1e-4]),  # a draw through the preheat collectors
                T0_schedule=np.array([5.0]),
                I_DN_schedule=np.array([800.0]),
                I_dH_schedule=np.array([100.0]),
            )
        assert len(df) == 1
        return df.iloc[0]

    collectors = [name for name in _variant_names() if "_STC_" in name]
    kinds = {name.rsplit("_", 1)[1] for name in collectors}
    assert set(WINDOWED) < kinds  # every named kind is a variant; the rest have no window
    noon_stagnation = []
    for name in collectors:
        rows = {label: second_zero(name, start_time, **window) for label, window in windows.items()}
        for row in rows.values():
            assert row["T_stc_stag [°C]"] > 100.0, name  # start_time puts the local hour's sun at second 0
            noon_stagnation.append(row["T_stc_stag [°C]"])
        active = {label: bool(row["stc_active [-]"]) for label, row in rows.items()}
        if name.rsplit("_", 1)[1] in WINDOWED:
            assert active == {"default": False, "over hour 0": True}, name
        else:
            assert active == {"default": True, "over hour 0": True}, name
    # At local midnight second 0 has no sun on the collector: start_time, not the clock, places it.
    night = second_zero("ASHPB_STC_preheat", "2026-03-20 00:00")
    assert night["T_stc_stag [°C]"] < min(noon_stagnation) - 50.0 and not night["stc_active [-]"]


def test_a_variant_takes_the_base_boilers_arguments():
    model = tmhp.ASHPB_PV_ESS(pv=PhotovoltaicSystem(), hp_capacity=12_000)
    assert model.hp_capacity == 12_000
    assert "``ASHPB_PV_ESS(pv=pv, hp_capacity=12_000)``" in _page()
    # "The GSHPB variants keep the single mixed tank: they refuse tank_model="stratified" and the other multi-node
    # tanks (NotImplementedError). The ASHPB has only the mixed tank."
    assert 'they refuse\n   ``tank_model="stratified"``' in _page()
    assert "tank_model" not in inspect.signature(tmhp.AirSourceHeatPumpBoiler).parameters
    for name in ("GSHPB_STC_preheat", "GSHPB_STC_tank", "GSHPB_STC_ground", "GSHPB_STC_routed", "GSHPB_PV_ESS"):
        component = {"pv": PhotovoltaicSystem()} if name.endswith("PV_ESS") else {"stc": SolarThermalCollector()}
        getattr(tmhp, name)(**component, tank_model="lumped")
        for multi_node in ("stratified", "hybrid"):
            with pytest.raises(NotImplementedError):
                getattr(tmhp, name)(**component, tank_model=multi_node)


def test_without_the_schedules_the_irradiance_is_zero(examples):
    day = {k: v for k, v in examples["shared"]["day"].items() if not k.startswith("I_")}
    pv = _run(tmhp.ASHPB_PV_ESS(pv=PhotovoltaicSystem(start_time="2026-03-20")), day)
    assert (pv["E_pv_out [W]"] == 0).all()
    routed = _run(tmhp.GSHPB_STC_routed(stc=SolarThermalCollector(start_time="2026-03-20")), day)
    assert not routed["stc_active [-]"].astype(bool).any()
    assert (routed["solar_route [-]"] == "off").all()


def test_a_steady_point_is_the_base_boilers_point():
    points = {
        "ASHPB": dict(T_tank_w=50, T0=7, Q_ref_tank=6000),
        "GSHPB": dict(T_tank_w=50, T_source=10, Q_ref_tank=6000),
    }
    expected = {base: cls().analyze_steady(**points[base]) for base, cls in BASES.items()}
    for name, (base, *_rest) in _variant_table().items():
        cls = getattr(tmhp, name)
        component = {"pv": PhotovoltaicSystem()} if name.endswith("_PV_ESS") else {"stc": SolarThermalCollector()}
        result = cls(**component).analyze_steady(**points[base])
        assert result.keys() == expected[base].keys(), name
        for key, value in expected[base].items():
            if isinstance(value, float) and np.isnan(value):
                assert np.isnan(result[key]), (name, key)
            elif not isinstance(value, dict):
                assert result[key] == value, (name, key)


def test_a_uv_lamp_goes_on_the_base_boiler_or_a_pv_variant_not_a_collector_variant(examples):
    day = examples["shared"]["day"]
    hour = {**day, "simulation_period_sec": 3600}
    hour = {k: (v[:12] if isinstance(v, np.ndarray) else v) for k, v in hour.items()}
    lamp = dict(lamp_watts=40.0, exposure_sec=600.0, num_switching=1, period_sec=3600.0)
    for name in _variant_names():
        cls = getattr(tmhp, name)
        if name.endswith("_PV_ESS"):
            df = _run(cls(pv=PhotovoltaicSystem(start_time="2026-03-20"), uv=UVLamp(**lamp)), hour)
            assert df["E_uv [W]"].sum() > 0, name
        else:
            with pytest.raises(TypeError, match="does not simulate a UV lamp"):
                cls(stc=SolarThermalCollector(), uv=UVLamp(**lamp))
    for cls in BASES.values():
        assert _run(cls(uv=UVLamp(**lamp)), hour)["E_uv [W]"].sum() > 0


# ---------------------------------------------------------------------------
# The shared day
# ---------------------------------------------------------------------------


def test_the_shared_day_is_the_one_the_page_describes(examples):
    page = _page()
    shared = examples["shared"]
    day, times, dt_s = shared["day"], shared["times"], shared["dt_s"]
    assert len(times) * dt_s == 86400 and (times.month == 3).all()
    (minutes,) = sentence(page, "in Seoul in {}-minute steps")
    states(minutes, dt_s / 60, "step")
    (outdoor,) = sentence(page, "with outdoor air at {} °C")
    assert set(day["T0_schedule"]) == {float(outdoor)}
    (start,) = sentence(page, "a tank that starts at {} °C")
    states(start, day["T_tank_w_init_C"], "initial tank temperature")
    evening, litres, mixed = sentence(page, "At noon and at {}:00 the tank supplies {} L of mixed water at {} °C")
    dhw = day["dhw_usage_schedule"]
    assert sorted(set(times.hour[dhw > 0])) == [12, int(evening)]
    for hour in (12, int(evening)):
        states(litres, dhw[times.hour == hour].sum() * dt_s * 1000, f"draw at {hour}:00")
    for cls in BASES.values():
        states(mixed, cls().T_mix_w_out_K - 273.15, "mixed-water temperature")


# ---------------------------------------------------------------------------
# The two examples
# ---------------------------------------------------------------------------


def test_the_pv_example_states_the_days_energy(examples):
    page = _page()
    df, printed = examples["pv"]
    dt_s, times = examples["shared"]["dt_s"], examples["shared"]["times"]
    kwh = {
        key: _kwh(df, key, dt_s)
        for key in ("E_tot [W]", "E_pv_out [W]", "E_pv_to_inv [W]", "E_grid_import [W]", "E_dump [W]")
    }
    assert printed == [f"{key:<18} {value:.2f} kWh" for key, value in kwh.items()]
    load, array = sentence(
        page,
        "The boiler uses {} kWh (``E_tot [W]``). The array produces {} kWh (``E_pv_out [W]``), mostly while the "
        "heat pump is off:",
    )
    quotes(load, kwh["E_tot [W]"], "E_tot")
    quotes(array, kwh["E_pv_out [W]"], "E_pv_out")
    # "mostly while the heat pump is off": more than half of the array output falls in steps without a run.
    off = df["E_tot [W]"].to_numpy() == 0
    assert df["E_pv_out [W]"][off].sum() > 0.5 * df["E_pv_out [W]"].sum()
    (direct,) = sentence(page, "Only {} kWh of the array output goes straight to the inverter")
    quotes(direct, kwh["E_pv_to_inv [W]"], "E_pv_to_inv")
    (grid,) = sentence(page, "The grid supplies the remaining {} kWh")
    quotes(grid, kwh["E_grid_import [W]"], "E_grid_import")
    (dump,) = sentence(page, "so {} kWh of array output is discarded")
    quotes(dump, kwh["E_dump [W]"], "E_dump")
    # The same day in hourly steps, its inputs averaged over each hour.
    hourly = {
        key: value.reshape(24, -1).mean(axis=1) if isinstance(value, np.ndarray) else value
        for key, value in examples["shared"]["day"].items()
    }
    hourly["dt_s"] = 3600
    coarse = _run(tmhp.ASHPB_PV_ESS(pv=PhotovoltaicSystem(start_time="2026-03-20")), hourly)
    direct_hourly, grid_hourly = sentence(
        page,
        "In hourly steps, with the inputs averaged over each hour, the same day sends {} kWh straight to the "
        "inverter and takes {} kWh from the grid.",
    )
    quotes(direct_hourly, _kwh(coarse, "E_pv_to_inv [W]", 3600), "hourly E_pv_to_inv")
    quotes(grid_hourly, _kwh(coarse, "E_grid_import [W]", 3600), "hourly E_grid_import")
    # "the draw spread over an hour leaves a shorter run at noon"
    noon_run = [
        f["runtime_fraction [-]"][hours_ == 12].sum() * dt
        for f, hours_, dt in ((df, times.hour, dt_s), (coarse, np.arange(24), 3600))
    ]
    assert noon_run[1] < noon_run[0]
    # The heat pump runs at midnight (tank below its lower set point, no sun) and during and just after the draws.
    hours = times.hour
    assert sorted(set(hours[df["E_tot [W]"] > 0])) == [0, 12, 19]
    draw = np.asarray(examples["shared"]["day"]["dhw_usage_schedule"]) > 0
    running = df["E_tot [W]"].to_numpy() > 0
    for hour in (12, 19):
        steps = np.flatnonzero(draw & (hours == hour))
        assert running[steps].all() and running[steps[-1] + 1], hour
    assert examples["shared"]["day"]["T_tank_w_init_C"] < AirSourceHeatPumpBoiler().T_tank_w_lower_bound
    assert (df["E_pv_out [W]"][hours == 0] == 0).all() and df["E_grid_import [W]"][hours == 0].sum() > 0
    # "The battery is full before noon and charges again in the afternoon; it covers the start of each draw and is
    # empty before the draw ends. At noon it then gives the heat pump the little that the array charges between two
    # runs."
    ess = EnergyStorageSystem()
    soc, discharge = df["SOC_ess [-]"].to_numpy(), df["E_ess_dis [W]"].to_numpy()
    assert soc[hours < 12].max() == pytest.approx(ess.SOC_max)
    noon, evening = (np.flatnonzero(draw & (hours == hour)) for hour in (12, 19))
    assert soc[evening[0] - 1] > soc[noon[-1] + 1] + 0.5  # recharged between the draws
    for steps in (noon, evening):
        assert discharge[steps[0]] > 0
        assert soc[steps].min() == pytest.approx(ess.SOC_min)
        emptied = steps[np.argmin(soc[steps])]
        after = discharge[emptied + 1 : steps[-1] + 12].sum()
        if steps is noon:
            assert 0 < after < 0.1 * discharge[steps[0] : emptied + 1].sum()
            assert soc[steps[-1]] < ess.SOC_min + 0.02
        else:
            assert after == pytest.approx(0.0, abs=1e-6)
    assert (discharge[~running] < 1e-6).all()
    assert "it covers the start of\neach draw and is empty before the draw ends." in page
    assert "At noon it then gives the heat pump the little that the array charges between two runs." in flat(page)


def test_the_routed_example_states_where_the_heat_went(examples):
    page = _page()
    df, printed = examples["routed"]
    dt_s, times = examples["shared"]["dt_s"], examples["shared"]["times"]
    route = df["solar_route [-]"]
    tank, ground = int((route == "tank").sum()), int((route == "ground").sum())
    active = df["stc_active [-]"].astype(bool)
    assert printed[0] == f"Tank steps {tank}, ground steps {ground}"
    keys = ("Q_solar_tank [W]", "Q_solar_ground [W]", "E_stc_pump [W]")
    assert printed[1:] == [f"{key:<18} {_kwh(df, key, dt_s):.2f} kWh" for key in keys]

    (lower,) = sentence(page, "(``T_tank_w_lower_bound``, {} °C by default)")
    states(lower, GroundSourceHeatPumpBoiler().T_tank_w_lower_bound, "GSHPB lower set point")
    (steps,) = sentence(page, "On this day the collector runs for {} steps")
    assert int(steps) == active.sum() == tank + ground
    shown_tank, below, heat_tank = sentence(
        page, "For {} of them, during and just after the noon draw, the tank is below {} °C and receives {} kWh"
    )
    assert int(shown_tank) == tank and below == lower
    quotes(heat_tank, _kwh(df, "Q_solar_tank [W]", dt_s), "Q_solar_tank")
    on_tank = np.flatnonzero(route == "tank")
    clock = times[on_tank]
    assert ((clock.hour == 12) & (clock.minute <= 20)).all()
    # The router reads the tank at the start of the step: the end of the step before.
    assert (df["T_tank_w [°C]"].to_numpy()[on_tank - 1] < float(lower)).all()
    shown_ground, heat_ground = sentence(page, "The other {} put {} kWh into the ground")
    assert int(shown_ground) == ground
    quotes(heat_ground, _kwh(df, "Q_solar_ground [W]", dt_s), "Q_solar_ground")
    (pump,) = sentence(page, "The collector pump draws {} kWh")
    quotes(pump, _kwh(df, "E_stc_pump [W]", dt_s), "E_stc_pump")
    assert df["E_tot [W]"].to_numpy() == pytest.approx(
        (df["E_cmp [W]"] + df["E_pmp [W]"] + df["E_stc_pump [W]"]).to_numpy()
    )

    # The router is asked only with sun on the collector inside its clock window.
    stc = SolarThermalCollector()
    routed = route != "off"
    assert all(stc.is_preheat_on(h + m / 60) for h, m in zip(times.hour[routed], times.minute[routed], strict=True))
    assert ((df["I_DN_stc [W/m2]"] + df["I_dH_stc [W/m2]"])[routed] > 0).all()


def test_the_default_router_and_a_router_of_your_own(examples):
    assert default_solar_router(T_tank_w=54.9, T_tank_lower=55.0) == "tank"
    assert default_solar_router(T_tank_w=55.0, T_tank_lower=55.0) == "ground"
    page = flat(_page())
    signature = re.search(
        r"a function that receives (.*?) \(temperatures in °C\) as keywords and returns (.*?)\.", page
    )
    assert signature is not None
    named = set(re.findall(r"``(\w+)``", signature.group(1)))
    returned = set(re.findall(r'``"(\w+)"``', signature.group(2)))
    assert returned == set(_ROUTES)
    calls: list[dict] = []

    def stay_off(**state):
        calls.append(state)
        return "off"

    day = examples["shared"]["day"]
    df = _run(tmhp.GSHPB_STC_routed(stc=SolarThermalCollector(start_time="2026-03-20"), solar_router=stay_off), day)
    assert calls and all(set(call) == named for call in calls)
    assert (df["solar_route [-]"] == "off").all() and df["Q_solar_ground [W]"].sum() == 0
