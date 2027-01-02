"""A test-only stand-in for a model's compressor maps.

Since #274 a model takes no compressor efficiencies of its own: its only
compressor input is a :class:`tmhp.compressor_efficiency.CompressorMapScale` on
the default maps. A few tests examine a mechanism -- a solver bracket, a limit,
a balance -- on a compressor shaped for it (a constant one, or one whose
efficiency collapses above a pressure ratio). They build the model inside
:func:`compressor_double`, which puts a :class:`CompressorDouble` where the
constructor resolves its scale. This is a test seam, not a library path.

The quantities are the library's: ``eta_v``, ``eta_ov`` and ``f_loss``, each a
number, a function ``f(PR, rps)`` or ``None`` for the default map. A test that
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

#: A number, a function ``f(PR, rps)`` or ``None`` (the default map).
Quantity = float | Callable[[float, float], float] | None


class CompressorDouble:
    """Fixed or shaped compressor quantities in place of the scaled default maps."""

    def __init__(self, eta_v: Quantity = None, eta_ov: Quantity = None, f_loss: Quantity = None) -> None:
        self.quantities = {"eta_v": eta_v, "eta_ov": eta_ov, "f_loss": f_loss}

    def evaluate(self, pressure_ratio: float, rps: float, P_discharge: float, work: float) -> CompressorEfficiencies:
        """The given quantities, and the default map for each that is not given; range-checked as the library's."""
        default = {
            "eta_v": lambda: IDENTITY_SCALE.eta_v(pressure_ratio, rps),
            "eta_ov": lambda: IDENTITY_SCALE.eta_ov(work, P_discharge, rps),
            "f_loss": lambda: IDENTITY_SCALE.f_loss(pressure_ratio, rps),
        }
        values = {}
        for name, given in self.quantities.items():
            if given is None:
                values[name] = default[name]()
            else:
                values[name] = float(given(pressure_ratio, rps)) if callable(given) else float(given)
        return check_efficiencies(**values)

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
