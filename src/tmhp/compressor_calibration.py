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
    For 1 kg of refrigerant let ``w`` be the isentropic work, ``x`` the default
    map's ``1/eta_ov - 1``, ``q`` the heat taken from the outdoor air and
    ``e_fan`` the fan's electricity. Then ::

        electricity = w + k_ov w x + e_fan
        heat        = q + (1 - f_loss) (w + k_ov w x)

    Both are straight lines in ``k_ov``, and the COP is one divided by the
    other. Divided by the constant term of the electricity it reads ::

        COP = (a + b k_ov) / (1 + g k_ov)

    The frost correction keeps this form. A full cycle also moves its
    temperatures a little when ``k_ov`` changes, so ``a``, ``b`` and ``g`` are
    not computed from the enthalpies of one cycle: each row's curve passes
    through three full cycles, which hold that effect.

The fit
    1. Solve every row with the full cycle at three values of ``k_ov``
       (:data:`START_VALUES`); they give the row's ``a``, ``b`` and ``g``.
    2. Take the ``k_ov`` with the smallest sum of
       ``ln(COP_model / COP_catalogue)**2`` over the rows, the COPs read from
       the curves.
    3. Solve every row with the full cycle at this ``k_ov`` and put it in place
       of the nearest of the three values. Repeat 2 and 3 until ``k_ov`` moves
       by less than :data:`K_OV_TOLERANCE`.

    The start values therefore do not decide the result, and every reported COP
    is of a full cycle. One pass, so four cycles per row, is usually enough when
    ``k_ov`` lies between the start values.

    The logarithm weighs a model that is a factor too high like one that is the
    same factor too low, and gives the same ``k_ov`` for the electricity as for
    the COP, since at a given capacity one is the inverse of the other. Every
    row counts the same.

What is reported
    :attr:`CompressorCalibration.points` lists the COP error of every row before
    and after the fit. One factor moves all rows together, so some rows can end
    further off; they are listed, not limited. ``error_held_out`` is the error
    of a row at the ``k_ov`` fitted without it (five folds). A row without a
    result at one of the values solved is left out of the fit and listed in
    :attr:`CompressorCalibration.excluded` with that ``k_ov`` and the reason.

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
    "K_OV_TOLERANCE",
    "START_VALUES",
    "BoilerCatalogue",
    "CalibrationVersionError",
    "CatalogueAdapter",
    "CataloguePoint",
    "CompressorCalibration",
    "PointOutcome",
    "calibrate_compressor",
]

#: The ``k_ov`` values every row is first solved at. They do not decide the result: with steps from 0.05 to 0.35
#: either side of 1 the fits of ten catalogues end at the same ``k_ov`` (``validation/calibration/method.py``).
START_VALUES: tuple[float, float, float] = (0.7, 1.0, 1.3)
#: Search limits of ``k_ov``: they take the best point of the default ``eta_ov`` map at an evaporating
#: temperature of 0 °C, 0.66, to 0.87 and to 0.39.
K_OV_LIMITS: tuple[float, float] = (0.3, 3.0)
#: Relative change of ``k_ov`` below which the fit stops.
K_OV_TOLERANCE = 1e-3

#: Passes after which the fit stops in any case.
_MAX_PASSES = 10
#: Folds of the held-out errors, and the seed of their split.
_N_FOLDS = 5
_FOLD_SEED = 0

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
    """What a model gives at one catalogue row; ``feasible`` False carries the ``reason``."""

    feasible: bool
    reason: str = "none"
    cop: float = math.nan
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


