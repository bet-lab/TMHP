"""FMI 3.0 co-simulation adapter tests for the ASHPB ``step()`` boundary."""

from __future__ import annotations

import math
from xml.etree import ElementTree
from zipfile import ZipFile

import numpy as np
import pytest

pytest.importorskip("pythonfmu3")

from pythonfmu3 import Fmi3Status, Fmi3StepResult

from tmhp import AirSourceHeatPumpBoiler
from tmhp.equipment_presets import resolve_preset
from tmhp.integrations._fmi_common import VARIABLE_DESCRIPTIONS
from tmhp.integrations.fmu3 import TmhpAshpbFmi3Slave, _finite

from ._expected_warnings import DYNAMIC_BELOW_DUTY, ENVELOPE_BELOW_SET_POINT
from ._fmu_build import PYTHONFMU3_PLATFORMS_WITH_BINARIES, build_fmu, simulation_obstacle

pytestmark = pytest.mark.filterwarnings(DYNAMIC_BELOW_DUTY, ENVELOPE_BELOW_SET_POINT)

PERIOD_S = 3 * 86400
DT = 600
T_SUR = 20.0
T_SUP = 15.0
T_TANK_INIT = 55.0
HPCAP = 15000.0
PRESET_VDISP_CC = 42.0
PRESET_FAN_M3S = 1.153
_OUTPUTS = ("E_cmp", "E_tot", "Q_ref_tank", "cop_sys", "T_tank_w")
_ANALYZE_DYNAMIC_OUTPUTS = {
    "E_cmp": "E_cmp [W]",
    "E_tot": "E_tot [W]",
    "Q_ref_tank": "Q_ref_tank [W]",
    "cop_sys": "cop_sys [-]",
    "T_tank_w": "T_tank_w [°C]",
}
_LEGACY_VARIABLE_ORDER = (
    "time",
    "ref",
    "hp_capacity",
    "T_tank_w_init",
    "T_sur",
    "T0",
    "dhw_draw",
    "T_sup_w",
    "E_cmp",
    "E_tot",
    "Q_ref_tank",
    "cop_sys",
    "T_tank_w",
    "hp_is_on",
    "converged",
    "failure_reason",
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, 0.0),
        (float("nan"), 0.0),
        (float("inf"), 0.0),
        (float("-inf"), 0.0),
        (2.5, 2.5),
    ],
)
def test_fmi3_numeric_boundary_outputs_are_finite(raw: float | None, expected: float) -> None:
    """FMI 3.0 numeric outputs never expose NaN or infinities."""
    assert _finite(raw) == expected


