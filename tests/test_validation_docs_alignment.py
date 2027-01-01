"""Guard the validation numbers quoted in prose against the harness output.

The whole point of this subsystem is that the published error figures are the
ones a user of the library would get. That guarantee is only as good as the
weakest copy of the numbers -- and a hand-typed figure in a documentation page
is exactly the kind of copy that drifts, which is how the previously published
MAPE came to describe a parameter set nobody was shipping.

So every number quoted in prose is recomputed here from the per-point CSVs
under ``validation/results/`` and looked for *in the place it is quoted* -- the
table row or the sentence that names the group -- never anywhere on the page,
so a figure cannot pass by matching an unrelated sentence. If the harness output
moves and the prose does not, this fails. That ``validation/results/`` itself
matches the code is ``test_validation_results_current.py``'s job.
"""

from __future__ import annotations

import io
import re
import subprocess
import textwrap
from collections.abc import Callable
from pathlib import Path

import pandas as pd
import pytest

from ._expected_warnings import (
    ENVELOPE_BELOW_SET_POINT,
    SET_POINT_AT_CRITICAL_POINT,
    STEADY_COMPRESSOR_OFF,
    STEADY_DUTY_CLAMPED,
)

pytestmark = pytest.mark.filterwarnings(
    ENVELOPE_BELOW_SET_POINT, SET_POINT_AT_CRITICAL_POINT, STEADY_COMPRESSOR_OFF, STEADY_DUTY_CLAMPED
)

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS = REPO_ROOT / "validation" / "results"
SUMMARY = RESULTS / "summary.csv"
ABLATION = REPO_ROOT / "validation" / "data" / "coefficient_ablation_parity.csv"
#: The parity pages of each family; ``validation/index.rst`` keeps the coverage, the maps and the group headlines.
ASHPB_PAGE = "docs/source/validation/ashpb-parity.rst"
ASHP_PAGE = "docs/source/validation/ashp-parity.rst"

Selector = Callable[[pd.DataFrame], pd.Series]


def _ashpb(df: pd.DataFrame) -> pd.Series:
    return (df.model_class == "ASHPB") & (df.status == "adopted")


def _daikin(df: pd.DataFrame) -> pd.Series:
    return (df.model_class == "ASHP") & (df.manufacturer == "Daikin") & (df.status == "adopted")


def _fujitsu(df: pd.DataFrame) -> pd.Series:
    return (df.model_class == "ASHP") & (df.manufacturer == "Fujitsu")


def _injected(df: pd.DataFrame) -> pd.Series:
    """The published injection circuit (``injection`` column of the results): anything but ``none``."""
    return df.injection.fillna("none") != "none"


#: Row label in the residuals table of validation/index.rst -> its points.
INDEX_ROWS: dict[str, Selector] = {
    "ASHPB, 10 units": _ashpb,
    "ASHPB, no injection, 6 units": lambda df: _ashpb(df) & ~_injected(df),
    "ASHPB, injection, 4 units": lambda df: _ashpb(df) & _injected(df),
    "ASHP, Daikin, 5 units": _daikin,
    "Daikin cooling": lambda df: _daikin(df) & (df["mode"] == "cooling"),
    "Daikin heating": lambda df: _daikin(df) & (df["mode"] == "heating"),
    "Daikin heating at or below −7 °C": lambda df: _daikin(df) & (df["mode"] == "heating") & (df.t_source_C <= -7.0),
    "ASHP, Fujitsu, 2 units": _fujitsu,
}

#: Lead-in of each family sentence in README.md -> its points.
README_SENTENCES: dict[str, Selector] = {
    "air-to-water (`AirSourceHeatPumpBoiler`, 10 units)": _ashpb,
    "air-to-air (`AirSourceHeatPump`, 5 Daikin units)": _daikin,
}


@pytest.fixture(scope="module")
def summary() -> pd.DataFrame:
    """Read the committed summary that backs the published coverage claims."""
    assert SUMMARY.is_file(), f"committed parity summary missing: {SUMMARY}"
    return pd.read_csv(SUMMARY)


@pytest.fixture(scope="module")
def points() -> pd.DataFrame:
    frames = [pd.read_csv(p) for p in sorted(RESULTS.glob("*.csv")) if p.name != SUMMARY.name]
    return pd.concat(frames, ignore_index=True)


def _read(relative: str) -> str:
    return (REPO_ROOT / relative).read_text(encoding="utf-8")


def _flat(relative: str) -> str:
    """Whitespace-collapsed text with ASCII minus, so line wraps and U+2212 do not matter."""
    return re.sub(r"\s+", " ", _read(relative)).replace("−", "-")


def _stats(rows: pd.DataFrame) -> tuple[float, float, int, int]:
    """Point-weighted COP MAPE, mean signed error [%], evaluated and attempted points."""
    good = rows[rows.usable]
    mape = float(good.abs_pct_error.mean())
    bias = float(((good.cop_pred - good.cop_target) / good.cop_target * 100.0).mean())
    return mape, bias, int(len(good)), int(len(rows))


def _signed(value: float) -> str:
    text = f"{value:+.1f}"
    return "-0.0" if text == "+0.0" and value < 0 else text


def _list_table_row(text: str, label: str) -> str:
    """The cells of the list-table row that starts with ``* - <label>``."""
    match = re.search(rf"^( *)\* - {re.escape(label)}\s*$", text, flags=re.MULTILINE)
    assert match, f"row {label!r} missing"
    indent = match.group(1)
    rest = text[match.end() :]
    # The next row, or the text after the table, which stands further left also where the table is in a fold.
    end = re.search(rf"^{indent}\* - |^(?!{indent} ) *\S", rest, flags=re.MULTILINE)
    return rest[: end.start() if end else len(rest)]


def _cooling_shr(rows: pd.DataFrame) -> pd.Series:
    """Sensible heat ratio of each cooling point, as its catalogue records it in the point's ``note``."""
    from validation.parity.spec import load_all

    notes = {(catalog.slug, point.id): point.note for catalog in load_all() for point in catalog.points}
    values = [
        float(re.search(r"SHR\s*([0-9.]+)", notes[(slug, pid)]).group(1))
        for slug, pid in zip(rows.slug, rows.point_id, strict=True)
    ]
    return pd.Series(values, index=rows.index)


def test_coverage_counts_match_the_harness(summary: pd.DataFrame) -> None:
    text = _flat("docs/source/validation/index.rst")
    attempted = int(summary.points.sum())
    evaluated = int(summary.points_usable.sum())
    assert f"{attempted} attempted, {evaluated} evaluated" in text


def test_index_opening_counts_match_the_points(points: pd.DataFrame) -> None:
    """The opening paragraph's counts, from each point's ``status`` and ``usable``: scored, shown but not scored,
    not evaluated, and the catalogues and standard of the points shown but not scored."""
    text = _flat("docs/source/validation/index.rst")
    opening = text[: text.index(".. container:: next-steps")]
    scored = points[(points.status == "adopted") & points.usable]
    held = points[(points.status == "hold") & points.usable]
    unevaluated = points[~points.usable]
    assert len(scored) + len(held) + len(unevaluated) == len(points)
    short = unevaluated[unevaluated.failure_reason == "capacity_short"]
    off = unevaluated[unevaluated.failure_reason != "capacity_short"]
    assert set(unevaluated.status) == {"adopted"} and off.failure_reason.str.endswith("_above_max").all()
    assert held.slug.nunique() == 2 and set(held.rating_standard).isdisjoint(set(scored.rating_standard))
    assert (
        f"Compare ASHPB (air-to-water) and ASHP (air-to-air) with {len(points)} catalogue operating points. "
        f"{len(scored)} points are scored. {len(held)} more, from two catalogues rated to another standard, are shown "
        f"but not scored. {len(unevaluated)} points are not evaluated: on {len(short)} the model falls short of the "
        f"published capacity and on {len(off)} it does not run, so they have no comparable COP."
    ) in opening


def _celsius(value: float, signed: bool) -> str:
    text = f"{value:g}"
    return f"+{text}" if signed and value > 0 else text


def test_coverage_temperature_spans_match_the_points(points: pd.DataFrame) -> None:
    """The coverage table's source and sink spans are the extremes of the attempted points.

    The table counts all attempted points, held catalogues included, so the span
    is over the same set; the scored units' own span is stated beside it.
    """
    raw = _read("docs/source/validation/index.rst")
    source = re.sub(r"\s+", " ", _list_table_row(raw, "Source temperature")).replace("−", "-")
    adopted = points[points.status == "adopted"]
    expected = (
        f"{_celsius(points.t_source_C.min(), True)} to {_celsius(points.t_source_C.max(), True)} °C "
        f"(scored units {_celsius(adopted.t_source_C.min(), True)} to "
        f"{_celsius(adopted.t_source_C.max(), True)} °C)"
    )
    assert expected in source, f"coverage table says {source.strip()!r}, the points span {expected!r}"
    sink = re.sub(r"\s+", " ", _list_table_row(raw, "Sink temperature"))
    expected = f"{_celsius(points.t_sink_C.min(), False)} to {_celsius(points.t_sink_C.max(), False)} °C"
    assert expected in sink, f"coverage table says {sink.strip()!r}, the points span {expected!r}"


@pytest.mark.parametrize("label", sorted(INDEX_ROWS))
def test_residuals_table_matches_the_harness(points: pd.DataFrame, label: str) -> None:
    """Each group row quotes its own MAPE, bias and evaluated/attempted count."""
    mape, bias, evaluated, attempted = _stats(points[INDEX_ROWS[label](points)])
    raw = _read("docs/source/validation/index.rst")
    row = re.sub(r"\s+", " ", _list_table_row(raw, label)).replace("−", "-")
    count = re.search(r"(\d+) units", label)
    if count:
        rows = points[INDEX_ROWS[label](points)]
        assert int(count.group(1)) == rows.slug.nunique(), f"unit count in {label!r} disagrees with the harness"
    for expected in (f"{mape:.1f} %", f"{_signed(bias)} %", f"{evaluated} / {attempted}"):
        assert expected in row, f"{label}: row says {row.strip()!r}, harness says {expected!r}"


@pytest.mark.parametrize("lead", sorted(README_SENTENCES))
def test_readme_family_figures_match_the_harness(points: pd.DataFrame, lead: str) -> None:
    mape, bias, evaluated, attempted = _stats(points[README_SENTENCES[lead](points)])
    expected = f"{lead}: COP MAPE {mape:.1f} %, bias {_signed(bias)} %, {evaluated}/{attempted} points"
    assert expected in _flat("README.md"), f"README.md lacks {expected!r}"


def test_readme_quotes_the_stated_biases(points: pd.DataFrame) -> None:
    """The sentence that names each known bias carries the harness value, and the direction it states holds."""
    text = _flat("README.md")
    daikin = points[_daikin(points)]
    cooling = daikin[daikin["mode"] == "cooling"]
    heating = daikin[daikin["mode"] == "heating"]
    by_t = {t: _stats(heating[heating.t_source_C == t])[1] for t in sorted(heating.t_source_C.unique())}
    cool_bias = _stats(cooling)[1]
    heat_bias, heat_n = _stats(heating)[1], _stats(heating)[2]
    lo, hi = cooling.t_source_C.min(), cooling.t_source_C.max()
    cool_lo = _stats(cooling[cooling.t_source_C == lo])[1]
    cool_hi = _stats(cooling[cooling.t_source_C == hi])[1]
    assert (
        f"Air-to-air cooling runs low ({_signed(cool_bias)} %; from {_signed(cool_lo)} % at {lo:g} °C "
        f"to {_signed(cool_hi)} % at {hi:g} °C outdoor"
    ) in text
    by_t_cool = [_stats(cooling[cooling.t_source_C == t])[1] for t in sorted(cooling.t_source_C.unique())]
    assert max(by_t_cool) < 0.0, "cooling no longer runs low at every outdoor temperature"
    # "lowest where the catalogue carries no latent load": the rows of sensible heat ratio 0.95 or above.
    shr = _cooling_shr(cooling)
    errors = (cooling.cop_pred - cooling.cop_target) / cooling.cop_target * 100.0
    assert errors[shr >= 0.95].mean() < errors[shr < 0.95].mean()
    assert (
        f"runs low ({_signed(heat_bias)} % over its {heat_n} points; {_signed(by_t[-10.0])} % at -10 °C, "
        f"{_signed(by_t[0.0])} % at 0 °C, and {_signed(by_t[6.0])} % at +6 °C, where the coil does not frost), "
        f"except at -15 °C ({_signed(by_t[-15.0])} %)"
    ) in text
    assert all(by_t[t] < 0 for t in by_t if t != -15.0) and by_t[-15.0] > 0, by_t
    ashpb = points[_ashpb(points)]
    frost_free = _stats(ashpb[ashpb.t_source_C >= 7.0])[1]
    plus_two = _stats(ashpb[ashpb.t_source_C == 2.0])[1]
    minus_seven = _stats(ashpb[ashpb.t_source_C == -7.0])[1]
    below = _stats(ashpb[ashpb.t_source_C < -7.0])[1]
    # Since the wet outdoor coil (#279) the frost-free rows run high: the harness gives no outdoor humidity, and
    # the default relative humidity of 0.84 puts a large latent load on the coil in warm air.
    assert f"it runs high at +7 °C outdoor and above ({_signed(frost_free)} %;" in text
    assert (
        f"low where the adjustment applies ({round(plus_two):+d} % at +2 °C, "
        f"{round(minus_seven):+d} % at -7 °C, {round(below):+d} % below;"
    ) in text
    assert max(plus_two, minus_seven, below) < 0.0 < frost_free
    for injected, words in ((False, "six rotaries without injection"), (True, "four injection scrolls")):
        rows = ashpb[_injected(ashpb) == injected]
        mape, bias, evaluated, attempted = _stats(rows)
        assert f"{words}" in text and f"{mape:.1f} % / {_signed(bias)} % ({evaluated}/{attempted}" in text, words
    bad = ashpb[~ashpb.usable]
    short = bad[bad.failure_reason == "capacity_short"]
    off = bad[bad.failure_reason != "capacity_short"]
    assert f"Of the {len(bad)} air-to-water points not evaluated, {len(short)} run below the published duty" in text
    at_ceiling = short[short.capacity_binding == "compressor"]
    discharge = short[short.capacity_binding == "discharge_temperature"]
    condensing = short[short.capacity_binding == "condensing_temperature"]
    assert len(at_ceiling) + len(discharge) + len(condensing) == len(short)
    words = {3: "three", 4: "four", 10: "ten"}
    assert (
        f"{words[len(at_ceiling)]} at the 120 rev/s speed ceiling (all three because of the frost adjustment), "
        f"{words[len(discharge)]} on the discharge-temperature limit and {words[len(condensing)]} of the Samsung unit "
        "at 65 °C leaving water on the R32 condensing limit"
    ) in text
    assert set(off.failure_reason) == {"discharge_temp_above_max"}
    above, (samsung,) = off[off.t_source_C == -15.0], off[off.t_source_C != -15.0].itertuples()
    assert set(above.t_sink_C) == {55.0, 60.0}
    assert (samsung.slug, samsung.t_source_C, samsung.t_sink_C) == ("samsung_ehs_mono_ht_r32_14kw", -10.0, 65.0)
    assert (
        f"The other {len(off)} do not run: six at -15 °C outdoor with 55 and 60 °C leaving water discharge above the "
        "limit at every duty tried, and the Samsung unit at -10 °C with 65 °C condenses above its limit at the larger "
        "duties and discharges above `T_dis_max` at the smaller ones."
    ) in text and len(above) == 6
    from tmhp.compressor_efficiency import COEFFICIENT_VERSION

    assert f"(`{COEFFICIENT_VERSION}`)" in text