def _number(result: Mapping[str, Any], key: str) -> float:
    """The finite number a result row holds under ``key``, or NaN."""
    try:
        value = float(result[key])
    except (KeyError, TypeError, ValueError):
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
        T_entering, m_dot_w = en14511_condenser_water(point.T_w_out, point.Q)
        try:
            result = model.analyze_steady(
                T_tank_w=T_entering, T0=point.T0, Q_ref_tank=point.Q, m_dot_w=m_dot_w, return_dict=True
            )
        except (InvalidCompressorEfficiency, ValueError, ArithmeticError) as exc:
            return PointOutcome(False, f"error: {type(exc).__name__}")
        failure = result.get("failure_reason", "none")
        if failure != "none":
            return PointOutcome(False, str(failure))
        delivered = abs(_number(result, "Q_ref_tank [W]"))
        cop = _number(result, "cop_sys [-]")
        if not (math.isfinite(cop) and cop > 0 and math.isfinite(delivered)):
            return PointOutcome(False, "no_cop")
        if delivered < point.Q * (1.0 - CAPACITY_SHORT_TOL):
            return PointOutcome(False, "capacity_short")
        return PointOutcome(
            True,
            cop=cop,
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
        values = {q: float(row[mapping[q]]) for q in _COLUMNS}
        if not (math.isfinite(values["cop"]) and values["cop"] > 0):
            raise ValueError(f"catalogue row {len(out)}: cop must be positive, got {values['cop']!r}")
        out.append(CataloguePoint(**values))
    if not out:
        raise ValueError("the catalogue has no rows")
    return out


def _kilowatt_hint(rows: Sequence[CataloguePoint]) -> str:
    """What to say of a table whose capacities all look like kilowatts; empty for any other table."""
    largest = max((abs(p.Q) for p in rows if math.isfinite(p.Q)), default=math.inf)
    if not 0 < largest < KILOWATT_SLIP_W:
        return ""
    return f"Q is in watts, and the largest in the catalogue is {largest:g}: it looks like kilowatts"


# ---------------------------------------------------------------- COP curves


def cop_curves(k_ov: Sequence[float], cop: np.ndarray) -> np.ndarray:
    """``a``, ``b`` and ``g`` of each row's ``COP = (a + b k_ov) / (1 + g k_ov)`` (one row of the result each).

    ``cop`` has a row per operating point and a column for each of the three
    values of ``k_ov``; the curve passes through the three COPs. A row whose
    COPs no such curve joins gives a non-finite ``g``.
    """
    k1, k2, k3 = k_ov
    c1, c2, c3 = cop.T
    low, high = (c2 - c1) / (k2 - k1), (c3 - c2) / (k3 - k2)
    with np.errstate(divide="ignore", invalid="ignore"):
        g = np.where(low == high, 0.0, (high - low) / (k1 * low - k3 * high))
        b = low + g * (c1 + k2 * low)
        a = c1 + (c1 * g - b) * k1
    return np.column_stack([a, b, g])


def curve_cop(curves: np.ndarray, k_ov: float) -> np.ndarray:
    """The COP each curve of :func:`cop_curves` gives at ``k_ov``."""
    a, b, g = curves.T
    return np.asarray((a + b * k_ov) / (1.0 + g * k_ov))


def positive_curves(curves: np.ndarray) -> np.ndarray:
    """Whether each curve gives a positive COP all over :data:`K_OV_LIMITS`.

    Numerator and denominator are straight lines, so their values at the two
    limits decide.
    """
    a, b, g = curves.T
    with np.errstate(invalid="ignore"):
        return np.all([(a + b * k > 0) & (1.0 + g * k > 0) for k in K_OV_LIMITS], axis=0) & np.isfinite(curves).all(1)


def best_k_ov(curves: np.ndarray, cop: np.ndarray) -> float:
    """The ``k_ov`` within :data:`K_OV_LIMITS` with the smallest sum of ``ln(COP_curve / cop)**2`` over the rows."""
    from scipy.optimize import minimize_scalar

    def loss(ln_k: float) -> float:
        return float(np.sum(np.log(curve_cop(curves, math.exp(ln_k)) / cop) ** 2))

    # Every curve falls with k_ov, so the sum has one minimum unless rows contradict each other by a factor of two.
    limits = [math.log(k) for k in K_OV_LIMITS]
    return math.exp(minimize_scalar(loss, bounds=limits, method="bounded", options={"xatol": 1e-9}).x)


def _folds(n: int, k: int, seed: int) -> list[np.ndarray]:
    """``range(n)`` split at random into ``k`` parts of equal size (within one), each sorted; at least two parts."""
    k = max(2, min(k, n))
    order = np.random.default_rng(seed).permutation(n)
    return [np.sort(order[i::k]) for i in range(k)]


def held_out_cop(curves: np.ndarray, cop: np.ndarray) -> np.ndarray:
    """The COP of each row at the ``k_ov`` fitted without it (five folds); NaN for a table of one row."""
    out = np.full(len(cop), math.nan)
    if len(cop) > 1:
        for test in _folds(len(cop), _N_FOLDS, _FOLD_SEED):
            rest = np.delete(np.arange(len(cop)), test)
            out[test] = curve_cop(curves[test], best_k_ov(curves[rest], cop[rest]))
    return out


# ---------------------------------------------------------------- result


@dataclass
class CompressorCalibration:
    """The result of :func:`calibrate_compressor`.

    :attr:`scale` is what a model takes (``compressor_scale=cal.scale``).
    :attr:`points` has one row per catalogue row: the catalogue values, whether
    the row was fitted, the COP of the default model (``cop_default``) and of
    the calibrated one (``cop_cal``), the relative COP errors
    ``error_default``, ``error_cal`` and ``error_held_out`` (0.05 = 5 % above
    the catalogue), and what the two models give there. :attr:`excluded` lists
    the rows left out of the fit, the ``k_ov`` at which each has no result, and
    why.
    """

    scale: CompressorMapScale
    points: pd.DataFrame
    excluded: list[dict[str, Any]]
    adapter: str
    #: The ``k_ov`` of each pass; the last is the fitted one.
    passes: tuple[float, ...]
    #: Whether another pass would move ``k_ov`` by less than :data:`K_OV_TOLERANCE`.
    converged: bool
    #: Full cycles solved, over all rows and values of ``k_ov``.
    cycle_evaluations: int
    coefficient_version: str = COEFFICIENT_VERSION

    @property
    def k_ov(self) -> float:
        """The fitted factor (``scale.k_ov``)."""
        return self.scale.k_ov

    @property
    def at_limit(self) -> bool:
        """Whether ``k_ov`` rests on one of its search limits (:data:`K_OV_LIMITS`)."""
        low, high = K_OV_LIMITS
        return self.k_ov <= low * (1.0 + K_OV_TOLERANCE) or self.k_ov >= high * (1.0 - K_OV_TOLERANCE)

    @property
    def mean_abs_error(self) -> dict[str, float]:
        """Mean absolute COP error of the fitted rows: ``"default"``, ``"cal"`` and ``"held_out"`` (0.05 = 5 %)."""
        rows = self.points[self.points["fitted"].astype(bool)]
        return {name: float(rows[f"error_{name}"].abs().mean()) for name in ("default", "cal", "held_out")}

    def plot_parity(self, *, title: str | None = None):
        """:func:`tmhp.compressor_plots.plot_cop_parity`: default maps against the calibrated scale."""
        from .compressor_plots import plot_cop_parity

        df = self.points[self.points["fitted"].astype(bool)]
        return plot_cop_parity(df["cop"], df["cop_default"], df["cop_cal"], title=title)

    def plot_map(self, quantity: str = "eta_ov", **kwargs):
        """:func:`tmhp.compressor_plots.plot_compressor_map`: the default maps before, :attr:`scale` after."""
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
                "scale": self.scale.as_dict(),
                "passes": self.passes,
                "converged": self.converged,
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
        than applied. So is a record of another layout (``ValueError``); fitting
        the catalogue again takes about a second.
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
            scale=CompressorMapScale(**data["scale"]),
            points=pd.DataFrame({k: [np.nan if v is None else v for v in col] for k, col in data["points"].items()}),
            excluded=list(data["excluded"]),
            adapter=data["adapter"],
            passes=tuple(float(k) for k in data["passes"]),
            converged=bool(data["converged"]),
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
        For a table that cannot be read, and when no row has a result at every
        value of ``k_ov`` solved: there is nothing to fit.

    Warns
    -----
    UserWarning
        When every ``Q`` is below 300 W, which looks like kilowatts, when
        ``k_ov`` ends on one of its search limits, and when it still moves after
        the last pass.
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
            f"k_ov ends on its search limit ({cal.k_ov:.3g}): the catalogue is further from the model than k_ov between "
            f"{K_OV_LIMITS[0]:g} and {K_OV_LIMITS[1]:g} reaches",
            UserWarning,
            stacklevel=2,
        )
    if not cal.converged:
        warnings.warn(
            f"k_ov still moves after {len(cal.passes)} passes: {', '.join(f'{k:.4g}' for k in cal.passes)}",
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


def _why_excluded(solved: Mapping[float, Sequence[PointOutcome]], i: int) -> dict[str, Any]:
    """The first ``k_ov`` at which row ``i`` has no result, the default model's 1 before the others, and why."""
    for k in sorted(solved, key=lambda k: k != 1.0):
        if not solved[k][i].feasible:
            return {"row": i, "k_ov": k, "reason": solved[k][i].reason}
    return {"row": i, "k_ov": None, "reason": "no_cop_curve"}


def _calibrate(
    make_model: Callable[[CompressorMapScale], Any], rows: list[CataloguePoint], adapter: CatalogueAdapter
) -> CompressorCalibration:
    """The fit of the module docstring; ``ValueError`` when no row can be fitted."""
    cop = np.array([p.cop for p in rows])
    values = list(START_VALUES)
    solved = {k: _solve_rows(make_model, rows, adapter, k) for k in values}

    def fit() -> tuple[np.ndarray, np.ndarray, float]:
        """The rows with a result at every ``k_ov`` solved, their curves through the present three, the best ``k_ov``."""
        curves = cop_curves(values, np.array([[o.cop for o in solved[k]] for k in values]).T)
        solvable = np.all([[o.feasible for o in outcomes] for outcomes in solved.values()], axis=0)
        used = np.flatnonzero(solvable & positive_curves(curves))
        if not len(used):
            counts = Counter(str(_why_excluded(solved, i)["reason"]) for i in range(len(rows)))
            reasons = ", ".join(f"{reason} ({n})" for reason, n in counts.most_common())
            hint = _kilowatt_hint(rows)
            raise ValueError(
                f"the model solves none of the {len(rows)} catalogue rows at every k_ov of "
                f"{', '.join(f'{k:.3g}' for k in solved)}: {reasons}" + (f". {hint}" if hint else "")
            )
        return used, curves[used], best_k_ov(curves[used], cop[used])

    passes: list[float] = []
    converged = False
    _, _, refitted = fit()
    while not converged and len(passes) < _MAX_PASSES:
        k_ov = refitted
        passes.append(k_ov)
        if k_ov not in solved:
            solved[k_ov] = _solve_rows(make_model, rows, adapter, k_ov)
        values[min(range(3), key=lambda i: abs(math.log(values[i] / k_ov)))] = k_ov
        used, curves, refitted = fit()
        converged = abs(refitted / k_ov - 1.0) < K_OV_TOLERANCE

    fitted = np.zeros(len(rows), dtype=bool)
    fitted[used] = True
    held_out = np.full(len(rows), math.nan)
    held_out[used] = held_out_cop(curves, cop[used])
    frame = []
    for i, (p, d, c) in enumerate(zip(rows, solved[1.0], solved[k_ov], strict=True)):
        frame.append(
            {
                "row": i,
                "T0": p.T0,
                "T_w_out": p.T_w_out,
                "Q": p.Q,
                "cop": p.cop,
                "fitted": bool(fitted[i]),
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
        excluded=[_why_excluded(solved, i) for i in range(len(rows)) if not fitted[i]],
        adapter=adapter.name,
        passes=tuple(passes),
        converged=converged,
        cycle_evaluations=len(solved) * len(rows),
    )
