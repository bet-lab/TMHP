"""The map parameters of the #255 study, and the library scale they give today.

Parameters (identity in brackets), as the committed results name them::

    lambda_v [1]   eta_v'  = lambda_v * eta_v
    kappa_ov [1]   1/eta_ov' - 1 = kappa_ov * (1/eta_ov - 1)
    lambda_f [1]   f_loss' = lambda_f * f_loss
    dN [0 rev/s]   speed of the eta_ov peak moved by dN
    sN [1]         width of eta_ov along N, relative to the peak
    dl [0]         ln r_p of the eta_ov peak moved by dl
    sl [1]         width of eta_ov along ln r_p

The three level factors are ``k_v``, ``k_ov`` and ``k_f`` of
:class:`tmhp.compressor_efficiency.CompressorMapScale`. The four shape
parameters moved and stretched the eta_ov polynomial of the maps
``ossorio-r290-2026-11-30`` and older; the maps since #442 have no such
constants, so a stage that frees them (M1-M3, S1-S3) cannot be run any more.
The code of those stages is at commit 5d73f074. Every result under
``results/`` was made with the older maps and has not been rerun.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace

from tmhp.compressor_efficiency import CompressorMapScale


@dataclass(frozen=True)
class Params:
    """One set of the study's map parameters; the defaults leave the maps as they are."""

    lambda_v: float = 1.0
    kappa_ov: float = 1.0
    lambda_f: float = 1.0
    dN: float = 0.0
    sN: float = 1.0
    dl: float = 0.0
    sl: float = 1.0

    def as_dict(self) -> dict[str, float]:
        """The parameters by name."""
        return asdict(self)


IDENTITY = Params()


def scale(params: Params) -> CompressorMapScale:
    """The library's scale factors for ``params``; ``ValueError`` when a shape parameter is not at its identity."""
    levels = replace(IDENTITY, lambda_v=params.lambda_v, kappa_ov=params.kappa_ov, lambda_f=params.lambda_f)
    if params != levels:
        raise ValueError(
            f"{params} moves or stretches the eta_ov map, which the maps since #442 do not allow; "
            "run the stages M1-M3 and S1-S3 at commit 5d73f074"
        )
    return CompressorMapScale(k_v=params.lambda_v, k_ov=params.kappa_ov, k_f=params.lambda_f)


def efficiencies(params: Params) -> dict[str, CompressorMapScale]:
    """Constructor keywords for a calibrated model: ``compressor_scale``."""
    return {"compressor_scale": scale(params)}