def test_index_prose_figures_match_the_harness(points: pd.DataFrame) -> None:
    """Figures quoted in the running text, each next to the words that name it."""
    text = _flat(ASHPB_PAGE)
    ashpb = points[_ashpb(points)]
    frost_free = _stats(ashpb[ashpb.t_source_C >= 7.0])
    at_two = _stats(ashpb[ashpb.t_source_C == 2.0])[1]
    at_minus_seven = _stats(ashpb[ashpb.t_source_C == -7.0])[1]
    below = _stats(ashpb[ashpb.t_source_C < -7.0])[1]
    expected = (
        f"The bias is {_signed(frost_free[1])} % over the {frost_free[2]} points at +7 °C outdoor and above, "
        f"where the coil does not frost, {_signed(at_two)} % at +2 °C, {_signed(at_minus_seven)} % at -7 °C "
        f"and {_signed(below)} % below -7 °C"
    )
    assert expected in text, f"ashpb-parity.rst lacks {expected!r}"
    # "runs lowest where it applies": every adjusted stratum is below the frost-free one.
    assert max(at_two, at_minus_seven, below) < frost_free[1]

    per_unit = {slug: _stats(g) for slug, g in ashpb.groupby("slug")}
    outlier = per_unit["panasonic_wh_mxc16j9e8"][1]
    assert f"unit runs {_signed(outlier)} % optimistic where the set runs {_signed(_stats(ashpb)[1])} %" in text
    siblings = [per_unit[s][1] for s in ("panasonic_wh_mxc09j3e8", "panasonic_wh_mxc12j9e8")]
    assert f"(its 9 and 12 kW siblings {_signed(siblings[0])} and {_signed(siblings[1])} %)" in text

    # The refrigerant paragraph of the air-to-air page: in the ASHP set refrigerant goes with manufacturer and
    # rating standard, so it states only that and the ASHPB figures, and draws no conclusion about refrigerant.
    ashp = _flat(ASHP_PAGE)
    air = points[points.model_class == "ASHP"]
    groups = air.groupby("refrigerant")[["manufacturer", "rating_standard"]].agg(lambda s: set(s))
    assert groups.to_dict("index") == {
        "R32": {"manufacturer": {"Daikin"}, "rating_standard": {"EN 14511"}},
        "R410A": {"manufacturer": {"Fujitsu"}, "rating_standard": {"AHRI 210/240"}},
    }
    n_r32, n_r410a = (int((air.refrigerant == r).sum()) for r in ("R32", "R410A"))
    assert (
        f"all {n_r32} R-32 points are Daikin's, rated to EN 14511, and all {n_r410a} R-410A points are Fujitsu's, "
        "rated to AHRI 210/240. The ASHP panel therefore cannot separate a refrigerant effect"
    ) in ashp
    refrigerant = {s: ashpb[ashpb.slug == s].refrigerant.iat[0] for s in per_unit}
    r410a = [per_unit[s][0] for s in per_unit if refrigerant[s] == "R410A"]
    others = [per_unit[s][0] for s in per_unit if refrigerant[s] != "R410A"]
    assert {refrigerant[s] for s in per_unit} == {"R32", "R290", "R410A"}
    words = {3: "three", 7: "seven"}
    assert (
        f"In the ASHPB set the {words[len(r410a)]} R-410A units sit at {min(r410a):.1f} to {max(r410a):.1f} % MAPE "
        f"and the {words[len(others)]} R-32 and R-290 units at {min(others):.1f} to {max(others):.1f} %"
    ) in ashp
    assert "not* a refrigerant effect" not in ashp
    # The paragraph whole, from its lead to the closing link, and the heading after it: observations only, so a
    # conclusion about refrigerant cannot come back in other words, appended to a sentence, between two or after.
    paragraphs = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n[ \t]*\n", _read(ASHP_PAGE))]
    (at,) = (
        i for i, p in enumerate(paragraphs) if p.startswith("**Both ASHP refrigerants are present for a reason.**")
    )
    paragraph = paragraphs[at]
    assert paragraphs[at + 1].startswith("What the indoor coil changes ==="), "the refrigerant paragraph ends its fold"
    assert paragraph == (
        "**Both ASHP refrigerants are present for a reason.** Daikin's pair-application range is entirely R-32. "
        "Without the Fujitsu R-410A units that panel would say nothing about whether the physics carries across "
        "working fluids. In the ASHP set, though, refrigerant goes with manufacturer and rating standard: "
        f"all {n_r32} R-32 points are Daikin's, rated to EN 14511, and all {n_r410a} R-410A points are Fujitsu's, "
        "rated to AHRI 210/240. The ASHP panel therefore cannot separate a refrigerant effect in the offset above "
        f"from the other two. In the ASHPB set the {words[len(r410a)]} R-410A units sit at {min(r410a):.1f} to "
        f"{max(r410a):.1f} % MAPE and the {words[len(others)]} R-32 and R-290 units at {min(others):.1f} to "
        f"{max(others):.1f} % (:doc:`ashpb-parity`)."
    ), f"ashp-parity.rst, the refrigerant paragraph is not, word for word, the observations: {paragraph!r}"


def test_index_product_line_cop_gap_matches_the_catalogues(points: pd.DataFrame) -> None:
    """The 16 kW unit's published COP against its 9 kW sibling: the range, the mean and the table rows.

    These are ratios of printed catalogue values, with no solve in them, so each
    figure must be the value rounded to the digits it shows.
    """
    from tests._docs_figures import decimals, sentence, table

    def quotes(cell: str, value: float, what: str) -> None:
        assert cell == f"{value:.{decimals(cell)}f}", f"{what}: the page says {cell}, the catalogues give {value:.6g}"

    raw = _read(ASHPB_PAGE)
    sizes = {9: "panasonic_wh_mxc09j3e8", 12: "panasonic_wh_mxc12j9e8", 16: "panasonic_wh_mxc16j9e8"}
    published = {
        kw: points[points.slug == slug].set_index(["t_source_C", "t_sink_C"]).cop_target for kw, slug in sizes.items()
    }
    gap = (1.0 - published[16] / published[9]) * 100.0
    assert gap.notna().all() and len(gap) == len(published[16])
    words = {15: "fifteen"}
    assert f"At every one of the {words[len(gap)]} conditions" in _flat(ASHPB_PAGE)
    low, high = sentence(raw, "machine's *published* COP is {} to {} % below the 9 kW machine's")
    quotes(low, gap.min(), "smallest gap")
    quotes(high, gap.max(), "largest gap")
    (mean,) = sentence(raw, "the largest is {} % worse on average over the fifteen conditions")
    quotes(mean, gap.mean(), "mean gap")
    rows = table(raw, "The published COP of the three sizes")
    for label, cells in rows.items():
        if label == "Condition":
            continue
        source, sink = (float(t.replace("−", "-")) for t in re.findall(r"([+−-]?\d+) °C", label))
        values = [published[kw][(source, sink)] for kw in (9, 12, 16)]
        for cell, value in zip(cells[:3], values, strict=True):
            quotes(cell, value, f"{label}: published COP")
        quotes(cells[3], values[2] / values[0], f"{label}: 16 kW / 9 kW")


def test_index_air_to_water_unit_table_matches_the_harness(points: pd.DataFrame) -> None:
    """One row per adopted air-to-water unit: its published compressor and injection, its figures."""
    raw = _read(ASHPB_PAGE)
    start = raw.index("The ASHPB headline by unit")
    table = raw[start : raw.index("No validation machine has a scroll without injection", start)]
    ashpb = points[_ashpb(points)]
    assert len(re.findall(r"^\s*\* - (?!Unit$)\S", table, flags=re.MULTILINE)) == ashpb.slug.nunique()
    for _, unit in ashpb.groupby("slug"):
        first = unit.iloc[0]
        cells = [
            c.strip()
            for c in re.sub(r"\s+", " ", _list_table_row(table, first.unit)).replace("−", "-").split(" - ")[1:]
        ]
        mape, bias, evaluated, attempted = _stats(unit)
        assert cells == [
            f"{mape:.1f} %",
            f"{_signed(bias)} %",
            f"{evaluated} / {attempted}",
            first.refrigerant,
            first.compressor_type,
            first.injection,
        ], (first.unit, cells)
    # Every unit runs on the one set of default maps: the harness passes no compressor kind to the model.
    from tmhp.compressor_efficiency import COEFFICIENT_VERSION

    assert set(ashpb.coefficient_version) == {COEFFICIENT_VERSION}
    assert "Every unit runs on the same maps" in re.sub(r"\s+", " ", table)
    kinds = ashpb.drop_duplicates("slug")
    scrolls = kinds[kinds.compressor_type == "scroll"]
    assert len(scrolls) == 4 and set(scrolls.injection) == {"vapor", "flash"}
    assert int((kinds.compressor_type == "rotary").sum()) == 6
    flat = _flat(ASHPB_PAGE)
    assert (
        "the four scrolls of the set have vapour or flash injection" in flat and "the six others are rotaries" in flat
    )


def test_index_prose_states_the_unevaluated_points_and_the_strata(points: pd.DataFrame) -> None:
    """The unevaluated air-to-water points, the frost split by injection and the held units, as the results have them.

    The air-to-water statements are on the air-to-water page, the air-to-air ones on the air-to-air page, and
    the group row of the held units in the summary's table.
    """
    text = _flat(ASHPB_PAGE)
    ashp = _flat(ASHP_PAGE)
    ashpb = points[_ashpb(points)]
    bad = ashpb[~ashpb.usable]
    # With the suction dry at the set superheat, the default (#357), some points do not run at all.
    assert set(bad.failure_reason) == {"capacity_short", "discharge_temp_above_max"}
    short = bad[bad.failure_reason == "capacity_short"]
    off = bad[bad.failure_reason != "capacity_short"]
    assert (
        f"**{len(bad)} ASHPB points are not evaluated: on {len(short)} the model falls short of the published duty by "
        f"more than 1 %** (``capacity_short``), **and on {len(off)} it does not run.**"
    ) in text
    at_ceiling = short[short.capacity_binding == "compressor"]
    assert (at_ceiling.rps >= 120.0 - 1e-6).all()
    discharge = short[short.capacity_binding == "discharge_temperature"]
    condensing = short[short.capacity_binding == "condensing_temperature"]
    assert len(at_ceiling) + len(discharge) + len(condensing) == len(short)
    words = {3: "Three", 4: "four", 10: "Ten"}
    assert f"{words[len(at_ceiling)]} short points run at the 120 rev/s speed ceiling" in text
    assert set(at_ceiling.unit) == {"WH-WXG16ME8"} and set(at_ceiling.t_source_C) == {-15.0}
    sinks = sorted(int(t) for t in at_ceiling.t_sink_C)
    assert f"WH-WXG16 at -15 °C outdoor, at {sinks[0]}, {sinks[1]} and {sinks[2]} °C leaving water" in text
    held_at = discharge.capacity_ratio * 100.0
    assert (
        f"{words[len(discharge)]} are held at {held_at.min():.0f} to {held_at.max():.0f} % of the duty by the "
        'discharge-temperature limit (``capacity_binding == "discharge_temperature"``)'
    ) in text
    mxc = discharge[discharge.unit.str.startswith("WH-MXC")]
    assert mxc.unit.nunique() == 3 and set(zip(mxc.t_source_C, mxc.t_sink_C, strict=True)) == {
        (-15.0, 45.0),
        (-7.0, 55.0),
        (-7.0, 60.0),
    }
    samsung = discharge[discharge.slug == "samsung_ehs_mono_ht_r32_14kw"]
    assert list(zip(samsung.t_source_C, samsung.t_sink_C, strict=True)) == [(-10.0, 50.0)] and len(mxc) + len(
        samsung
    ) == len(discharge)
    assert set(condensing.slug) == {"samsung_ehs_mono_ht_r32_14kw"} and (condensing.t_sink_C == 65.0).all()
    ratio = condensing.capacity_ratio * 100.0
    assert (
        f"The other {words[len(condensing)]} are the Samsung unit at 65 °C leaving water, held at {ratio.min():.0f} "
        f"to {ratio.max():.0f} % of the duty by the 65 °C condensing limit of R32"
    ) in text
    samsung_off = off.slug == "samsung_ehs_mono_ht_r32_14kw"
    above = off[~samsung_off]
    assert (
        len(above) == 6
        and above.unit.nunique() == 3
        and set(zip(above.t_source_C, above.t_sink_C, strict=True))
        == {
            (-15.0, 55.0),
            (-15.0, 60.0),
        }
    )
    (hot,) = off[samsung_off].itertuples()
    assert (hot.t_source_C, hot.t_sink_C) == (-10.0, 65.0)
    assert (
        "six are the three WH-MXC units at -15 °C outdoor with 55 and 60 °C leaving water, above ``T_dis_max`` at "
        "every duty the search tries, and one is the Samsung unit at -10 °C with 65 °C, which condenses above the "
        "limit from about 78 % of the published duty up and discharges above ``T_dis_max`` at every smaller duty the "
        "search tries. All seven report ``discharge_temp_above_max``."
    ) in text
    air = points[points.model_class == "ASHP"]
    assert air.usable.all()
    scored, held = (int((air.status == s).sum()) for s in ("adopted", "hold"))
    assert set(air[air.status == "adopted"].manufacturer) == {"Daikin"}
    assert set(air[air.status == "hold"].manufacturer) == {"Fujitsu"}
    assert (
        f"**Every ASHP point is evaluated**: the {scored} Daikin points are scored, and the {held} Fujitsu points "
        "are shown but not scored."
    ) in ashp
    # "large in heating, where 95 of the 100 Fujitsu heating points run high": a count, not a single sign.
    fujitsu_heating = points[_fujitsu(points) & (points["mode"] == "heating")]
    high = int((fujitsu_heating.cop_pred > fujitsu_heating.cop_target).sum())
    assert high < len(fujitsu_heating)
    assert f"where {high} of the {len(fujitsu_heating)} Fujitsu heating points run high" in ashp
    # The ASHPB units that publish a displacement are the Panasonic ones; Samsung and every ASHP unit publish none.
    from validation.parity.spec import load_all

    catalogs = load_all(include_hold=True)
    published = [c for c in catalogs if c.published_inputs.get("displacement_cc")]
    assert {c.model_class for c in published} == {"ASHPB"} and {c.manufacturer for c in published} == {"Panasonic"}
    unpublished = {(c.model_class, c.manufacturer) for c in catalogs if c not in published}
    assert unpublished == {("ASHPB", "Samsung"), ("ASHP", "Daikin"), ("ASHP", "Fujitsu")}
    assert (
        f"The {_COUNT_WORDS[len(published)]} Panasonic ASHPB units publish compressor displacement; the Samsung ASHPB "
        "unit and every ASHP unit run on the library's default displacement."
    ) in ashp
    # And the harness uses them so: each catalogue's model, built as the parity run builds it for every mode it
    # rates, runs on the published displacement where there is one and on the library's default elsewhere. The
    # model reports its displacement as ``V_cmp_ref`` [m³/rev] and records a default in ``default_input_estimates``.
    from validation.parity.run import _build_model

    from tmhp.default_inputs import estimate_displacement

    for catalog in catalogs:
        default = estimate_displacement(catalog.nominal_capacity_kW * 1000.0, catalog.refrigerant)
        for mode in sorted({point.mode for point in catalog.points}):
            model = _build_model(catalog, mode=mode)
            where = f"{catalog.slug}, {mode}"
            if catalog in published:
                given = float(catalog.published_inputs["displacement_cc"]) * 1.0e-6
                assert model.V_cmp_ref == pytest.approx(given, rel=1e-12), where
                assert "V_cmp_ref" not in model.default_input_estimates, where
            else:
                assert model.V_cmp_ref == default.value, where
                assert model.default_input_estimates["V_cmp_ref"].value == default.value, where

    injected, single = ashpb[_injected(ashpb)], ashpb[~_injected(ashpb)]

    def by_outdoor(rows: pd.DataFrame) -> list[str]:
        sel = (rows.t_source_C >= 7.0, rows.t_source_C == 2.0, rows.t_source_C == -7.0, rows.t_source_C < -7.0)
        return [f"{_signed(_stats(rows[s])[1])} %" for s in sel]

    a, b, c, d = by_outdoor(single)
    assert f"The machines without injection run {a} frost-free, {b} at +2 °C, {c} at -7 °C and {d} below -7 °C." in text
    a, b, c, d = by_outdoor(injected)
    assert f"The machines with injection run {a}, {b}, {c} and {d} in the same four groups." in text

    fujitsu_rows = points[_fujitsu(points)]
    fujitsu = _stats(fujitsu_rows)
    assert f"their bias is {_signed(fujitsu[1])} % (all {fujitsu[3]})" in ashp and fujitsu[2] == fujitsu[3]
    cool, heat = (_stats(fujitsu_rows[fujitsu_rows["mode"] == m])[1] for m in ("cooling", "heating"))
    raw = _read("docs/source/validation/index.rst")
    row = re.sub(r"\s+", " ", _list_table_row(raw, "ASHP, Fujitsu, 2 units"))
    assert f"{_signed(cool)} % in cooling, {_signed(heat)} % in heating" in row

    # "The two Fujitsu units run high": in both modes.
    assert cool > 0.0 and heat > 0.0
    daikin = points[_daikin(points)]
    assert daikin.unit.nunique() == 5
    cooling = daikin[daikin["mode"] == "cooling"]
    lo, hi = cooling.t_source_C.min(), cooling.t_source_C.max()
    assert (
        f"from {_signed(_stats(cooling[cooling.t_source_C == lo])[1])} % at {lo:g} °C to "
        f"{_signed(_stats(cooling[cooling.t_source_C == hi])[1])} % at {hi:g} °C outdoor"
    ) in ashp
    by_t_cool = {t: _stats(cooling[cooling.t_source_C == t])[1] for t in sorted(cooling.t_source_C.unique())}
    assert max(by_t_cool.values()) < 0.0 and max(by_t_cool, key=by_t_cool.get) == hi  # "low at every ..., least at 40"
    heating = daikin[daikin["mode"] == "heating"]
    by_t_heat = {t: _stats(heating[heating.t_source_C == t])[1] for t in sorted(heating.t_source_C.unique())}
    assert by_t_heat.pop(-15.0) > 0.0 > max(by_t_heat.values())  # "low at every outdoor temperature but the coldest"


