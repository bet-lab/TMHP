"""FMI 2.0 co-simulation FMU wrapping the tmhp ASHPB ``step()`` kernel.

The slave advances :class:`~tmhp.AirSourceHeatPumpBoiler` one communication
step at a time through the public ``step()`` seam, so any FMI master (fmpy,
OMSimulator, Dymola, …) can drive the refrigerant-cycle-resolved heat-pump
model as a co-simulation component.

After installing the ``integrations`` extra, build from the repository root::

    uv run --no-sync pythonfmu build -f src/tmhp/integrations/fmu.py -d .

See :doc:`/integrations/fmu` for validation and a simulation with FMPy.

Lead track is FMI 2.0 (co-simulation only): ``tmhp`` exposes no continuous
state derivatives, and 2.0 co-sim is the most broadly importable flavour.
Boundary outputs are sanitized to avoid non-finite numeric values, while
``converged`` and ``failure_reason`` preserve step-level diagnostics for the
importing master.

.. note::
   Native-wheel caveat (CoolProp/numpy/scipy): the FMU is a *tool-coupling*
   artifact, not a hermetic binary — the importing environment must provide
   ``tmhp`` and its native dependencies for the chosen (OS, arch, Python-ABI).
   No save-state/rollback at this scope (single-pass co-sim only).

.. note::
   Run as an FMU, this script sets ``OPENBLAS_NUM_THREADS=1`` in the host
   process before numpy loads, unless the environment already sets it; so does
   PythonFMU's builder when it imports the file in a process without numpy.
   The step solves scalar equations, and OMSimulator aborted at exit in 9 of
   1980 runs with OpenBLAS worker threads, 1 of 1500 with this default and 0 of
   1500 with the variable set in the environment (#315).
"""

from __future__ import annotations

import os
import sys
from typing import Any, cast
from xml.etree.ElementTree import Element, SubElement

# PythonFMU runs this file inside the importing tool's process before numpy is loaded there. numpy's and scipy's
# OpenBLAS would then start worker threads, which the FMU's scalar solves do not use. With them, 9 of 1980 OMSimulator
# runs aborted at exit on a corrupted heap, mostly while OpenBLAS joined them; with this default 1 of 1500 did, and
# with the variable set in the environment 0 of 1500 (#315). Ask for one thread unless the environment already sets
# it. PythonFMU's builder importing this file in a process without numpy sets it too; an ordinary import of this
# module comes after numpy and changes nothing.
if "numpy" not in sys.modules:
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

from pythonfmu import (
    Boolean,
    Fmi2Causality,
    Fmi2Slave,
    Fmi2Variability,
    Real,
    String,
)
from pythonfmu.enums import Fmi2Status

# Imported as part of a package, the adapter uses that package's own classes, also in a copy of TMHP under another
# name (#351). As an FMU's script it is a top-level module without a package and takes the installed tmhp.
if __package__:
    from .. import AirSourceHeatPumpBoiler
    from ..dynamic_context import DynamicState
    from . import _fmi_common
else:
    from tmhp import AirSourceHeatPumpBoiler
    from tmhp.dynamic_context import DynamicState
    from tmhp.integrations import _fmi_common

# PythonFMU ends the embedded Python from an exit handler; keep scipy's _uarray error type alive through it (#315).
_fmi_common.keep_uarray_error_type_alive()

_finite = _fmi_common.finite
_failure_reason = _fmi_common.failure_reason
_DESCRIPTIONS = _fmi_common.VARIABLE_DESCRIPTIONS

_REAL_UNITS = {
    "hp_capacity": "W",
    "T_tank_w_init": "degC",
    "T_sur": "degC",
    "T0": "degC",
    "RH_out": "1",
    "dhw_draw": "m3/s",
    "T_sup_w": "degC",
    "E_cmp": "W",
    "E_tot": "W",
    "Q_ref_tank": "W",
    "cop_sys": "1",
    "T_tank_w": "degC",
    "V_cmp_disp_cc": "cm3",
    "dV_fan_a_rated": "m3/s",
}
_UNIT_SPECS: tuple[tuple[str, dict[str, str]], ...] = (
    ("W", {"kg": "1", "m": "2", "s": "-3"}),
    ("degC", {"K": "1", "offset": "273.15"}),
    ("m3/s", {"m": "3", "s": "-1"}),
    ("cm3", {"m": "3", "factor": "1e-6"}),
    ("1", {}),
)


