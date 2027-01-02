"""COP bias of the ASHP units against the outdoor temperature, with the mean and the mean without the frost adjustment."""

from __future__ import annotations

import dataclasses
import warnings
from typing import Any

import pandas as pd
from validation.parity.run import run_catalog
from validation.parity.spec import load_all

from scripts.data._common import REPO_ROOT, rounded
from tmhp import OperatingLimitWarning

#: The catalogues give no point between the last temperature with frost and 6 °C [°C].
FROST_BELOW = 5.0


def units_of(model_class: str, manufacturer: str | None = None) -> tuple[str, ...]:
    """The catalogues of a model class, or of one manufacturer in it."""
    return tuple(c.slug for c in load_all() if c.model_class == model_class and manufacturer in (None, c.manufacturer))


DAIKIN = units_of("ASHP", "Daikin")
FUJITSU = units_of("ASHP", "Fujitsu")


def files_of(slugs: tuple[str, ...]) -> tuple[str, ...]:
    """The committed results of the catalogues, and what a run of them reads."""
    results = [f"validation/results/{slug}.csv" for slug in slugs]
    catalogues = [f"validation/catalogs/{slug}.yaml" for slug in slugs]
    return (*results, *catalogues, "validation/parity/run.py", "validation/parity/spec.py")


INPUTS = files_of(DAIKIN + FUJITSU)


def biased(rows: pd.DataFrame) -> pd.DataFrame:
    """The evaluated points with their COP bias [%]."""
    rows = rows[rows.usable].copy()
    rows["bias"] = 100 * (rows.cop_pred / rows.cop_target - 1)
    return rows


def committed(slugs: tuple[str, ...]) -> pd.DataFrame:
    return biased(
        pd.concat([pd.read_csv(REPO_ROOT / f"validation/results/{slug}.csv") for slug in slugs], ignore_index=True)
    )


def without_frost(slugs: tuple[str, ...]) -> pd.DataFrame:
    """The points at which the coil can frost, run without the frost and defrost adjustment."""
    runs = []
    for slug in slugs:
        (catalogue,) = load_all(slug)
        cold = tuple(p for p in catalogue.points if p.mode == "heating" and p.t_source_C < FROST_BELOW)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", OperatingLimitWarning)
            runs.append(run_catalog(dataclasses.replace(catalogue, points=cold), {"defrost": False}))
    return biased(pd.concat(runs, ignore_index=True))


def mean_line(rows: pd.DataFrame, **more: Any) -> dict[str, Any]:
    means = rows.groupby("t_source_C").bias.mean()
    return {"x": rounded(means.index, 1), "y": rounded(means, 3), **more}


def dots(rows: pd.DataFrame, **more: Any) -> dict[str, Any]:
    rows = rows.sort_values(["t_source_C", "bias"])
    text = [f"{unit}, {sink:g} °C" for unit, sink in zip(rows.unit, rows.t_sink_C, strict=True)]
    return {"draw": "dots", "x": rounded(rows.t_source_C, 1), "y": rounded(rows.bias, 1), "text": text, **more}


def table_rows(rows: pd.DataFrame, *labels: str) -> list[list[Any]]:
    """Points, 10th percentile, mean and 90th percentile of the bias at each outdoor temperature."""
    return [
        [*labels, round(float(t), 1), len(bias), *rounded([bias.quantile(0.1), bias.mean(), bias.quantile(0.9)], 3)]
        for t, bias in rows.groupby("t_source_C").bias
    ]


def build() -> dict[str, Any]:
    daikin, fujitsu = committed(DAIKIN), committed(FUJITSU)
    heating, cooling = (daikin[daikin["mode"] == mode] for mode in ("heating", "cooling"))
    return {
        "x": {"name": "Outdoor air", "unit": "°C", "digits": 0, "domain": [-17, 42], "ticks": [-15, -5, 5, 15, 25, 35]},
        "at": 0,
        "panels": [
            {
                "name": "COP bias",
                "unit": "%",
                "digits": 1,
                "height": 280,
                "domain": [-30, 40],
                "ticks": [-30, -20, -10, 0, 10, 20, 30, 40],
                "limits": [{"value": 0, "label": "Catalogue"}],
            }
        ],
        "series": [
            dots(heating, name="Heating point", role="heat"),
            mean_line(heating, name="Heating mean", role="heat"),
            mean_line(without_frost(DAIKIN), name="Heating mean, no frost", role="heat", dash=True),
            dots(cooling, name="Cooling point", role="water"),
            mean_line(cooling, name="Cooling mean", role="water"),
        ],
        "table": {
            "title": "Bias by outdoor temperature, Fujitsu units included",
            "columns": ["Units", "Mode", "Outdoor air [°C]", "Points", "10th percentile [%]", "Mean [%]", "90th [%]"],
            "digits": [0, 0, 1, 0, 1, 1, 1],
            "rows": [
                row
                for name, units in (("Daikin", daikin), ("Fujitsu, not scored", fujitsu))
                for mode in ("heating", "cooling")
                for row in table_rows(units[units["mode"] == mode], name, mode.capitalize())
            ],
        },
    }