def _bias_lines(name: str) -> dict[tuple[str, int], dict[float, float]]:
    """The mean lines of a bias chart: (series name, option of its switch) -> outdoor temperature -> bias [%]."""
    return {
        (line["name"], line.get("when", [0])[0]): dict(zip(line["x"], line["y"], strict=True))
        for line in _figure(name)["series"]
        if line.get("draw") != "dots"
    }


def _alt(page: str, chart: str) -> str:
    """The alternative text of a chart of a page, with ASCII minus."""
    match = re.search(rf"^    :name: {chart}\n    :alt: (.*)$", _read(page), flags=re.MULTILINE)
    assert match, f"{page} has no chart {chart}"
    return match.group(1).replace("−", "-")


def test_ashp_bias_chart_draws_the_results(points: pd.DataFrame) -> None:
    """The dots and means of the air-to-air chart are the committed points; its alternative text and prose quote it."""
    daikin = points[_daikin(points)]
    lines = _bias_lines("parity-ashp")
    for mode, name in (("heating", "Heating"), ("cooling", "Cooling")):
        rows = daikin[daikin["mode"] == mode]
        (cloud,) = (s for s in _figure("parity-ashp")["series"] if s["name"] == f"{name} point")
        assert len(cloud["x"]) == len(rows)
        means = {t: _stats(rows[rows.t_source_C == t])[1] for t in rows.t_source_C.unique()}
        assert lines[f"{name} mean", 0] == pytest.approx(means, abs=1e-3)
    heat, bare = lines["Heating mean", 0], lines["Heating mean, no frost", 0]
    # "acts at 0 °C and below. Without it the same rows run high."
    assert set(bare) == {t for t in heat if t <= 0.0} and min(bare.values()) > 0.0
    # "At 0 °C the two smallest units run 19 to 25 % low and the three larger ones 2 to 5 % low": by rated size.
    at_zero = daikin[(daikin["mode"] == "heating") & (daikin.t_source_C == 0.0)]
    low = -((at_zero.cop_pred / at_zero.cop_target - 1.0) * 100.0)
    small = at_zero.nominal_kW.isin(sorted(at_zero.nominal_kW.unique())[:2])
    assert (
        f"At 0 °C the two smallest units run {low[small].min():.0f} to {low[small].max():.0f} % low and the three "
        f"larger ones {low[~small].min():.0f} to {low[~small].max():.0f} % low"
    ) in _flat(ASHP_PAGE)
    alt = _alt(ASHP_PAGE, "parity-ashp-chart")
    assert (
        f"In heating the mean is {_signed(heat[-15.0])} % at -15 °C, {_signed(heat[-10.0])} % at -10 °C, "
        f"{_signed(heat[0.0])} % at 0 °C and {_signed(heat[6.0])} % at 6 °C, and without the frost adjustment it is "
        f"{_signed(bare[-15.0])} % at -15 °C and {_signed(bare[0.0])} % at 0 °C."
    ) in alt
    cool = lines["Cooling mean", 0]
    assert f"between {_signed(min(cool.values()))} and {_signed(max(cool.values()))} % from 20 to 40 °C" in alt
    mape, bias, *_ = _stats(daikin)
    cool_bias = _stats(daikin[daikin["mode"] == "cooling"])[1]
    flat = _flat(ASHP_PAGE)
    assert f"the COP of the five Daikin units runs {-bias:.1f} % below their catalogues on average" in flat
    assert f"brings the mean cooling bias from {_signed(cool_bias)} to" in flat


def test_ashpb_bias_chart_draws_the_results(points: pd.DataFrame) -> None:
    """The means of the air-to-water chart, for each option of its switch, and what the page says about them."""
    ashpb = points[_ashpb(points)]
    groups = (ashpb, ashpb[~_injected(ashpb)], ashpb[_injected(ashpb)])
    assert _figure("parity-ashpb")["choices"][0]["options"] == ["All units", "No injection", "Injection"]
    lines = _bias_lines("parity-ashpb")
    for option, rows in enumerate(groups):
        for t, bias in lines["Mean", option].items():
            assert bias == pytest.approx(_stats(rows[rows.t_source_C == t])[1], abs=1e-3), (option, t)
        # "Without the adjustment the same rows run high."
        assert min(lines["Mean, no frost", option].values()) > 0.0
    mean, bare = lines["Mean", 0], lines["Mean, no frost", 0]
    # "low where the coil frosts, high in warm air"
    assert max(mean[t] for t in (-15.0, -7.0, 2.0)) < 0.0 < min(mean[t] for t in (7.0, 25.0))
    assert (
        f"For all units the mean is {_signed(mean[-15.0])} % at -15 °C, {_signed(mean[-7.0])} % at -7 °C, "
        f"{_signed(mean[2.0])} % at 2 °C, {_signed(mean[7.0])} % at 7 °C and {_signed(mean[25.0])} % at 25 °C. "
        f"Without the frost adjustment it is {_signed(bare[2.0])} % at 2 °C."
    ) in _alt(ASHPB_PAGE, "parity-ashpb-chart")
    single, injected = lines["Mean", 1], lines["Mean", 2]
    assert all(injected[t] < single[t] for t in (-15.0, -7.0, 2.0))
    mape, bias, *_ = _stats(ashpb)
    flat = _flat(ASHPB_PAGE)
    assert f"{_signed(injected[-15.0])} % against {_signed(single[-15.0])} % at -15 °C" in flat
    assert (
        f"the COP of the ten ASHPB (air-to-water) units lies {bias:.1f} % above their catalogues on average, with a "
        f"mean absolute error of {mape:.1f} %"
    ) in flat
    at_25, at_16 = ashpb[ashpb.t_source_C == 25.0], ashpb[ashpb.t_source_C == 16.0]
    assert (
        f"The frost-free figure is {_signed(mean[7.0])} % at +7 °C but {_signed(_stats(at_25)[1])} % over the "
        f"{len(at_25)} points at +25 °C and {_signed(_stats(at_16)[1])} % over the three at +16 °C"
    ) in flat
    assert len(at_16) == 3


def test_group_chart_draws_the_groups_of_the_table(points: pd.DataFrame) -> None:
    """Each bar and circle of the group chart is the bias and MAPE of its group, and the alternative text says so."""
    names = {
        "ASHPB": "ASHPB, 10 units",
        "No injection": "ASHPB, no injection, 6 units",
        "Injection": "ASHPB, injection, 4 units",
        "ASHP, Daikin": "ASHP, Daikin, 5 units",
        "Daikin, cooling": "Daikin cooling",
        "Daikin, heating": "Daikin heating",
        "ASHP, Fujitsu": "ASHP, Fujitsu, 2 units",
    }
    rows = _figure("parity-groups")["rows"]
    assert [row["name"] for row in rows] == list(names)
    labels = list(names.values())
    stats = [_stats(points[INDEX_ROWS[label](points)]) for label in labels]
    for row, label, (mape, bias, *_) in zip(rows, labels, stats, strict=True):
        assert row["text"].replace("−", "-") == f"{_signed(bias)} %, {mape:.1f} %", label
        (bar,), (circle,) = row["segments"], row["marks"]
        assert bar["from"] + bar["to"] == pytest.approx(bias, abs=0.01) and circle["at"] == pytest.approx(
            mape, abs=0.01
        )
        assert f"{_signed(bias)} and {mape:.1f} %" in _alt("docs/source/validation/index.rst", "parity-groups-chart")


#: The row label of each model class in the capacity tables of the parity pages.
CAPACITY_ROW_LABEL = {"ASHP": "ASHP", "ASHPB": "ASHPB"}
_SCOPE = {"adopted": "Scored", "hold": "Shown but not scored"}
_COUNT_WORDS = dict(enumerate(("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")))


def _capacity_rows(page: str) -> list[list[str]]:
    """The body rows of the capacity list-table of a parity page, each as its cells."""
    section = _read(page).split("\nCapacity\n========\n", 1)[1]
    table = section.split(".. list-table::", 1)[1].split("\n\n", 2)[1]  # past the options, up to the blank line
    table = textwrap.indent(textwrap.dedent(table), "    ")  # the table is folded
    header, *rows = (
        [cell.strip() for cell in row.split("\n      - ")] for row in ("\n" + table).split("\n    * - ")[1:]
    )
    assert header == [
        "Model class",
        "Scope",
        "Short points",
        "Mean ratio",
        "Minimum ratio",
        "Ceilings (mean headroom)",
        "Lower bounds",
        "No estimate",
    ], page
    return rows


@pytest.mark.parametrize(("page", "model_class"), [(ASHP_PAGE, "ASHP"), (ASHPB_PAGE, "ASHPB")])
def test_parity_capacity_tables_print_the_manifest(page: str, model_class: str) -> None:
    """Each row of a parity page's capacity table is its status's capacity score in ``manifest.json``."""
    import json

    manifest = json.loads((RESULTS / "manifest.json").read_text(encoding="utf-8"))
    multiplier = manifest["capacity_probe_lower_bound_multiplier"]
    scores = {
        status: by_class[model_class]
        for status, by_class in manifest["capacity_by_status_and_model_class"].items()
        if model_class in by_class
    }
    expected = []
    for status, score in scores.items():
        points = score["points_capacity_ceiling"] + score["points_capacity_lower_bound"]
        points += score["points_capacity_no_estimate"]  # every point has a probe estimate or none
        lower = score["points_capacity_lower_bound"]
        expected.append(
            [
                CAPACITY_ROW_LABEL[model_class],
                _SCOPE[status],
                f"{score['points_capacity_short']} / {points}",
                f"{100.0 * score['capacity_ratio_mean']:.2f} %",
                f"{100.0 * score['capacity_ratio_min']:.2f} %",
                f"{score['points_capacity_ceiling']} ({100.0 * score['capacity_ceiling_headroom_mean']:.2f} %)",
                f"{lower} ({100.0 * multiplier:.0f} %)" if lower else "0",
                f"{score['points_capacity_no_estimate']}",
            ]
        )
    assert _capacity_rows(page) == expected
    if model_class == "ASHPB":
        # "Compressor speed binds three of the ASHPB points, the discharge-temperature limit binds ten, and the
        # condensing temperature limit binds four." (No point stopped on the discharge limit before #357.)
        counts = scores["adopted"]["capacity_binding_counts"]
        assert set(counts) == {"compressor", "condensing_temperature", "discharge_temperature"}
        flat = _flat(page)
        words = {**_COUNT_WORDS, 10: "ten"}
        assert (
            f"Compressor speed binds {words[counts['compressor']]} of the ASHPB points, the discharge-temperature "
            f"limit binds {words[counts['discharge_temperature']]}, and the condensing temperature limit binds "
            f"{words[counts['condensing_temperature']]}."
        ) in flat
        # The probe asks for the multiplier of the published duty, the lower bound's headroom.
        assert f"the probe requests {multiplier:g} times the published duty" in flat
        assert (
            f"the units deliver {100.0 * scores['adopted']['capacity_ratio_mean']:.2f} % of the published duty" in flat
        )
    else:
        headroom = sorted(100.0 * score["capacity_ceiling_headroom_mean"] for score in scores.values())
        assert (
            "Every ASHP point delivers its published duty, and on average the units could deliver "
            f"{headroom[0]:.0f} to {headroom[1]:.0f} % of it."
        ) in _flat(page)
        assert all(not score["capacity_binding_counts"] for score in scores.values())


def test_parity_pages_state_the_dry_suction() -> None:
    """The control is off by default (#357): both parity pages say every scored point runs with a dry suction at the
    set superheat, and the manifest carries no ``discharge_control_strata``."""
    import json

    assert "discharge_control_strata" not in json.loads((RESULTS / "manifest.json").read_text(encoding="utf-8"))
    for page, family in ((ASHP_PAGE, "ASHP"), (ASHPB_PAGE, "ASHPB")):
        flat = _flat(page)
        assert f"Every scored {family} point runs with the suction dry at the set superheat" in flat, page
        assert "without discharge control" not in flat and "with wet suction" not in flat, page


def test_index_ceiling_points_meet_the_duty_without_the_frost_adjustment(points: pd.DataFrame) -> None:
    """'All three meet the published duty with the frost and defrost adjustment switched off', re-solved."""
    import dataclasses

    from validation.parity.run import run_catalog
    from validation.parity.spec import load_all

    ashpb = points[_ashpb(points)]
    at_ceiling = ashpb[~ashpb.usable & (ashpb.rps >= 120.0 - 1e-6)]
    for slug, rows in at_ceiling.groupby("slug"):
        catalog = load_all(slug)[0]
        catalog = dataclasses.replace(catalog, points=tuple(p for p in catalog.points if p.id in set(rows.point_id)))
        frost_free = run_catalog(catalog, {"defrost": False})
        assert frost_free.usable.all(), (slug, frost_free.failure_reason.tolist())
    assert "All three meet the published duty with the frost and defrost adjustment switched off" in _flat(ASHPB_PAGE)


def test_index_residual_causes_quote_the_decomposition(points: pd.DataFrame) -> None:
    """The rating-point biases, the latent-load correlation and the Fujitsu speeds of the 'three things' admonition."""
    import numpy as np

    decomposition = pd.read_csv(REPO_ROOT / "validation" / "data" / "residual_decomposition.csv")
    text = _flat(ASHP_PAGE)
    daikin_d = decomposition[decomposition.manufacturer == "Daikin"].sort_values("nameplate_EER", ascending=False)
    fujitsu_d = decomposition[decomposition.manufacturer == "Fujitsu"]
    heat_d, heat_f = daikin_d.bias_heating_pct, fujitsu_d.bias_heating_pct
    assert f"Daikin lands between {round(heat_d.min())} and {round(heat_d.max())} %" in text
    assert f"Fujitsu at +{round(heat_f.min())} to +{round(heat_f.max())} %" in text
    assert f"about {round(heat_f.mean() - heat_d.mean(), -1):.0f} points at the heating rating point" in text
    cool_d, cool_f = daikin_d.bias_cooling_pct, fujitsu_d.bias_cooling_pct
    assert f"Daikin spans {round(cool_d.min())} to {round(cool_d.max())} %, falling with nameplate EER" in text
    assert cool_d.is_monotonic_increasing  # sorted by falling EER, the bias rises: it falls with EER
    assert f"Fujitsu +{round(cool_f.min())} to +{round(cool_f.max())} %" in text
    smallest = daikin_d.head(3).bias_cooling_pct
    assert set(daikin_d.head(3).cooling_kW) == set(sorted(daikin_d.cooling_kW)[:3])
    assert f"sit {round(-smallest.max())} to {round(-smallest.min())} % low (①)" in text

    daikin = points[_daikin(points)]
    cooling = daikin[daikin["mode"] == "cooling"]
    errors = (cooling.cop_pred - cooling.cop_target) / cooling.cop_target * 100.0
    r = float(np.corrcoef(_cooling_shr(cooling), errors)[0, 1])
    assert f"of the {len(cooling)} cooling points correlates with their sensible heat ratio at *r* = {r:.2f}".replace(
        "-", "−"
    ) in re.sub(r"\s+", " ", _read(ASHP_PAGE))
    fujitsu_heating = points[_fujitsu(points) & (points["mode"] == "heating")]
    speeds = sorted(fujitsu_heating.groupby("unit").rps.median())
    assert f"(median {speeds[0]:.0f} and {speeds[1]:.0f} rev/s of 120)" in text
    assert (fujitsu_heating.rps < 120.0).all()


