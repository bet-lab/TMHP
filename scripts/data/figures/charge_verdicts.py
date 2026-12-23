"""Where a charge goes on past the nameplate cut-out at reduced duty, at each whole degree of the heat source."""

from __future__ import annotations

import contextlib
import io
import itertools
import warnings
from collections.abc import Callable, Iterable
from typing import Any

import numpy as np

import tmhp
from tmhp.compressor_envelope import condensing_tank_cutout

STEP_S = 300
#: The limits a cycle just below the nameplate duty names: the frost correction leaves it that much short.
FROST = {"condensing_temperature", "compressor"}
AIR = range(-30, 21)


def machine(boiler_class: type, **options: Any) -> Callable[[float], str | None]:
    """The verdict of a boiler by its source temperature: ``None`` where it charges on past its cut-out, else the row's
    ``reduced_duty_withheld``.

    One step from just above the cut-out, with a call for heat: the compressor runs in it only on the condensing limit.
    """
    cutout = condensing_tank_cutout(boiler_class(**options))
    boiler = boiler_class(
        **options,
        condensing_limit_control="reduce_duty",
        T_tank_w_lower_bound=cutout + 1,
        T_tank_w_upper_bound=cutout + 3,
    )
    # A water-source boiler takes the source temperature as a schedule, the ground-source one at construction.
    by_water = boiler_class is tmhp.WaterSourceHeatPumpBoiler

    def verdict(source: float) -> str | None:
        one = np.full(1, float(source))
        water = {"T_source_w_schedule": one} if by_water else {}
        run = boiler.analyze_dynamic(STEP_S, STEP_S, cutout + 0.5, np.zeros(1), one, **water)
        if run["reduced_duty_fraction [-]"].iloc[0] > 0:
            return None
        reason = run["reduced_duty_withheld"].iloc[0]
        assert reason, (boiler_class.__name__, options, source)
        return str(reason)

    return verdict


def segments(verdicts: list[tuple[int, str | None]]) -> list[dict[str, Any]]:
    """The bars: applied, withheld by the frost correction, or by a limit of the cold source.

    Each degree stands for itself and half a degree to both sides.
    """

    def role(reason: str | None) -> str:
        return "ink" if reason is None else "water" if reason in FROST else "context"

    bars = []
    for name, group in itertools.groupby(verdicts, key=lambda item: role(item[1])):
        degrees = [degree for degree, _ in group]
        bars.append({"from": degrees[0] - 0.44, "to": degrees[-1] + 0.44, "role": name})
    return bars


def build() -> dict[str, Any]:
    ashpb, ground = tmhp.AirSourceHeatPumpBoiler, tmhp.GroundSourceHeatPumpBoiler
    rows, table = [], []
    with warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
        warnings.simplefilter("ignore", tmhp.OperatingLimitWarning)
        machines: list[tuple[str, Callable[[float], str | None], Iterable[int]]] = [
            ("ASHPB, R290", machine(ashpb), AIR),
            ("ASHPB, R32", machine(ashpb, ref="R32"), AIR),
            ("ASHPB, R290, dry coil", machine(ashpb, outdoor_wet_coil=False), AIR),
            ("ASHPB, R32, dry coil", machine(ashpb, ref="R32", outdoor_wet_coil=False), AIR),
            ("WSHPB, R290", machine(tmhp.WaterSourceHeatPumpBoiler), range(2, 21)),
            ("GSHPB, R290", lambda T: machine(ground, Ts=float(T))(T), range(3, 21)),
        ]
        for name, ask, degrees in machines:
            verdicts = [(degree, ask(degree)) for degree in degrees]
            rows.append({"name": name, "segments": segments(verdicts)})
            for reason, group in itertools.groupby(verdicts, key=lambda item: item[1]):
                run = [degree for degree, _ in group]
                table.append([name, run[0], run[-1], reason or "applied"])
    return {
        "x": {
            "name": "Outdoor air, source water or undisturbed ground",
            "unit": "°C",
            "domain": [-31, 21],
            "ticks": [-30, -20, -10, 0, 10, 20],
        },
        "left": 164,
        "keys": [
            {"role": "ink", "mark": "fill", "label": "Charges on at reduced duty"},
            {"role": "water", "mark": "fill", "label": "Withheld: frost correction"},
            {"role": "context", "mark": "fill", "label": "Withheld: limit of a cold source"},
        ],
        "rows": rows,
        "table": {
            "title": "What the heat source does to a charge past the cut-out",
            "columns": ["Machine", "From [°C]", "To [°C]", "Applied, or what withholds it"],
            "digits": [None, 0, 0, None],
            "rows": table,
        },
    }
