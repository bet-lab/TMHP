"""A test-only stand-in for a model's compressor maps.

Since #274 a model takes no compressor efficiencies of its own: its only
compressor input is a :class:`tmhp.compressor_efficiency.CompressorMapScale` on
the default maps. A few tests examine a mechanism -- a solver bracket, a limit,
a balance -- on a compressor shaped for it (a constant one, or one whose
efficiency collapses above a pressure ratio). They build the model inside
:func:`compressor_double`, which puts a :class:`CompressorDouble` where the
constructor resolves its scale. This is a test seam, not a library path.

The quantities are the library's: ``eta_v``, ``eta_ov`` and ``f_loss``, each a
number, a function ``f(PR, rps, T_evap_C)`` or ``None`` for the default map. A test that
was recorded with the textbook pair of before #274 states the same compressor
directly in these terms (with the old inputs in a comment).
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable, Iterator
from typing import Any

import pytest

import tmhp.reference_state as reference_state
from tmhp.compressor_efficiency import IDENTITY_SCALE, CompressorEfficiencies, check_efficiencies

#: A number, a function ``f(PR, rps, T_evap_C)`` or ``None`` (the default map).
Quantity = float | Callable[[float, float, float], float] | None


class CompressorDouble:
    """Fixed or shaped compressor quantities in place of the scaled default maps."""

    def __init__(self, eta_v: Quantity = None, eta_ov: Quantity = None, f_loss: Quantity = None) -> None:
        self.quantities = {"eta_v": eta_v, "eta_ov": eta_ov, "f_loss": f_loss}

    def _value(self, name: str, pr: float, rps: float, T_evap_C: float) -> float:
        given = self.quantities[name]
        if given is None:
            if name == "f_loss":
                return IDENTITY_SCALE.f_loss(pr, rps)
            return getattr(IDENTITY_SCALE, name)(pr, rps, T_evap_C)
        return float(given(pr, rps, T_evap_C)) if callable(given) else float(given)

    def evaluate(self, pressure_ratio: float, rps: float, T_evap_K: float) -> CompressorEfficiencies:
        T_evap_C = T_evap_K - 273.15
        return check_efficiencies(
            *(self._value(n, pressure_ratio, rps, T_evap_C) for n in ("eta_v", "eta_ov", "f_loss"))
        )

    def extrapolated(self, *args: Any, **kwargs: Any) -> bool:
        """The default maps' data domain where one of the quantities is a default map; none for given ones."""
        if any(q is None for q in self.quantities.values()):
            return IDENTITY_SCALE.extrapolated(*args, **kwargs)
        return False


@contextlib.contextmanager
def compressor_double(double: CompressorDouble) -> Iterator[CompressorDouble]:
    """Models built inside get ``double`` as their compressor (``compressor_scale`` left out)."""
    original = reference_state.resolve_scale

    def resolve(scale):
        return double if scale is None or scale is double else original(scale)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(reference_state, "resolve_scale", resolve)
        yield double


def build(cls, double: CompressorDouble, **kwargs: Any):
    """``cls(**kwargs)`` with ``double`` as its compressor."""
    with compressor_double(double):
        return cls(**kwargs)