def test_result_keys_state_the_data_domain_of_the_maps() -> None:
    """``efficiency_extrapolated`` is described against the data domain the library carries."""
    from tmhp.compressor_efficiency import DOMAIN, MAP_DOMAIN

    text = _flat("docs/source/results/result-keys.rst")
    start = text.index("* - ``efficiency_extrapolated``")
    row = text[start : text.index("* - ``pr_floor_active``", start)]
    low, high = DOMAIN.rps_range
    assert f"the speeds {low:g}–{high:g} rev/s" in row
    hull = MAP_DOMAIN["hull_PR_Te"]
    prs, temps = [pr for pr, _ in hull], [t for _, t in hull]
    assert f"spans PR {min(prs):.2f}–{max(prs):.2f} and {min(temps):.1f} to {max(temps):.1f} °C" in row
    assert "``T_ref_evap_sat [°C]``" in row
    assert f"every speed below {low:g} rev/s" in row and f"every speed above {high:g} rev/s" in row


def test_coverage_claims_match_the_catalogues(summary: pd.DataFrame) -> None:
    text = _read("docs/source/validation/index.rst")
    for manufacturer in sorted(summary.manufacturer.unique()):
        assert manufacturer in text, f"{manufacturer} is in the results but not named on the page"
    for refrigerant in sorted(summary.refrigerant.unique()):
        assert refrigerant in text, f"{refrigerant} is in the results but not named on the page"
    low, high = summary.nominal_kW.min(), summary.nominal_kW.max()
    assert f"{low:.1f} – {high:.1f} kW" in text


def test_index_names_the_shipped_coefficients() -> None:
    from tmhp.compressor_efficiency import COEFFICIENT_VERSION

    text = _flat("docs/source/validation/index.rst")
    assert f"``{COEFFICIENT_VERSION}``" in text


def _figure(name: str) -> dict:
    """The data file of a figure of the documentation."""
    import json

    return json.loads((REPO_ROOT / f"docs/source/_static/data/figures/{name}.json").read_text(encoding="utf-8"))


def _summary_table(text: str) -> str:
    start = text.index("Summary\n=======")
    return text[start : text.index("\n\n\n", start)]


#: Row label of the strata table in defaults.rst -> the archive stratum it quotes.
HX_STRATA_ROWS = {
    "Outdoor coil, condensing": "outdoor_coil|fin_tube|condensing",
    "Outdoor coil, evaporating": "outdoor_coil|fin_tube|evaporating",
    "Plate condenser of air-to-water units": "water_condenser|bphe|condensing",
    "Coaxial source exchanger, condensing": "liquid_source_hx|water_to_air|coaxial|condensing",
    "Coaxial source exchanger, evaporating": "liquid_source_hx|water_to_air|coaxial|evaporating",
    "Water-to-air indoor coil, condensing": "indoor_coil|water_to_air|fin_tube|condensing",
}


def _hx_entry(stratum: str) -> dict:
    from tmhp.default_inputs import _artifact

    entry = _artifact("hx_approach_regression.json")["strata"][stratum]
    assert entry["meets_shipping_gate"] and entry["law"]["kind"] == "leaving_approach", stratum
    return entry


def _approach(stratum: str) -> str:
    return f"{_hx_entry(stratum)['law']['dT_out_K']:.2f} K"


def _size(stratum: str) -> tuple[int, int, int]:
    entry = _hx_entry(stratum)
    return entry["n"], entry["n_holdout_groups"], len(entry["manufacturers"])


def _hold_out_K(stratum: str, law: str = "ua_per_duty") -> str:
    """The error of a conductance proportional to the duty (or of another ``law``) for a product line held out of
    the fit."""
    import json

    regression = json.loads((REPO_ROOT / "validation/default_inputs/hx_approach/regression.json").read_text())
    return f"{regression['fits'][stratum]['candidates'][law]['group_holdout']['RMSE_K']:.1f} K"


def _assert_conductance_rows_state_the_shipped_defaults(table: str, a2a, a2w) -> None:
    """The heat-exchanger rows of the Summary and the table of the defaults state the rating-point LMTDs the
    constructors use (#311), the rule ``UA = hp_capacity / LMTD`` and the hold-out error of that rule."""
    from tmhp import GroundSourceHeatPump, GroundSourceHeatPumpBoiler, WaterSourceHeatPumpBoiler
    from tmhp.constants import c_w
    from tmhp.default_inputs import RATED_LMTD_DEFAULTS_K, WALL_INDOOR_STRATUM, _artifact

    def uses(model, name: str, stratum: str, conductance: str) -> str:
        """``name`` of ``model`` is the stratum's shipped LMTD, recorded with its rule and its checked nameplates, and
        the conductance ``conductance`` is ``hp_capacity`` over it; the value as the page prints it."""
        estimate = model.default_input_estimates[name]
        assert estimate.key == stratum and estimate.status == "shipped", (name, estimate.key)
        assert estimate.unit == "K" and estimate.value == RATED_LMTD_DEFAULTS_K[stratum] == getattr(model, name), name
        assert estimate.assumptions[0].startswith("UA = hp_capacity / LMTD"), name
        assert "rounded to 0.5 K" in estimate.assumptions[-1] and estimate.capacity_range_W == (5000.0, 16000.0), name
        assert getattr(model, conductance) == pytest.approx(model.hp_capacity / estimate.value, rel=1e-12), name
        return f"{estimate.value:.1f} K"

    cond, evap = "outdoor_coil|fin_tube|condensing", "outdoor_coil|fin_tube|evaporating"
    condensing = uses(a2a, "LMTD_ou_cond_rated", cond, "UA_ou_rated")
    evaporating = uses(a2a, "LMTD_ou_evap_rated", evap, "UA_ou_evap_rated")
    assert uses(a2w, "LMTD_ou_rated", evap, "UA_ou_rated") == evaporating
    wall = uses(a2a, "LMTD_iu_rated", WALL_INDOOR_STRATUM, "UA_iu_rated")
    water_to_air = "indoor_coil|water_to_air|fin_tube|condensing"
    gshp = GroundSourceHeatPump()
    water_air = uses(gshp, "LMTD_iu_rated", water_to_air, "UA_iu_rated")
    liquid_c = "liquid_source_hx|water_to_air|coaxial|condensing"
    liquid_e = "liquid_source_hx|water_to_air|coaxial|evaporating"
    source_c = uses(gshp, "LMTD_ground_cond_rated", liquid_c, "UA_ground_rated")
    source_e = uses(gshp, "LMTD_ground_evap_rated", liquid_e, "UA_ground_evap_rated")
    assert uses(GroundSourceHeatPumpBoiler(), "LMTD_ground_rated", liquid_e, "UA_ground") == source_e
    assert uses(WaterSourceHeatPumpBoiler(), "LMTD_water_rated", liquid_e, "UA_water") == source_e
    plate = "water_condenser|bphe|condensing"
    tank = uses(a2w, "LMTD_tank_hx_rated", plate, "UA_tank_hx")
    assert a2w.m_dot_w_rated == pytest.approx(a2w.hp_capacity / (c_w * a2w.dT_w_rated))

    # The Summary: the value, and what a conductance proportional to the duty misses for a product line held out.
    def both(first: str, second: str, one: str, other: str) -> list[str]:
        return [
            f"Rating-point LMTD {one} as a condenser, {other} as an evaporator",
            f"{_hold_out_K(first)} and {_hold_out_K(second)} in the saturation temperature",
        ]

    assert _defaults_cells(table, "Outdoor coil") == both(cond, evap, condensing, evaporating)
    assert _defaults_cells(table, "Source or loop exchanger") == both(liquid_c, liquid_e, source_c, source_e)
    assert _defaults_cells(table, "Indoor coil, GSHP") == [
        f"Rating-point LMTD {water_air}",
        f"{_hold_out_K(water_to_air)} in the saturation temperature",
    ]
    assert _defaults_cells(table, "Plate condenser of a boiler") == [
        f"Rating-point LMTD {tank} at a water rise of {a2w.dT_w_rated:g} K",
        f"{_hold_out_K(plate)} in the saturation temperature",
    ]
    # The archive issues no value for wall-mounted indoor coils, and the row says the value is not the data's.
    assert not _artifact("hx_approach_regression.json")["strata"][WALL_INDOOR_STRATUM]["meets_shipping_gate"]
    assert _defaults_cells(table, "Indoor coil, ASHP") == [
        f"Rating-point LMTD {wall}",
        "Unknown: the value is not derived from data",
    ]

    # The table of the defaults: the input of each class and its value.
    text = _read(DEFAULTS_PAGE)
    start = text.index(".. list-table:: Default rating-point LMTD (:data:`tmhp.default_inputs.RATED_LMTD_DEFAULTS_K`)")
    lmtds = text[start : text.index("\n\nAn 8 kW ASHP therefore", start)]
    rows = {
        "Outdoor coil, condensing": ("ASHP ``LMTD_ou_cond_rated``", condensing),
        "Outdoor coil, evaporating": ("ASHP ``LMTD_ou_evap_rated``, ASHPB ``LMTD_ou_rated``", evaporating),
        "Wall-mounted indoor coil": ("ASHP ``LMTD_iu_rated``", wall),
        "Water-to-air indoor coil": ("GSHP ``LMTD_iu_rated``", water_air),
        "Plate condenser": ("``LMTD_tank_hx_rated`` of the three boilers", tank),
        "Coaxial source exchanger, condensing": ("GSHP ``LMTD_ground_cond_rated``", source_c),
        "Coaxial source exchanger, evaporating": (
            "GSHP ``LMTD_ground_evap_rated``, GSHPB ``LMTD_ground_rated``, WSHPB ``LMTD_water_rated``",
            source_e,
        ),
    }
    assert len(rows) == len(RATED_LMTD_DEFAULTS_K) == lmtds.count("* - ") - 1
    for label, cells in rows.items():
        assert _defaults_cells(lmtds, label) == list(cells), label

    # Where the values come from, as the estimates record it: the earlier default conductance over the checked
    # nameplates, rounded, and the wall coil's fixed ratio.
    record = a2a.default_input_estimates["LMTD_ou_cond_rated"]
    low, high = (edge / 1000 for edge in record.capacity_range_W)
    rounding = re.search(r"rounded to (\S+ K)", record.assumptions[-1]).group(1)
    wall_note = a2a.default_input_estimates["LMTD_iu_rated"].assumptions[-1]
    ratio = re.search(r"UA = (\S+ W/K per watt of nameplate)", wall_note).group(1)
    flat = re.sub(r"\s+", " ", text)
    for sentence in (
        f"(for an LMTD, outside {low:g} to {high:g} kW)",
        f"The default conductance of earlier releases at {low:g} to {high:g} kW, as ``hp_capacity / UA`` rounded to "
        f"{rounding}.",
        f"Each is the default conductance of earlier releases for {low:g} to {high:g} kW, written as "
        f"``hp_capacity / UA`` and rounded to {rounding}.",
        f"so ``LMTD_iu_rated`` is the fixed ratio of earlier releases, {ratio}, as an LMTD.",
    ):
        assert sentence in flat, sentence


def test_defaults_page_states_the_bias_of_the_comparison(points: pd.DataFrame) -> None:
    """The COP bias the page gives for each family, beside that of the earlier conductances, is the comparison's."""
    ashp, ashpb = (_signed(_stats(points[select(points)])[1]).replace("-", "−") for select in (_daikin, _ashpb))
    flat = re.sub(r"\s+", " ", _read(DEFAULTS_PAGE))
    assert re.search(
        rf"a COP bias of {re.escape(ashp)} % where it was −\d\.\d %, and the ASHPB bias moves from \+\d\.\d % to "
        rf"{re.escape(ashpb)} %\.",
        flat,
    ), (ashp, ashpb)


def test_defaults_conductance_strata_and_holdout_tables_match_the_archive() -> None:
    """The strata table quotes the packaged archive; the hold-out table quotes the archive's regression.json."""
    import json

    text = _read("docs/source/validation/defaults.rst")
    start = text.index(".. list-table:: The strata the default LMTDs come from")
    strata = text[start : text.index("The 59 sources are", start)]
    for label, stratum in HX_STRATA_ROWS.items():
        entry = _hx_entry(stratum)
        leave, itd = entry["band_p10_p50_p90"]["leave_K"], entry["band_p10_p50_p90"]["ITD_K"]
        cells = [c.strip() for c in re.sub(r"\s+", " ", _list_table_row(strata, label)).split(" - ")[1:]]
        n, g, m = _size(stratum)
        assert cells[1:] == [
            f"{n} / {g} / {m}",
            f"{leave[1]:.2f} K ({leave[0]:.1f}–{leave[2]:.1f})",
            f"{itd[1]:.1f} K",
        ], (label, cells)

    regression = json.loads((REPO_ROOT / "validation/default_inputs/hx_approach/regression.json").read_text())
    start = text.index(".. list-table:: Product-line hold-out error")
    holdout = text[start : text.index("The leaving approach wins", start)]
    holdout_rows = {
        "Outdoor coil, condensing": "outdoor_coil|fin_tube|condensing",
        "Outdoor coil, evaporating": "outdoor_coil|fin_tube|evaporating",
        "Plate condenser of air-to-water units": "water_condenser|bphe|condensing",
        "Coaxial source exchanger, evaporating": "liquid_source_hx|water_to_air|coaxial|evaporating",
        "Coaxial source exchanger, condensing": "liquid_source_hx|water_to_air|coaxial|condensing",
        "Water-to-air indoor coil, condensing": "indoor_coil|water_to_air|fin_tube|condensing",
    }
    for label, stratum in holdout_rows.items():
        candidates = regression["fits"][stratum]["candidates"]
        cells = [c.strip() for c in re.sub(r"\s+", " ", _list_table_row(holdout, label)).split(" - ")[1:]]
        expected = [
            f"{candidates[k]['group_holdout']['RMSE_K']:.2f} K" for k in ("leaving_approach", "ua_per_duty", "itd")
        ]
        assert cells == expected, (label, cells)
    # The packaged archive is the release regression.json was built for.
    from tmhp.default_inputs import _artifact

    assert _artifact("hx_approach_regression.json")["data_sha256"] == regression["data_sha256"]


def test_defaults_example_table_matches_the_constructors() -> None:
    """Every cell of the table for one machine is what the constructor of that column gives."""
    from tmhp import (
        AirSourceHeatPump,
        AirSourceHeatPumpBoiler,
        GroundSourceHeatPump,
        GroundSourceHeatPumpBoiler,
        WaterSourceHeatPumpBoiler,
    )
    from tmhp.compressor_efficiency import DOMAIN
    from tmhp.compressor_envelope import default_rps_max
    from tmhp.default_inputs import estimate_displacement

    text = _read(DEFAULTS_PAGE)
    start = text.index(".. list-table:: The sizes these rules give a machine of 8 kW with R32")
    table = text[start : text.index("``model.default_input_estimates`` holds the same record", start)]
    ashp, ashpb, gshp, gshpb, wshpb = (
        cls(hp_capacity=8000.0, ref="R32")
        for cls in (
            AirSourceHeatPump,
            AirSourceHeatPumpBoiler,
            GroundSourceHeatPump,
            GroundSourceHeatPumpBoiler,
            WaterSourceHeatPumpBoiler,
        )
    )
    assert gshpb.UA_ground == wshpb.UA_water and gshpb.UA_tank_hx == wshpb.UA_tank_hx
    rows = {
        "Outdoor coil, condensing [W/K]": (".0f", ashp.UA_ou_rated, None, None, None),
        "Outdoor coil, evaporating [W/K]": (".0f", ashp.UA_ou_evap_rated, ashpb.UA_ou_rated, None, None),
        "Indoor coil [W/K]": (".0f", ashp.UA_iu_rated, None, gshp.UA_iu_rated, None),
        "Source or loop exchanger, condensing [W/K]": (".0f", None, None, gshp.UA_ground_rated, None),
        "Source or loop exchanger, evaporating [W/K]": (
            ".0f",
            None,
            None,
            gshp.UA_ground_evap_rated,
            gshpb.UA_ground,
        ),
        "Plate condenser [W/K]": (".0f", None, ashpb.UA_tank_hx, None, gshpb.UA_tank_hx),
        "Displacement [cm³/rev]": (".2f", *(1e6 * m.V_cmp_ref for m in (ashp, ashpb, gshp, gshpb))),
        "Outdoor airflow [m³/s]": (".3f", ashp.dV_ou_fan_a_rated, ashpb.dV_fan_a_rated, None, None),
        "Indoor airflow [m³/s]": (".3f", ashp.dV_iu_fan_a_rated, None, gshp.dV_iu_fan_a_rated, None),
    }
    for label, (digits, *values) in rows.items():
        expected = ["–" if value is None else format(value, digits) for value in values]
        assert _defaults_cells(table, label) == expected, label
    assert _defaults_cells(table, "Rated compressor speed [rev/s]") == [
        *(f"{m.rps_rated:.1f}" for m in (ashp, ashpb, gshp)),
        f"{gshpb.rps_rated:.1f}, {wshpb.rps_rated:.1f}",
    ]
    for model in (ashp, ashpb, gshp, gshpb, wshpb):
        assert model.V_cmp_ref == estimate_displacement(8000.0, "R32").value
        assert DOMAIN.rps_range[0] <= model.rps_rated <= DOMAIN.rps_range[1]
        assert model.rps_max == default_rps_max(model.rps_rated)

    # A GSHPB is rated fast, and fastest with R134a.
    warm = GroundSourceHeatPumpBoiler(hp_capacity=8000.0, ref="R134a").rps_rated
    flat = _flat(DEFAULTS_PAGE)
    assert f"{gshpb.rps_rated:.1f} rev/s in the table above and {warm:.1f} with R134a" in flat

    # The case that explains the rule: the outdoor coil of an 8 kW ASHP cooling at its rating point.
    import math

    from tmhp.constants import c_a
    from tmhp.default_inputs import hx_duty_per_nameplate

    stratum = "outdoor_coil|fin_tube|condensing"
    capacity_rate = c_a * 101_325 / (287.05 * 308.15) * ashp.dV_ou_fan_a_rated
    duty = 8000.0 * hx_duty_per_nameplate(stratum, "cooling")
    leaving = 35.0 + duty / capacity_rate
    condensing = 35.0 + duty / (capacity_rate * (1.0 - math.exp(-ashp.UA_ou_rated / capacity_rate)))
    assert (
        f"An 8 kW ASHP therefore has an outdoor coil of {ashp.UA_ou_rated:.0f} W/K for cooling. At its rating point "
        f"air enters that coil at 35 °C and leaves it at {leaving:.0f} °C, and the refrigerant condenses at "
        f"{condensing:.0f} °C."
    ) in flat
    solved = ashp.analyze_steady(8000.0, 35.0, 27.0)
    assert solved["T_ref_cond_sat_v [°C]"] == pytest.approx(condensing, abs=0.2)
    mean = duty / ashp.UA_ou_rated
    assert mean == pytest.approx(duty / 8000.0 * ashp.LMTD_ou_cond_rated)
    assert (
        f"the outdoor coil above rejects {duty / 8000.0:.2f} W per watt of nameplate, at a mean difference of "
        f"{mean:.1f} K."
    ) in flat


