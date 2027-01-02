"""Fit the overall-efficiency factor ``k_ov`` to a heat pump's catalogue (#189, #441).

A model's compressor is the default maps of :mod:`tmhp.compressor_efficiency`
under a :class:`~tmhp.compressor_efficiency.CompressorMapScale` (#274). This
module finds the ``k_ov`` that makes a model follow a product's published
operating points::

    from tmhp import AirSourceHeatPumpBoiler, calibrate_compressor

    def make_model(scale):
        return AirSourceHeatPumpBoiler(ref="R32", hp_capacity=9000.0, V_cmp_ref=42e-6, compressor_scale=scale)

    cal = calibrate_compressor(make_model, table_df, columns={"T0": "air_C", "T_w_out": "water_C", "Q": "Q_W", "cop": "COP"})
    model = make_model(cal.scale)           # or AirSourceHeatPumpBoiler(..., compressor_scale=cal.scale)

The catalogue
    One row per operating point: outdoor air ``T0`` [°C], leaving water
    ``T_w_out`` [°C], heating capacity ``Q`` [W] and ``cop``. The model is
    solved at that capacity with the EN 14511 water boundary (the water enters
    the standard's rise below ``T_w_out``, at the flow that carries ``Q`` at
    that rise; :func:`tmhp.standard_conditions.en14511_condenser_water`), as
    the validation harness and the EnergyPlus plugin do. A row the model
    delivers more than 1 % short of ``Q``, or does not run at because no
    operating point delivers ``Q`` (``"compressor_min_speed"``: the compressor
    delivers more at its minimum speed), has no result.

What is fitted
    ``k_ov`` alone. It multiplies ``1/eta_ov - 1``, the electricity beyond the
    isentropic work as a share of that work, by one number at every operating
    point: the contours of the ``eta_ov`` map stay where they are and their
    values change. The other factors stay at their identities. At a given
    capacity ``eta_v`` changes the speed and hardly the COP, and a heating COP
    does not separate ``f_loss`` from ``eta_ov``.

COP as a function of ``k_ov``
    The full cycle at one ``k_ov``, ``k0``, tells how the COP changes with it.
    Of the unit's electricity the share ``power_share`` is the compressor's
    beyond the isentropic work, and of the heat to the water the share
    ``heat_share`` comes from it. At another ``k_ov`` this part is ``k_ov / k0``
    times as large and the rest stays, for the same kilogram of refrigerant::

        COP = COP(k0) (1 + heat_share z) / (1 + power_share z),    z = k_ov / k0 - 1

    This takes the temperatures of the cycle and the compressor speed as fixed.
    They move a little with ``k_ov``, so the fit solves the full cycle again at
    the ``k_ov`` it finds.

The fit
    1. Solve every row with the full cycle at ``k_ov`` = 1, the default maps.
    2. From these cycles compute every row's COP at each ``k_ov`` from 0.3 to 3
       in steps of 0.001, and take the ``k_ov`` with the smallest mean absolute
       COP error (MAPE), the mean of ``abs(COP_model / COP_catalogue - 1)``.
    3. Solve every row with the full cycle at this ``k_ov`` and repeat 2 from
       these cycles, until it gives a ``k_ov`` that has been solved and no row
       has been left out since.

    The result is the ``k_ov`` solved with the smallest MAPE. So the fit never
    raises the MAPE of its rows above that of the default maps, and every
    reported COP is of a full cycle. Two values beyond 1 are usually enough.

What is reported
    :attr:`CompressorCalibration.points` lists the COP error of every row before
    and after the fit. One factor moves all rows together, so some rows can end
    further off; they are listed, not limited. ``error_held_out`` is the error
    of a fitted row at the ``k_ov`` of the same fit to all other rows of the
    table. A row without a result at one of the values solved is left out of the
    fit and listed in :attr:`CompressorCalibration.excluded` with that ``k_ov``
    and the reason.

    Diagnostics never reject a row: the discharge below the isentropic one
    (``f_loss > 1 - eta_ov``) with the shell loss ``Q_cmp_loss``, and the maps
    read outside their data (``efficiency_extrapolated``).

Limitation (#275): ``k_ov`` leaves ``f_loss`` alone, so the shell heat loss is
not tied to the overall efficiency; a calibration can reach a machine whose
discharge lies below the isentropic one.
"""

from __future__ import annotations

import math
import warnings
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np
import pandas as pd