def _schedule() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return a deterministic three-day weather and DHW schedule."""
    t = np.arange(0, PERIOD_S, DT)
    hod = (t % 86400) / 3600.0
    T0 = 5.0 + 5.0 * np.sin(2 * np.pi * (hod - 9) / 24)
    dhw = np.where((np.abs(hod - 7) < 0.5) | (np.abs(hod - 20) < 0.5), 5e-5, 0.0)
    return t, T0, dhw


def _raw_step_trajectory() -> list[dict]:
    """Drive the public ``step()`` kernel directly."""
    t, T0, dhw = _schedule()
    model = AirSourceHeatPumpBoiler(ref="R32", hp_capacity=HPCAP)
    state = model.make_initial_state(T_TANK_INIT, 1.0)
    rows: list[dict] = []
    for n in range(len(t)):
        inputs = {
            "n": n,
            "current_time_s": float(t[n]),
            "T0": float(T0[n]),
            "dV_mix_w_out": float(dhw[n]),
            "T_sup_w": T_SUP,
            "T_sur": T_SUR,
            "I_DN": 0.0,
            "I_dH": 0.0,
        }
        state, res = model.step(state, inputs, DT)
        rows.append(res)
    return rows


def _analyze_dynamic_reference():
    """Run the public batch API over the same schedule used by the FMU smoke."""
    t, T0, dhw = _schedule()
    model = AirSourceHeatPumpBoiler(ref="R32", hp_capacity=HPCAP)
    return model.analyze_dynamic(
        simulation_period_sec=PERIOD_S,
        dt_s=DT,
        T_tank_w_init_C=T_TANK_INIT,
        dhw_usage_schedule=dhw,
        T0_schedule=T0,
        T_sup_w_schedule=np.full(len(t), T_SUP),
        T_sur_schedule=np.full(len(t), T_SUR),
    )


def _failure_reason(row: dict) -> str:
    """Return the normalized failure reason for a step result row."""
    value = row.get("failure_reason", "none")
    if value is None:
        return "none"
    return str(value)


def _make_slave(*, tank_temperature: float = T_TANK_INIT) -> TmhpAshpbFmi3Slave:
    """Create an initialized FMI 3.0 slave with deterministic parameters."""
    slave = TmhpAshpbFmi3Slave(instance_name="tmhp_ashpb_fmi3")
    slave.ref = "R32"
    slave.hp_capacity = HPCAP
    slave.T_tank_w_init = tank_temperature
    slave.T_sur = T_SUR
    slave.exit_initialization_mode()
    return slave


def test_fmu3_slave_default_parameters_remain_model_defaults() -> None:
    """An empty FMI 3.0 preset retains the legacy model defaults."""
    slave = _make_slave()
    standalone = AirSourceHeatPumpBoiler(ref="R32", hp_capacity=HPCAP)

    assert slave.preset == ""
    assert slave._hp is not None
    for name in ("V_cmp_ref", "UA_tank_hx", "UA_ou_rated", "dV_fan_a_rated"):
        assert getattr(slave._hp, name) == getattr(standalone, name)


@pytest.mark.parametrize(
    ("field", "value"),
    [("V_cmp_disp_cc", 0.0), ("V_cmp_disp_cc", -1.0), ("dV_fan_a_rated", 0.0)],
)
def test_fmu3_slave_rejects_invalid_preset_parameters(field: str, value: float) -> None:
    slave = TmhpAshpbFmi3Slave(instance_name="tmhp_ashpb_fmi3_invalid_preset")
    slave.preset = "validated_rule_set"
    slave.V_cmp_disp_cc = PRESET_VDISP_CC
    slave.dV_fan_a_rated = PRESET_FAN_M3S
    setattr(slave, field, value)

    with pytest.raises(ValueError, match=field):
        slave.exit_initialization_mode()


def test_fmu3_slave_validated_preset_reproduces_standalone_step_kernel() -> None:
    """The FMI 3.0 preset trajectory equals the same standalone model."""
    t, T0, dhw = _schedule()
    slave = TmhpAshpbFmi3Slave(instance_name="tmhp_ashpb_fmi3_validated")
    slave.ref = "R32"
    slave.hp_capacity = HPCAP
    slave.T_tank_w_init = T_TANK_INIT
    slave.T_sur = T_SUR
    slave.preset = "validated_rule_set"
    slave.V_cmp_disp_cc = PRESET_VDISP_CC
    slave.dV_fan_a_rated = PRESET_FAN_M3S
    slave.exit_initialization_mode()

    kwargs = resolve_preset("validated_rule_set")(
        "R32",
        HPCAP,
        V_cmp_disp_cc=PRESET_VDISP_CC,
        dV_fan_a_rated=PRESET_FAN_M3S,
    )
    model = AirSourceHeatPumpBoiler(ref="R32", hp_capacity=HPCAP, **kwargs)
    state = model.make_initial_state(T_TANK_INIT)

    for n in range(12):
        inputs = {
            "n": n,
            "current_time_s": float(t[n]),
            "T0": float(T0[n]),
            "dV_mix_w_out": float(dhw[n]),
            "T_sup_w": T_SUP,
            "T_sur": T_SUR,
            "I_DN": 0.0,
            "I_dH": 0.0,
        }
        state, expected = model.step(state, inputs, DT)
        slave.T0 = inputs["T0"]
        slave.dhw_draw = inputs["dV_mix_w_out"]
        slave.T_sup_w = T_SUP

        result = slave.do_step(float(t[n]), DT)
        assert result.status == Fmi3Status.ok
        for output, result_key in _ANALYZE_DYNAMIC_OUTPUTS.items():
            expected_value = _finite(expected.get(result_key))
            assert getattr(slave, output) == pytest.approx(expected_value, rel=1e-12, abs=1e-9)


_OBSERVABLE = (*_OUTPUTS, "hp_is_on", "converged", "failure_reason", "time")
_INVALID_INPUTS = [
    ("T0", float("nan")),
    ("dhw_draw", -1.0e-5),
    ("T_sup_w", float("inf")),
    ("T_sur", float("-inf")),
    ("RH_out", float("nan")),
    ("RH_out", -0.1),
    ("RH_out", 1.1 + 1e-9),
    ("RH_out", 1.5),
    ("RH_out", 35.0),
]


def _observable(slave: TmhpAshpbFmi3Slave) -> dict[str, object]:
    """Every value an FMI 3.0 importer can read back after a step."""
    return {name: getattr(slave, name) for name in _OBSERVABLE}


def _running_slave() -> TmhpAshpbFmi3Slave:
    """A slave after one accepted 60 s step with the compressor running."""
    slave = _make_slave(tank_temperature=40.0)
    slave.T0 = 2.0
    assert slave.do_step(0.0, 60.0) == Fmi3StepResult(status=Fmi3Status.ok)
    assert slave.hp_is_on is True
    assert slave.E_tot > 0.0
    slave.log_queue.clear()
    return slave


@pytest.mark.parametrize(("field", "value"), _INVALID_INPUTS)
def test_fmu3_slave_discards_invalid_input_without_observable_change(field: str, value: float) -> None:
    """An invalid input is discarded and leaves the FMU as it was (FMI 3.0.2 sec. 2.2.4, 4.2.1).

    ``fmi3Discard`` promises "the FMU is in the same state as before the call",
    and ``earlyReturn`` must not signal an error, so neither the carried state,
    the step counter, the time, nor any output may change.
    """
    slave = _running_slave()
    before = _observable(slave)
    state, n = slave._state, slave._n
    setattr(slave, field, value)

    result = slave.do_step(60.0, 60.0)

    assert result == Fmi3StepResult(status=Fmi3Status.discard)
    assert _observable(slave) == before
    assert slave._state is state
    assert slave._n == n
    messages = [message.msg for message in slave.log_queue]
    assert len(messages) == 1
    assert field in messages[0]
    assert slave.log_queue[0].status == Fmi3Status.discard
    assert slave.log_queue[0].debug is True  # forwarded only while debug logging is on


def test_fmu3_slave_retries_a_discarded_step_with_corrected_input() -> None:
    """After a discard the importer can repeat the step with a valid input."""
    slave = _running_slave()
    reference = _running_slave()
    slave.RH_out = 1.5
    assert slave.do_step(60.0, 60.0).status == Fmi3Status.discard

    slave.RH_out = reference.RH_out = 0.9
    assert slave.do_step(60.0, 60.0) == Fmi3StepResult(status=Fmi3Status.ok)
    assert reference.do_step(60.0, 60.0) == Fmi3StepResult(status=Fmi3Status.ok)

    assert _observable(slave) == _observable(reference)
    assert slave._n == reference._n == 2


@pytest.mark.parametrize(
    ("current_time", "step_size"),
    [
        (60.0, 0.0),
        (60.0, -60.0),
        (60.0, float("inf")),
        (60.0, float("nan")),
        (float("nan"), 60.0),
    ],
)
def test_fmu3_slave_answers_illegal_step_arguments_with_error(current_time: float, step_size: float) -> None:
    """Illegal ``fmi3DoStep`` arguments return ``fmi3Error`` (FMI 3.0.2 sec. 2.2.4)."""
    slave = _running_slave()
    before = _observable(slave)
    state = slave._state

    result = slave.do_step(current_time, step_size)

    assert result == Fmi3StepResult(status=Fmi3Status.error)
    assert _observable(slave) == before
    assert slave._state is state
    assert slave._n == 1
    assert len(slave.log_queue) == 1
    assert slave.log_queue[0].status == Fmi3Status.error

    # After fmi3Error the instance is terminated: a further step is refused too,
    # also after another exit_initialization_mode(); only a reset (a new slave) clears it.
    assert slave.do_step(60.0, 60.0) == Fmi3StepResult(status=Fmi3Status.error)
    assert _observable(slave) == before
    assert slave._n == 1
    slave.exit_initialization_mode()
    assert slave.do_step(0.0, 60.0) == Fmi3StepResult(status=Fmi3Status.error)


@pytest.mark.parametrize("rh_out", [1.0 + 1e-9, 1.005, 1.1])
def test_fmu3_slave_uses_humidity_up_to_110_percent_as_saturated(rh_out: float) -> None:
    """A fraction above 1 up to the EPW limit of 1.1 is saturated air, used as 1 (#232)."""
    a = _make_slave(tank_temperature=40.0)
    b = _make_slave(tank_temperature=40.0)
    a.T0 = b.T0 = 2.0
    a.RH_out = rh_out
    b.RH_out = 1.0

    assert a.do_step(0.0, 60.0).status == Fmi3Status.ok
    assert b.do_step(0.0, 60.0).status == Fmi3Status.ok

    assert _observable(a) == _observable(b)
    assert a.E_tot > 0.0


@pytest.mark.parametrize("rh_out", [None, 0.0, 0.35, 1.0])
def test_fmu3_slave_outdoor_humidity_matches_step_kernel(rh_out: float | None) -> None:
    """Check the unconnected and connected inputs against the public step kernel."""
    slave = _make_slave(tank_temperature=40.0)
    slave.T0 = 2.0
    model = AirSourceHeatPumpBoiler(ref="R32", hp_capacity=HPCAP)
    state = model.make_initial_state(slave.T_tank_w_init, 1.0)
    inputs = {
        "n": 0,
        "current_time_s": 0.0,
        "T0": slave.T0,
        "dV_mix_w_out": 0.0,
        "T_sup_w": T_SUP,
        "T_sur": T_SUR,
        "I_DN": 0.0,
        "I_dH": 0.0,
    }
    if rh_out is not None:
        inputs["RH_out"] = slave.RH_out = rh_out

    _, expected = model.step(state, inputs, DT)

    assert slave.do_step(0.0, DT).status == Fmi3Status.ok
    assert slave.E_tot > 0.0
    for output, result_key in _ANALYZE_DYNAMIC_OUTPUTS.items():
        assert getattr(slave, output) == _finite(expected[result_key])


def test_fmu3_slave_reproduces_step_kernel() -> None:
    """``do_step()`` reproduces the raw ``step()`` trajectory."""
    t, T0, dhw = _schedule()
    ref = _raw_step_trajectory()
    slave = _make_slave()

    for n in range(len(t)):
        slave.T0 = float(T0[n])
        slave.dhw_draw = float(dhw[n])
        slave.T_sup_w = T_SUP
        result = slave.do_step(float(t[n]), DT)

        assert result.status == Fmi3Status.ok
        assert result.earlyReturn is False
        for name in _OUTPUTS:
            assert not math.isnan(getattr(slave, name)), f"{name} NaN at step {n}"

        assert slave.E_cmp == pytest.approx(ref[n]["E_cmp [W]"], rel=1e-12, abs=1e-9)
        assert slave.E_tot == pytest.approx(ref[n]["E_tot [W]"], rel=1e-12, abs=1e-9)
        assert slave.Q_ref_tank == pytest.approx(ref[n]["Q_ref_tank [W]"], rel=1e-12, abs=1e-9)
        assert slave.T_tank_w == pytest.approx(ref[n]["T_tank_w [°C]"], rel=1e-12, abs=1e-9)
        assert slave.hp_is_on == bool(ref[n]["hp_is_on"])
        assert slave.converged == bool(ref[n].get("converged", True))
        assert slave.failure_reason == _failure_reason(ref[n])
        ref_cop = ref[n].get("cop_sys [-]", float("nan"))
        if not (ref_cop is None or math.isnan(float(ref_cop))):
            assert slave.cop_sys == pytest.approx(float(ref_cop), rel=1e-12, abs=1e-9)
        else:
            assert slave.cop_sys == 0.0


@pytest.fixture(scope="module")
def fmu3_file(tmp_path_factory):
    """The FMI 3.0 archive PythonFMU3 builds from the adapter (built once per module)."""
    pytest.importorskip("fmpy")
    from pythonfmu3.builder import FmuBuilder

    import tmhp.integrations.fmu3 as fmu3_mod

    return build_fmu(FmuBuilder, fmu3_mod.__file__, tmp_path_factory.mktemp("fmu3"))


def test_fmu3_builds_and_validates(fmu3_file) -> None:
    """PythonFMU3 build: the FMI 3.0 archive passes fmpy's validation and declares the documented interface."""
    from fmpy.validation import validate_fmu

    fmu_file = fmu3_file
    assert validate_fmu(str(fmu_file)) == []
    with ZipFile(fmu_file) as archive:
        root = ElementTree.fromstring(archive.read("modelDescription.xml"))
    assert root.attrib["fmiVersion"] == "3.0"
    # The step kernel takes any positive dt, as the FMI 2.0 archive declares too.
    co_simulation = root.find("./CoSimulation")
    assert co_simulation is not None
    assert co_simulation.attrib["canHandleVariableCommunicationStepSize"] == "true"
    variable_names = [variable.attrib["name"] for variable in root.findall("./ModelVariables/*")]
    assert variable_names[: len(_LEGACY_VARIABLE_ORDER)] == list(_LEGACY_VARIABLE_ORDER)
    assert variable_names[-4:] == ["preset", "V_cmp_disp_cc", "dV_fan_a_rated", "RH_out"]
    # Importers address variables by value reference: they number the variables from 0 in this order.
    value_references = [int(variable.attrib["valueReference"]) for variable in root.findall("./ModelVariables/*")]
    assert value_references == list(range(len(variable_names)))
    humidity = root.find("./ModelVariables/Float64[@name='RH_out']")
    assert humidity is not None
    assert humidity.attrib["causality"] == "input"
    assert humidity.attrib["variability"] == "continuous"
    assert float(humidity.attrib["start"]) == -1.0
    descriptions = {
        variable.attrib["name"]: variable.attrib.get("description")
        for variable in root.findall("./ModelVariables/*")
        if variable.attrib["name"] in VARIABLE_DESCRIPTIONS
    }
    assert descriptions == VARIABLE_DESCRIPTIONS
    unit_names = {unit.attrib["name"] for unit in root.findall("./UnitDefinitions/Unit")}
    assert {"W", "s", "degC", "m3/s", "cm3", "1"} <= unit_names
    units = {}
    for variable in root.findall("./ModelVariables/*"):
        if "unit" in variable.attrib:
            units[variable.attrib["name"]] = variable.attrib["unit"]
    assert units["T0"] == "degC"
    assert units["RH_out"] == "1"
    assert units["dhw_draw"] == "m3/s"
    assert units["E_cmp"] == "W"
    assert units["cop_sys"] == "1"
    assert units["V_cmp_disp_cc"] == "cm3"
    assert units["dV_fan_a_rated"] == "m3/s"


def test_fmu3_simulates_like_analyze_dynamic(fmu3_file) -> None:
    """FMPy round-trip of the FMI 3.0 artifact against analyze_dynamic().

    Skipped where fmpy cannot run the archive (no export library for the
    platform); Linux, Windows and macOS must run it."""
    import fmpy

    fmu_file = fmu3_file
    obstacle = simulation_obstacle(fmu_file, PYTHONFMU3_PLATFORMS_WITH_BINARIES)
    if obstacle is not None:
        pytest.skip(obstacle)

    t, T0, dhw = _schedule()
    input_dtype = np.dtype([("time", "f8"), ("T0", "f8"), ("dhw_draw", "f8"), ("T_sup_w", "f8")])
    signals = np.zeros(len(t), dtype=input_dtype)
    signals["time"] = t
    signals["T0"] = T0
    signals["dhw_draw"] = dhw
    signals["T_sup_w"] = T_SUP

    result = fmpy.simulate_fmu(
        str(fmu_file),
        start_time=0.0,
        stop_time=PERIOD_S - DT,
        output_interval=DT,
        input=signals,
        output=list(_ANALYZE_DYNAMIC_OUTPUTS),
        start_values={
            "ref": "R32",
            "hp_capacity": HPCAP,
            "T_tank_w_init": T_TANK_INIT,
            "T_sur": T_SUR,
        },
    )

    for name in _ANALYZE_DYNAMIC_OUTPUTS:
        values = np.asarray(result[name], dtype=float)
        assert not np.isnan(values).any(), f"{name} NaN crossed FMI boundary"

    ref = _analyze_dynamic_reference()
    for out_name, ref_col in _ANALYZE_DYNAMIC_OUTPUTS.items():
        sim_after = np.asarray(result[out_name], dtype=float)[1:]
        ref_values = ref[ref_col].to_numpy(dtype=float)
        if out_name == "cop_sys":
            ref_values = np.where(np.isnan(ref_values), 0.0, ref_values)
        k = min(len(ref_values), len(sim_after))
        assert k >= len(ref_values) - 1, (
            f"FMU produced too few steps for {out_name} ({len(sim_after)} vs {len(ref_values)})"
        )
        np.testing.assert_allclose(
            sim_after[:k],
            ref_values[:k],
            rtol=1e-9,
            atol=1e-9,
            err_msg=out_name,
        )


def test_fmu3_importer_receives_discard_then_error_for_rejected_steps(fmu3_file, tmp_path) -> None:
    """The built FMI 3.0 FMU answers a rejected step as the adapter contract says.

    Drives the archive through FMPy's C binding, so the status code, the
    outputs and the log message are the ones a real importer receives. The
    out-arguments start true, so a step that leaves ``earlyReturn``,
    ``eventHandlingNeeded`` or ``terminateSimulation`` unwritten fails.
    Skipped where fmpy cannot run the archive; Linux, Windows and macOS must
    run it.
    """
    from ctypes import byref

    import fmpy
    from fmpy import read_model_description
    from fmpy.fmi3 import FMU3Slave, fmi3Boolean, fmi3Float64, fmi3LogMessageCallback

    obstacle = simulation_obstacle(fmu3_file, PYTHONFMU3_PLATFORMS_WITH_BINARIES)
    if obstacle is not None:
        pytest.skip(obstacle)

    md = read_model_description(str(fmu3_file))
    vr = {variable.name: variable.valueReference for variable in md.modelVariables}
    unzip = fmpy.extract(str(fmu3_file), unzipdir=tmp_path / "fmu3")

    def run(logging_on: bool) -> list[tuple[int, str]]:
        logged: list[tuple[int, str]] = []

        def log_message(_env, status, _category, message):
            logged.append((int(status), message.decode("utf-8")))

        fmu = FMU3Slave(
            guid=md.guid,
            unzipDirectory=unzip,
            modelIdentifier=md.coSimulation.modelIdentifier,
            instanceName=f"tmhp_fmi3_rejected_step_{logging_on}",
        )
        fmu.instantiate(loggingOn=logging_on, logMessage=fmi3LogMessageCallback(log_message))
        try:
            fmu.setFloat64([vr["T_tank_w_init"]], [40.0])
            fmu.enterInitializationMode(startTime=0.0)
            fmu.setFloat64([vr["T0"]], [2.0])
            fmu.exitInitializationMode()
            fmu.doStep(currentCommunicationPoint=0.0, communicationStepSize=60.0)

            def read() -> tuple[list[float], list[bool], str]:
                return (
                    fmu.getFloat64([vr[name] for name in (*_OUTPUTS, "time")]),
                    fmu.getBoolean([vr["hp_is_on"], vr["converged"]]),
                    fmu.getString([vr["failure_reason"]])[0],
                )

            def raw_step(current_time: float, step_size: float) -> int:
                event, terminate, early = fmi3Boolean(True), fmi3Boolean(True), fmi3Boolean(True)
                last = fmi3Float64(-1.0)
                status = fmu.dll.fmi3DoStep(
                    fmu.component,
                    fmi3Float64(current_time),
                    fmi3Float64(step_size),
                    fmi3Boolean(True),
                    byref(event),
                    byref(terminate),
                    byref(early),
                    byref(last),
                )
                # The adapter never signals a refusal through these (FMI 3.0.2 sec. 4.2.1).
                # FMI leaves them undefined after a discard or an error (sec. 2.2.4);
                # PythonFMU3 1.x writes false regardless, and the test holds it to that.
                assert (event.value, terminate.value, early.value) == (False, False, False)
                return int(status)  # lastSuccessfulTime is undefined after a refusal

            before = read()
            assert before[0][-1] == 60.0
            assert before[1] == [True, True]

            fmu.setFloat64([vr["RH_out"]], [1.5])
            assert raw_step(60.0, 60.0) == 2  # fmi3Discard
            assert read() == before

            fmu.setFloat64([vr["RH_out"]], [0.9])
            assert raw_step(60.0, 60.0) == 0  # the corrected step is accepted
            retried = read()
            assert retried[0][-1] == 120.0
            assert retried[1][1] is True
            assert retried[2] == "none"

            assert raw_step(120.0, 0.0) == 3  # fmi3Error for an illegal step size
            assert read() == retried
            assert raw_step(120.0, 60.0) == 3  # terminated after the error
            assert read() == retried

            fmu.reset()  # leaves Terminated: a new run is accepted again
            fmu.setFloat64([vr["T_tank_w_init"]], [40.0])
            fmu.enterInitializationMode(startTime=0.0)
            fmu.setFloat64([vr["T0"]], [2.0])
            fmu.exitInitializationMode()
            assert raw_step(0.0, 60.0) == 0
            assert read() == before
        finally:
            fmu.freeInstance()
        return logged

    logged = run(logging_on=True)
    assert [status for status, _ in logged] == [2, 3, 3]  # the returned statuses
    assert "RH_out" in logged[0][1]
    assert "communicationStepSize" in logged[1][1]
    assert "terminated" in logged[2][1]
    assert run(logging_on=False) == []
