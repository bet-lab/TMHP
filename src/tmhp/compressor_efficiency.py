"""Compressor efficiency: the three quantities, the default maps and the scale factors on them.

A heat-pump model describes its compressor by three quantities, each defined
from the states and flows around the compressor:

``eta_v`` -- volumetric efficiency
    ``eta_v = m_dot / (rho_1 V N)``: the delivered fraction of the swept
    volume. It sets the mass flow.
``eta_ov`` -- overall efficiency
    ``eta_ov = m_dot (h_2s - h_1) / E_cmp``: the isentropic enthalpy rise of
    the flow over the electrical input at the **inverter input** (grid side;
    the drive is not modelled apart from the compressor). It sets the power.
``f_loss`` -- heat-loss share
    ``f_loss = Q_cmp_loss / E_cmp``: the share of the electrical input that
    leaves the compressor as heat instead of reaching the gas.

The cycle closes the compressor with these three alone (#274)::

    m_dot      = rho_1 V N eta_v
    E_cmp      = m_dot (h_2s - h_1) / eta_ov
    Q_cmp_loss = f_loss E_cmp
    h_2        = h_1 + (E_cmp - Q_cmp_loss) / m_dot

so the discharge enthalpy follows from the energy balance and has no
efficiency of its own (:func:`discharge_enthalpy`). No isentropic or
electromechanical efficiency is defined: with heat leaving the shell, the
irreversibility of the compression cannot be told apart from the mechanical
and electrical losses by what is measured outside the compressor. ``h_2`` may
lie below ``h_2s`` when the heat loss is large (``f_loss > 1 - eta_ov``).

Default maps
------------
Three maps of one compressor, fitted to the 134 measured points of a 46 cm3
R290 scroll (Ossorio's thesis, Appendix 1; the same tests as Compressor A of
Ossorio & Navarro-Peris 2023) with the electrical input as compressor plus
inverter (#217, #218), where each quantity is computed from the measured
states as defined above (``h_2`` from the measured discharge temperature).
They have ten constants (#442)::

    w / eta_ov = c . [w, p_c, p_c / n, n^2]
    eta_v      = c . [1, PR, PR / n]
    f_loss     = c . [1, PR, PR / n]

``PR``
    pressure ratio, discharge over suction pressure.
``n``
    speed over 60 rev/s (:data:`N_REF_RPS`).
``p_c``
    discharge pressure [bar].
``w``
    isentropic compression work of 1 m3 of suction gas,
    ``w = rho_1 (h_2s - h_1)`` [bar; 1 bar = 100 kJ/m3]
    (:func:`compression_work`). ``w / eta_ov`` is then the electrical input
    per 1 m3 of suction gas.

``eta_v`` and ``f_loss`` are the same for every refrigerant. ``eta_ov`` is
not: at one pressure ratio and speed, ``w`` and ``p_c`` depend on the
refrigerant and on the evaporating temperature, so a model evaluates the map
with the suction state and the pressures of the cycle it solves. The same ten
constants serve every refrigerant and every machine. The fit, its data and
its scores are archived in ``validation/coefficients/<COEFFICIENT_VERSION>/``
(README there, with the comparison against the 21-constant polynomials these
maps replace); the constants between the ``GENERATED`` markers below are
emitted from that archive by ``validation/compressor_maps/ossorio_te/emit.py``.

Scale factors
-------------
A model does not take efficiencies of its own: the maps are the same for
every machine, and a target machine is followed by scaling them
(:class:`CompressorMapScale`, constructor argument ``compressor_scale``)::

    eta_v'        = k_v eta_v
    f_loss'       = k_f f_loss
    1/eta_ov' - 1 = k_ov (1/eta_ov - 1)

Each factor is one number for all operating points; the default 1 gives the
map as it is.

Outside their data the maps are followed as they are -- nothing is held or
clamped there; the range rule below is the only bound.

Rules
-----
* Range (:func:`check_efficiencies`): ``eta_v > 0`` (finite, no upper bound),
  ``0 < eta_ov <= 1`` and ``0 <= f_loss < 1``. A value outside makes the
  operating point infeasible (:class:`InvalidCompressorEfficiency`); nothing
  is clipped.
* Data domain: the maps carry the domain of their fitting data
  (:class:`MapDomain`): the speeds 30-110 rev/s and the convex (PR, T_e) hull
  of the measured points. It feeds the ``efficiency_extrapolated`` flag of a
  result and nothing else (:meth:`CompressorMapScale.extrapolated`).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, fields
from functools import wraps
from typing import Any, NamedTuple, cast

# --- BEGIN GENERATED Ossorio map coefficients ---
# Emitted by ``python -m validation.compressor_maps.ossorio_te.emit`` from
# validation/coefficients/ossorio-r290-2027-01-01/coefficients.json.
COEFFICIENT_VERSION = "ossorio-r290-2027-01-01"
MAP_TERMS: dict[str, tuple[str, ...]] = {
    "eta_ov": ("w", "p_c", "p_c/n", "n^2"),
    "eta_v": ("1", "PR", "PR/n"),
    "f_loss": ("1", "PR", "PR/n"),
}
MAP_COEFFICIENTS: dict[str, tuple[float, ...]] = {
    "eta_ov": (0.5031144244479493, 0.2179763219056507, 0.1028324846813059, 0.7222787760491728),
    "eta_v": (1.0075313414111855, -0.009276915458912467, -0.005642764191243729),
    "f_loss": (0.09583349016110566, -0.002787041142665185, 0.008386880308613967),
}
MAP_DOMAIN: dict[str, Any] = {
    "N_rps": (30.0, 110.0),
    "hull_PR_Te": (
        (8.226673213867404, -30.22),
        (12.667054686847852, -30.11),
        (2.22284856625581, 25.0),
        (1.796478696296018, 25.05),
        (1.440381993403251, 24.99),
        (1.439120643473566, 24.97),
        (1.7587340092509858, 0.01),
        (3.402611370202053, -19.91),
        (3.4247891359756553, -20.01),
    ),
}
# --- END GENERATED Ossorio map coefficients ---

#: The three quantities, in the order :class:`CompressorEfficiencies` holds them.
QUANTITIES = ("eta_v", "eta_ov", "f_loss")

#: Speed [rev/s] the maps divide by: ``n = N / N_REF_RPS``.
N_REF_RPS = 60.0

_PA_PER_BAR = 1.0e5


class InvalidCompressorEfficiency(ValueError):
    """An evaluated compressor quantity lies outside its range, or a map has no value at the point."""


@dataclass(frozen=True)
class HullDomain:
    """Convex polygon in a plane, vertices counter-clockwise (used for the data domain)."""

    vertices: tuple[tuple[float, float], ...]

    def contains(self, x: float, y: float, rtol: float = 0.0) -> bool:
        """Whether (x, y) lies inside (``rtol``: also accept a point that far outside, relatively)."""
        if self._inside(x, y):
            return True
        if rtol <= 0.0:
            return False
        return any(
            self._inside(x * (1.0 + a * rtol), y * (1.0 + b * rtol))
            for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1))
        )

    def _inside(self, x: float, y: float) -> bool:
        if not (math.isfinite(x) and math.isfinite(y)):
            return False
        v = self.vertices
        sign = 0.0
        for (x1, y1), (x2, y2) in zip(v, v[1:] + v[:1], strict=True):
            cross = (x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)
            if cross == 0.0:
                continue
            if sign == 0.0:
                sign = cross
            elif (cross > 0.0) != (sign > 0.0):
                return False
        return True


def _hull(vertices: tuple[tuple[float, float], ...]) -> HullDomain:
    """Hull with counter-clockwise vertices (the archive writes scipy ConvexHull order)."""
    area = sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(vertices, vertices[1:] + vertices[:1], strict=True))
    return HullDomain(tuple(vertices) if area > 0 else tuple(reversed(vertices)))


@dataclass(frozen=True)
class MapDomain:
    """Data domain of the default maps: a speed range and the convex (PR, T_e) hull of the measured points.

    Used for the ``efficiency_extrapolated`` flag only: outside it the maps
    are followed as they are (no hold, no clamp).
    """

    hull_PR_Te: HullDomain
    rps_range: tuple[float, float]

    def contains(self, pressure_ratio: float, rps: float, T_evap_C: float | None = None, rtol: float = 0.0) -> bool:
        """Whether (PR, N[, T_e]) lies inside; without ``T_evap_C`` only the speed range is checked."""
        lo, hi = self.rps_range
        if not (math.isfinite(rps) and lo * (1.0 - rtol) <= rps <= hi * (1.0 + rtol)):
            return False
        if T_evap_C is None:
            return True
        return self.hull_PR_Te.contains(pressure_ratio, T_evap_C, rtol=rtol)


DOMAIN = MapDomain(_hull(MAP_DOMAIN["hull_PR_Te"]), MAP_DOMAIN["N_rps"])


def compression_work(rho_suction: float, h_suction: float, h_isentropic: float) -> float:
    """Isentropic compression work of 1 m3 of suction gas, ``w = rho_1 (h_2s - h_1)`` [Pa = J/m3]."""
    return rho_suction * (h_isentropic - h_suction)


#: A compression work below this share of the discharge pressure is round-off. At a pressure ratio of 1 + e the share is
#: about e.
_NO_WORK = 1e-9


def _relative_speed(rps: float) -> float:
    """``n = N / 60``; :class:`InvalidCompressorEfficiency` unless the speed is finite and positive."""
    if not (math.isfinite(rps) and rps > 0.0):
        raise InvalidCompressorEfficiency(f"no map value at rps={rps!r}")
    return rps / N_REF_RPS


def _ratio_map(quantity: str, pressure_ratio: float, rps: float) -> float:
    """``c . [1, PR, PR / n]`` of ``eta_v`` or ``f_loss``."""
    n = _relative_speed(rps)
    if not (math.isfinite(pressure_ratio) and pressure_ratio > 0.0):
        raise InvalidCompressorEfficiency(f"no map value at PR={pressure_ratio!r}")
    c0, c1, c2 = MAP_COEFFICIENTS[quantity]
    return c0 + c1 * pressure_ratio + c2 * pressure_ratio / n


def map_eta_v(pressure_ratio: float, rps: float) -> float:
    """Volumetric efficiency ``m_dot / (rho_1 V N)`` of the default map."""
    return _ratio_map("eta_v", pressure_ratio, rps)


def map_eta_ov(work: float, P_discharge: float, rps: float) -> float:
    """Overall efficiency ``m_dot (h_2s - h_1) / E_cmp`` of the default map, E_cmp the compressor + inverter input.

    ``work`` is :func:`compression_work` [Pa] and ``P_discharge`` the
    discharge pressure [Pa]. Without a positive work (a discharge pressure at
    or below the suction pressure) the map has no value
    (:class:`InvalidCompressorEfficiency`). Between equal pressures the fluid
    properties can leave a work of round-off size; it counts as none.
    """
    n = _relative_speed(rps)
    if not (math.isfinite(work) and math.isfinite(P_discharge) and work > _NO_WORK * P_discharge > 0.0):
        raise InvalidCompressorEfficiency(f"no map value at w={work!r} Pa, p_c={P_discharge!r} Pa")
    w, p_c = work / _PA_PER_BAR, P_discharge / _PA_PER_BAR
    c_w, c_p, c_pn, c_n = MAP_COEFFICIENTS["eta_ov"]
    return w / (c_w * w + c_p * p_c + c_pn * p_c / n + c_n * n * n)


def map_f_loss(pressure_ratio: float, rps: float) -> float:
    """Heat-loss share ``Q_cmp_loss / E_cmp`` of the default map."""
    return _ratio_map("f_loss", pressure_ratio, rps)


class CompressorEfficiencies(NamedTuple):
    """The three compressor quantities at one operating point (:data:`QUANTITIES`)."""

    eta_v: float
    eta_ov: float
    f_loss: float


def check_efficiencies(eta_v: float, eta_ov: float, f_loss: float) -> CompressorEfficiencies:
    """The three quantities if each lies in its range, else :class:`InvalidCompressorEfficiency`.

    * ``eta_v > 0`` and finite, with no upper bound: it is a measured ratio,
      ``m_dot / (rho_1 V N)`` with ``rho_1`` at the suction port, and the
      measured points of the default map reach 1.01 at a low pressure ratio and
      a warm evaporator, so a value above one is an operating point, not an
      error.
    * ``0 < eta_ov <= 1``: no flow is compressed for nothing, and the hermetic
      compressors the maps describe take at least the isentropic work; a
      value above one is a map or scale outside what the model represents.
    * ``0 <= f_loss < 1``: zero is an adiabatic compressor; a negative share
      would be heat gained through the shell, which runs hotter than its
      surroundings, and a share of one or more leaves nothing for the gas.
    """
    if not (math.isfinite(eta_v) and eta_v > 0.0):
        raise InvalidCompressorEfficiency(f"eta_v must be finite and positive, got {eta_v!r}")
    if not (math.isfinite(eta_ov) and 0.0 < eta_ov <= 1.0):
        raise InvalidCompressorEfficiency(f"eta_ov must lie in (0, 1], got {eta_ov!r}")
    if not (math.isfinite(f_loss) and 0.0 <= f_loss < 1.0):
        raise InvalidCompressorEfficiency(f"f_loss must lie in [0, 1), got {f_loss!r}")
    return CompressorEfficiencies(eta_v, eta_ov, f_loss)


def discharge_enthalpy(h_suction: float, h_isentropic: float, eta_ov: float, f_loss: float) -> float:
    """Discharge enthalpy ``h_2 = h_1 + (E_cmp - Q_cmp_loss) / m_dot`` [J/kg].

    With ``E_cmp = m_dot (h_2s - h_1) / eta_ov`` and ``Q_cmp_loss = f_loss
    E_cmp`` this is ``h_1 + (1 - f_loss) (h_2s - h_1) / eta_ov``; it lies below
    ``h_2s`` when ``f_loss > 1 - eta_ov``.
    """
    return h_suction + (1.0 - f_loss) * (h_isentropic - h_suction) / eta_ov


def compressor_power(m_dot: float, h_suction: float, h_isentropic: float, eta_ov: float) -> float:
    """Electrical input ``E_cmp = m_dot (h_2s - h_1) / eta_ov`` [W]."""
    return m_dot * (h_isentropic - h_suction) / eta_ov


def restate_compressor_loss(result: dict[str, Any], power_key: str = "E_cmp [W]") -> None:
    """Set ``Q_cmp_loss [W]`` of a result row to ``f_loss [-]`` times its compressor input, in place.

    For a row whose compressor input has been averaged after the cycle was
    solved (frost and defrost): the shell loss is reported as
    the heat-loss share of the input the row reports. A row without the two
    keys, or with a non-finite share (an off row), is left as it is.
    """
    if "Q_cmp_loss [W]" not in result:
        return
    share = result.get("f_loss [-]")
    power = result.get(power_key)
    if isinstance(share, (int, float)) and isinstance(power, (int, float)) and math.isfinite(share):
        result["Q_cmp_loss [W]"] = float(share) * float(power)


_SCALE_FIELDS = ("k_v", "k_ov", "k_f")
_REMOVED_SCALE_FIELDS = ("delta_N", "w_N", "delta_r", "w_r")


@dataclass(frozen=True)
class CompressorMapScale:
    """Scale factors on the default compressor maps -- the only way to change a model's compressor.

    ``k_v`` and ``k_f`` multiply ``eta_v`` and ``f_loss``; ``k_ov`` multiplies
    ``1/eta_ov - 1``, the electrical input beyond the isentropic work over
    that work (see the module docstring for the formulas). The defaults give
    the maps as they are. ``k_v`` and ``k_ov`` must be positive and ``k_f``
    nonnegative (``ValueError`` otherwise); a factor that puts a quantity
    outside its range at an operating point makes that point infeasible
    (:func:`check_efficiencies`).

    The factors ``delta_N``, ``w_N``, ``delta_r`` and ``w_r`` of earlier
    releases are gone (#442): they moved and stretched the ``eta_ov`` map
    about its peak, a place the present map does not have as a constant.
    Passing one raises ``TypeError``.
    """

    k_v: float = 1.0
    k_ov: float = 1.0
    k_f: float = 1.0

    def __new__(cls, *args: Any, **kwargs: Any) -> CompressorMapScale:
        removed = [name for name in _REMOVED_SCALE_FIELDS if name in kwargs]
        if removed:
            raise TypeError(
                f"CompressorMapScale({removed[0]}=...) was removed (#442): delta_N, w_N, delta_r and w_r moved and "
                "stretched the eta_ov map about its peak in speed and pressure ratio, and the present eta_ov map has "
                "no such constants. Scale its level with k_ov (tmhp.calibrate_compressor fits k_ov to a catalogue)."
            )
        return super().__new__(cls)

    def __post_init__(self) -> None:
        for name in _SCALE_FIELDS:
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError(f"{name} must be a real number, got {value!r}")
            value = float(value)
            if not math.isfinite(value):
                raise ValueError(f"{name} must be finite, got {value!r}")
            object.__setattr__(self, name, value)
        for name in ("k_v", "k_ov"):
            if not getattr(self, name) > 0.0:
                raise ValueError(f"{name} must be positive, got {getattr(self, name)!r}")
        if not self.k_f >= 0.0:
            raise ValueError(f"k_f must be nonnegative, got {self.k_f!r}")

    @property
    def is_identity(self) -> bool:
        """Whether the scale leaves the default maps as they are."""
        return self == CompressorMapScale()

    def as_dict(self) -> dict[str, float]:
        """The three factors by name."""
        return {f.name: getattr(self, f.name) for f in fields(self)}

    def eta_v(self, pressure_ratio: float, rps: float) -> float:
        """Scaled volumetric efficiency (no range check)."""
        return self.k_v * map_eta_v(pressure_ratio, rps)

    def eta_ov(self, work: float, P_discharge: float, rps: float) -> float:
        """Scaled overall efficiency (no range check); arguments as :func:`map_eta_ov`."""
        value = map_eta_ov(work, P_discharge, rps)
        if self.k_ov == 1.0:
            return value
        # 1/eta' - 1 = k (1/eta - 1), written without the reciprocals
        return value / (value + self.k_ov * (1.0 - value))

    def f_loss(self, pressure_ratio: float, rps: float) -> float:
        """Scaled heat-loss share (no range check)."""
        return self.k_f * map_f_loss(pressure_ratio, rps)

    def evaluate(self, pressure_ratio: float, rps: float, P_discharge: float, work: float) -> CompressorEfficiencies:
        """The three quantities at one operating point, range-checked (:func:`check_efficiencies`).

        ``pressure_ratio`` [-], speed ``rps`` [rev/s], discharge pressure
        ``P_discharge`` [Pa] and ``work``, the isentropic compression work of
        1 m3 of suction gas [Pa] (:func:`compression_work`).
        """
        return check_efficiencies(
            self.eta_v(pressure_ratio, rps),
            self.eta_ov(work, P_discharge, rps),
            self.f_loss(pressure_ratio, rps),
        )

    def extrapolated(self, pressure_ratio: float, rps: float, T_evap_C: float | None = None, rtol: float = 0.0) -> bool:
        """Whether the maps are read outside their fitting data at ``(PR, N[, T_e])``.

        Without ``T_evap_C`` only the speed range is checked. ``rtol`` accepts
        a point that far outside, relatively. The factors do not change it.
        """
        return not DOMAIN.contains(pressure_ratio, rps, T_evap_C, rtol=rtol)


#: The default maps as they are.
IDENTITY_SCALE = CompressorMapScale()


def resolve_scale(scale: CompressorMapScale | None) -> CompressorMapScale:
    """``scale``, or the identity for ``None``; ``TypeError`` for anything else, a subclass included."""
    if scale is None:
        return IDENTITY_SCALE
    # exactly the class: a subclass could replace the maps, which no model takes (#274)
    if type(scale) is not CompressorMapScale:
        raise TypeError(f"compressor_scale must be a CompressorMapScale or None, got {type(scale).__name__}")
    return scale


def efficiency_extrapolated(
    scale: CompressorMapScale | None, pressure_ratio: float, rps: float, T_evap_C: float | None = None
) -> bool:
    """Whether the (scaled) maps are evaluated outside their fitting data at (PR, N[, T_e]).

    For a result row use ``PR = P_ref_cmp_out / P_ref_cmp_in``, ``N = cmp_rpm /
    60`` and ``T_e = T_ref_evap_sat``.
    """
    return resolve_scale(scale).extrapolated(pressure_ratio, rps, T_evap_C)


def reject_invalid_efficiency[F: Callable](function: F) -> F:
    """Return an infeasible state (``None``) where a compressor quantity is out of range."""

    @wraps(function)
    def wrapped(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except InvalidCompressorEfficiency:
            return None

    return cast(F, wrapped)