from ._validation import KILOWATT_SLIP_W
from .compressor_efficiency import COEFFICIENT_VERSION, CompressorMapScale, InvalidCompressorEfficiency
from .operating_limits import OperatingLimitWarning
from .standard_conditions import en14511_condenser_water

__all__ = [
    "K_OV_LIMITS",
    "BoilerCatalogue",
    "CalibrationVersionError",
    "CatalogueAdapter",
    "CataloguePoint",
    "CompressorCalibration",
    "PointOutcome",
    "calibrate_compressor",
]

#: Search limits of ``k_ov``: with R290 they take the best point of the default ``eta_ov`` map at an
#: evaporating temperature of 0 °C, 0.67, to 0.87 and to 0.40.
K_OV_LIMITS: tuple[float, float] = (0.3, 3.0)
#: The values the fit chooses from: all with three decimals between the limits.
_K_OV = np.arange(round(1000 * K_OV_LIMITS[0]), round(1000 * K_OV_LIMITS[1]) + 1) / 1000

_COLUMNS = ("T0", "T_w_out", "Q", "cop")
#: Shortfall of the published capacity beyond which a row has no result.
CAPACITY_SHORT_TOL = 0.01
_SCHEMA = 2


class CalibrationVersionError(ValueError):
    """A saved calibration was fitted on other default maps than the library's."""


# ---------------------------------------------------------------- catalogue


@dataclass(frozen=True)
class CataloguePoint:
    """One catalogue row: outdoor air ``T0`` [°C], leaving water ``T_w_out`` [°C], capacity ``Q`` [W], ``cop``."""

    T0: float
    T_w_out: float
    Q: float
    cop: float


@dataclass(frozen=True)
class PointOutcome:
    """What a model gives at one catalogue row; ``feasible`` False carries the ``reason``.

    A row with a result has its COP and the two shares the fit computes other
    COPs from: ``power_share``, the part of the electricity that ``k_ov`` scales
    (the compressor's beyond the isentropic work), and ``heat_share``, the part
    of the useful heat that comes from it, 0 in cooling. ``ValueError`` for a
    row with a result without a positive COP and two shares from 0 to 1, and for
    a COP without a result.
    """

    feasible: bool
    reason: str = "none"
    cop: float = math.nan
    power_share: float = math.nan
    heat_share: float = math.nan
    Q: float = math.nan
    T_dis: float = math.nan
    rps: float = math.nan
    pr: float = math.nan
    T_evap: float = math.nan
    eta_v: float = math.nan
    eta_ov: float = math.nan
    f_loss: float = math.nan
    Q_cmp_loss: float = math.nan
    extrapolated: bool = False

    def __post_init__(self) -> None:
        if self.feasible and not (0 < self.cop < math.inf and 0 <= self.power_share <= 1 and 0 <= self.heat_share <= 1):
            raise ValueError("a row with a result needs a positive cop, and power_share and heat_share from 0 to 1")
        if not self.feasible and not math.isnan(self.cop):
            raise ValueError("a row without a result has no cop")

    @property
    def below_isentropic(self) -> bool:
        """Discharge enthalpy below the isentropic one: ``f_loss > 1 - eta_ov``."""
        return bool(self.feasible and self.f_loss > 1.0 - self.eta_ov)


class CatalogueAdapter(Protocol):
    """How a family of models, the boilers or the air-to-air units, is solved at a catalogue row."""

    @property
    def name(self) -> str:
        """A label recorded with the calibration."""
        ...

    def solve(self, model: Any, point: CataloguePoint) -> PointOutcome:
        """The model at ``point``; never raises for a point without a result."""
        ...


def _number(result: Mapping[str, Any] | pd.Series, key: str) -> float:
    """The finite number a row holds under ``key``, or NaN; a truth value is no number."""
    try:
        held = result[key]
        value = math.nan if isinstance(held, (bool, np.bool_)) else float(held)
    except (KeyError, TypeError, ValueError, OverflowError):
        return math.nan
    return value if math.isfinite(value) else math.nan


