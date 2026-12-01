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

Since #274 a model takes these only as a
:class:`tmhp.compressor_efficiency.CompressorMapScale` (:func:`scale`), whose
shape factors are written about the rounded peak (70 rev/s, PR 3.79) with an
additive pressure-ratio shift. The level factors, ``dN`` and ``sN`` map onto
it exactly; ``sl`` and a nonzero ``dl`` map onto a stretch about PR 3.79 and
the shift that moves the peak to the same pressure ratio, which read the map
slightly differently away from the peak (about 2e-5 in eta_ov for sl = 0.9). The committed results under ``results/`` were made before
#274 with the parameters as written above (the models were then given the
maps as efficiency callables) and have not been rerun.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

from tmhp.compressor_efficiency import (
    ETA_OV_PEAK_PR,
    ETA_OV_PEAK_RPS,
    CompressorMapScale,
    InvalidCompressorEfficiency,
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


def scale(params: Params) -> CompressorMapScale:
    """The library's scale factors for ``params`` (see the module docstring for what maps exactly)."""
    return CompressorMapScale(
        k_v=params.lambda_v,
        k_ov=params.kappa_ov,
        k_f=params.lambda_f,
        # N~ = N* + (N - N* - dN) / sN about 70.04 rev/s is the same about 70 rev/s with this shift
        delta_N=params.dN + (ETA_OV_PEAK_RPS - PEAK_N) * (params.sN - 1.0),
        w_N=params.sN,
        # the peak moves to the same pressure ratio
        delta_r=PEAK_PR * math.exp(params.dl) - ETA_OV_PEAK_PR if params.dl != 0.0 else 0.0,
        w_r=params.sl,
    )


def efficiencies(params: Params) -> dict[str, CompressorMapScale]:
    """Constructor keywords for a calibrated model: ``compressor_scale``."""
    return {"compressor_scale": scale(params)}
