"""Names ``tmhp`` still answers at the top level although they belong to one of its modules (#302).

Until #302 ``tmhp/__init__.py`` star-imported eleven support modules, so that ``tmhp.K2C`` worked beside
``tmhp.calc_util.K2C``. The public names are ``tmhp.__all__`` and the module paths; the names below answer
with a :class:`DeprecationWarning` and are removed in the release after 0.1.0. The list is closed: a name
added to a module is not added here.
"""

from __future__ import annotations

_NAMES_BY_MODULE = {
    "calc_util": """
        atm2Pa bar2Pa Btu2J C2F C2K cm22m2 cm2in cm2m cm2mm cm32m3 d2h d2m d2r d2s d2y F2C ft2m g2kg GJ2J h2d
        h2m h2s in2cm J2Btu J2GJ J2kJ J2kWh J2MJ K2C kg2g kg2mg kg2t kJ2J km2m kPa2Pa kW2W kWh2J L2m3 m22cm2
        m22mm2 m2cm m2d m2ft m2h m2km m2mm m2s m32cm3 m32L mg2kg MJ2J mm22m2 mm2cm mm2m MPa2Pa MW2W mW2W Pa2atm
        Pa2bar Pa2kPa Pa2MPa r2d s2d s2h s2m t2kg W2GW W2kW W2MW W2mW y2d
    """,
    "constants": """
        beta c_a c_w ex_eff_NG g k_a k_D k_d k_w mu_w P0_PA Pr_a Pr_w R_a rho_a rho_w sigma SP T0_K
        water_viscosity
    """,
    "cop": """
        calc_ASHP_cooling_COP calc_ASHP_heating_COP calc_GSHP_COP
    """,
    "dhw": """
        build_dhw_usage_ratio calc_cold_water_temp calc_total_water_use_from_schedule DHW_REQUEST_KEY
        dhw_service_columns DHW_SETPOINT_TOL_K DHW_UNMET_KEY DHWUnmetWarning
        make_dhw_schedule_from_Annex_42_profile summarize_dhw_service warn_if_dhw_unmet
    """,
    "dynamic_context": """
        bound_tolerance check_hp_schedule_active collect_subsystem_state ControlState CycleSolveOutcome
        delivered_tank_heat determine_heat_source_on_off determine_tank_refill_flow DUTY_MATCH_RTOL DutyLimit
        DynamicState EVENT_TIME_TOL_S in_step_stop_reason InStepRun limit_tank_flows merge_running_rows
        REDUCED_DUTY_FRACTION_KEY REDUCED_DUTY_WITHHELD_KEY resolve_step_operation scale_running_rates
        simulate_thermostat_step step_hp_result StepContext STOP_BOILING_LIMIT STOP_CONDENSING_LIMIT Subsystem
        SUBSYSTEM_METHODS SUBSYSTEM_STATE_KEY SubsystemExergy T_WATER_BOIL_C tank_free_heat_rate TANK_LEVEL_MIN
        tank_mass_energy_residual tank_step_flows TankStepFlows TEMPERATURE_TOL_K unphysical_cycle_detail
        warn_if_tank_boiling
    """,
    "enex_functions": """
        calc_boussinessq_mixing_flow calc_mixing_valve_flows calc_mixing_valve_temp
        calc_Orifice_flow_coefficient calc_stc_performance cubic_function linear_function print_balance
        quadratic_function quartic_function update_tank_temperature
    """,
    "g_function": """
        air_dynamic_viscosity air_prandtl_number chi f G_FLS
    """,
    "heat_exchanger": """
        calc_HX_perf_for_target_heat calc_UA_from_dV_fan
    """,
    "heat_transfer": """
        calc_h_vertical_plate calc_LMTD_counter_flow calc_LMTD_parallel_flow calc_simple_tank_UA
        calc_UA_tank_arr TRIDIAG_MATRIX_ALGORITHM VERTICAL_PLATE_CORRELATIONS VerticalPlateCorrelation
    """,
    "hx_fan": """
        calc_fan_power_from_dV_fan
    """,
    "mollier_diagram": """
        plot_ph_diagram plot_th_diagram plot_ts_diagram
    """,
    "pump": """
        darcy_friction_factor
    """,
    "refrigerant": """
        calc_ref_state create_lmtd_constraints find_ref_loop_optimal_operation props_si
    """,
    "simulation_summary": """
        print_simulation_summary
    """,
    "subsystems": """
        EnergyStorageSystem PhotovoltaicSystem SolarThermalCollector UVLamp
    """,
    "thermodynamics": """
        calc_energy_flow calc_exergy_flow calc_refrigerant_exergy convert_electricity_to_exergy
        generate_entropy_exergy_term
    """,
    "uv_treatment": """
        calc_uv_exposure_time calc_uv_lamp_power get_uv_params_from_turbidity
    """,
    "weather": """
        decompose_ghi_to_poa load_kma_solar_csv load_kma_T0_sol_hourly_csv plane_of_array_irradiance
        solar_position
    """,
}

#: The module that defines each name.
DEPRECATED_NAMES: dict[str, str] = {
    name: module for module, names in _NAMES_BY_MODULE.items() for name in names.split()
}


def deprecated_name_message(name: str) -> str:
    """The warning text for ``tmhp.<name>``."""
    return (
        f"tmhp.{name} is deprecated at the top level and will be removed in the release after 0.1.0; "
        f"use tmhp.{DEPRECATED_NAMES[name]}.{name} instead."
    )