@dataclass(frozen=True)
class BoilerCatalogue:
    """:class:`tmhp.AirSourceHeatPumpBoiler` at an EN 14511 catalogue row (``analyze_steady``).

    The boundary is the validation harness's and the EnergyPlus plugin's: the
    water enters the standard's rise below the leaving temperature, at the
    flow that carries the published capacity at that rise.
    """

    name: str = "AirSourceHeatPumpBoiler (EN 14511)"

    def solve(self, model: Any, point: CataloguePoint) -> PointOutcome:
        """The steady state at the row's capacity; without a result where the model cannot deliver it."""
        if not (math.isfinite(point.Q) and point.Q > 0):
            return PointOutcome(False, "invalid_duty")
        try:
            T_entering, m_dot_w = en14511_condenser_water(point.T_w_out, point.Q)
            result = model.analyze_steady(
                T_tank_w=T_entering, T0=point.T0, Q_ref_tank=point.Q, m_dot_w=m_dot_w, return_dict=True
            )
        except (InvalidCompressorEfficiency, ValueError, ArithmeticError) as exc:
            return PointOutcome(False, f"error: {type(exc).__name__}: {exc}")
        failure = result.get("failure_reason", "none")
        if failure != "none":
            return PointOutcome(False, str(failure))
        delivered = abs(_number(result, "Q_ref_tank [W]"))
        cop = _number(result, "cop_sys [-]")
        if not (math.isfinite(cop) and cop > 0 and math.isfinite(delivered)):
            return PointOutcome(False, "no_cop")
        if delivered < point.Q * (1.0 - CAPACITY_SHORT_TOL):
            return PointOutcome(False, "capacity_short")
        beyond_isentropic = 1.0 - _number(result, "eta_ov [-]")  # share of the compressor's electricity
        h_in, h_out, h_liquid = (_number(result, f"h_ref_{state} [J/kg]") for state in ("cmp_in", "cmp_out", "exp_in"))
        return PointOutcome(
            True,
            cop=cop,
            power_share=beyond_isentropic * _number(result, "E_cmp [W]") / _number(result, "E_tot [W]"),
            heat_share=beyond_isentropic * (h_out - h_in) / (h_out - h_liquid),
            Q=delivered,
            T_dis=_number(result, "T_ref_cmp_out [°C]"),
            rps=_number(result, "cmp_rpm [rpm]") / 60.0,
            pr=_number(result, "pr_cmp [-]"),
            T_evap=_number(result, "T_ref_evap_sat [°C]"),
            eta_v=_number(result, "eta_v [-]"),
            eta_ov=_number(result, "eta_ov [-]"),
            f_loss=_number(result, "f_loss [-]"),
            Q_cmp_loss=_number(result, "Q_cmp_loss [W]"),
            extrapolated=bool(result.get("efficiency_extrapolated", False)),
        )


def _read_points(points: pd.DataFrame, columns: Mapping[str, str] | None) -> list[CataloguePoint]:
    """The rows of the table, its columns named by ``columns``; ``ValueError`` for a table that cannot be read."""
    mapping = {name: name for name in _COLUMNS}
    if columns:
        unknown = set(columns) - set(mapping)
        if unknown:
            raise ValueError(f"unknown catalogue quantities {sorted(unknown)}; known: {sorted(mapping)}")
        mapping.update(columns)
    missing = [q for q in _COLUMNS if mapping[q] not in points.columns]
    if missing:
        raise ValueError(f"the catalogue has no column for {missing} (columns= maps a quantity to a column)")
    out: list[CataloguePoint] = []
    for _, row in points.iterrows():
        values = {q: _number(row, mapping[q]) for q in _COLUMNS}
        unread = [q for q, value in values.items() if math.isnan(value)]
        if unread:
            raise ValueError(f"catalogue row {len(out)}: no number for {unread}")
        if values["cop"] <= 0:
            raise ValueError(f"catalogue row {len(out)}: cop must be positive, got {values['cop']:g}")
        out.append(CataloguePoint(**values))
    if not out:
        raise ValueError("the catalogue has no rows")
    return out


def _kilowatt_hint(rows: Sequence[CataloguePoint]) -> str:
    """What to say of a table whose capacities all look like kilowatts; empty for any other table."""
    if not all(0 < p.Q < KILOWATT_SLIP_W for p in rows):
        return ""
    return f"Q is in watts, and the largest in the catalogue is {max(p.Q for p in rows):g}: it looks like kilowatts"


# ---------------------------------------------------------------- COP at other k_ov


def cop_at(outcomes: Sequence[PointOutcome], k0: float, k_ov: float | np.ndarray) -> np.ndarray:
    """The COP of each row at other values of ``k_ov``, from its full cycle at ``k0`` (see the module docstring).

    ``outcomes`` are rows with a result. The array has a line per value of
    ``k_ov`` and a column per row.
    """
    shares = np.array([(o.cop, o.power_share, o.heat_share) for o in outcomes], dtype=float)
    cop, power_share, heat_share = shares.reshape(-1, 3).T
    z = np.reshape(k_ov, (-1, 1)) / k0 - 1.0
    cops: np.ndarray = cop * (1.0 + heat_share * z) / (1.0 + power_share * z)
    return cops


