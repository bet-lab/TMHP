"""What the docs say about the discharge-temperature limit against the catalogues.

``docs/source/concepts/shared/compressor.rst`` and the scope table quote on
how many catalogue points the limit binds, how many of them are delivered
short and how many are off, and the COP bias of the scored points. The
figures are those of the committed ``validation/results`` (which
``tests/test_validation_results_current.py`` keeps the model's). Until #357
the pages quoted the points the discharge-temperature control held with a
wet suction instead.
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import pytest
from validation.parity.spec import load_all

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "validation" / "results"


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
    page = _flat("concepts/shared/compressor.rst")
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
        "leaving water."
    ) in page
    scope = _flat("concepts/scope-and-limits.rst")
    assert (
        f"The limit binds on {len(short) + len(off)} of the {len(points)} air-to-water catalogue points of the "
        f"scored units, all R32: {len(short)} are delivered short and {len(off)} are off. None of them is scored"
    ) in scope
    assert set(off.slug) == {"panasonic_wh_mxc09j3e8", "panasonic_wh_mxc12j9e8", "panasonic_wh_mxc16j9e8"}
    assert set(zip(off.t_source_C, off.t_sink_C, strict=True)) == {(-15.0, 55.0), (-15.0, 60.0)}
    # The harness checklist sends a contributor to the page that holds these counts.
    checklist = " ".join((ROOT / "validation" / "README.md").read_text(encoding="utf-8").split())
    assert "discharge-limit counts on `docs/source/concepts/shared/compressor.rst`, until" in checklist


def test_the_cop_of_the_scored_points(points: pd.DataFrame) -> None:
    scored = points[points.usable]
    assert (
        f"None of these points is scored; the {len(scored)} scored points average {_pct(scored.bias.mean())} % "
        "COP bias against the catalogues."
    ) in _flat("concepts/shared/compressor.rst")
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
    ) in _flat("concepts/shared/compressor.rst")
