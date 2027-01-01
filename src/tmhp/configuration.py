"""Opt-in grouped constructor arguments and result access for the five heat-pump models.

Use :func:`build_model` with the model class and any subset of the six groups.
Use :func:`results` on a steady dictionary or a results frame. The model still
owns all defaults, validation, calculations and result keys.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from inspect import Parameter, signature
from typing import Literal, SupportsFloat, TypedDict, overload

import pandas as pd

from .compressor_efficiency import CompressorMapScale
from .defrost import DefrostModel
from .source_fluid import SourceFluid

__all__ = [
    "Equipment",
    "Compressor",
    "Source",
    "HeatExchanger",
    "Controls",
    "Tank",
    "build_model",
    "Results",
    "Performance",
    "Cycle",
    "TankResults",
    "results",
]


class Equipment(TypedDict, total=False):
    """Rated capacity [W], refrigerant, cycle temperature differences [K] and room set point [°C]."""

    hp_capacity: float
    ref: str
    dT_superheat: float
    dT_subcool: float
    T_a_room: float


class Compressor(TypedDict, total=False):
    """Displacement [m³/rev], speeds [rev/s], map scaling and cycle limits."""

    V_cmp_ref: float | None
    rps_rated: float | None
    rps_min: float
    rps_max: float | None
    compressor_scale: CompressorMapScale | None
    PR_cycle_min: float
    PR_cycle_max: float
    T_dis_max: float | Literal["auto"] | None
    T_cond_max: float | Literal["auto"] | None
    #: Below 1: the discharge-temperature control may wet the suction down to this quality (1, the default: off).
    x_suction_min: float | Literal["auto"] | None


class Source(TypedDict, total=False):
    """Outdoor coil, ground field or water loop. Use only the fields of your model."""

    defrost: DefrostModel | bool | None
    outdoor_wet_coil: bool
    Ts: float
    source_fluid: str | SourceFluid | None
    N_1: int | None
    N_2: int | None
    H_b: float | None
    dV_b_f_lpm: float | None
    E_pmp: float | None
    v_river: float
    ground_flow_ref_lpm: float | None
    borehole_dynamics: bool | None


class HeatExchanger(TypedDict, total=False):
    """Rating-point LMTDs, approach and water temperature rise [K], water flow [kg/s], conductances [W/K].

    Each exchanger is given by its ``LMTD_*_rated`` (``UA = hp_capacity / LMTD``); use only the
    fields of your model. The ``UA_*`` conductances are deprecated.
    """

    dT_hx_min: float
    LMTD_tank_hx_rated: float | None
    LMTD_ou_rated: float | None
    LMTD_ou_cond_rated: float | None
    LMTD_ou_evap_rated: float | None
    LMTD_iu_rated: float | None
    LMTD_ground_rated: float | None
    LMTD_ground_cond_rated: float | None
    LMTD_ground_evap_rated: float | None
    LMTD_water_rated: float | None
    UA_ou_rated: float | None
    UA_ou_evap_rated: float | None
    UA_iu_rated: float | None
    UA_tank_hx: float | None
    UA_ground_rated: float | None
    UA_ground: float | None
    UA_water: float | None
    dT_w_rated: float
    m_dot_w_rated: float | None


class Controls(TypedDict, total=False):
    """Boiler temperature targets [°C], cycling times [s], operating windows [h] and limits."""

    T_tank_w_lower_bound: float
    T_tank_w_upper_bound: float
    T_mix_w_out: float
    min_on_time_s: float
    min_off_time_s: float
    hp_on_schedule: list[tuple[float, float]] | None
    prevent_simultaneous_flow: bool
    condensing_limit_control: Literal["stop", "reduce_duty"] | None


class Tank(TypedDict, total=False):
    """Boiler dimensions [m], surroundings [°C], fill and GSHPB tank backend."""

    r0: float
    H: float
    x_shell: float
    x_ins: float
    T_sur: float
    tank_always_full: bool
    tank_model: Literal["lumped", "stratified", "hybrid"]
    n_tank_nodes: int
    condenser_node: int | None


def build_model[Model](
    model: type[Model],
    *,
    equipment: Equipment | None = None,
    compressor: Compressor | None = None,
    source: Source | None = None,
    heat_exchanger: HeatExchanger | None = None,
    controls: Controls | None = None,
    tank: Tank | None = None,
    **options: object,
) -> Model:
    """Create the same model as a direct constructor call with the supplied names.

    Omitted fields keep the model defaults. Explicit values, including zero,
    False and None, pass through unchanged. Other constructor arguments can be
    supplied as individual keywords. A misplaced, repeated or unsupported name
    raises TypeError. The constructor handles physical limits and aliases.
    """
    groups = (
        ("equipment", Equipment, equipment),
        ("compressor", Compressor, compressor),
        ("source", Source, source),
        ("heat_exchanger", HeatExchanger, heat_exchanger),
        ("controls", Controls, controls),
        ("tank", Tank, tank),
    )
    for name, schema, values in groups:
        if values is None:
            continue
        if not isinstance(values, Mapping):
            raise TypeError(f"{name} must be a mapping of constructor options")
        for key, value in values.items():
            if key not in schema.__annotations__:
                raise TypeError(f"{name} has no option {key!r}. Check the group or pass a model-specific keyword.")
            if key in options:
                raise TypeError(f"Option {key!r} was supplied twice. Keep it in {name} or as a separate keyword.")
            options[key] = value

    parameters = signature(model).parameters
    if not any(p.kind == Parameter.VAR_KEYWORD for p in parameters.values()):
        for key in options:
            if key not in parameters:
                raise TypeError(f"{model.__name__} does not accept {key!r}. Check the model's constructor.")
    return model(**options)


@dataclass(frozen=True, eq=False)
class Performance[Value]:
    """System and refrigerant COP, electrical input, signed request and indoor-coil duty."""

    system_cop: Value | None
    refrigerant_cop: Value | None
    power_W: Value | None
    compressor_W: Value | None
    request_W: Value | None
    indoor_heat_W: Value | None


@dataclass(frozen=True, eq=False)
class Cycle[Value]:
    """Evaporating and condensing (saturated vapour) states, compressor outlet and flow."""

    evaporation_C: Value | None
    condensation_C: Value | None
    evaporation_Pa: Value | None
    condensation_Pa: Value | None
    discharge_C: Value | None
    mass_flow_kg_s: Value | None
    speed_rpm: Value | None


@dataclass(frozen=True, eq=False)
class TankResults[Value]:
    """Tank state, heat from the refrigerant, losses and domestic hot-water service."""

    temperature_C: Value | None
    heat_W: Value | None
    loss_W: Value | None
    draw_m3_s: Value | None
    unmet_dhw_W: Value | None


@dataclass(frozen=True, eq=False)
class Results[Value]:
    """Grouped scalar values or indexed Series. A missing quantity is None."""

    performance: Performance[Value]
    cycle: Cycle[Value]
    tank: TankResults[Value]
    _keys: tuple[str, ...]

    def keys(self, *, unit: str | None = None) -> tuple[str, ...]:
        """List original keys in order, optionally matching the exact unit, e.g. 'W' or '°C'."""
        if unit is None:
            return self._keys
        return tuple(key for key in self._keys if key.endswith(f" [{unit}]"))


def _read_results[Value](keys: tuple[str, ...], get: Callable[[str], Value | None]) -> Results[Value]:
    """Use the same original key for each shortcut on a row and on a frame."""
    return Results(
        performance=Performance(
            system_cop=get("cop_sys [-]"),
            refrigerant_cop=get("cop_ref [-]"),
            power_W=get("E_tot [W]"),
            compressor_W=get("E_cmp [W]"),
            request_W=get("Q_request [W]"),
            indoor_heat_W=get("Q_ref_iu [W]"),
        ),
        cycle=Cycle(
            evaporation_C=get("T_ref_evap_sat [°C]"),
            condensation_C=get("T_ref_cond_sat_v [°C]"),
            evaporation_Pa=get("P_ref_evap_sat [Pa]"),
            condensation_Pa=get("P_ref_cond_sat_v [Pa]"),
            discharge_C=get("T_ref_cmp_out [°C]"),
            mass_flow_kg_s=get("m_dot_ref [kg/s]"),
            speed_rpm=get("cmp_rpm [rpm]"),
        ),
        tank=TankResults(
            temperature_C=get("T_tank_w [°C]"),
            heat_W=get("Q_ref_tank [W]"),
            loss_W=get("Q_tank_loss [W]"),
            draw_m3_s=get("dV_mix_w_out [m3/s]"),
            unmet_dhw_W=get("Q_dhw_unmet [W]"),
        ),
        _keys=keys,
    )


@overload
def results(data: Mapping[str, object]) -> Results[float]: ...


@overload
def results(data: pd.DataFrame) -> Results[pd.Series]: ...


def results(data: Mapping[str, object] | pd.DataFrame) -> Results[float] | Results[pd.Series]:
    """Read a steady result dictionary or a frame without changing it or converting units.

    Frame columns must be unique. Present numeric values retain zeros and NaNs.
    Missing keys give None. Use :meth:`Results.keys` to find other fields.
    """
    if isinstance(data, pd.DataFrame):
        if not data.columns.is_unique:
            raise ValueError("Result columns must be unique")
        return _read_results(tuple(data.columns), data.get)
    if not isinstance(data, Mapping):
        raise TypeError("Expected a steady result mapping or a pandas DataFrame")

    def scalar(key: str) -> float | None:
        """Return a numeric result if present and identify malformed values by key."""
        value = data.get(key)
        if value is None:
            return None
        if not isinstance(value, SupportsFloat):
            raise TypeError(f"Expected a numeric value for {key!r}")
        return float(value)

    return _read_results(tuple(data), scalar)