# ---------------------------------------------------------------- result


@dataclass
class CompressorCalibration:
    """The result of :func:`calibrate_compressor`.

    :attr:`scale` is what a model takes (``compressor_scale=cal.scale``).
    :attr:`points` has one row per catalogue row: the catalogue values, whether
    the row was fitted, the COP of the default model (``cop_default``) and of
    the calibrated one (``cop_cal``), the relative COP errors
    ``error_default``, ``error_cal`` and ``error_held_out`` (0.05 = 5 % above
    the catalogue; NaN where the model has no result), and what the two models
    give there. :attr:`excluded` lists
    the rows left out of the fit, the ``k_ov`` at which each has no result, and
    why.
    """

    scale: CompressorMapScale
    points: pd.DataFrame
    excluded: list[dict[str, Any]]
    adapter: str
    #: The values of ``k_ov`` the fit solved with the full cycle, in this order; the first is 1, the default maps.
    passes: tuple[float, ...]
    #: Full cycles asked for: the rows times the values of ``k_ov``, those of the fit and of ``error_held_out``.
    cycle_evaluations: int
    coefficient_version: str = COEFFICIENT_VERSION

    @property
    def k_ov(self) -> float:
        """The fitted factor (``scale.k_ov``)."""
        return self.scale.k_ov

    @property
    def at_limit(self) -> bool:
        """Whether ``k_ov`` rests on one of its search limits (:data:`K_OV_LIMITS`)."""
        return self.k_ov in K_OV_LIMITS

    @property
    def mean_abs_error(self) -> dict[str, float]:
        """Mean absolute COP error of the fitted rows: ``"default"``, ``"cal"`` and ``"held_out"`` (0.05 = 5 %).

        ``"held_out"`` is the mean of the rows with a result at the ``k_ov`` fitted without them.
        """
        rows = self.points[self.points["fitted"].astype(bool)]
        return {name: float(rows[f"error_{name}"].abs().mean()) for name in ("default", "cal", "held_out")}

    def plot_parity(self, *, title: str | None = None):
        """:func:`tmhp.compressor_plots.plot_cop_parity`: default maps against the calibrated scale."""
        from .compressor_plots import plot_cop_parity

        df = self.points[self.points["fitted"].astype(bool)]
        return plot_cop_parity(df["cop"], df["cop_default"], df["cop_cal"], title=title)

    def plot_map(self, quantity: str = "eta_ov", **kwargs):
        """:func:`tmhp.compressor_plots.plot_compressor_map`: the default maps before, :attr:`scale` after.

        The ``eta_ov`` map depends on the refrigerant: give the unit's
        (``refrigerant="R32"``), or the map of R290 is drawn.
        """
        from .compressor_plots import plot_compressor_map

        return plot_compressor_map(None, self.scale, quantity=quantity, **kwargs)

    def to_dict(self) -> dict[str, Any]:
        """A JSON-safe record (NaN as None); :meth:`from_dict` reads it back."""

        def clean(o: Any) -> Any:
            if isinstance(o, dict):
                return {str(k): clean(v) for k, v in o.items()}
            if isinstance(o, (list, tuple)):
                return [clean(v) for v in o]
            if isinstance(o, (bool, np.bool_)):
                return bool(o)
            if isinstance(o, (int, np.integer)):
                return int(o)
            if isinstance(o, (float, np.floating)):
                return float(o) if math.isfinite(float(o)) else None
            return o

        record: dict[str, Any] = clean(
            {
                "schema": _SCHEMA,
                "coefficient_version": self.coefficient_version,
                "adapter": self.adapter,
                "k_ov": self.k_ov,
                "passes": self.passes,
                "points": self.points.to_dict(orient="list"),
                "excluded": self.excluded,
                "cycle_evaluations": self.cycle_evaluations,
            }
        )
        return record

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> CompressorCalibration:
        """Read :meth:`to_dict` back; :class:`CalibrationVersionError` if the default maps have changed since.

        The factor scales one set of default maps: on other maps the same number
        describes another machine, so a record of other maps is refused rather
        than applied. So is a record of another ``schema`` (``ValueError``);
        fitting the catalogue again takes a second or two.
        """
        version = data.get("coefficient_version")
        if version != COEFFICIENT_VERSION:
            raise CalibrationVersionError(
                f"calibration fitted on the default maps {version!r}; the library's are {COEFFICIENT_VERSION!r}. "
                "Fit the catalogue again."
            )
        if data.get("schema") != _SCHEMA:
            raise ValueError(
                f"calibration record of schema {data.get('schema')!r}; the library reads {_SCHEMA}. "
                "Fit the catalogue again."
            )
        return cls(
            scale=CompressorMapScale(k_ov=data["k_ov"]),
            points=pd.DataFrame({k: [np.nan if v is None else v for v in col] for k, col in data["points"].items()}),
            excluded=list(data["excluded"]),
            adapter=data["adapter"],
            passes=tuple(float(k) for k in data["passes"]),
            cycle_evaluations=int(data["cycle_evaluations"]),
            coefficient_version=version,
        )


