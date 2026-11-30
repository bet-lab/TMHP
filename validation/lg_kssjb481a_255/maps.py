"""Calibrated compressor maps: level scales (#189) and the peak-coordinate transform C (#91).

Parameters (identity in brackets)::

    lambda_v [1]   eta_v'  = lambda_v * eta_v(PR, N, T_e)
    kappa_ov [1]   1/eta_ov' - 1 = kappa_ov * (1/eta_ov,0 - 1)
    lambda_f [1]   f_loss' = lambda_f * f_loss(PR, N)
    dN [0 rev/s]   speed of the eta_ov peak moves by dN
    sN [1]         width of eta_ov along N, relative to the peak
    dl [0]         ln r_p of the eta_ov peak moves by dl (the peak r_p is multiplied by exp(dl))
    sl [1]         width of eta_ov along ln r_p

The shape transform acts on eta_ov only, around the default map's peak
(N*, l*) = (70.04 rev/s, ln 3.7858), which does not depend on T_e::

    N~ = N* + (N - N* - dN) / sN
    l~ = l* + (l - l* - dl) / sl
    eta_ov,0 = map_eta_ov(exp(l~), N~, T_e)

The pressure-ratio transform works on ln r_p, the variable the map is written
in; a transformed r_p = exp(l~) is always positive.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

from tmhp.compressor_efficiency import (
    DOMAIN,
    InvalidCompressorEfficiency,
    SuctionState,
    SuctionStateRequired,
    map_eta_ov,
    map_eta_v,
    map_f_loss,
)

#: Peak of the default eta_ov map inside its data (scripts/data/gen_compressor_map_data.py, #253).
PEAK_PR = 3.7858
PEAK_N = 70.04
PEAK_L = math.log(PEAK_PR)


@dataclass(frozen=True)
class Params:
    lambda_v: float = 1.0
    kappa_ov: float = 1.0
    lambda_f: float = 1.0
    dN: float = 0.0
    sN: float = 1.0
    dl: float = 0.0
    sl: float = 1.0

    def as_dict(self) -> dict[str, float]:
        return asdict(self)

    @property
    def peak(self) -> tuple[float, float]:
        """(r_p, N) of the calibrated eta_ov peak."""
        return PEAK_PR * math.exp(self.dl), PEAK_N + self.dN


IDENTITY = Params()


def transformed(params: Params, pressure_ratio: float, rps: float) -> tuple[float, float]:
    """(r_p~, N~): where the calibrated eta_ov looks the default map up."""
    l = math.log(pressure_ratio)
    l_t = PEAK_L + (l - PEAK_L - params.dl) / params.sl
    n_t = PEAK_N + (rps - PEAK_N - params.dN) / params.sN
    return math.exp(l_t), n_t


def eta_ov(params: Params, pressure_ratio: float, rps: float, T_evap_C: float) -> float:
    pr_t, n_t = transformed(params, pressure_ratio, rps)
    base = map_eta_ov(pr_t, n_t, T_evap_C)
    if not base > 0.0:
        raise InvalidCompressorEfficiency(f"default eta_ov {base!r} at the transformed point")
    return 1.0 / (1.0 + params.kappa_ov * (1.0 / base - 1.0))


def f_loss(params: Params, pressure_ratio: float, rps: float) -> float:
    return params.lambda_f * map_f_loss(pressure_ratio, rps)


def eta_v(params: Params, pressure_ratio: float, rps: float, T_evap_C: float) -> float:
    return params.lambda_v * map_eta_v(pressure_ratio, rps, T_evap_C)


class Diagnostics:
    """Counts what the cycle evaluated (shared by the three callables of one model)."""

    def __init__(self) -> None:
        self.calls = 0
        self.eta_is_above_one = 0
        self.eta_v_above_one = 0
        self.lookup_outside = 0  # transformed eta_ov lookup outside the map's data

    def as_dict(self) -> dict[str, int]:
        return dict(vars(self))


class CalibratedEfficiency:
    """One package quantity of the calibrated maps, called ``model(PR, rps, state)``."""

    needs_state = True

    def __init__(self, quantity: str, params: Params, diagnostics: Diagnostics | None = None) -> None:
        self.quantity = quantity
        self.params = params
        self.diagnostics = diagnostics

    def __call__(self, pressure_ratio: float, rps: float, state: SuctionState | None = None) -> float:
        if state is None:
            raise SuctionStateRequired(f"calibrated {self.quantity} needs the suction state")
        if not (math.isfinite(pressure_ratio) and pressure_ratio > 0.0 and math.isfinite(rps)):
            raise InvalidCompressorEfficiency(f"no map value at PR={pressure_ratio!r}, rps={rps!r}")
        T_e = state.T_evap_K - 273.15
        p = self.params
        d = self.diagnostics
        if self.quantity == "eta_cmp":
            return 1.0 - f_loss(p, pressure_ratio, rps)
        if self.quantity == "eta_cmp_vol":
            value = eta_v(p, pressure_ratio, rps, T_e)
            if d is not None:
                d.eta_v_above_one += value > 1.0
            return value
        eta_em = 1.0 - f_loss(p, pressure_ratio, rps)
        if not eta_em > 0.0:
            raise InvalidCompressorEfficiency("calibrated loss share leaves no input for the gas")
        value = eta_ov(p, pressure_ratio, rps, T_e) / eta_em
        if d is not None:
            d.calls += 1
            d.eta_is_above_one += value > 1.0
            pr_t, n_t = transformed(p, pressure_ratio, rps)
            d.lookup_outside += not DOMAIN.contains(pr_t, n_t, T_e)
        return value


def efficiencies(params: Params, diagnostics: Diagnostics | None = None) -> dict[str, CalibratedEfficiency]:
    """Constructor keywords ``eta_cmp_isen``, ``eta_cmp_vol``, ``eta_cmp`` for a calibrated model."""
    return {q: CalibratedEfficiency(q, params, diagnostics) for q in ("eta_cmp_isen", "eta_cmp_vol", "eta_cmp")}
