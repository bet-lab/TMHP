r"""Record of the ``ossorio-r290-te-2026-11-21`` compressor efficiency maps, read from their fit archive.

Three polynomial maps of one 46 cm3/rev R290 scroll, fitted to the 134
measured points of Ossorio's thesis (#217, #218)::

    eta_v, eta_ov = c . [1, l, l^2, l^3, N, N^2, l N, T_e]
    f_loss        = c . [1, l, l^2, l^3, N, N^2, l N]

with ``l = ln PR``, ``N`` the shaft speed in rev/s and ``T_e`` the evaporating
saturation temperature in degrees C. The package's quantities follow as
``eta_cmp_vol = eta_v``, ``eta_cmp = 1 - f_loss`` and
``eta_cmp_isen = eta_ov / (1 - f_loss)``.

These are the maps the library shipped as its defaults when this record was
made (``tmhp.compressor_efficiency``, same ``COEFFICIENT_VERSION``). The
record reads the coefficients from the archive
``validation/coefficients/ossorio-r290-te-2026-11-21/coefficients.json`` and
not from the library, so it keeps these numbers when the library's maps
change. Its use is the tests whose scenario -- a limit reached at a stated
duty, a point just inside or outside the envelope -- was recorded on a
machine built with these maps (``tests/conftest.py``, marker
``earlier_defaults``). ``tests/test_recorded_compressor_maps.py`` checks the
record against the library while the library ships the same version.

The models declare ``needs_state`` and are called ``model(PR, rps, state)``
like the library's defaults; ``state`` has the evaporating saturation
temperature ``T_evap_K``. They carry no ``validity_domain``, so a heat-pump
model built with them reports ``efficiency_extrapolated = False``
everywhere, like any user-supplied model. Otherwise they answer as the
library's maps do: a call without the suction state raises
``SuctionStateRequired``, and a pressure ratio or speed with no map value, or
a loss share that leaves no input for the gas (``f_loss >= 1``), raises
``InvalidCompressorEfficiency``, which makes the operating point infeasible.
"""

from __future__ import annotations

import json
import math
from functools import cache
from pathlib import Path

from tmhp.compressor_efficiency import InvalidCompressorEfficiency, SuctionState, SuctionStateRequired

COEFFICIENT_VERSION = "ossorio-r290-te-2026-11-21"
ARCHIVE = Path(__file__).resolve().parents[1] / COEFFICIENT_VERSION / "coefficients.json"
#: Map name -> number of coefficients (the T_e term only for eta_v and eta_ov).
TERMS = {"eta_v": 8, "eta_ov": 8, "f_loss": 7}


@cache
def coefficients() -> dict[str, tuple[float, ...]]:
    """The coefficients of the three maps, from the archive."""
    archive = json.loads(ARCHIVE.read_text(encoding="utf-8"))
    if archive["version"] != COEFFICIENT_VERSION:
        raise ValueError(f"{ARCHIVE} records {archive['version']!r}, not {COEFFICIENT_VERSION!r}")
    maps = {name: tuple(float(c) for c in archive["maps"][name]["coefficients"]) for name in TERMS}
    for name, count in TERMS.items():
        if len(maps[name]) != count:
            raise ValueError(f"{name}: {len(maps[name])} coefficients in {ARCHIVE}, expected {count}")
    return maps


def _terms(pressure_ratio: float, rps: float) -> tuple[float, ...]:
    if not (math.isfinite(pressure_ratio) and pressure_ratio > 0.0 and math.isfinite(rps)):
        raise InvalidCompressorEfficiency(f"no map value at PR={pressure_ratio!r}, rps={rps!r}")
    log_pr = math.log(pressure_ratio)
    return (1.0, log_pr, log_pr * log_pr, log_pr**3, rps, rps * rps, log_pr * rps)


def _map(name: str, pressure_ratio: float, rps: float, T_evap_C: float | None = None) -> float:
    terms = _terms(pressure_ratio, rps)
    if T_evap_C is not None:
        terms = (*terms, T_evap_C)
    return math.fsum(c * x for c, x in zip(coefficients()[name], terms, strict=True))


class RecordedMapEfficiency:
    """One of ``eta_cmp_vol`` / ``eta_cmp`` / ``eta_cmp_isen`` from the recorded maps."""

    needs_state = True

    def __init__(self, quantity: str) -> None:
        if quantity not in ("eta_cmp_vol", "eta_cmp", "eta_cmp_isen"):
            raise ValueError(f"no recorded map for {quantity!r}")
        self.quantity = quantity

    def __call__(self, pressure_ratio: float, rps: float, state: SuctionState | None = None) -> float:
        if state is None:
            raise SuctionStateRequired(f"the recorded {self.quantity} map needs the suction state")
        loss = _map("f_loss", pressure_ratio, rps)
        if self.quantity == "eta_cmp":
            return 1.0 - loss
        T_evap_C = state.T_evap_K - 273.15
        if self.quantity == "eta_cmp_vol":
            return _map("eta_v", pressure_ratio, rps, T_evap_C)
        if not 1.0 - loss > 0.0:
            raise InvalidCompressorEfficiency(f"map loss share {loss!r} leaves no input for the gas")
        return _map("eta_ov", pressure_ratio, rps, T_evap_C) / (1.0 - loss)

    def __repr__(self) -> str:
        return f"RecordedMapEfficiency({self.quantity!r}, {COEFFICIENT_VERSION!r})"


def make_eta_vol(rps_rated: float | None = None) -> RecordedMapEfficiency:
    """Volumetric efficiency (the maps read the absolute speed; ``rps_rated`` is not used)."""
    return RecordedMapEfficiency("eta_cmp_vol")


def make_eta_isen(rps_rated: float | None = None) -> RecordedMapEfficiency:
    """Isentropic efficiency ``eta_ov / (1 - f_loss)`` (``rps_rated`` is not used)."""
    return RecordedMapEfficiency("eta_cmp_isen")


def make_eta_em(rps_rated: float | None = None) -> RecordedMapEfficiency:
    """Share of the electrical input that reaches the gas, ``1 - f_loss`` (``rps_rated`` is not used)."""
    return RecordedMapEfficiency("eta_cmp")