# ---------------------------------------------------------------- driver


def calibrate_compressor(
    make_model: Callable[[CompressorMapScale], Any],
    points: pd.DataFrame,
    *,
    columns: Mapping[str, str] | None = None,
    adapter: CatalogueAdapter | None = None,
) -> CompressorCalibration:
    """Fit ``k_ov`` of the default compressor maps to a catalogue (see the module docstring).

    Parameters
    ----------
    make_model
        ``make_model(scale)`` builds a NEW model with ``compressor_scale=scale``
        (called once per value of ``k_ov``; a model is never changed in place).
    points
        The catalogue, one row per operating point.
    columns
        Maps the quantities ``T0``, ``T_w_out``, ``Q`` and ``cop`` to column
        names of ``points``; a quantity not mapped is read from the column of
        its own name.
    adapter
        How a row is solved; :class:`BoilerCatalogue` by default.

    Raises
    ------
    ValueError
        For a table that cannot be read, when no row has a result at every value
        of ``k_ov`` solved, the default maps' 1 first: there is nothing to fit,
        and when every row has the same result at another ``k_ov`` as at 1:
        ``make_model`` does not use its ``scale``.

    Warns
    -----
    UserWarning
        When every ``Q`` is between 0 and 300 W, which looks like kilowatts, and when
        ``k_ov`` ends on one of its search limits.
    """
    solver: CatalogueAdapter = adapter if adapter is not None else BoilerCatalogue()
    rows = _read_points(points, columns)
    with warnings.catch_warnings():
        # the fit visits machines at their limits; the outcome of each row records its own state
        warnings.simplefilter("ignore", OperatingLimitWarning)
        cal = _calibrate(make_model, rows, solver)
    hint = _kilowatt_hint(rows)
    if hint:
        warnings.warn(hint, UserWarning, stacklevel=2)
    if cal.at_limit:
        warnings.warn(
            f"k_ov ends on its search limit {cal.k_ov:g}: a value outside {K_OV_LIMITS[0]:g} to {K_OV_LIMITS[1]:g} "
            "may fit the catalogue better",
            UserWarning,
            stacklevel=2,
        )
    return cal


def _solve_rows(
    make_model: Callable[[CompressorMapScale], Any], rows: Sequence[CataloguePoint], adapter: CatalogueAdapter, k: float
) -> list[PointOutcome]:
    """Every row on a new model at ``k_ov = k``; a model that cannot be built has no result at any row."""
    try:
        model = make_model(CompressorMapScale(k_ov=k))
    except (InvalidCompressorEfficiency, ValueError, ArithmeticError) as exc:
        return [PointOutcome(False, f"no_model: {type(exc).__name__}: {exc}")] * len(rows)
    return [adapter.solve(model, p) for p in rows]


def _without_result(solved: Mapping[float, Sequence[PointOutcome]], n: int) -> list[dict[str, Any]]:
    """Each of the ``n`` rows without a result at a ``k_ov`` solved: the first such ``k_ov`` and the reason."""
    first: dict[int, dict[str, Any]] = {}
    for k, outcomes in solved.items():
        for i, outcome in enumerate(outcomes):
            if not outcome.feasible:
                first.setdefault(i, {"row": i, "k_ov": k, "reason": outcome.reason})
    return [first[i] for i in sorted(first)]