def test_defaults_figures_draw_the_packaged_archives() -> None:
    """The three figures of the page hold the laws the constructors use and the units those laws rest on."""
    from tmhp.default_inputs import (
        DEFAULT_DISPLACEMENT_BASIS,
        _artifact,
        estimate_displacement,
        estimate_max_airflow,
    )

    flat = _flat(DEFAULTS_PAGE)

    # The leaving approach: the percentiles are those of the packaged archive, and the tick is the median.
    data = _figure("hx-approach")
    assert len(data["rows"]) == len(HX_STRATA_ROWS)
    bars = [(row["segments"][0]["from"], row["marks"][0]["at"], row["segments"][0]["to"]) for row in data["rows"]]
    archive = [
        tuple(round(value, 3) for value in _hx_entry(stratum)["band_p10_p50_p90"]["leave_K"])
        for stratum in HX_STRATA_ROWS.values()
    ]
    assert sorted(bars) == sorted(archive)
    assert sorted(row["text"] for row in data["rows"]) == sorted(map(_approach, HX_STRATA_ROWS.values()))
    # How the median is taken: each product line once, against the plain median of the same points.
    outdoor = "outdoor_coil|fin_tube|condensing"
    points = pd.read_csv(REPO_ROOT / "validation/default_inputs/hx_approach/measurements.csv")
    plain = points[points.eligible & (points.stratum == outdoor)].leave_K
    assert (
        f"Over all {len(plain)} points of condensing outdoor coils the plain median is {plain.median():.2f} K" in flat
    )
    assert f"with each line counted once it is {_approach(outdoor)}, and that is the one the default came from" in flat
    low, _, high = _hx_entry(outdoor)["band_p10_p50_p90"]["leave_K"]
    assert f"condense about {high - low:.0f} K apart" in flat

    # The displacement: the default for each refrigerant and the compressors of the fit.
    basis = _artifact("compressor_displacement_regression.json")["bases"][DEFAULT_DISPLACEMENT_BASIS]
    data = _figure("displacement-per-kw")
    per_kw = {row["name"]: row["marks"][0]["at"] for row in data["rows"]}
    for refrigerant, value in per_kw.items():
        assert value == pytest.approx(estimate_displacement(8000.0, refrigerant).value * 1e6 / 8, abs=5e-4)
    assert sum(row[2] for row in data["table"]["rows"]) == basis["n"]
    assert f"the {basis['n']} catalogue compressors behind it" in flat
    summary = _defaults_cells(_summary_table(_read(DEFAULTS_PAGE)), "Compressor displacement")
    assert summary == [
        f"{per_kw['R32']:.2f} cm³/rev per kilowatt with R32, {per_kw['R290']:.2f} with R290",
        f"{basis['nested_family_cv']['MAPE_pct']:.1f} % for a compressor of another family",
    ]
    by = [basis[f"nested_{group}_cv"]["MAPE_pct"] for group in ("family", "manufacturer", "refrigerant")]
    assert f"printed displacement is missed by {by[0]:.1f}, {by[1]:.1f} and {by[2]:.1f} %" in flat
    condition = basis["reference_condition"]
    assert f"{condition['T_evap_C']:g} / {condition['T_cond_C']:g} °C" in flat
    assert f"the catalogues agree on it: {basis['eta_vol_rps']:.1f} rev/s" in flat
    rows = pd.read_csv(REPO_ROOT / "validation/default_inputs/compressor_displacement/measurements.csv")
    usable = rows[rows.eligible]
    others = usable[usable.basis != DEFAULT_DISPLACEMENT_BASIS]
    assert len(usable) - len(others) == basis["n"] and set(others.basis) == {"rotary_single_fixed_50Hz"}
    assert f"The archive holds {len(usable)} usable rows; the other {len(others)} are fixed-speed" in flat

    # The airflows: the line is the law the constructor calls, and every eligible unit is a point.
    data = _figure("fan-airflow")
    kinds = [("cooling", "outdoor", "single_split"), ("cooling", "indoor", "wall_mounted")]
    kinds += [("cooling", "indoor", "water_to_air"), ("heating", "outdoor", "air_to_water")]
    assert data["choices"][0]["options"] == [row[0] for row in data["table"]["rows"]]
    strata = _artifact("fan_airflow_regression.json")["strata"]
    for option, (mode, side, kind) in enumerate(kinds):
        units, line = (item for item in data["series"] if item["when"] == [option])
        assert len(units["x"]) == strata[f"airflow|{mode}|{side}|{kind}"]["n"]
        for x, y in zip(line["x"], line["y"], strict=True):
            assert y == pytest.approx(
                estimate_max_airflow(1000 * x, side=side, product=kind, mode=mode).value, abs=2e-4
            )
    errors = [entry["nested_family_cv"]["MAPE_pct"] for entry in strata.values() if "nested_family_cv" in entry]
    assert f"A product of another family lies {min(errors):.0f} to {max(errors):.0f} % from the line" in flat
    by_maker = strata["airflow|heating|outdoor|air_to_water"]["manufacturer_holdout_bias_pct"].values()
    assert f"is missed by -{abs(min(by_maker)):.0f} % to +{max(by_maker):.0f} %" in flat
    summary = _summary_table(_read(DEFAULTS_PAGE))
    for label, (first, second) in {
        "Rated outdoor airflow": ("cooling|outdoor|single_split", "heating|outdoor|air_to_water"),
        "Rated indoor airflow": ("cooling|indoor|wall_mounted", "cooling|indoor|water_to_air"),
    }.items():
        rule, error = _defaults_cells(summary, label)
        pair = [strata[f"airflow|{key}"] for key in (first, second)]
        for entry in pair:
            law = entry["selected_law"]
            assert law["kind"] == "linear" and f"``{law['a']:.4f}·Q + {law['b']:.4f}`` m³/s" in rule
        missed = [f"{entry['nested_family_cv']['MAPE_pct']:.1f} %" for entry in pair]
        assert error == f"{missed[0]} and {missed[1]} for a product of another family"


def test_defaults_summary_states_the_shipped_rules() -> None:
    """The Summary and the source table under it state each shipped value."""
    import json

    from tmhp import AirSourceHeatPump, AirSourceHeatPumpBoiler
    from tmhp.compressor_efficiency import COEFFICIENT_VERSION
    from tmhp.compressor_envelope import default_rps_max
    from tmhp.default_inputs import DEFAULT_DISPLACEMENT_BASIS, _artifact

    text = _read(DEFAULTS_PAGE)
    table = _summary_table(text)
    start = text.index(".. dropdown:: Source and archive of each rule")
    sources = text[start : text.index("An archive named", start)]
    a2a = AirSourceHeatPump(hp_capacity=5000.0, ref="R32")
    a2w = AirSourceHeatPumpBoiler(hp_capacity=9000.0, ref="R32")

    _assert_conductance_rows_state_the_shipped_defaults(table, a2a, a2w)

    basis = _artifact("compressor_displacement_regression.json")["bases"][DEFAULT_DISPLACEMENT_BASIS]
    displacement = _defaults_cells(sources, "Displacement")[0]
    assert f"{basis['n']} catalogue rows" in displacement and f"{basis['n_families']} families" in displacement

    efficiency = " ".join(_defaults_cells(sources, "Compressor efficiency"))
    archive = json.loads((DEFAULTS_ARCHIVE / "coefficients.json").read_text())
    assert archive["compressor"].startswith("46 cm3/rev R290 scroll")
    low, high = archive["domain"]["N_rps"]
    assert f"{archive['points']} measured points of a 46 cm³/rev R290 scroll at {low:g} to {high:g} rev/s" in (
        efficiency
    )
    cv = {name: archive["maps"][name]["cv_rmse"] for name in ("eta_v", "eta_ov", "f_loss")}
    assert (
        f"{archive['cv']['folds']}-fold cross-validated RMSE {cv['eta_v']:.4f} (:math:`\\eta_v`), "
        f"{cv['eta_ov']:.4f} (:math:`\\eta_{{ov}}`) and {cv['f_loss']:.4f} (:math:`f_{{loss}}`)"
    ) in efficiency
    assert "power of compressor and inverter together" in efficiency
    assert archive["power_basis"].startswith("compressor + inverter")
    assert f"``validation/coefficients/{COEFFICIENT_VERSION}/``" in efficiency
    assert _defaults_cells(table, "Compressor efficiency")[1] == (
        f"{cv['eta_ov']:.3f} in the overall efficiency, for the compressor measured"
    )

    assert a2a.rps_min == a2w.rps_min
    assert [default_rps_max(rated) for rated in (40.0, 80.0, 100.0)] == [120.0, 120.0, 150.0]
    assert _defaults_cells(table, "Compressor speed range")[0] == (
        f"{a2w.rps_min:g} to {default_rps_max(a2w.rps_rated):g} rev/s; the ceiling is 1.5 times the rated speed "
        "where that is higher"
    )
    assert f"lie outside the efficiency data, {low:g} to {high:g} rev/s" in " ".join(
        _defaults_cells(sources, "Compressor speed range")
    )
    assert a2w.rps_min < low and default_rps_max(a2w.rps_rated) > high
    assert a2a.PR_cycle_max == a2w.PR_cycle_max
    assert _defaults_cells(table, "Pressure ratio")[0] == f"At most {a2a.PR_cycle_max:g}"

    # The page names the default version where it says how to regenerate it; neither it nor the maps' page links
    # anything private or names a removed model.
    page = _flat(DEFAULTS_PAGE)
    assert f"The default compressor maps are version ``{COEFFICIENT_VERSION}``" in page
    page += " " + _flat(MAPS_PAGE)
    assert "notion" not in page.lower()
    for removed in (
        "compressor_efficiency_legacy",
        "default_displacement",
        "ETA_ISEN_MIN",
        "FittedEfficiency",
        "rotary_speed_variant",
        "shao_informed",
        "ossorio_anchored",
        "CompressorSpec",
        "rotary_twin_inverter",
    ):
        assert removed not in page, removed


def test_scope_page_gives_the_error_of_each_air_source_family(points: pd.DataFrame) -> None:
    """The table at the head of *What has been compared with data*: the units, the bias and the mean absolute error."""
    from tmhp.compressor_efficiency import MAP_DOMAIN

    text = _read("docs/source/concepts/scope-and-limits.rst")
    slowest, fastest = MAP_DOMAIN["N_rps"]
    assert f"Every speed below {slowest:g} or above {fastest:g} rev/s lies outside the data" in re.sub(
        r"\s+", " ", text
    )
    for label, select in (("ASHPB (air-to-water)", _ashpb), ("ASHP (air-to-air)", _daikin)):
        rows = points[select(points)]
        mape, bias, *_ = _stats(rows)
        cells = [cell.strip() for cell in re.sub(r"\s+", " ", _list_table_row(text, label)).split(" - ")[1:]]
        assert cells == [str(rows.slug.nunique()), f"{_signed(bias)} %".replace("-", "−"), f"{mape:.1f} %"], label


def test_scope_page_states_the_high_lift_gate_as_the_results_have_it(points: pd.DataFrame) -> None:
    """The gate table and the reported injection points are the committed results, row for row.

    Every gate point is scored now, and all three are inside the tolerance. The solved points are re-solved to
    check that each delivers the duty below the ceiling and lies inside the data of the maps.
    """
    from validation.gate.evaluate import catalogue_point, load_gate
    from validation.parity.run import _build_model, _run_point

    from tmhp.compressor_efficiency import MAP_DOMAIN

    text = _read("docs/source/concepts/scope-and-limits.rst")
    start = text.index("High lift: hot water in cold weather")
    assert text[:start].rstrip().endswith(".. _high-lift-deficit:")  # other pages link to the label
    section = text[start : text.index("Simplified: computed, but approximately", start)]
    flat = re.sub(r"\s+", " ", section)
    gate = load_gate()
    tolerance = gate["gate"]["tolerance_rel"]

    def stored(entry):
        catalog, point = catalogue_point(entry)
        row = pd.read_csv(RESULTS / f"{catalog.slug}.csv").set_index("point_id").loc[point.id]
        return catalog, point, row

    within, outside, differences = [], [], []
    for entry in gate["gate"]["catalogue_points"]:
        catalog, point, row = stored(entry)
        assert not catalog.injected and catalog.published_inputs["compressor_type"] == "rotary"
        assert row.usable, catalog.name  # every gate point is scored
        model = _build_model(catalog)
        solved = _run_point(model, catalog, point)
        assert solved["capacity_clamped"] is None and solved["cmp_rpm [rpm]"] / 60.0 < model.rps_max
        assert not solved["efficiency_extrapolated"], catalog.name  # inside the data of the maps
        label = f"{catalog.name} ({catalog.refrigerant}, {catalog.nominal_capacity_kW:g} kW)"
        cells = [c.strip() for c in re.sub(r"\s+", " ", _list_table_row(section, label)).split(" - ")[1:]]
        difference = row.cop_pred / row.cop_target - 1
        differences.append(difference)
        (within if abs(difference) <= tolerance else outside).append(catalog.name)
        assert cells == [
            f"{row.cop_target:.2f}",
            f"{row.cop_pred:.3f}",
            f"{100 * difference:+.1f} %".replace("-", "−"),
            f"pressure ratio {row.pr_cmp:.1f}, {row.rps:.0f} rev/s, overall efficiency {row.eta_ov:.3f}",
        ], (catalog.name, cells)
    assert len(within) == 3 and outside == []
    assert "With the defaults all three points are within it" in flat
    assert "WH-UQ09HE8 is the closest to the tolerance, and the gate is met as it is written" in flat
    assert "All three deliver the published duty below the 120 rev/s ceiling" in flat
    assert "``efficiency_extrapolated`` is false at each" in flat
    top_pr, top_t = max(MAP_DOMAIN["hull_PR_Te"])
    assert f"reach a pressure ratio of {top_pr:.2f} at an evaporating temperature of −{abs(top_t):.0f} °C" in flat
    below = sorted(-100 * d for d in differences)
    assert (
        f"gives three machines with a single-stage compressor a COP {below[0]:.0f} to {below[-1]:.0f} % below their "
        "catalogues"
    ) in flat

    injection = gate["reported"]["vapour_injection"]["catalogue_points"]
    by_unit: dict[str, list[str]] = {}
    shortfalls: dict[str, list[float]] = {}
    for entry in injection:
        catalog, _, row = stored(entry)
        size = f"{catalog.nominal_capacity_kW:g} kW"
        by_unit.setdefault(size, []).append(f"{100 * (row.cop_pred / row.cop_target - 1):+.1f}".replace("-", "−"))
        shortfalls.setdefault(size, []).append(-100 * (row.cop_pred / row.cop_target - 1))
    for size, (w55, w65) in by_unit.items():
        assert f"{w55} and {w65} % at {size}" in flat, (size, w55, w65)
    # Since the frost correction at the evaporating temperature (#280) the 16 kW machine is no longer
    # under-predicted, and with the rating-point LMTD defaults (#311) it runs above its catalogue at both points:
    # "the 9 and 12 kW units below and the 16 kW one up to 1.1 % above".
    assert min(shortfalls["9 kW"] + shortfalls["12 kW"]) > 0
    assert max(shortfalls["16 kW"]) < 0
    above = -min(shortfalls["16 kW"])
    deepest = max(max(s) for s in shortfalls.values())
    assert deepest == max(shortfalls["9 kW"])
    assert (
        f"a machine with injection runs from {deepest:.0f} % below its catalogue (9 kW) to {above:.1f} % above it "
        "(16 kW) at these points"
    ) in flat
    refused = re.sub(r"\s+", " ", text[text.index("Refused: outside the models") :])
    assert (
        f"run up to {deepest:.0f} % below their catalogues at A−7/W55 and A−7/W65, the 9 and 12 kW units below "
        f"and the 16 kW one up to {above:.1f} % above"
    ) in refused

    ashpb = points[_ashpb(points)]
    single = ashpb[~_injected(ashpb)]
    cold = single[single.t_source_C == -7.0]
    mape, bias, evaluated, _ = _stats(cold)
    assert f"the {evaluated} points evaluated at −7 °C run {_signed(bias).replace('-', '−')} % on average" in flat
    assert f"run {_signed(_stats(ashpb[_injected(ashpb)])[1]).replace('-', '−')} % on average and the six" in flat
    assert f"without injection {_signed(_stats(single)[1]).replace('-', '−')} %" in flat


