"""The ``earlier_defaults`` marker of ``tests/conftest.py``: what it gives a machine, and what it leaves alone.

A marked test gets the machine a bare constructor built with the earlier
default inputs: the earlier speed ceiling among them. The compressor maps are
the library's in either case (#274: a model takes no efficiencies of its own,
so the marker no longer gives the recorded maps of 2026-11-21). An unmarked
test gets the library's defaults,
whatever ran before it in the same process: the two never share a reference
state, although the library's cache key cannot tell them apart.
"""

from __future__ import annotations

import warnings

import pytest

import tmhp.reference_state as reference_state
from tests import conftest
from tmhp import AirSourceHeatPump, AirSourceHeatPumpBoiler, GroundSourceHeatPumpBoiler, WaterSourceHeatPumpBoiler
from tmhp.compressor_efficiency import IDENTITY_SCALE
from tmhp.compressor_envelope import default_rps_max

#: The library's own cache, bound when this module is imported (collection runs outside every marker).
LIBRARY_CACHE = reference_state._CACHE
#: Every input the marker would otherwise fill in, given explicitly: what is left to differ is the speed
#: ceiling, and the reference-state cache key is the same inside the marker and outside it.
EXPLICIT = dict(
    ref="R32",
    hp_capacity=9000.0,
    V_cmp_ref=4.2e-5,
    UA_tank_hx=1800.0,
    UA_ou_rated=1260.0,
    m_dot_w_rated=0.0,
    dV_fan_a_rated=1.35,
)


def _build(cls=AirSourceHeatPumpBoiler, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return cls(**kwargs)


def test_an_unmarked_machine_has_the_library_defaults():
    assert reference_state._CACHE is LIBRARY_CACHE
    hp = _build(**EXPLICIT)
    assert hp.compressor_scale is IDENTITY_SCALE
    assert hp.rps_max == default_rps_max(hp.rps_rated) == 120.0


@pytest.mark.earlier_defaults
def test_a_marked_machine_has_the_library_maps_and_the_earlier_speed_ceiling():
    assert reference_state._CACHE is conftest._EARLIER_REFERENCE_STATES is not LIBRARY_CACHE
    hp = _build(**EXPLICIT)
    assert hp.compressor_scale is IDENTITY_SCALE
    assert hp.rps_rated < 60.0
    assert hp.rps_max == pytest.approx(2.0 * hp.rps_rated) == conftest.earlier_rps_max(hp.rps_rated)
    # A machine rated fast keeps 1.5 times its rated speed; one in between is capped at 120 rev/s.
    assert conftest.earlier_rps_max(90.0) == 135.0 and conftest.earlier_rps_max(70.0) == 120.0


@pytest.mark.earlier_defaults
def test_a_marked_test_keeps_what_it_gives_itself():
    hp = _build(**EXPLICIT, rps_max=95.0)
    assert hp.rps_max == 95.0


@pytest.mark.parametrize(
    "cls",
    [AirSourceHeatPumpBoiler, GroundSourceHeatPumpBoiler, WaterSourceHeatPumpBoiler],
    ids=lambda cls: cls.__name__,
)
def test_a_marked_boiler_stops_at_the_condensing_limit(cls):
    """The charge past the nameplate cut-out is a later default (#227): a marked test gives it itself."""
    with conftest.earlier_default_inputs():
        assert _build(cls).condensing_limit_control == "stop"
        assert _build(cls, condensing_limit_control="reduce_duty").condensing_limit_control == "reduce_duty"
    assert _build(cls).condensing_limit_control == "reduce_duty"


@pytest.mark.earlier_defaults
@pytest.mark.current_defaults
def test_the_opt_out_inside_a_marked_scope_gets_the_library_defaults():
    assert reference_state._CACHE is LIBRARY_CACHE
    hp = _build(**EXPLICIT)
    assert hp.rps_max == default_rps_max(hp.rps_rated)


@pytest.mark.parametrize("first", ["library", "earlier"])
def test_marked_and_unmarked_machines_never_share_a_reference_state(first):
    """The same constructor call inside the marker and outside it, in either order, solves its own rated state."""
    # A capacity no other test uses, so that neither cache holds the state before this test.
    kwargs = {**EXPLICIT, "hp_capacity": 9000.0 + (17.0 if first == "library" else 23.0)}

    def library():
        assert reference_state._CACHE is LIBRARY_CACHE
        return _build(**kwargs)

    def earlier():
        with conftest.earlier_default_inputs():
            return _build(**kwargs)

    order = (library, earlier) if first == "library" else (earlier, library)
    a, b = order[0](), order[1]()
    again_a, again_b = order[0](), order[1]()
    # Each context solved its own state and finds it again; the other context's build did not replace it.
    assert a.reference_state is again_a.reference_state and b.reference_state is again_b.reference_state
    assert a.reference_state is not b.reference_state
    new, old = (a, b) if first == "library" else (b, a)
    # The maps are the library's in both, so the rated speeds agree; the speed ceilings do not, and the
    # states stay apart all the same.
    assert new.rps_max != old.rps_max
    # The library's key does not tell the two apart: the same key holds a different state in each cache.
    shared = [
        key
        for key in LIBRARY_CACHE.keys() & conftest._EARLIER_REFERENCE_STATES.keys()
        if LIBRARY_CACHE[key] is new.reference_state
    ]
    assert len(shared) == 1
    assert conftest._EARLIER_REFERENCE_STATES[shared[0]] is old.reference_state
    assert reference_state._CACHE is LIBRARY_CACHE  # restored after the block


def test_the_marker_reaches_the_space_conditioning_models_too():
    with conftest.earlier_default_inputs():
        room = _build(AirSourceHeatPump, ref="R32")
    assert room.rps_max == conftest.earlier_rps_max(room.rps_rated)
    plain = _build(AirSourceHeatPump, ref="R32")
    assert plain.rps_max == default_rps_max(plain.rps_rated)