def _calibrate(
    make_model: Callable[[CompressorMapScale], Any], rows: list[CataloguePoint], adapter: CatalogueAdapter
) -> CompressorCalibration:
    """The fit of the module docstring; ``ValueError`` when no row can be fitted."""
    published = np.array([p.cop for p in rows])
    solved: dict[float, list[PointOutcome]] = {}  # all rows at each k_ov asked for, shared by the fits below

    def solve(k_ov: float) -> list[PointOutcome]:
        """Every row at ``k_ov``, solved once; ``ValueError`` when the model gives the results of 1 again."""
        if k_ov not in solved:
            solved[k_ov] = _solve_rows(make_model, rows, adapter, k_ov)
            same = [
                (a.cop, a.power_share) == (b.cop, b.power_share)
                for a, b in zip(solved[1.0], solved[k_ov], strict=True)
                if a.feasible and b.feasible
            ]
            if k_ov != 1.0 and same and all(same):
                raise ValueError(
                    "the COPs do not change with k_ov: make_model(scale) must pass on compressor_scale=scale"
                )
        return solved[k_ov]

    def mean_error(used: list[int], k0: float, k_ov: float | np.ndarray) -> np.ndarray:
        """The mean absolute COP error of the rows ``used`` at each ``k_ov``, from their cycles at ``k0``."""
        cops = cop_at([solved[k0][i] for i in used], k0, k_ov)
        return np.asarray(np.abs(cops / published[used] - 1.0).mean(axis=1))

    def fit(used: list[int]) -> tuple[float, list[float], list[int]]:
        """Fit the rows ``used``: the ``k_ov`` (NaN if no row is left), the values solved and the rows left."""
        rows_at: dict[float, int] = {}  # the values solved, in order, and the number of rows last fitted from each
        k_ov = 1.0
        while rows_at.get(k_ov) != len(used):  # the same number is the same rows: they would ask for the same again
            used = [i for i in used if solve(k_ov)[i].feasible]
            rows_at[k_ov] = len(used)
            if not used:
                return math.nan, list(rows_at), used
            k_ov = float(_K_OV[mean_error(used, k_ov, _K_OV).argmin()])
        return min(rows_at, key=lambda k: mean_error(used, k, k)[0]), list(rows_at), used

    k_ov, passes, used = fit(list(range(len(rows))))
    excluded = _without_result({k: solved[k] for k in passes}, len(rows))
    if not used:
        counts = Counter(f"{lost['reason']} at k_ov {lost['k_ov']:g}" for lost in excluded)
        reasons = ", ".join(f"{reason} ({n})" for reason, n in counts.most_common())
        hint = _kilowatt_hint(rows)
        raise ValueError(
            f"none of the {len(rows)} catalogue rows is left to fit: {reasons}" + (f". {hint}" if hint else "")
        )
    held_out = np.full(len(rows), math.nan)
    for i in used:
        without, _, left = fit([j for j in range(len(rows)) if j != i])
        if left:
            held_out[i] = solved[without][i].cop
    frame = []
    for i, (p, d, c) in enumerate(zip(rows, solved[1.0], solved[k_ov], strict=True)):
        frame.append(
            {
                "row": i,
                "T0": p.T0,
                "T_w_out": p.T_w_out,
                "Q": p.Q,
                "cop": p.cop,
                "fitted": i in used,
                "cop_default": d.cop,
                "cop_cal": c.cop,
                "error_default": d.cop / p.cop - 1.0,
                "error_cal": c.cop / p.cop - 1.0,
                "error_held_out": held_out[i] / p.cop - 1.0,
                "feasible_default": d.feasible,
                "reason_default": d.reason,
                "Q_default": d.Q,
                "T_dis_default": d.T_dis,
                "rps_default": d.rps,
                "feasible_cal": c.feasible,
                "reason_cal": c.reason,
                "Q_cal": c.Q,
                "T_dis_cal": c.T_dis,
                "rps_cal": c.rps,
                "pr_cal": c.pr,
                "T_evap_cal": c.T_evap,
                "eta_v_cal": c.eta_v,
                "eta_ov_cal": c.eta_ov,
                "f_loss_cal": c.f_loss,
                "Q_cmp_loss_cal": c.Q_cmp_loss,
                "below_isentropic": c.below_isentropic,
                "extrapolated": c.extrapolated,
            }
        )
    return CompressorCalibration(
        scale=CompressorMapScale(k_ov=k_ov),
        points=pd.DataFrame(frame),
        excluded=excluded,
        adapter=adapter.name,
        passes=tuple(passes),
        cycle_evaluations=len(solved) * len(rows),
    )