def test_defaults_air_to_water_airflow_law_matches_the_packaged_stratum() -> None:
    """The law, the size of its data and its hold-out error, as the table and the Summary state them."""
    from tmhp.default_inputs import _artifact

    entry = _artifact("fan_airflow_regression.json")["strata"]["airflow|heating|outdoor|air_to_water"]
    law = entry["selected_law"]
    formula = {
        "power": f"``{law['a']:.4f}·Q^{law.get('b', 0):.3f}``",
        "linear": f"``{law['a']:.4f}·Q + {law.get('b', 0):.4f}``",
        "proportional": f"``{law['a']:.4f}·Q``",
    }[law["kind"]]
    low, high = (value / 1000.0 for value in entry["capacity_range_W"])
    text = _read("docs/source/validation/defaults.rst")
    start = text.index(".. list-table:: Catalogue airflow laws the constructors use")
    table = text[start : text.index("The duty is the one the nameplate names", start)]
    row = re.sub(r"\s+", " ", _list_table_row(table, "ASHPB outdoor, heating-rated"))
    cells = [cell.strip() for cell in row.split(" - ")[1:]]
    assert cells == [
        formula,
        f"{entry['n']} / {entry['n_families']} / {len(entry['manufacturers'])}",
        f"{low:.1f}–{high:.1f}",
        f"{entry['nested_family_cv']['MAPE_pct']:.1f} %",
    ], cells
    rule, error = _defaults_cells(_summary_table(text), "Rated outdoor airflow")
    assert f"ASHPB: {formula} m³/s" in rule
    assert f"and {entry['nested_family_cv']['MAPE_pct']:.1f} % for a product of another family" in error
    assert entry.get("status", "shipped") == "shipped"
    # The scatter the section states is the packaged hold-out error, by family and by manufacturer.
    section = re.sub(r"\s+", " ", text[text.index("The air-to-water outdoor stratum is the weakest") :])
    by_maker = entry["nested_manufacturer_cv"]
    biases = entry["manufacturer_holdout_bias_pct"].values()
    assert (
        f"{entry['n']} rows from {entry['n_families']} families and {len(entry['manufacturers'])} manufacturers"
        in section
    )
    assert f"({', '.join(entry['manufacturers'])})" in section
    assert f"misses by {by_maker['MAPE_pct']:.1f} % on average" in section
    assert f"between −{abs(min(biases)):.0f} % and +{max(biases):.0f} % by manufacturer" in section
    assert f"a family held out by {entry['nested_family_cv']['MAPE_pct']:.1f} %" in section


def test_defaults_ablation_table_matches_the_study(points: pd.DataFrame) -> None:
    """The description table quotes ``coefficient_ablation_parity.csv``, cell for cell.

    Since #274 a model takes no efficiencies of its own: the study runs the shipped compressor only.
    """
    from tmhp.compressor_efficiency import COEFFICIENT_VERSION

    ablation = pd.read_csv(ABLATION).set_index("variant")
    assert list(ablation.index) == ["defaults"]
    section = _maps_section("Does the map survive both tests?")
    flat = re.sub(r"\s+", " ", section)
    assert "The default compressor maps were run through both, with the model code these pages document" in flat
    assert "Neither half was used to fit the maps or to choose their axes." in flat
    for variant in ablation.index:
        # Plain cells: reStructuredText does not nest a literal inside bold, so the shipped row is not set in bold.
        row = re.sub(r"\s+", " ", _list_table_row(section, f"``{variant}``"))
        assert "**" not in row, variant
        cells = [cell.strip() for cell in row.split(" - ")[1:]]
        mape = ablation.at[variant, "MAPE_air_to_water_pct"]
        bias = ablation.at[variant, "bias_air_to_water_pct"]
        expected = [f"{mape:.1f} %", f"{_signed(bias)} %".replace("-", "−"), str(int(ablation.at[variant, "points"]))]
        assert cells[1:] == expected, f"{variant}: row {cells!r}, study says {expected!r}"
        if variant == "defaults":
            assert cells[0].startswith("what TMHP uses by default") and f"``{COEFFICIENT_VERSION}``" in cells[0]

    # The ``defaults`` row is the harness output the index page quotes, and the prose gives it to two decimals.
    mape, bias, evaluated, attempted = _stats(points[_ashpb(points)])
    assert ablation.at["defaults", "MAPE_air_to_water_pct"] == pytest.approx(mape)
    assert ablation.at["defaults", "bias_air_to_water_pct"] == pytest.approx(bias)
    assert int(ablation.at["defaults", "points"]) == int(points.usable.sum())
    ascii_flat = flat.replace("−", "-")
    assert f"The default maps come to {mape:.2f} % with a {bias:+.2f} % bias" in ascii_flat
    assert f"of the {attempted} points of the ten units, {evaluated} are evaluated with the defaults" in flat
    # One description on all ten units: the harness passes no compressor kind.
    assert set(points[_ashpb(points)].coefficient_version) == {COEFFICIENT_VERSION}
    assert "one compressor description on all ten units" in flat
    # "A point at which the model cannot deliver the catalogue's duty, or does not run, is not evaluated": the
    # unevaluated points of the ten units are short of the duty or off at an envelope limit (#357).
    unevaluated = points[_ashpb(points) & ~points.usable]
    assert len(unevaluated) == attempted - evaluated
    assert set(unevaluated.failure_reason) <= {
        "capacity_short",
        "discharge_temp_above_max",
        "condensing_temp_above_max",
    }
    assert "cannot deliver the catalogue's duty, or does not run, is not evaluated" in flat


DEFAULTS_PAGE = "docs/source/validation/defaults.rst"
MAPS_PAGE = "docs/source/validation/compressor-maps.rst"
DEFAULTS_ARCHIVE = REPO_ROOT / "validation" / "coefficients" / "ossorio-r290-2026-11-30"
#: The archive the shipped one replaced (#247): same data, all three maps cubic in ln PR. It keeps the description
#: of the source and the comparison of #218 that chose the axes (``comparison/``); the shipped README points to it.
EARLIER_ARCHIVE = REPO_ROOT / "validation" / "coefficients" / "ossorio-r290-te-2026-11-21"
TREND_VERDICT = REPO_ROOT / "validation" / "data" / "en14825_trend_verdict.csv"
TREND_POINTS = REPO_ROOT / "validation" / "data" / "en14825_trend_points.csv"
KEYMARK_SUMMARY = REPO_ROOT / "validation" / "data" / "keymark_en14825_summary.csv"
KEYMARK_GRADIENT = REPO_ROOT / "validation" / "data" / "keymark_en14825_gradient.csv"

_NUMBER_WORDS = (
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
)


def _defaults_section(title: str, underline: str = "-", page: str = DEFAULTS_PAGE) -> str:
    """The text of one section of a page (defaults.rst unless named), from its title to the next title of the same
    or a higher level."""
    text = _read(page)
    start = text.index(f"{title}\n{underline * len(title)}\n")
    levels = "=" if underline == "=" else "=-"
    following = re.search(rf"^[^\n]+\n[{levels}]{{3,}}\n", text[start + len(title) + 1 :], flags=re.MULTILINE)
    return text[start : start + len(title) + 1 + following.start()] if following else text[start:]


def _maps_section(title: str, underline: str = "-") -> str:
    """The text of one section of compressor-maps.rst, the page the compressor efficiency section of defaults.rst
    became; its title is the page title."""
    return _defaults_section(title, underline, MAPS_PAGE)


def _defaults_cells(table: str, label: str) -> list[str]:
    """The cells after the first of the list-table row whose first line is ``label``."""
    return [cell.strip() for cell in re.sub(r"\s+", " ", _list_table_row(table, label)).split(" - ")[1:]]


def test_defaults_page_names_the_archive_of_the_library() -> None:
    """The archive the page quotes is the one the library's constants were emitted from."""
    import json

    from tmhp.compressor_efficiency import COEFFICIENT_VERSION, MAP_COEFFICIENTS, MAP_DOMAIN

    assert DEFAULTS_ARCHIVE.name == COEFFICIENT_VERSION
    archive = json.loads((DEFAULTS_ARCHIVE / "coefficients.json").read_text())
    assert archive["version"] == COEFFICIENT_VERSION
    for name, coefficients in MAP_COEFFICIENTS.items():
        assert list(coefficients) == archive["maps"][name]["coefficients"], name
    assert [list(v) for v in MAP_DOMAIN["hull_PR_Te"]] == archive["domain"]["hull_PR_Te"]
    section = re.sub(r"\s+", " ", _maps_section("Compressor map fit and scores", "="))
    assert f"version ``{COEFFICIENT_VERSION}``" in section
    assert f"``validation/coefficients/{COEFFICIENT_VERSION}/``, and its README" in section


def test_defaults_compressor_maps_quote_the_archive_and_the_library() -> None:
    """The forms, the fit table and the definitions of the three quantities, as the archive and the library hold them."""
    import json

    from tmhp.compressor_efficiency import IDENTITY_SCALE

    archive = json.loads((DEFAULTS_ARCHIVE / "coefficients.json").read_text())
    maps = _maps_section("The maps")
    flat = re.sub(r"\s+", " ", maps)
    assert "the speed :math:`N` in rev/s and the evaporating saturation temperature :math:`T_e` in °C" in flat
    assert "no reference speed, no scale" in flat and "relative to the rated speed of the machine" in flat
    # Six terms for f_loss and the same six and T_e for eta_v, quadratic in PR; eight for eta_ov, cubic in ln PR
    # with T_e (#247). Each formula on the page is its map's terms as the archive records them.
    terms = {name: archive["maps"][name]["terms"] for name in ("eta_v", "eta_ov", "f_loss")}
    assert len(terms["f_loss"]) == 6 and terms["eta_v"] == [*terms["f_loss"], "T_e"]
    assert len(terms["eta_ov"]) == 8 and terms["eta_ov"][-1] == "T_e" and "ln PR" in terms["eta_ov"]
    as_math = {
        "1": "1",
        "PR": "PR",
        "PR^2": "PR^2",
        "N": "N",
        "N^2": "N^2",
        "N PR": r"PR\,N",
        "T_e": "T_e",
        "ln PR": "l",
        "(ln PR)^2": "l^2",
        "(ln PR)^3": "l^3",
        "N ln PR": r"l\,N",
    }
    for symbol, name in ((r"\eta_v", "eta_v"), (r"f_{loss}", "f_loss"), (r"\eta_{ov}", "eta_ov")):
        vector = r",\ ".join(as_math[t] for t in terms[name])
        assert f"{symbol} = c \\cdot [{vector}]" in flat, name
    assert r":math:`l = \ln PR`" in flat
    # Why this basis: the #247 comparison of the forms, fitted with the folds of the archive.
    forms = json.loads(
        (REPO_ROOT / "validation" / "compressor_maps" / "ossorio_te" / "form_compare" / "scores.json").read_text()
    )["scores"]
    before, quadratic = forms["current"], forms["pr_quadratic"]
    for name in ("eta_v", "f_loss"):
        assert quadratic[name]["cv_rmse"] == pytest.approx(archive["maps"][name]["cv_rmse"], abs=5e-5), name
        assert quadratic[name]["cv_rmse"] <= before[name]["cv_rmse"] and quadratic[name]["terms"] == len(terms[name])
    assert (
        f"cross-validated RMSE {quadratic['eta_v']['cv_rmse']:.4f} against {before['eta_v']['cv_rmse']:.4f} and "
        f"{quadratic['f_loss']['cv_rmse']:.4f} against {before['f_loss']['cv_rmse']:.4f} for a cubic in "
        r":math:`\ln PR`)"
    ) in flat
    ratio = quadratic["eta_ov"]["cv_rmse"] / before["eta_ov"]["cv_rmse"]
    assert f"has {ratio:.1f} times the cross-validated error" in flat
    assert f"fitted to the {archive['points']} points by least squares" in flat
    start = maps.index(".. list-table:: Fit of the maps")
    table = maps[start:]
    for label, name in ((":math:`\\eta_v`", "eta_v"), (":math:`\\eta_{ov}`", "eta_ov"), (":math:`f_{loss}`", "f_loss")):
        entry = archive["maps"][name]
        assert _defaults_cells(table, label) == [
            f"{entry['rmse']:.4f}",
            f"{entry['cv_rmse']:.4f}",
            f"{entry['max_abs_error']:.3f}",
        ], name
    assert f"{archive['cv']['folds']}-fold CV RMSE" in table

    # A model uses the three maps as they are, as the page says (#274).
    modelled = re.sub(r"\s+", " ", _maps_section("What is modelled, and where each loss sits"))
    assert (
        "A model uses the three maps as they are: :math:`\\eta_v` sets the mass flow, :math:`\\eta_{ov}` the "
        "electrical input and :math:`f_{loss}` the heat that leaves the shell"
    ) in modelled
    from tmhp.compressor_efficiency import map_eta_ov, map_eta_v, map_f_loss

    assert tuple(IDENTITY_SCALE.evaluate(4.0, 50.0, 273.15 - 5.0)) == (
        map_eta_v(4.0, 50.0, -5.0),
        map_eta_ov(4.0, 50.0, -5.0),
        map_f_loss(4.0, 50.0),
    )
    assert "the power at the **inverter input**" in modelled and "There is no separate drive model:" in modelled
    assert archive["power_basis"].startswith("compressor + inverter")
    assert archive["environment"]["fluid"] == "Propane"
    assert "with CoolProp (propane)" in modelled


