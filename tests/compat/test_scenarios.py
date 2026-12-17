"""Shared scenarios and the same-commit native reference every host is judged against."""

from __future__ import annotations

import dataclasses

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("pythonfmu")
pytest.importorskip("pythonfmu3")

from tmhp.integrations.fmu import TmhpAshpbSlave
from tmhp.integrations.fmu3 import TmhpAshpbFmi3Slave

from .._expected_warnings import ENVELOPE_BELOW_SET_POINT
from .compare import compare
from .scenarios import OUTPUTS_EXACT, OUTPUTS_REAL, PARAMETERS, SCENARIOS, native_reference, write_inputs_csv

pytestmark = pytest.mark.filterwarnings(ENVELOPE_BELOW_SET_POINT)


def test_s1_inputs_cover_frost_on_off_and_idle():
    """S1 spans frosting (below 0 °C) and mild (above 5 °C) weather, humid air, and draw and idle steps."""
    inputs = SCENARIOS["S1"].inputs
    assert len(inputs) == 192
    assert inputs["T0"].min() < 0 < 5 < inputs["T0"].max()
    assert inputs["RH_out"].between(0.65 - 1e-12, 0.95 + 1e-12).all()  # 0.8 + 0.15 rounds above 0.95
    assert (inputs["dhw_draw"] > 0).any()
    assert (inputs["dhw_draw"] == 0).any()


@pytest.mark.parametrize("slave_class", [TmhpAshpbSlave, TmhpAshpbFmi3Slave], ids=["fmi2", "fmi3"])
def test_scenario_parameters_differ_from_the_fmu_start_values(slave_class):
    """A host that never sets a parameter must not pass by luck, so no scenario value is the FMU's start value."""
    defaults = slave_class(instance_name="defaults")
    for name, value in PARAMETERS.items():
        assert getattr(defaults, name) != value, name


@pytest.mark.parametrize("name", list(PARAMETERS))
def test_a_host_that_drops_a_parameter_fails_l2(name):
    """Running with one parameter left at the FMU's start value gives outputs outside the comparator's tolerance."""
    scenario = SCENARIOS["S2-3600"]
    dropped = dataclasses.replace(
        scenario, parameters={**scenario.parameters, name: getattr(TmhpAshpbSlave(instance_name="defaults"), name)}
    )
    verdict = compare(
        native_reference(scenario, "fmi2"),
        native_reference(dropped, "fmi2"),
        real_columns=OUTPUTS_REAL,
        exact_columns=OUTPUTS_EXACT,
    )
    assert not verdict.passed


def test_reference_matches_in_process_slave_steps():
    """The reference's last row is what the FMI 2 slave gives after six one-hour steps driven by hand."""
    scenario = SCENARIOS["S2-3600"]
    reference = native_reference(scenario, "fmi2")

    slave = TmhpAshpbSlave(instance_name="by_hand")
    for name, value in scenario.parameters.items():
        setattr(slave, name, value)
    slave.exit_initialization_mode()
    for row in scenario.inputs.itertuples(index=False):
        for name in ("T0", "RH_out", "dhw_draw", "T_sup_w"):
            setattr(slave, name, getattr(row, name))
        assert slave.do_step(row.time, scenario.step_s)

    last = reference.iloc[-1]
    assert last["time"] == scenario.stop_s
    for name in OUTPUTS_REAL + OUTPUTS_EXACT:
        assert last[name] == getattr(slave, name), name


def test_fmi2_and_fmi3_references_agree():
    """Both FMI versions wrap the same model, so their references agree to round-off."""
    scenario = SCENARIOS["S2-3600"]
    fmi2 = native_reference(scenario, "fmi2")
    fmi3 = native_reference(scenario, "fmi3")
    assert list(fmi2["time"]) == list(fmi3["time"])
    np.testing.assert_allclose(fmi3[list(OUTPUTS_REAL)], fmi2[list(OUTPUTS_REAL)], rtol=1e-12, atol=0)
    for name in OUTPUTS_EXACT:
        assert list(fmi3[name]) == list(fmi2[name]), name


def test_reference_stops_at_rejected_step():
    """S3 rejects the step at 3 h, so the reference ends with the row the last accepted step produced."""
    reference = native_reference(SCENARIOS["S3"], "fmi2")
    assert reference["time"].iloc[-1] == 10800
    assert len(reference) == 13


def test_replay_uses_given_inputs():
    """Replaying with other inputs (a warmer day) gives another electricity trace."""
    scenario = SCENARIOS["S2-3600"]
    warmer = scenario.inputs.assign(T0=scenario.inputs["T0"] + 1.0)
    base = native_reference(scenario, "fmi2")
    replay = native_reference(scenario, "fmi2", inputs=warmer)
    assert not np.array_equal(base["E_tot"].to_numpy(), replay["E_tot"].to_numpy())


def test_inputs_csv_round_trips(tmp_path):
    """The inputs file a host reads holds exactly the scenario's values."""
    scenario = SCENARIOS["S1"]
    path = tmp_path / "in.csv"
    write_inputs_csv(scenario, path)
    assert path.read_text().splitlines()[0] == "time,T0,RH_out,dhw_draw,T_sup_w"
    # pandas' default parser may round the last digit; the round-trip parser reads what C strtod reads.
    pd.testing.assert_frame_equal(pd.read_csv(path, float_precision="round_trip"), scenario.inputs, check_exact=True)