def _ensure_initial_unknowns(root: Element) -> None:
    """Add FMI 2.0 InitialUnknowns for PythonFMU-generated outputs.

    PythonFMU 0.7 writes ``ModelStructure/Outputs`` but omits
    ``ModelStructure/InitialUnknowns``. FMPy validation expects the output set
    to be listed there, so mirror the output indexes to keep the generated FMU
    statically interoperable.
    """
    model_structure = root.find("ModelStructure")
    if model_structure is None or model_structure.find("InitialUnknowns") is not None:
        return

    outputs = model_structure.find("Outputs")
    if outputs is None:
        return

    indexes = [unknown.attrib["index"] for unknown in outputs.findall("Unknown") if "index" in unknown.attrib]
    if not indexes:
        return

    initial_unknowns = SubElement(model_structure, "InitialUnknowns")
    for index in indexes:
        SubElement(initial_unknowns, "Unknown", attrib={"index": index})


class TmhpAshpbSlave(Fmi2Slave):
    """ASHPB single-timestep co-simulation kernel (FMI 2.0)."""

    author = "BET Lab"
    description = "tmhp ASHPB one-dt co-simulation kernel (FMI 2.0)"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)

        # --- Parameters (fixed at initialization) ---
        self.ref = "R290"
        self.hp_capacity = 15000.0
        self.T_tank_w_init = 55.0
        self.T_sur = 20.0  # surrounding (tank-loss) temperature [°C]
        self.preset = ""
        self.V_cmp_disp_cc = 0.0
        self.dV_fan_a_rated = 0.0
        self.register_variable(
            String(
                "ref",
                causality=Fmi2Causality.parameter,
                variability=Fmi2Variability.fixed,
                description=_DESCRIPTIONS["ref"],
            )
        )

        for nm in ("hp_capacity", "T_tank_w_init", "T_sur"):
            self.register_variable(
                Real(
                    nm,
                    causality=Fmi2Causality.parameter,
                    variability=Fmi2Variability.fixed,
                    description=_DESCRIPTIONS[nm],
                )
            )

        # --- Inputs (master sets before each do_step) ---
        self.T0 = 7.0  # outdoor air temperature [°C]
        self.dhw_draw = 0.0  # service-water draw-off [m³/s] (-> dV_mix_w_out)
        self.T_sup_w = 15.0  # mains make-up water temperature [°C]
        for nm in ("T0", "dhw_draw", "T_sup_w"):
            self.register_variable(
                Real(
                    nm,
                    causality=Fmi2Causality.input,
                    variability=Fmi2Variability.continuous,
                    description=_DESCRIPTIONS[nm],
                )
            )

        # --- Outputs (master reads after each do_step) ---
        self.E_cmp = 0.0
        self.E_tot = 0.0
        self.Q_ref_tank = 0.0
        self.cop_sys = 0.0
        self.T_tank_w = self.T_tank_w_init
        self.hp_is_on = False
        self.converged = True
        self.failure_reason = "none"
        for nm in ("E_cmp", "E_tot", "Q_ref_tank", "cop_sys", "T_tank_w"):
            self.register_variable(Real(nm, causality=Fmi2Causality.output, description=_DESCRIPTIONS[nm]))
        # FMI forbids variability="continuous" on Boolean variables.
        for nm in ("hp_is_on", "converged"):
            self.register_variable(
                Boolean(
                    nm,
                    causality=Fmi2Causality.output,
                    variability=Fmi2Variability.discrete,
                    description=_DESCRIPTIONS[nm],
                )
            )
        self.register_variable(
            String(
                "failure_reason",
                causality=Fmi2Causality.output,
                variability=Fmi2Variability.discrete,
                description=_DESCRIPTIONS["failure_reason"],
            )
        )

        # Appended parameters: keep every existing variable's value reference
        # stable for backward compatibility with previously generated FMUs.
        self.register_variable(
            String(
                "preset",
                causality=Fmi2Causality.parameter,
                variability=Fmi2Variability.fixed,
                description=_DESCRIPTIONS["preset"],
            )
        )
        for nm in ("V_cmp_disp_cc", "dV_fan_a_rated"):
            self.register_variable(
                Real(
                    nm,
                    causality=Fmi2Causality.parameter,
                    variability=Fmi2Variability.fixed,
                    description=_DESCRIPTIONS[nm],
                )
            )

        # Append the optional input to preserve every existing value reference.
        self.RH_out = _fmi_common.RH_OUT_USE_MODEL_DEFAULT
        self.register_variable(
            Real(
                "RH_out",
                causality=Fmi2Causality.input,
                variability=Fmi2Variability.continuous,
                description=_DESCRIPTIONS["RH_out"],
            )
        )

        self._hp: AirSourceHeatPumpBoiler | None = None
        self._state: DynamicState | None = None
        self._n = 0

    def to_xml(self, model_options: dict[str, str] | None = None) -> Element:
        """Build a static FMI 2.0 model description for PythonFMU."""
        root = cast(Element, super().to_xml({} if model_options is None else model_options))
        _fmi_common.ensure_unit_definitions(root, _UNIT_SPECS, insertion_after={"CoSimulation", "ModelExchange"})
        _fmi_common.apply_fmi2_real_units(root, _REAL_UNITS)
        _ensure_initial_unknowns(root)
        return root

    def exit_initialization_mode(self) -> None:
        # Parameters are final here — build the model and seed the state.
        preset_kwargs = _fmi_common.preset_kwargs(
            self.preset,
            ref=self.ref,
            hp_capacity=self.hp_capacity,
            V_cmp_disp_cc=self.V_cmp_disp_cc,
            dV_fan_a_rated=self.dV_fan_a_rated,
        )
        self._hp = AirSourceHeatPumpBoiler(ref=self.ref, hp_capacity=self.hp_capacity, **preset_kwargs)
        self._state = self._hp.make_initial_state(self.T_tank_w_init)
        self._n = 0
        self.T_tank_w = self.T_tank_w_init

    def do_step(self, current_time: float, step_size: float) -> bool:
        if self._hp is None or self._state is None:
            raise RuntimeError("FMU slave used before exit_initialization_mode()")
        # A refused step changes nothing an importer can observe, and the log
        # names the rejected value. PythonFMU maps ``False`` to fmi2Discard
        # (and an exception to fmi2Fatal, never fmi2Error), so illegal step
        # sizes are discarded too. Its bridge then reports fmi2Terminated, and
        # without FMU-state restore an FMI 2.0 importer ends the run there.
        # See tmhp.integrations.fmu3 for the FMI 3.0 contract.
        problem = _fmi_common.invalid_step_arguments(current_time, step_size) or _fmi_common.invalid_step_inputs(
            T0=self.T0, RH_out=self.RH_out, dhw_draw=self.dhw_draw, T_sup_w=self.T_sup_w, T_sur=self.T_sur
        )
        if problem is not None:
            self.log(_fmi_common.rejected_step_message(current_time, problem), status=Fmi2Status.discard)
            return False

        inputs = {
            "n": self._n,
            "current_time_s": float(current_time),
            "T0": float(self.T0),
            "dV_mix_w_out": float(self.dhw_draw),
            "T_sup_w": float(self.T_sup_w),
            "T_sur": float(self.T_sur),
            "I_DN": 0.0,
            "I_dH": 0.0,
        }
        rh_out = _fmi_common.outdoor_humidity_input(self.RH_out)
        if rh_out is not None:
            inputs["RH_out"] = rh_out
        self._state, res = self._hp.step(self._state, inputs, float(step_size))

        self.E_cmp = _finite(res["E_cmp [W]"])
        self.E_tot = _finite(res["E_tot [W]"])
        self.Q_ref_tank = _finite(res["Q_ref_tank [W]"])
        self.cop_sys = _finite(res.get("cop_sys [-]", float("nan")))
        self.T_tank_w = _finite(res["T_tank_w [°C]"])
        self.hp_is_on = bool(res.get("hp_is_on", self.E_cmp > 0.0))
        self.converged = bool(res.get("converged", True))
        self.failure_reason = _failure_reason(res.get("failure_reason", "none"))

        self._n += 1
        return True