def test_defaults_data_section_matches_the_archive() -> None:
    """Points, speeds, evaporating range, pages and the agreement with the author's values are the archive's."""
    import json

    archive = json.loads((DEFAULTS_ARCHIVE / "coefficients.json").read_text())
    raw_name = "ossorio_thesis_r290_134.csv"
    raw = pd.read_csv(DEFAULTS_ARCHIVE / raw_name)
    derived = pd.read_csv(DEFAULTS_ARCHIVE / "points.csv")
    flat = re.sub(r"\s+", " ", _maps_section("The data")).replace("−", "-")
    assert len(raw) == len(derived) == archive["points"]
    speeds = sorted(int(s) for s in raw.speed_rps.unique())
    listed = ", ".join(str(s) for s in speeds[:-1]) + f" and {speeds[-1]}"
    assert f"holds {len(raw)} measured points of a 46 cm³/rev R290 scroll compressor at {listed} rev/s" in flat
    low, high = archive["domain"]["T_evap_C"]
    assert (raw.Tevap_C.min(), raw.Tevap_C.max()) == (low, high)
    assert f"evaporating at {low:.1f} to {high:.1f} °C" in flat
    pages = f"PDF pp. {raw.source_pdf_page.min()}–{raw.source_pdf_page.max()}"
    assert pages in flat
    check = archive["check"]
    assert (
        f"agree with the author's tabulated values to {check['eta_v_vs_author_max_abs']:.3f} for :math:`\\eta_v` "
        f"and {check['eta_ov_vs_author_max_abs']:.3f} for :math:`\\eta_{{ov}}`"
    ) in flat
    assert "compressor_plus_inverter_power_W" in raw.columns and "compressor_power_W" in raw.columns
    # The shipped archive carries the data file of the earlier one and leaves the description of the source to its
    # README, which names the 133 points of the 2024 correlations.
    readme = re.sub(r"\s+", " ", (DEFAULTS_ARCHIVE / "README.md").read_text())
    assert f"described in the README of `{EARLIER_ARCHIVE.name}/`" in readme
    assert (DEFAULTS_ARCHIVE / raw_name).read_bytes() == (EARLIER_ARCHIVE / raw_name).read_bytes()
    earlier = re.sub(r"\s+", " ", (EARLIER_ARCHIVE / "README.md").read_text())
    assert "which reports 133 points" in earlier and "(133 points)" in flat
    assert "Every input of the fit is committed" in flat


def test_defaults_te_term_and_axis_comparison_quote_the_archive() -> None:
    """Why the T_e term, with each map in its own basis as the shipped archive scores it, and the comparison of #218
    that chose the axes, with the numbers of ``comparison/scores.json`` of the earlier archive that holds it."""
    import json

    import numpy as np
    from validation.compressor_maps.ossorio_te.fit import FOLDS, PR_BASIS, SEED, basis

    from tmhp.compressor_efficiency import map_eta_ov

    # The T_e table of the shipped README: each map refitted on its own basis without and with the term, scored with
    # the folds of fit.py (te_error_figures.py).
    points = pd.read_csv(DEFAULTS_ARCHIVE / "points.csv")
    folds = np.random.default_rng(SEED).permutation(len(points)) % FOLDS
    scores = {}
    for name in ("eta_ov", "eta_v", "f_loss"):
        y = points[name].to_numpy()
        for key, t_evap in (("without", None), ("with", points.T_evap_C)):
            design = basis(points.PR, points.N_rps, t_evap, PR_BASIS[name])
            residual = y - design @ np.linalg.lstsq(design, y, rcond=None)[0]
            held_out = np.empty_like(y)
            for k in range(FOLDS):
                train = folds != k
                held_out[~train] = design[~train] @ np.linalg.lstsq(design[train], y[train], rcond=None)[0]
            scores[name, key] = (float(np.sqrt(np.mean(residual**2))), float(np.sqrt(np.mean((y - held_out) ** 2))))
    readme = re.sub(r"\s+", " ", (DEFAULTS_ARCHIVE / "README.md").read_text())
    for name in ("eta_ov", "eta_v", "f_loss"):
        (rmse_a, cv_a), (rmse_b, cv_b) = scores[name, "without"], scores[name, "with"]
        assert f"| {name} | {rmse_a:.4f} / {rmse_b:.4f} |" in readme, name
        assert f"| {cv_a:.4f} / {cv_b:.4f} (" in readme, name
    # The shipped maps are the ones with the term for eta_v and eta_ov and the one without it for f_loss.
    archive = json.loads((DEFAULTS_ARCHIVE / "coefficients.json").read_text())
    for name, key in (("eta_ov", "with"), ("eta_v", "with"), ("f_loss", "without")):
        assert scores[name, key][1] == pytest.approx(archive["maps"][name]["cv_rmse"], rel=1e-9), name

    why = re.sub(r"\s+", " ", _maps_section("Why the evaporating temperature")).replace("−", "-")
    (eo_a, eo_b), (ev_a, ev_b) = ([scores[name, k][1] for k in ("without", "with")] for name in ("eta_ov", "eta_v"))
    assert (
        f"cross-validated RMSE falls from {eo_a:.3f} to {eo_b:.3f} for :math:`\\eta_{{ov}}` and from "
        f"{ev_a:.3f} to {ev_b:.3f} for :math:`\\eta_v`"
    ) in why
    # f_loss: "one changes its error by 0.0001", in-sample and cross-validated.
    for k in (0, 1):
        assert f"{scores['f_loss', 'without'][k] - scores['f_loss', 'with'][k]:.4f}" == "0.0001", k
    assert "one changes its error by 0.0001" in why
    # The 2024 correlation (the same tests) is described in the README of the earlier archive, which the shipped
    # one points to for the source.
    earlier = re.sub(r"\s+", " ", (EARLIER_ARCHIVE / "README.md").read_text())
    for phrase in ("(P_c + 6.70)/(P_e + 0.51)", "rises from 0.60 to 0.70 between T_e = -10 and 15 degrees C"):
        assert phrase in earlier, phrase
    assert "(P_c + 6.70)/(P_e + 0.51)" in why and "rises from 0.60 to 0.70" in why
    low, high = map_eta_ov(3.0, 70.0, -10.0), map_eta_ov(3.0, 70.0, 15.0)
    assert f"The map gives {low:.2f} and {high:.2f} there" in why

    # The comparison of #218 stays in the earlier archive; the shipped README and the page say where.
    assert f"That evidence stays in `{EARLIER_ARCHIVE.name}/comparison/`" in readme
    assert not (DEFAULTS_ARCHIVE / "comparison").exists()
    comparison = json.loads((EARLIER_ARCHIVE / "comparison" / "scores.json").read_text())
    measured = comparison["measured_r290"]["scores"]
    a, b = measured["a_pr_n"], measured["b_pr_n_te"]
    assert a["cv_fl"] == b["cv_fl"]  # f_loss carries no T_e term in either candidate
    section = _maps_section("The comparison that chose the axes")
    flat = re.sub(r"\s+", " ", section)
    assert f"``comparison/`` of ``{EARLIER_ARCHIVE.name}/``" in flat
    catalogue = comparison["catalogue_fit"]["results"]
    rows = {
        "PR–N quadratic of the 2024 correlations": "current_quadratic",
        "(a) PR–N": "a_pr_n",
        "(b) PR–N + :math:`T_e`, chosen": "b_pr_n_te",
        "(c) terminal + inverter": "c_terminal_inverter",
    }
    finals = []
    for label, key in rows.items():
        cells = _defaults_cells(section, label)
        fit = catalogue[key]
        stages = [fit["baseline"]["rmse"], fit["lambda_only"]["rmse"], fit["shape"]["rmse"]]
        finals.append(stages[-1])
        assert cells[1] == " / ".join(f"{v:.3f}" for v in stages), (label, cells)
        if key == "current_quadratic":
            grid = measured["current_quadratic_in_grid"]["eo"]
            assert cells[0] == f"{measured[key]['eo']:.3f} (inside its grid {grid:.3f})", cells
        else:
            assert cells[0] == f"{measured[key]['eo']:.3f} ({measured[key]['cv_eo']:.3f})", (label, cells)
    # The adopted candidate is the best on the measured compressor; the catalogue does not separate them.
    assert min(measured, key=lambda k: measured[k]["eo"]) == "b_pr_n_te"
    assert max(finals) - min(finals) <= 0.04 + 5e-4
    assert "All four end within 0.04 of each other" in flat
    levels = [catalogue[k][stage]["params"][0] for k in rows.values() for stage in ("lambda_only", "shape")]
    assert f"lifts :math:`\\lambda_{{ov}}` to {min(levels):.1f}–{max(levels):.1f}" in flat
    warnings_ = sorted(catalogue[k]["shape"]["eta_is_warnings"] for k in rows.values())
    assert f"at {warnings_[0]} or {warnings_[-1]} of the 50 rows" in flat and set(warnings_) == {15, 16}
    assert "An inference, not a result of the comparison" in flat
    assert "the calibration takes up gaps that are not the compressor's" in flat


def test_defaults_limits_quote_the_archive_and_the_library(summary: pd.DataFrame, points: pd.DataFrame) -> None:
    """The limits are stated with the numbers of the library and of the committed results."""
    from tmhp.compressor_efficiency import DOMAIN, map_eta_ov, map_eta_v

    flat = re.sub(r"\s+", " ", _maps_section("Limits"))
    for heading in (
        "**One R290 scroll for every machine.**",
        "**Uncalibrated, the defaults run low against the ASHP catalogues.**",
        "**Over-compression at a low pressure ratio.**",
        f"**Outside {DOMAIN.rps_range[0]:g}–{DOMAIN.rps_range[1]:g} rev/s the maps are extrapolated.**",
        "**The volumetric map passes one**",
    ):
        assert heading in flat, heading

    # The validation set the maps are applied to: rotaries and swings, scrolls only with injection.
    water = summary[(summary.model_class == "ASHPB") & (summary.status == "adopted")]
    air = summary[(summary.model_class == "ASHP") & (summary.status == "adopted")]
    assert set(air.compressor_type) == {"swing"} and int((water.compressor_type == "rotary").sum()) == 6
    assert set(water[water.compressor_type == "scroll"].injection) == {"vapor", "flash"}
    assert "to the rotary and swing compressors of most of the validation set" in flat

    # The uncalibrated biases, per family.
    a2w, a2a = _stats(points[_ashpb(points)])[1], _stats(points[_daikin(points)])[1]
    w, a = (_signed(v).replace("-", "−") for v in (a2w, a2a))
    assert f"a COP bias of {w} % for the ten ASHPB units and {a} % for the five ASHP units" in flat
    daikin = points[_daikin(points)]
    assert all(_stats(daikin[daikin["mode"] == m])[1] < 0 for m in ("cooling", "heating"))  # "cooling and heating"
    intro = re.sub(r"\s+", " ", _maps_section("Compressor map fit and scores", "="))
    assert f"bias of {w} % for the ASHPB units and {a} % for the" in intro
    concept = re.sub(r"\s+", " ", _read("docs/source/concepts/compressor-efficiency.rst"))
    assert f"{w} % for the ten scored air-to-water units (ASHPB) and {a} % for the five scored air-to-air" in concept

    # Over-compression: the map at a low and at a middle pressure ratio.
    low, mid = map_eta_ov(1.5, 70.0, 10.0), map_eta_ov(4.0, 70.0, 10.0)
    assert low < 0.7 * mid
    assert f":math:`\\eta_{{ov}}` is {low:.2f} at a pressure ratio of 1.5 against {mid:.2f} at 4" in flat
    assert "an inference about other machines: the archive holds no rotary data" in flat

    # Outside the speed range of the data.
    speeds = {n: map_eta_ov(3.0, n, 0.0) for n in (70.0, 30.0, 15.0, 110.0, 120.0)}
    assert (
        f"is {speeds[70.0]:.3f} at 70 rev/s, {speeds[30.0]:.3f} at 30 and {speeds[15.0]:.3f} at 15 rev/s, and "
        f"{speeds[110.0]:.3f} at 110 and {speeds[120.0]:.3f} at 120 rev/s"
    ) in flat

    # Above one: the volumetric map at a low lift and a warm evaporator.
    value = map_eta_v(1.5, 70.0, 20.0)
    assert value > 1.0 and f"({value:.3f} at a pressure ratio of 1.5, :math:`T_e` = 20 °C and 70 rev/s)" in flat


def test_an_explicit_displacement_is_rated_as_given() -> None:
    """A ``V_cmp_ref`` passed to the constructor is the displacement the machine is rated with.

    The six machines of the rated-speed table, each given 42 cm³/rev per 9 kW whatever the refrigerant (a
    displacement that is too large for R32 and too small for R290 and R134a): every one is constructible, the
    explicit displacement is kept, its rated speed is the one listed here, and it moves against the catalogue one
    as the displacement does.
    One machine, GSHP 4 kW R32, is then rated below the speed range of the efficiency data; none above it.
    """
    from tmhp import (
        AirSourceHeatPump,
        AirSourceHeatPumpBoiler,
        GroundSourceHeatPump,
        GroundSourceHeatPumpBoiler,
        WaterSourceHeatPumpBoiler,
    )
    from tmhp.compressor_efficiency import DOMAIN
    from tmhp.default_inputs import estimate_displacement
    from tmhp.reference_state import ReferenceStateError

    per_W = 42.0e-6 / 9000.0
    # Machine and the rated speed it gets with that displacement, to one decimal [rev/s].
    machines = (
        (AirSourceHeatPump, 4000.0, "R32", "31.0"),  # 30.9 at the 3 K superheat ASHP had before #357
        (AirSourceHeatPumpBoiler, 15000.0, "R290", "68.6"),
        (GroundSourceHeatPump, 4000.0, "R32", "25.6"),
        (GroundSourceHeatPumpBoiler, 8000.0, "R290", "79.6"),  # 79.8 at the 3 K superheat before #357
        (GroundSourceHeatPumpBoiler, 8000.0, "R134a", "109.7"),  # 110.0 before #357
        (WaterSourceHeatPumpBoiler, 8000.0, "R290", "60.7"),
    )
    n_low, n_high = DOMAIN.rps_range
    below, above, unbuildable = [], [], []
    for cls, capacity, ref, rated in machines:
        label = (cls.__name__, capacity, ref)
        try:
            given = cls(hp_capacity=capacity, ref=ref, V_cmp_ref=per_W * capacity)
        except ReferenceStateError:
            unbuildable.append(label)
            continue
        assert given.V_cmp_ref == per_W * capacity, label
        assert f"{given.rps_rated:.1f}" == rated, label
        catalogue = cls(hp_capacity=capacity, ref=ref)
        larger = given.V_cmp_ref > estimate_displacement(capacity, ref).value
        # The larger displacement reaches the rated duty at the lower speed.
        assert (given.rps_rated < catalogue.rps_rated) == larger, label
        if given.rps_rated < n_low:
            below.append(label)
        if given.rps_rated > n_high:
            above.append(label)
    assert (below, above, unbuildable) == ([(GroundSourceHeatPump.__name__, 4000.0, "R32")], [], [])


