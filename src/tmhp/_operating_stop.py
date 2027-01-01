"""The tank temperature at which an operating limit ends a boiler's run (#401).

A dynamic step solves its cycle at the mean tank temperature of the
compressor's run. The pressure ratio and the discharge temperature rise as the
tank warms, so a cycle that runs at the mean may not run at the temperature
the run ends at, and a cycle refused at the mean may run at the temperature
the run starts from. Judged at the mean alone, a long step heats the tank past
the temperature the limit allows and a short one stops before it.

:class:`OperatingStop` finds that temperature: the hottest tank for which the
boiler's cycle still runs in the source state of the step. It is given on a
fixed grid of 1/:data:`STOP_GRID_PER_K` K, so it does not depend on the
temperatures the search starts from, on the step length or on what an earlier
step left behind: the source state decides it.

The search rests on one property of the limits it serves: a hotter tank only
tightens them. At the same duty and source it raises the condensing pressure,
and with it the pressure ratio and the discharge temperature, so the tank
temperatures that run lie below the ones that are refused, without a gap
between them.

:func:`tmhp.dynamic_context.resolve_step_operation` uses the temperature as
the cut-out of the step. This module imports only the limits' names.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Hashable, Mapping
from typing import Any

from ._capacity_binding import (
    BINDING_DISCHARGE,
    BINDING_PRESSURE_RATIO,
    CONDENSING_TEMP_ABOVE_MAX,
    DISCHARGE_TEMP_ABOVE_MAX,
    PR_ABOVE_MAX,
    SOURCE_FLUID_FREEZING,
)

#: The stop temperature is a multiple of 1/64 K (0.016 K). A binary fraction:
#: the grid points are exact in floating point, and the step between two of
#: them is of the order of the tolerances the limits themselves are judged
#: with (``DISCHARGE_TOL_K``, ``CONDENSING_TOL_K``: 0.01 K).
STOP_GRID_PER_K = 64

#: ``hp_stop_reason`` of a run that ended where a limit refuses every duty, by
#: the ``failure_reason`` of the cycle just above that tank temperature.
STOP_REASON_OF_LIMIT: Mapping[str, str] = {
    DISCHARGE_TEMP_ABOVE_MAX: "discharge_limit",
    PR_ABOVE_MAX: "pressure_ratio_limit",
    CONDENSING_TEMP_ABOVE_MAX: "condensing_limit",
}

#: ``failure_reason`` of a cycle from which the search goes down to a colder
#: tank: the limits above, the freezing limit of the source, and a cycle that
#: does not exist at all (``cycle_invalid``: far beyond them, a condensing
#: temperature at the critical point). The stop is a limit's all the same: a
#: search that has met no limit, only tank temperatures without a cycle, has
#: not found one.
#:
#: The freezing limit alone gives no stop: a hotter tank takes less from the
#: source. Where a colder tank has a cycle and a hotter one is refused for
#: freezing, the freezing limit leaves a small duty only, and that one runs into
#: one of the two limits (the discharge is hotter at low speed). Which one,
#: :meth:`OperatingStop.limit_near` says.
SEARCHED_REASONS = frozenset({*STOP_REASON_OF_LIMIT, SOURCE_FLUID_FREEZING, "cycle_invalid"})
#: What ends a run where a search has found it above a tank temperature that runs.
FOUND_REASONS = frozenset({*STOP_REASON_OF_LIMIT, SOURCE_FLUID_FREEZING})


def _says_more(reason: str | None, than: str | None) -> bool:
    """Whether ``reason`` names what ends a run at least as well as ``than``: a limit, freezing, anything else."""
    rank = {**dict.fromkeys(STOP_REASON_OF_LIMIT, 2), SOURCE_FLUID_FREEZING: 1}
    return rank.get(reason or "", 0) >= rank.get(than or "", 0)


#: Bounds on how fast a hotter tank moves a running cycle towards its limits, at the same duty and source:
#: the discharge temperature by less than this many kelvin per kelvin ...
_T_DIS_RISE_MAX = 6.0
#: ... and the logarithm of the pressure ratio by less than this [1/K] (the saturation pressure of the
#: refrigerants in use rises by 2-4 % per kelvin), ...
_LOG_PR_RISE_MAX = 0.06
#: ... each with this much room besides [K], for the approach the cycle's search settles on.
_CLEAR_MARGIN_K = 2.0

#: The limit behind a duty that was reduced although the tank's own line asked for more.
_LIMIT_OF_BINDING: Mapping[str, str] = {
    BINDING_DISCHARGE: DISCHARGE_TEMP_ABOVE_MAX,
    BINDING_PRESSURE_RATIO: PR_ABOVE_MAX,
}


def limit_behind(cycle: Mapping[str, Any]) -> str:
    """The ``failure_reason`` name of what keeps ``cycle`` from its duty: why it is off, or the limit that reduced it."""
    reason = cycle.get("failure_reason")
    if reason and reason != "none":
        return str(reason)
    binding = str(cycle.get("capacity_binding") or "")
    return _LIMIT_OF_BINDING.get(binding, binding)


class OperatingStop:
    """Finds the hottest tank a boiler's cycle runs for, and remembers what the source state has shown.

    A boiler keeps one for a run and names the source state and its two limits
    before each step (:meth:`at_source`). One whose steps can be repeated makes
    a new one in each, from the ``hint`` the step before left in the state
    (:meth:`hint`).
    """

    def __init__(self) -> None:
        self._limits: tuple[float | None, float | None] = (None, None)
        self._key: Hashable = None
        self._last: int | None = None  # grid index of the last stop found, ...
        self._moved = 0  # ... and how far it lay from the one before: where the next search starts
        #: Heat [W] of the cycle that ran to the last stop: the first guess of the run time of a charge held there.
        self.last_duty_W = 0.0
        self._stretch: OperatingStop | None = None
        self._forget()

    def hint(self) -> tuple:
        """Where the next search starts, in plain values: for :meth:`from_hint`."""
        return self._last, self._moved, self.last_duty_W, None if self._stretch is None else self._stretch.hint()

    @classmethod
    def from_hint(cls, hint: tuple | None) -> OperatingStop:
        """A finder that knows nothing of any source state and starts where the one of ``hint`` would have."""
        stop = cls()
        if hint is not None:
            stop._last, stop._moved, stop.last_duty_W, stretch = hint
            stop._stretch = None if stretch is None else cls.from_hint(stretch)
        return stop

    def _forget(self) -> None:
        self._runs_C = -math.inf
        self._refused_C = math.inf
        self._reason = ""

    def at_source(self, key: Hashable) -> OperatingStop:
        """The same finder for the source state ``key``: what another state has shown is dropped.

        For a source that depends on how long the compressor runs in the step
        (a borehole field), each run time is another state.
        """
        if key != self._key:
            self._key = key
            self._forget()
        return self

    def on_stretch(self) -> OperatingStop:
        """The finder for a charge that runs on along the condensing limit, for the same source state and limits.

        There the question is another one -- whether the cycle delivers that
        limit's duty, not whether any duty runs -- so what one of the two
        finders has been shown says nothing to the other.
        """
        if self._stretch is None:
            self._stretch = OperatingStop()
        return self._stretch.within(*self._limits).at_source(self._key)

    def within(self, T_dis_max: float | None, PR_max: float | None) -> OperatingStop:
        """The same finder for these limits (``None``: no such limit): another pair drops what was known."""
        if (T_dis_max, PR_max) != self._limits:
            self._limits = (T_dis_max, PR_max)
            self._forget()
        return self

    def clear(self, cycle: Mapping[str, Any], dT: float) -> bool:
        """Whether a tank ``dT`` [K] hotter than the one ``cycle`` runs for is certain to stay inside both limits.

        A bound from the running cycle, without a solve: its discharge
        temperature and pressure ratio, each raised by more than a tank ``dT``
        hotter can raise it, stay below the limits. ``False`` is "not
        certain", and the caller then solves the cycle there. It is asked for
        the end of a run, so that a run far from both limits costs the one
        cycle it always did. The condensing limit is not asked about: a boiler
        knows the tank temperature it acts at without a cycle
        (:func:`tmhp.compressor_envelope.condensing_tank_cutout`), and the run
        does not pass it.
        """
        T_dis_max, PR_max = self._limits
        span = max(0.0, dT) + _CLEAR_MARGIN_K

        def inside(key: str, grown: Callable[[float], float], limit: float | None) -> bool:
            value = cycle.get(key)
            if limit is None or not math.isfinite(limit):
                return True
            return isinstance(value, (int, float)) and math.isfinite(value) and grown(float(value)) < limit

        return inside("T_ref_cmp_out [°C]", lambda T: T + _T_DIS_RISE_MAX * span, T_dis_max) and inside(
            "pr_cmp [-]", lambda pr: pr * math.exp(_LOG_PR_RISE_MAX * span), PR_max
        )

    def limit_near(self, cycle: Mapping[str, Any]) -> str:
        """The ``failure_reason`` name of the limit, of the two, that a running ``cycle`` is nearer to, in tank kelvins."""
        T_dis_max, PR_max = self._limits
        T_dis, pr = (float(cycle.get(key) or math.nan) for key in ("T_ref_cmp_out [°C]", "pr_cmp [-]"))
        below_T_dis = math.inf if T_dis_max is None else (T_dis_max - T_dis) / _T_DIS_RISE_MAX
        below_PR = math.inf if PR_max is None or not pr > 0.0 else math.log(PR_max / pr) / _LOG_PR_RISE_MAX
        return PR_ABOVE_MAX if below_PR < below_T_dis else DISCHARGE_TEMP_ABOVE_MAX

    def learn(self, tank_C: float, reason: str | None) -> None:
        """Keep that the cycle runs at tank temperature ``tank_C`` (``reason`` ``None``) or why it does not."""
        if reason is None:
            self._runs_C = max(self._runs_C, tank_C)
            if tank_C >= self._refused_C:  # the freezing limit alone had refused a colder tank
                self._refused_C = math.inf
        elif reason in SEARCHED_REASONS and tank_C < self._refused_C:
            self._refused_C, self._reason = tank_C, reason

    @property
    def key(self) -> Hashable:
        """The source state the finder was last asked for (:meth:`at_source`)."""
        return self._key

    @property
    def last_C(self) -> float | None:
        """The last stop found [°C], of this source state or an earlier one; ``None`` before the first."""
        return None if self._last is None else self._last / STOP_GRID_PER_K

    def refusal(self, tank_C: float, why: Callable[[float], str | None]) -> str | None:
        """Why no cycle runs at ``tank_C`` (``None``: one does), from what is known or else from ``why(tank_C)``."""
        if tank_C <= self._runs_C:
            return None
        if tank_C >= self._refused_C:
            return self._reason
        reason = why(tank_C)
        self.learn(tank_C, reason)
        return reason

    def find(
        self,
        why: Callable[[float], str | None],
        T_runs_C: float,
        T_refused_C: float,
        reason: str | None,
        near_C: float | None = None,
    ) -> tuple[float, str] | None:
        """The hottest grid temperature at which the cycle runs [°C], and what refuses a hotter tank.

        ``why(T_C)`` is ``None`` where the cycle runs and the reason where it
        does not. ``T_runs_C`` runs, ``T_refused_C`` above it is refused for
        ``reason``; with ``reason`` ``None`` that is not known, and the answer
        is ``None`` if the cycle runs there too. The search starts where the
        stop would be if it moved on as it did last time (the source changes
        little from step to step), or at ``near_C`` where the caller expects
        it (another run time of the same step), goes on in doubling strides
        and closes by halving the interval; the start changes the number of
        questions, not the temperature.

        The reason is that of the next grid point, or of the nearest hotter one
        that was refused by a limit: next to the stop, where only a narrow band
        of duties is left, a cycle can also fail for the freezing limit or for
        its heat exchanger.
        """
        lo = math.floor(T_runs_C * STOP_GRID_PER_K)
        hi = math.ceil(T_refused_C * STOP_GRID_PER_K)

        def refused(k: int) -> str | None:
            return self.refusal(k / STOP_GRID_PER_K, why)

        if near_C is not None or self._last is not None:
            moved = self._moved if near_C is None else 0
            start = math.floor(near_C * STOP_GRID_PER_K) if near_C is not None else (self._last or 0) + moved
            k = min(max(start, lo), hi - 1)
            stride = max(1, abs(moved) // 4)
            at_k = None if k == lo else refused(k)
            if at_k is None:
                lo = k
                while lo + stride < hi:
                    above = refused(lo + stride)
                    if above is not None:
                        hi, reason = lo + stride, above if _says_more(above, reason) else reason
                        break
                    lo, stride = lo + stride, 2 * stride
            else:
                hi, reason = k, at_k if _says_more(at_k, reason) else reason
                while lo < hi - stride:
                    below = refused(hi - stride)
                    if below is None:
                        lo = hi - stride
                        break
                    hi, reason, stride = hi - stride, below if _says_more(below, reason) else reason, 2 * stride
        if reason is None:
            reason = why(T_refused_C)
            if reason is None:
                return None
        while hi - lo > 1:
            k = (lo + hi) // 2
            at_k = refused(k)
            if at_k is None:
                lo = k
            else:
                hi, reason = k, at_k if _says_more(at_k, reason) else reason
        if reason in FOUND_REASONS:  # else no limit's stop: nothing for the next step to start from
            if near_C is None:
                self._moved = 0 if self._last is None else lo - self._last
            self._last = lo
        return lo / STOP_GRID_PER_K, reason


def cools_short_of(T_stop_C: float, T_start_C: float, T_end_C: float) -> bool:
    """Whether a tank that cools through a step without a run ends it above the stop, and was not there from the start.

    The stop is known to a step of the grid, and the coldest tank of the step can lie between it and the next one. The
    compressor is then off for want of a cycle, and has not stopped at the end of a charge. A tank that rests no more
    than a grid step above its stop is at it.
    """
    return T_end_C > T_stop_C and T_start_C - T_stop_C > 1.0 / STOP_GRID_PER_K


def extrapolated_stop(found_at: list[tuple[float, float]], f: float) -> float | None:
    """The stop [°C] to expect for a run time ``f``, from the stops found for others: where the search starts."""
    if not found_at:
        return None
    f_last, T_last = found_at[-1]
    others = [(g, T) for g, T in found_at if abs(g - f_last) > 1e-3]
    if not others:
        return T_last
    g, T = others[-1]
    return T_last + (T_last - T) * (f - f_last) / (f_last - g)