def _git_show(spec: str) -> str | None:
    """``git show <rev>:<path>`` in this checkout, or ``None`` where the history is not there (a shallow clone)."""
    try:
        done = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "show", spec], capture_output=True, text=True, check=False, timeout=60
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def test_defaults_trend_verdict_prose_matches_the_study() -> None:
    """Counts, medians, percentiles and speeds of the EN 14825 paragraphs are the committed study's."""
    from tmhp.compressor_efficiency import DOMAIN

    verdict = pd.read_csv(TREND_VERDICT)
    trend = pd.read_csv(TREND_POINTS)
    reference = pd.read_csv(KEYMARK_SUMMARY).set_index(["application", "point"])
    gradient = pd.read_csv(KEYMARK_GRADIENT).set_index("application")
    flat = re.sub(r"\s+", " ", _maps_section("Does the map survive both tests?"))
    key = ["application", "capacity_kW", "refrigerant", "oversizing"]

    def outside(variant: str) -> pd.DataFrame:
        """Per run and point: -1 below the certified p10, +1 above the p90, 0 inside."""
        cop = trend[trend.variant == variant].pivot_table(index=key, columns="point", values="cop")
        return _defaults_outside_band(cop)

    def by_application(mask: pd.Series) -> tuple[int, int]:
        counts = mask.groupby(level="application").sum()
        return int(counts.get("low", 0)), int(counts.get("medium", 0))

    by_variant = verdict.groupby("variant")
    assert sorted(by_variant.groups) == ["defaults"]  # the other descriptions are gone with #274
    assert (by_variant.size() == 30).all() and (by_variant.C1_shape.sum() == 30).all()
    shipped = verdict[verdict.variant == "defaults"]

    # Shape: the gradient criterion, for the default and for the descriptions it does not separate from it.
    assert int(shipped.C3_gradient.sum()) == 30 and "lands inside the certified p10–p90 in all thirty runs" in flat
    medians = shipped.groupby("application").gradient_DA.median()
    assert (
        f"median {medians['low']:.2f} modelled against {gradient.ratio_median['low']:.2f} certified for the "
        f"low-temperature application and {medians['medium']:.2f} against {gradient.ratio_median['medium']:.2f} for "
        "the medium-temperature one"
    ) in flat
    assert (
        f"of the {int(reference.n[('low', 'A')]):,} certified low-temperature records and 98.7 % of the "
        f"{int(reference.n[('medium', 'A')]):,} medium-temperature ones"
    ) in flat
    # The limit of the criterion stays stated: a description without speed dependence met it in every run.
    assert (
        "The gradient criterion is not a sharp one: a compressor description with no speed dependence at all, its "
        "efficiencies frozen at their rated point, met it in every run, so a pass does not show that the "
        "compressor's dependence on speed is right."
    ) in flat
    # Those runs are the variant "constant" of the committed verdict before #274 (7e572de3), which took the
    # descriptions out: the same thirty runs, every one inside the certified gradient band.
    before = _git_show(f"7e572de3^1:{TREND_VERDICT.relative_to(REPO_ROOT).as_posix()}")
    if before is not None:  # a shallow checkout has no history; the page sentence is checked above either way
        earlier = pd.read_csv(io.StringIO(before))
        frozen = earlier[earlier.variant == "constant"].set_index(key).sort_index()
        assert len(frozen) == 30 and bool(frozen.C3_gradient.all())
        assert frozen.index.equals(shipped.set_index(key).sort_index().index)

    # Level: with the frost correction at the evaporating temperature (#280) and the rating-point LMTD defaults
    # (#311) twenty runs pass, and every miss is point B below the certified p10.
    flags = outside("defaults")
    inside = (flags == 0).all(axis=1)
    assert int(inside.sum()) == int(shipped.C2_level.sum()) == 20
    assert "**The level passes in twenty of the thirty runs.** Twenty runs have all four points inside" in flat
    missed = ~inside
    assert ((flags.drop(columns="B") == 0).all(axis=None)) and (flags.B <= 0).all()
    assert (missed == (flags.B < 0)).all()
    low_missed, medium_missed = by_application(missed)
    assert (low_missed, medium_missed) == (7, 3)
    assert (
        "In the other ten, seven of the low-temperature application and three of the medium-temperature one, "
        "point B is below the 10th percentile; no other point of any run is outside the band"
    ) in flat
    by_refrigerant = missed.groupby(level=["refrigerant", "application"]).sum()
    assert by_refrigerant[("R410A", "low")] == by_refrigerant[("R410A", "medium")] == 3
    assert by_refrigerant[("R290", "low")] == by_refrigerant[("R290", "medium")] == 0
    assert (by_refrigerant[("R32", "low")], by_refrigerant[("R32", "medium")]) == (4, 0)
    runs = missed.groupby(level=["refrigerant", "application"]).size()
    assert runs[("R32", "low")] == runs[("R32", "medium")] == 9  # "four of the nine"
    assert (
        "The R410A runs miss in both applications, all six of them, and the R290 runs in neither; the R32 runs "
        "miss in four of the nine low-temperature runs and in none of the medium-temperature ones"
    ) in flat

    def percentiles(frame: pd.DataFrame, application: str) -> str:
        row = frame[
            (frame.application == application)
            & (frame.refrigerant == "R32")
            & (frame.capacity_kW == 9.0)
            & (frame.oversizing == 0.667)
        ].iloc[0]
        return " / ".join(f"{row[f'pct_{point}']:.0f}" for point in "ABCD")

    low = percentiles(shipped, "low")
    last = int(low.rsplit(" / ", 1)[-1])
    suffix = "th" if last % 100 in (11, 12, 13) else {1: "st", 2: "nd", 3: "rd"}.get(last % 10, "th")
    assert f"sits at the {low}{suffix} percentile at points A / B / C / D" in flat
    assert f"the medium-temperature one at {percentiles(shipped, 'medium')}." in flat

    # Where the compressor runs at each point, against the data of the maps.
    n_low = DOMAIN.rps_range[0]
    speed = trend[trend.variant == "defaults"].groupby("point").rps
    assert f"At A it turns at {speed.min()['A']:.0f} to {speed.max()['A']:.0f} rev/s" in flat
    slow_b = int((trend[(trend.variant == "defaults") & (trend.point == "B")].rps < n_low).sum())
    assert slow_b == 30
    assert (
        f"at B at {speed.min()['B']:.0f} to {speed.max()['B']:.0f}, below the {n_low:g} rev/s where the data of the "
        f"maps start, in all {slow_b} runs"
    ) in flat
    # C and D are below the bottom of the range: the unit at its lowest step (validation.floor.at_lowest_step),
    # within LOWEST_STEP_SPEED_RTOL of the speed floor.
    from validation.floor import LOWEST_STEP_SPEED_RTOL

    low_cd = min(speed.min()["C"], speed.min()["D"])
    high_cd = max(speed.max()["C"], speed.max()["D"])
    assert low_cd == pytest.approx(15.0, rel=1e-3) and high_cd <= 15.0 * (1.0 + LOWEST_STEP_SPEED_RTOL) * 1.001
    assert f"at C and D at {low_cd:.0f} to {high_cd:.0f}, the speed floor" in flat

    assert "Nothing was adjusted to improve this count." in flat


def test_defaults_figures_measured_on_a_model_are_what_the_library_returns() -> None:
    """The figures the page quotes from a built machine: COP down to the speed floor, the lift of a split unit."""
    from validation.analysis.en14825_trend import en14825_water_flow, solve_at_leaving_water

    from tmhp import AirSourceHeatPump, AirSourceHeatPumpBoiler
    from tmhp.compressor_efficiency import DOMAIN

    # Frost left out, the running machine: full load, 75 % and the speed floor at two conditions.
    limits = re.sub(r"\s+", " ", _maps_section("Limits")).replace("−", "-")
    from validation.floor import at_lowest_step

    model = AirSourceHeatPumpBoiler(hp_capacity=9000.0, ref="R32", defrost=False)
    flow = en14825_water_flow(model.hp_capacity, "low")
    figures = {}
    for t_outdoor, leaving in ((-7.0, 45.0), (7.0, 35.0)):
        cops = []
        for fraction in (1.0, 0.75, 0.1):
            # Below what the machine delivers at its floor the unit is off: its lowest step is read, as in the study.
            result, _ = at_lowest_step(
                lambda q, t=t_outdoor, w=leaving: solve_at_leaving_water(model, t, w, q, flow),
                model.hp_capacity * fraction,
                row=lambda out: out[0],
            )
            assert result["failure_reason"] == "none"
            cops.append(float(result["cop_sys [-]"]))
        # The smallest request is below the floor: the lowest step runs at (about) ``rps_min``.
        assert result["cmp_rpm [rpm]"] / 60.0 == pytest.approx(model.rps_min, rel=0.05)
        figures[t_outdoor] = (*cops, 100.0 * float(result["Q_ref_tank [W]"]) / model.hp_capacity)
        assert model.rps_min < DOMAIN.rps_range[0] and bool(result["efficiency_extrapolated"])
    cold, mild = figures[-7.0], figures[7.0]
    assert (
        f"at -7 °C outdoor air and 45 °C leaving water has a COP of {cold[0]:.2f} at full load, {cold[1]:.2f} at 75 % "
        f"load and {cold[2]:.2f} at its lowest step ({cold[3]:.0f} % of the nameplate); at +7 °C and 35 °C it has "
        f"{mild[0]:.2f}, {mild[1]:.2f} and {mild[2]:.2f} ({mild[3]:.0f} %)"
    ) in limits

    # The pressure ratio a default split unit reaches delivering its nameplate heating from -15 degC.
    ratios = []
    for capacity, ref in ((3500.0, "R32"), (4000.0, "R32"), (8000.0, "R410A")):
        unit = AirSourceHeatPump(hp_capacity=capacity, ref=ref)
        result = unit.analyze_steady(Q_r_iu=-capacity, T0=-15.0, T_a_room=20.0, return_dict=True, verbose=False)
        assert result["failure_reason"] == "none" and result["capacity_clamped"] is None
        ratios.append(result["P_ref_cmp_out [Pa]"] / result["P_ref_cmp_in [Pa]"])
    assert (
        f"delivering its nameplate heating from -15 °C outdoor air reaches {min(ratios):.1f} to {max(ratios):.1f}"
    ) in _flat(DEFAULTS_PAGE)


_TREND_KEY = ["application", "capacity_kW", "refrigerant", "oversizing"]


def _defaults_trend_cops(**model_settings) -> pd.DataFrame:
    """COP at the four EN 14825 points of the study's thirty cases, for a boiler built with ``model_settings``."""
    from validation.analysis.en14825_trend import (
        CONFIGURATIONS,
        EN14825_POINTS,
        OVERSIZING,
        en14825_water_flow,
        solve_at_leaving_water,
    )
    from validation.floor import at_lowest_step

    from tmhp import AirSourceHeatPumpBoiler

    rows = []
    for application, test_points in EN14825_POINTS.items():
        for capacity, refrigerant in CONFIGURATIONS:
            model = AirSourceHeatPumpBoiler(hp_capacity=capacity, ref=refrigerant, **model_settings)
            flow = en14825_water_flow(capacity, application)
            for oversizing in OVERSIZING:
                row = dict(zip(_TREND_KEY, (application, capacity / 1000.0, refrigerant, oversizing), strict=True))
                for label, t_outdoor, leaving, load_ratio in test_points:
                    # Declared at the capacity it runs at there: the study's lowest step (validation.floor).
                    result, _ = at_lowest_step(
                        lambda q, m=model, t=t_outdoor, w=leaving, f=flow: solve_at_leaving_water(m, t, w, q, f),
                        capacity * oversizing * load_ratio,
                        row=lambda out: out[0],
                    )
                    assert result["failure_reason"] == "none", (application, refrigerant, label)
                    row[label] = float(result["cop_sys [-]"])
                rows.append(row)
    return pd.DataFrame(rows).set_index(_TREND_KEY)


def _defaults_outside_band(cops: pd.DataFrame) -> pd.DataFrame:
    """Per case and point: -1 below the certified p10, +1 above the p90, 0 inside (``keymark_en14825_summary.csv``)."""
    reference = pd.read_csv(KEYMARK_SUMMARY).set_index(["application", "point"])
    application = cops.index.get_level_values("application")
    flags = pd.DataFrame(index=cops.index)
    for point in "ABCD":
        p10 = application.map(lambda a, p=point: reference.cop_p10[(a, p)]).to_numpy()
        p90 = application.map(lambda a, p=point: reference.cop_p90[(a, p)]).to_numpy()
        flags[point] = (cops[point].to_numpy() > p90).astype(int) - (cops[point].to_numpy() < p10).astype(int)
    return flags


def _defaults_count(mask: pd.Series) -> tuple[int, int]:
    counts = mask.groupby(level="application").sum()
    return int(counts.get("low", 0)), int(counts.get("medium", 0))


def test_defaults_frost_paragraph_is_what_the_models_return() -> None:
    """The trajectory without the frost adjustment and with it at the estimated coil temperature, on the study's thirty cases."""
    from tmhp.defrost import DefrostModel

    committed = pd.read_csv(TREND_POINTS).query("variant == 'defaults'")
    shipped = committed.pivot_table(index=_TREND_KEY, columns="point", values="cop")
    without = _defaults_trend_cops(defrost=False)
    correlation = _defaults_trend_cops(defrost=DefrostModel(coil_temperature="correlation"))
    flat = re.sub(r"\s+", " ", _maps_section("Does the map survive both tests?"))

    # Frost acts on the two cold points only.
    for other in (without, correlation):
        assert (other[["C", "D"]] - shipped.loc[other.index, ["C", "D"]]).abs().to_numpy().max() < 1e-6
    flags = _defaults_outside_band(without)
    above_a = _defaults_count(flags.A > 0)
    passing = int((flags == 0).all(axis=1).sum())
    # A run that fails fails at point A (the two medium-temperature ones also at B), never below the p10.
    assert passing + above_a[0] + above_a[1] == 30 and not (flags < 0).to_numpy().any()
    assert (
        f"{_NUMBER_WORDS[above_a[0]]} of the 15 low-temperature runs and {_NUMBER_WORDS[above_a[1]]} of the 15 "
        "medium-temperature runs are above the 90th percentile at point A" in flat
    )
    assert f"the other {passing} runs pass" in flat
    medians = (without.D / without.A).groupby(level="application").median()
    assert f"without it the two medians are {medians['low']:.2f} and {medians['medium']:.2f}" in flat
    flags = _defaults_outside_band(correlation)
    assert not (flags == 0).all(axis=1).any()
    assert int((flags.B < 0).sum()) == 30
    assert "point B is below the 10th percentile in all 30 runs, no run passing" in flat
    # How much of the correlation's correction the shipped adjustment, at the evaporating temperature, keeps.
    kept = {
        point: (without[point] - shipped.loc[without.index, point]) / (without[point] - correlation[point])
        for point in "AB"
    }
    assert (
        f"point A keeps {kept['A'].min():.2f} to {kept['A'].max():.2f} of the correlation's correction and "
        f"point B {kept['B'].min():.2f} to {kept['B'].max():.2f} of it"
    ) in flat
    below_b = int((_defaults_outside_band(shipped.loc[without.index]).B < 0).sum())
    assert f"point B is below the 10th percentile in {below_b} of the 30 runs" in flat


def test_implied_conductance_table_matches_the_decomposition() -> None:
    """The per-machine back-out in ashp-parity.rst quotes ``residual_decomposition.csv``."""
    decomposition = pd.read_csv(REPO_ROOT / "validation" / "data" / "residual_decomposition.csv")
    text = _read(ASHP_PAGE)
    start = text.index("Where each machine sits in the measured band")
    section = text[start : text.index(".. figure::", start)]
    from validation.analysis.residual_decomposition import measured_band

    low, high = measured_band()
    assert f"The band is **Q/{low:.1f} to Q/{high:.1f}**" in re.sub(r"\s+", " ", section)
    for _, machine in decomposition.iterrows():
        row = re.sub(r"\s+", " ", _list_table_row(section, machine.unit))
        divisor = machine.implied_ua_divisor
        expected = "none in Q/2–Q/16" if pd.isna(divisor) else f"Q/{divisor:.1f}"
        assert f"{machine.nameplate_EER:.2f}" in row, f"{machine.unit}: EER, row {row.strip()!r}"
        assert expected in row, f"{machine.unit}: row {row.strip()!r}, decomposition says {expected!r}"
        # In the band or outside it, and on which side, as the back-out has it.
        if low <= divisor <= high:
            assert row.strip().endswith("inside"), (machine.unit, row)
        else:
            side = "low end" if divisor > high else "high end"
            assert f"**outside** ({side})" in row, (machine.unit, row)


#: Model guide -> the scored points its validation line quotes (None: no catalogue comparison).
MODEL_GUIDE_LINES: dict[str, tuple[Selector, str, str] | None] = {
    "docs/source/models/ashpb.rst": (_ashpb, "10 units", "validation/ashpb-parity"),
    "docs/source/models/ashp.rst": (_daikin, "5 Daikin units", "validation/ashp-parity"),
    "docs/source/models/gshpb.rst": None,
    "docs/source/models/gshp.rst": None,
    "docs/source/models/wshpb.rst": None,
}


@pytest.mark.parametrize("guide", sorted(MODEL_GUIDE_LINES))
def test_each_model_guide_opens_with_its_validation_status(points: pd.DataFrame, guide: str) -> None:
    """The line above a guide's navigation quotes the harness, or says the family has no catalogue comparison."""
    page = _read(guide)
    assert page.count("**Validation:**") == 1, guide  # one status line, above the navigation
    head = page.split(".. container:: model-navigation")[0]
    line = re.sub(r"\s+", " ", head.split("**Validation:** ")[1]).strip().replace("−", "-")
    entry = MODEL_GUIDE_LINES[guide]
    if entry is None:
        assert line == (
            "no catalogue comparison. The model solves the same refrigerant cycle as the ASHPB and the ASHP, and the "
            "test suite runs it at representative operating points (:doc:`/validation/index`)."
        )
        assert set(points.model_class) == {"ASHPB", "ASHP"}  # no other family in the harness
        assert "without a catalogue comparison" in _flat("docs/source/models/index.rst")
        return
    selector, units, page = entry
    rows = points[selector(points)]
    mape, bias, evaluated, attempted = _stats(rows)
    assert int(units.split()[0]) == rows.slug.nunique()
    held = ""
    if guide.endswith("ashp.rst"):
        fujitsu = points[_fujitsu(points)]
        assert set(fujitsu.status) == {"hold"}
        held = f"; {fujitsu.slug.nunique()} Fujitsu units rated to another standard are shown but not scored"
    assert line == (
        f"compared with the catalogues of {units}, with the library's defaults: COP MAPE {mape:.1f} %, bias "
        f"{_signed(bias)} %, {evaluated} of {attempted} points evaluated{held} (:doc:`/{page}`)."
    ), (guide, line)
