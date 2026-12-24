# Changelog

Notable changes to TMHP are recorded in this file. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). The package has not
been tagged yet, so every change is listed under *Unreleased*. Each entry
gives the date its change was merged into the main branch, and within each
section entries are listed newest first by that date. The measurements
behind a change are in its issue or pull request, not here.

## Unreleased

### Added

- Charging past the cut-out at reduced duty,
  `condensing_limit_control="reduce_duty"` on ASHPB, WSHPB and the lumped tank
  of GSHPB: a dynamic run follows an inverter unit along the condensing limit
  instead of ending the charge at the nameplate cut-out. A multi-node GSHPB
  tank raises `ValueError` with it
  ([#204](https://github.com/bet-lab/TMHP/issues/204), merged 2026-11-22). A
  stretch whose compressor falls short of the nameplate duty at its speed
  ceiling at the knee by more than 0.1 % is withheld (`"compressor"`). A tank
  that cools to its stop can be held there at the duty the limit leaves. When
  it is held, when the compressor runs on, rests or starts in the next step
  instead, and how a withheld step behaves, are stated on the page *Operating
  limits* under *Results & troubleshooting* in the documentation.

### Changed

- The default results of dynamic runs that reach the condensing limit change:
  ASHPB, WSHPB and GSHPB with the lumped tank charge the tank on past the
  nameplate cut-out at a reduced duty
  (`condensing_limit_control="reduce_duty"`;
  [#227](https://github.com/bet-lab/TMHP/issues/227)). The 15 kW R32 ASHPB at
  15 °C outdoor, one hour from 50 °C with set points of 60–62 °C, heats its
  tank to 62.00 °C instead of 57.99 °C, and its default set points become
  60–63 °C instead of 53–58 °C (R410A the same). The default R290
  machines with their 60–65 °C set points give the same results, with two more
  columns, `reduced_duty_fraction [-]` and `reduced_duty_withheld`; a minimum
  run time can take their tank past 67.99 °C, to about 73 °C. `analyze_steady`
  gives the same results with either option. A run of an R32 or R410A machine
  that reaches the limit often solves more cycles, because the end of the
  charge depends on the source temperature. `condensing_limit_control="stop"`
  gives the earlier runs. The stratified and hybrid tanks of GSHPB keep
  `"stop"`.
- `condensing_limit_control="reduce_duty"` charges at outdoor temperatures at
  which it was withheld ([#227](https://github.com/bet-lab/TMHP/issues/227)):
  the 15 kW R32 ASHPB at 84 % humidity at 2, 3 and 5 °C, and R410A at −9, −7
  and −6 °C. On a frosting coil the reduced duty starts where the duty line of
  that coil leaves the nameplate duty, below the nameplate cut-out, and where
  the discharge limit is reached above the compressor's lowest speed the charge
  ends at that temperature. The duty line is solved only in steps that reach
  it. The check of a frosting unit ends at the first cycle that the discharge
  limit or the pressure ratio holds, so `reduced_duty_withheld` names the other
  of the two at some outdoor temperatures. Set points above the nameplate
  cut-out are capped at it where the reduced duty is withheld at the source the
  cap is evaluated at, as for WSHPB with `Ts` at 5 °C or colder; such a unit
  charges as with `"stop"` on every source. The R32 unit was capped at 63.1 °C
  there, which its charge does not reach.
- The suction superheat is `dT_superheat` at every operating point of every
  model ([#373](https://github.com/bet-lab/TMHP/issues/373)). It was lowered
  where the evaporator approach was below `dT_superheat + dT_hx_min` (5.5 K by
  default), which happens at part load. Such a duty now runs at that smallest
  approach, with a lower evaporating temperature, and the unit does not stop
  for it. The heating COP at part load is lower: the default air-to-air unit
  at 7/20 °C and 1600 W has 5.53, 2.8 % less than 5.69. Full load moves little,
  and air-to-air cooling hardly at all. Air-source units reach their discharge
  or pressure-ratio limit sooner in cold air: a 15 kW R32 boiler is off against
  a 55 °C tank below −3 °C outdoor, where it ran down to −9 °C, and the default
  air-to-air unit (R32) heating a 20 °C room is off below −28 °C, where it ran
  down to −34 °C. GSHPB, WSHPB and GSHP run some small duties that were off. A
  smaller `dT_superheat` comes closer to the former results; no setting
  reproduces them exactly. The subcooling is still lowered where the condenser
  approach does not admit it. The catalogue errors hardly move (air-to-air
  heating bias −8.0 to −8.3 %, air-to-water +1.1 % as before), but the EN 14825
  comparison is further off: at point B the 9 kW R32 boiler has a COP of 3.93,
  where it had 4.14, and none of the 30 runs passes the check on the level of
  the four COPs, where 20 did.
- **Breaking:** `failure_detail` no longer takes the value
  `"outdoor_coil_excess_at_min_airflow"`
  ([#373](https://github.com/bet-lab/TMHP/issues/373)): an ASHPB outdoor coil
  that could take more heat than the cycle at its smallest airflow runs with
  area to spare. In the same state `source_hx_residual [W]` is negative,
  `Q_HX_available [W]` exceeds `Q_ref_required [W]` with `hx_feasible` true,
  `ground_balance` is `"slack_bound"` in heating, and `UA_ou [W/K]`,
  `NTU_ou [-]` and `epsilon_ou [-]` are those of the area in use. A
  `dT_superheat + dT_hx_min` that leaves no evaporator approach below the
  largest one the models try raises `ValueError`.
- **Breaking:** the suction is dry at the set superheat by default in every
  model ([#357](https://github.com/bet-lab/TMHP/issues/357)). `x_suction_min`,
  which was 0.9 and let the superheat fall and the suction turn wet to hold the
  discharge temperature, defaults to 1.0 for every refrigerant, and 1.0,
  `"auto"` and `None` leave the suction dry. A point whose discharge is above
  `T_dis_max` then runs at a smaller duty
  (`capacity_binding="discharge_temperature"`) or is off with
  `failure_reason="discharge_temp_above_max"`. R717 and R32 boilers lose most:
  asked for 15 kW, a 15 kW R717 unit is off against a 45 °C tank at 0 °C
  outdoor and an R32 unit against a 55 °C tank at −7 °C, where both ran. R410A
  boilers deliver less at the coldest hot-water points (8.5 kW against a 55 °C
  tank at −15 °C). `x_suction_min=0.9` restores the former control.
  `x_suction_min=1` used to lower the superheat only; it now switches the
  control off.
- **Breaking:** the result key `x_ref_cmp_in [-]`, the vapour quality at the
  compressor suction, is `quality_ref_cmp_in [-]` in every model
  ([#357](https://github.com/bet-lab/TMHP/issues/357)). The old name read like
  the specific exergy `x_ref_cmp_in [J/kg]` and is not kept as an alias.
- `dT_superheat` defaults to 5 K in every model; ASHP and GSHPB had 3 K
  ([#357](https://github.com/bet-lab/TMHP/issues/357)). `dT_superheat=3` gives
  the former value.
- A boiler request that no smaller duty can meet either is off with
  `failure_reason="discharge_temp_above_max"` where the discharge temperature
  refuses the smallest duty tried, whatever limit the request itself met
  first, as it was for `"condensing_temp_above_max"`
  ([#357](https://github.com/bet-lab/TMHP/issues/357)). Heat and power are
  unchanged.
- TMHP requires pvlib 0.16.2 or later instead of 0.15.0
  ([#367](https://github.com/bet-lab/TMHP/issues/367), merged 2026-12-20):
  earlier releases read `DatetimeIndex.dayofyear`, which pandas 3.1
  deprecates. With `decomposition="dirint"`, `decompose_ghi_to_poa` can change
  the DNI and DHI, and the plane irradiance made from them, in an hour with
  only one usable neighbour (on the other side the sun is below the horizon,
  at dawn and dusk, or the GHI is missing): pvlib 0.16.0 takes the stability
  index there from that neighbour instead of halving it, and the new index can
  select a different coefficient and so change the irradiance. With only pvlib
  changed, the erbs, disc and boland decompositions under each sky model and
  `plane_of_array_irradiance` are bit-identical in the cases compared. pvlib
  0.16 also deprecates the `king` sky model, so `transposition="king"` warns
  with pvlib's `pvlibDeprecationWarning` (a `UserWarning`).
- TMHP requires NumPy 2.3.5 or later instead of 2.2.3
  ([#365](https://github.com/bet-lab/TMHP/issues/365), merged 2026-12-20).
  NumPy 2.2.3 to 2.3.0 on macOS arm64 raise spurious `RuntimeWarning`s from
  matrix products, among them the quadrature of the finite line source
  g-function.
- The FMI 2.0 and FMI 3.0 FMUs and the EnergyPlus Python Plugin default to
  `ref="R290"` instead of `"R32"` (the plugin's `TMHP_ASHPB_REF`)
  ([#354](https://github.com/bet-lab/TMHP/pull/354), merged 2026-12-19).
- The base boilers ASHPB, GSHPB and WSHPB take for `stc`, `pv` and `uv` an
  object with the `step()` and `assemble_results()` methods of
  `tmhp.dynamic_context.Subsystem`, and raise `TypeError` at construction for
  any other ([#353](https://github.com/bet-lab/TMHP/pull/353),
  merged 2026-12-19): one without the methods or with one inherited
  unimplemented from `Subsystem`, asynchronous, a generator, or unable to take
  the four arguments a step passes. The message names the methods and the
  variants to use. Before, a `SolarThermalCollector` or a `PhotovoltaicSystem` given to
  ASHPB raised `AttributeError` in a dynamic run, and GSHPB and WSHPB ran
  without it. The three boilers now step a subsystem the same way: GSHPB and
  WSHPB pass the irradiance to a `pv` subsystem, and ASHPB adds the terms of
  a subsystem's optional `calc_exergy()` to its exergy balance, as does
  `ASHPB_PV_ESS` for the subsystems it steps through ASHPB. The solar-thermal
  variants keep a `pv` they are given without coupling or running it, as
  before; the GSHPB ones no longer add its exergy terms. `Subsystem` lists
  only the two required methods.
- `tmhp.equipment_presets.validated_rule_set()` returns `UA_tank_hx` instead
  of the deprecated `UA_tank` ([#345](https://github.com/bet-lab/TMHP/pull/345),
  merged 2026-12-19).
- The six solar-thermal boiler variants, `ASHPB_STC_preheat`,
  `ASHPB_STC_tank`, `GSHPB_STC_preheat`, `GSHPB_STC_tank`, `GSHPB_STC_ground`
  and `GSHPB_STC_routed`, raise `TypeError` when given a UV lamp (`uv=` other
  than `None`) ([#346](https://github.com/bet-lab/TMHP/pull/346), merged
  2026-12-19). They never simulated a UV lamp; before, they warned and ran
  without it. The base boilers and their PV + ESS variants take `uv=` as
  before.
- A request below the least duty the speed floor delivers is off; there is no
  on/off cycling mean at the speed floor
  ([#278](https://github.com/bet-lab/TMHP/issues/278), merged 2026-12-16). The
  least duty at the floor is the least the search finds the floor to deliver,
  not the duty of the most efficient floor machine, and the tank control of
  the boilers reads the same floor. A request the discharge-temperature limit
  refuses and that is not delivered short at a smaller duty is off with
  `failure_reason == "discharge_temp_above_max"`. An ASHP cooling request,
  with a room humidity above zero given (`RH_room > 0`), that the indoor coil
  cannot carry at the fans' smallest airflows is off with
  `"hx_not_converged"`. Where a larger duty ran, both were met by on/off
  cycling of it. The removed result keys and arguments are listed under
  *Removed*.
- The frost correction of the outdoor coil is evaluated at the evaporating
  temperature of each candidate operating point, and the load weighting is
  removed ([#280](https://github.com/bet-lab/TMHP/issues/280), merged
  2026-12-15).
  - `DefrostModel`: `load_weighted` is removed (passing it raises
    `TypeError`); `coil_temperature` is new, default `"evaporating"`;
    `transition_K` defaults to 0 instead of 3 K and `frost_point_band_K` to
    `None` instead of 3.0.
  - `DefrostModel.frost_state()`: with the default `coil_temperature` it needs
    the coil temperature `T_coil_C`, the evaporating temperature of the
    operating point (`DefrostModel().frost_state(2)` raises `ValueError`;
    `coil_temperature="correlation"` gives the outdoor-air estimate).
    `DefrostModel.frost_state()` no longer takes `load_ratio`; also removed
    are the `DefrostModel` methods `frost_state_at_duty()`,
    `reference_capacity()` and `load_ratio()`, the fields `load_ratio` and
    `frost_drive_ratio` of `FrostState`, and from `tmhp.defrost`
    `steady_defrost()`, `T_RATING_HEATING_C` and `LOAD_RATIO_ATOL`. A search
    evaluates the frost of each candidate with `tmhp.defrost.FrostCondition`.
- The outdoor coil of ASHP and ASHPB in heating is wet by default
  ([#279](https://github.com/bet-lab/TMHP/issues/279), merged 2026-12-15).
  `outdoor_wet_coil=False` gives the earlier dry coil; the humidity keys then
  report the humidity with no water taken out.
- The compressor is described by three maps, the volumetric efficiency
  `eta_v`, the overall efficiency `eta_ov` and the heat-loss share `f_loss`
  ([#274](https://github.com/bet-lab/TMHP/issues/274), merged 2026-12-01). A
  model takes no efficiencies of its own, only scale factors on the default
  maps, and `eta_v` may exceed one (it was capped at one). The result keys
  this changed are listed under *Removed*.
- `eta_v` and `f_loss` are quadratic in the pressure ratio instead of cubic in
  `ln PR` ([#247](https://github.com/bet-lab/TMHP/issues/247), merged
  2026-12-01). `eta_ov` stays cubic in `ln PR`.
- The default compressor is one set of maps for every compressor, fitted to
  one R290 scroll, instead of the type-specific semi-empirical models of
  2026-11-15 ([#217](https://github.com/bet-lab/TMHP/issues/217), merged
  2026-11-21). The choice of the maps' axes and form is in
  [#218](https://github.com/bet-lab/TMHP/issues/218). The removed models are
  listed under *Removed*.
- The compressor efficiencies default to the type-specific semi-empirical
  models of 2026-11-15, chosen with the new argument `compressor_type`
  (`"rotary_twin_inverter"` by default, `"scroll"`, `"rotary_single_fixed"` or
  a `CompressorSpec`), instead of one quadratic map fitted to BITZER scroll
  data ([#182](https://github.com/bet-lab/TMHP/issues/182), merged
  2026-11-16). The map and its validity domain went from
  `tmhp.compressor_efficiency`: `COEFFICIENTS_ETA_V`, `COEFFICIENTS_ETA_IS`,
  `COEFFICIENTS_ETA_EM`, `coefficients()`, `make_eta_vol()`,
  `make_eta_isen()`, `make_eta_em()`, `eta_vol_default`, `eta_isen_default`,
  `eta_em_default`, `FittedEfficiency`, `ValidityDomain`, `VALIDITY_DOMAIN`,
  `PR_FIT_MIN`, `PR_FIT_MAX`, `RPS_FIT_MIN`, `RPS_FIT_MAX`, `PR_FOLLOW_MIN`,
  `RPS_FOLLOW_MIN`, `RPS_REF` and `SOURCE_URL`; `default_efficiencies()` gives
  the defaults of a machine. The module `tmhp.compressor_efficiency_legacy`,
  which held the correlations `v2026-09-24`, is removed.
- The default refrigerant of ASHPB is R290 instead of R134a
  ([#182](https://github.com/bet-lab/TMHP/issues/182), merged 2026-11-16);
  that of GSHPB and WSHPB is R290 instead of R410A
  ([#136](https://github.com/bet-lab/TMHP/issues/136), merged 2026-11-14).
- Default heat-exchanger conductances are set by leaving-end approach
  temperatures from machine data instead of fixed shares of `hp_capacity`
  ([#182](https://github.com/bet-lab/TMHP/issues/182), merged 2026-11-16).
  Before: ASHP `UA_ou = hp_capacity / 5`; the boilers'
  `UA_tank_hx = hp_capacity / 5`; the ASHPB outdoor coil `0.7 × UA_tank_hx`;
  `0.18 × hp_capacity` on the source side of GSHP, GSHPB and WSHPB
  (`UA_ground_rated`, `UA_ground`, `UA_water`); GSHP's indoor coil
  `0.08 × hp_capacity`. ASHP's indoor coil keeps `0.16 × hp_capacity`, which
  was `0.8 × UA_ou` and no longer follows `UA_ou_rated`. The boilers' sink is
  a plate condenser with circulating water. `m_dot_w_rated=0` selects the
  earlier form without it and then needs `UA_tank_hx` (alone it raises
  `ValueError`); `UA_tank_hx=hp_capacity / 5` gives the earlier default.
- Default displacement and airflow come from catalogue data instead of
  constants ([#182](https://github.com/bet-lab/TMHP/issues/182), merged
  2026-11-16), and the GSHP loop inputs scale with capacity
  ([#128](https://github.com/bet-lab/TMHP/issues/128), merged 2026-11-13).
  - Displacement: a catalogue regression per refrigerant instead of 42 cm³/rev
    per 9 kW for every refrigerant, in every model. With that constant the
    default ASHPB, GSHPB and GSHP raised `ReferenceStateError` at construction
    with R600a; they are now constructed with it.
    `tmhp.compressor_speed.default_displacement()` and the constant it
    applied, `DISPLACEMENT_PER_W`, are removed; the catalogue default is
    `tmhp.default_inputs.estimate_displacement()`.
  - Rated airflow: catalogue laws instead of `0.0002 m³/s` per watt outdoors
    for air-to-air, `0.00015 m³/s` per watt outdoors for air-to-water and
    `5.37e-5 m³/s` per watt indoors. ASHP's indoor default had gone from
    `0.0002` to `5.37e-5` m³/s per watt on 2026-11-13
    ([#130](https://github.com/bet-lab/TMHP/issues/130)). The constants of
    that indoor value, `tmhp.hx_fan.INDOOR_AIRFLOW_PER_W` and
    `tmhp.ground_source_heat_pump.IU_AIRFLOW_PER_W`, are removed; the
    catalogue default is `tmhp.default_inputs.estimate_max_airflow()`.
  - GSHP: the ground loop, pump and borehole field scale with `hp_capacity`
    instead of the values of the 4 kW machine, and the indoor airflow went
    from `0.0002 m³/s` per watt to `5.37e-5`
    ([#128](https://github.com/bet-lab/TMHP/issues/128), 2026-11-13) and then
    to the catalogue law. The arguments `ground_flow_ref_lpm=20.04, E_pmp=100,
    N_1=1, N_2=1, dV_iu_fan_a_rated=0.0002 * hp_capacity,
    indoor_approach_max_K=20` restore those fixed inputs and the earlier
    indoor approach bound; they do not restore the defaults changed in other
    entries.
- ASHP `dT_approach_bounds` is 1 to 30 K instead of 1 to 20 K
  ([#182](https://github.com/bet-lab/TMHP/issues/182), merged 2026-11-16).
- The default speed ceiling `rps_max` is `max(120, 1.5 × rps_rated)` instead
  of `max(min(2 × rps_rated, 120), 1.5 × rps_rated)`
  ([#182](https://github.com/bet-lab/TMHP/issues/182), merged 2026-11-16). The
  factor 2 of the earlier rule, `tmhp.compressor_envelope.RPS_MAX_PER_RATED`,
  is removed.
- `operating_range()` and the catalogue comparisons hand a boiler the water
  entering its condenser instead of a tank below the leaving water with no
  flow ([#182](https://github.com/bet-lab/TMHP/issues/182), merged
  2026-11-16). That tank was 2.5 K below by default in `operating_range()`,
  and by a catalogue's `sink_offset_K` (default 0 K; 2.5 K in each of the ten
  catalogues then) in the comparisons. ASHPB, the only boiler with catalogue
  comparisons, gets the leaving water less the EN 14511 rise (5 K up to
  45 °C, 8 K at 55 °C, 10 K at 65 °C) at the flow that carries the duty at
  that rise. In `operating_range()`, GSHPB and WSHPB get the rise of their
  rated circulating flow (5 K at the nameplate duty by default), and a boiler
  with `m_dot_w_rated=0` gets the leaving water itself. The default
  `sink_offset_K` of `operating_range()` is `None` instead of 2.5 K, and the
  constant `tmhp.standard_conditions.LEAVING_WATER_TO_TANK_K` (2.5 K) is
  removed.
- Result keys that differed between the families for the same quantity have
  one name each ([#96](https://github.com/bet-lab/TMHP/issues/96), merged
  2026-11-14). There is no alias. The compressor keys changed again with
  [#274](https://github.com/bet-lab/TMHP/issues/274). Old and new keys:
  - `pressure_ratio` (GSHP) to `pr_cmp [-]`;
  - `pr_clamped` (ASHPB) to `pr_floor_active`;
  - `Q_ref_tank_request [W]` (ASHPB) and `Q_tank_load [W]` (GSHPB, WSHPB) to
    `Q_request [W]`, the duty requested. The old `Q_tank_load [W]` was
    `Q_request [W]` times `runtime_fraction [-]` on a dynamic row and 0 on a
    steady row that failed;
  - `ground_flow_ref_ratio` (GSHP, GSHPB) to `ground_flow_ratio`;
  - `fan_flow_min_limit` and `fan_flow_max_limit` (ASHPB) to
    `ou_fan_flow_min_limit` and `ou_fan_flow_max_limit`;
  - `cmp_rps [rev/s]` (GSHP, GSHPB) removed;
  - `T_cond [°C]` (GSHPB, WSHPB) to `T_ref_cond_sat_l [°C]`;
  - `err_Q_evap [W]` (GSHP), `err_Q_ground [W]` (GSHPB) and
    `err_Q_water [W]` (WSHPB) to `source_hx_residual [W]`;
  - `X_bhe_in [W]` and `X_bhe_out [W]` (GSHPB, WSHPB) to `X_bhe_f_in [W]` and
    `X_bhe_f_out [W]`;
  - `Xc_ref_ou [W]` and `X_eff_ref_ou [-]` (ASHPB) to `Xc_ou_hx [W]` and
    `X_eff_ou_hx [-]`;
  - `eta_is [-]` and `eta_em [-]` (GSHP, GSHPB) to `eta_cmp_isen [-]` and
    `eta_cmp [-]`;
  - `eta_v [-]` (GSHP, GSHPB) to `eta_cmp_vol [-]`.
- The air-side heat capacity of ASHP and ASHPB uses the density of the actual
  air instead of 15 °C standard air (1.225 kg/m³) at every temperature
  ([#139](https://github.com/bet-lab/TMHP/issues/139), merged 2026-11-14).
- The five families share one compressor operating envelope: a
  discharge-temperature limit with discharge-temperature control, a condensing
  limit `T_cond_max`, and `PR_cycle_max` = 11 for every family instead of 20
  for the boilers and 5 for GSHP (the discharge limit and the pressure ratio
  merged 2026-11-13 in [#114](https://github.com/bet-lab/TMHP/issues/114), the
  condensing limit 2026-11-14 in
  [#136](https://github.com/bet-lab/TMHP/issues/136)). With the default
  `"stop"`, a boiler's `T_tank_w_upper_bound` above the tank temperature the
  condensing limit allows at the nameplate duty is lowered to it at
  construction with an `OperatingLimitWarning`; `T_tank_w_setpoints_requested`
  keeps the values asked for. The warning was a `UserWarning` in #136 and is
  an `OperatingLimitWarning` since
  [#159](https://github.com/bet-lab/TMHP/issues/159) (merged 2026-11-14).
- A boiler request with no cycle, its condensing temperature at or above the
  critical point, reports `condensing_temp_above_max` when a tenth of the
  request is refused by the condensing limit, and runs short of the request on
  that limit when a tenth of it runs and the duty it is reduced to is held by
  the limit ([#136](https://github.com/bet-lab/TMHP/issues/136), merged
  2026-11-14). It reported `cycle_invalid`, as it still does in every other
  case but one: where the discharge temperature refuses that tenth, the
  request reports `discharge_temp_above_max`
  ([#357](https://github.com/bet-lab/TMHP/issues/357)).
- `AirSourceHeatPump.max_capacity()` no longer sweeps a grid of approach
  temperatures: `grid_points` is accepted and unused (it was 13), and
  `rel_tol` defaults to 0.001 instead of 0.005
  ([#135](https://github.com/bet-lab/TMHP/issues/135), merged 2026-11-14).
- GSHP `indoor_approach_min_K` / `indoor_approach_max_K` default to 1 to 25 K
  instead of 1 to 20 K ([#128](https://github.com/bet-lab/TMHP/issues/128),
  merged 2026-11-13).
- The COP of the physics-based ASHP and GSHP space-conditioning models is the
  heat delivered to the indoor air, with fan heat counted once, over the
  system electricity, instead of the coil-duty COP `Q_ref_iu / E_tot`
  ([#85](https://github.com/bet-lab/TMHP/issues/85), merged 2026-10-11).
  Regenerate earlier outputs before comparing them.
- The compressor efficiencies default to a quadratic map in pressure ratio and
  speed fitted to BITZER scroll data instead of the correlations `v2026-09-24`
  (merged 2026-10-06). The correlations moved from
  `tmhp.compressor_efficiency` to `tmhp.compressor_efficiency_legacy` with
  these of their names: `ETA_VOL_A`, `ETA_VOL_B`, `ETA_VOL_C`,
  `ETA_VOL_FLOOR`, `ETA_OI_A`, `ETA_OI_B`, `ETA_OI_C`, `ETA_OI_HAS_DRIVE`,
  `ETA_LEAK_C`, `ETA_LEAK_TWO_SIDED`, `ETA_FLOW_D`, `ETA_FLOW_TWO_SIDED`,
  `ETA_EM_REF`, `ETA_EM_N0`, `ETA_EM_P0`, `ETA_ISEN_FLOOR`, `N_STAR_MAX`,
  `eta_oi_product()`, `speed_factor_em()`, `load_factor_em()`,
  `leakage_factor()` and `flow_factor()`; `coefficients()`, `make_eta_vol()`,
  `make_eta_isen()`, `make_eta_em()` and the `*_default` efficiencies stayed
  and give the map.
- An omitted GSHP displacement takes the same capacity-based default as the
  other models instead of a fixed 100 cm³/rev
  ([#73](https://github.com/bet-lab/TMHP/issues/73), merged 2026-10-02).
- `AirSourceHeatPump.max_capacity()` no longer takes `q_start`, the duty its
  search grew from (passing it raises `TypeError`); it tests each trial duty
  against a grid of approach temperatures set with the new `grid_points`
  ([#43](https://github.com/bet-lab/TMHP/issues/43), merged 2026-10-01).

### Deprecated

- The constructor arguments that no calculation uses raise
  `DeprecationWarning` when given
  ([#353](https://github.com/bet-lab/TMHP/pull/353), merged
  2026-12-19): `T0`, `B`, `D_b`, `r_b`, `k_g`, `k_s`, `c_s`, `rho_s` and
  `t_max_s` of WSHPB, `T0` of GSHPB, `dt_s` of GSHP and `dV_mix_w_out_max` of
  ASHPB, GSHPB and WSHPB. Their defaults are `None`: left out, an argument
  is checked and kept as before; results do not change. Each model's API page
  lists them under *Arguments without effect*.
- The older names of the rated fan airflow raise `DeprecationWarning`:
  ASHPB's `dV_fan_a_ref`, ASHP's `dV_ou_fan_a_ref` and `dV_iu_fan_a_ref`, and
  GSHP's `dV_iu_fan_a_ref`
  ([#353](https://github.com/bet-lab/TMHP/pull/353), merged
  2026-12-19). Given, each still replaces its `*_rated` argument, as before
  without a warning; they are listed under *Deprecated arguments*.
- The older constructor argument names of the five models raise
  `DeprecationWarning`, naming the class and the argument to use
  ([#345](https://github.com/bet-lab/TMHP/pull/345), merged 2026-12-19); how
  their values are used is unchanged. These did not warn before: `V_disp_cmp`
  on all five; `UA_tank`, `UA_cond_design` and `UA_evap_design` on ASHPB,
  GSHPB and WSHPB; ASHPB's `dV_ou_fan_a_design`, `dP_ou_fan_design`,
  `A_cross_ou`, `eta_ou_fan_design` and `vsd_coeffs_ou`; and the fan
  `*_design` names of ASHP (six) and GSHP (three). Each model's API page lists
  its older names and what replaces them under *Deprecated arguments*.

### Removed

- `X_SUCTION_MIN`, `X_SUCTION_MIN_DEFAULT` and `default_x_suction_min` of
  `tmhp.compressor_envelope`: the default of `x_suction_min` is the same for
  every refrigerant ([#357](https://github.com/bet-lab/TMHP/issues/357)).
- `tmhp.subsystems.warn_if_uv_ignored`, which only the solar-thermal boiler
  variants used ([#346](https://github.com/bet-lab/TMHP/pull/346), merged
  2026-12-19).
- The result keys `capacity_ratio [-]`, `part_load_factor [-]`,
  `E_cycling_loss [W]` (ASHP, GSHP and the steady rows of the boilers),
  `X_cycling_loss [W]` (ASHP, GSHP dynamic) and `runtime_fraction [-]` (ASHP,
  GSHP and the steady rows of the boilers)
  ([#278](https://github.com/bet-lab/TMHP/issues/278), merged 2026-12-16). A
  boiler's dynamic step keeps `runtime_fraction [-]`. With them went
  `tmhp.CyclingDegradation` and its module `tmhp.cycling`, and the
  `Cd_cycling` argument of the five models; passing it raises `TypeError`.
  From `tmhp.compressor_envelope` went `remembering_smallest_duties()` and
  `remember_smallest_duty()`, which kept the smallest running duty of a
  condition across trial solves, and the `condition` argument of
  `raise_duty_within_envelope()`.
- The isentropic and electromechanical efficiencies of the compressor and
  their result keys `eta_cmp_isen [-]` and `eta_cmp [-]`
  ([#274](https://github.com/bet-lab/TMHP/issues/274), merged 2026-12-01). The
  compressor reports `eta_ov [-]`, `f_loss [-]` and `Q_cmp_loss [W]`, and
  `eta_cmp_vol [-]` is `eta_v [-]` again. The comparison compressor
  descriptions (an ideal compressor and two sets of earlier correlations) are
  removed with them, and so are the constructor arguments that set the
  efficiencies: `eta_cmp`, `eta_cmp_isen` and `eta_cmp_vol` of the five
  models, `eta_cmp_mech` of ASHP and GSHPB, `eta_cmp_electro_mech` of ASHPB,
  and `eta_em` and `eta_v` of GSHP. Passing one raises `TypeError`; the
  compressor is changed with `compressor_scale`, a
  `tmhp.compressor_efficiency.CompressorMapScale` that scales the maps. From
  `tmhp.compressor_efficiency` went `MapEfficiency`, `SuctionState`,
  `SuctionStateRequired`, `default_efficiencies()` and `needs_state()`; the
  maps are `map_eta_v()`, `map_eta_ov()` and `map_f_loss()`.
  `efficiency_extrapolated()` takes `scale` (a `CompressorMapScale` or `None`)
  instead of `model`, `tmhp.compressor_envelope.efficiency_extrapolated_at()`
  `scale` instead of `models`, and `tmhp.compressor_plots.efficiency_grid()`
  `source` instead of `efficiencies`.
  `tmhp.compressor_speed.refrigerant_aware_displacement()` takes `eta_v=None`
  and `compressor_scale=None` instead of `eta_vol=0.90` and `eta_isen=0.70`.
  `tmhp.reference_state.solve_reference_state()` takes `compressor_scale`
  instead of `eta_cmp_isen`, `eta_cmp_vol` and `eta_cmp`, and `ReferenceState`
  holds `eta_v`, `eta_ov` and `f_loss` instead of them.
  `tmhp.refrigerant.calc_ref_state()` takes the keyword-only `eta_ov` and
  `f_loss` instead of `eta_cmp_isen` and `rps`. A removed keyword raises
  `TypeError`.
- The BITZER compressor data, and the archives and pipeline of the models
  fitted with them: the semi-empirical models of 2026-11-15 and the quadratic
  map of 2026-10-06 ([#222](https://github.com/bet-lab/TMHP/issues/222),
  merged 2026-11-30). They remain in the repository history.
- The constants `MAP_N_REF_RPS` (70 rev/s) and `MAP_TE_SCALE_K` (10 K) of
  `tmhp.compressor_efficiency`, by which the default maps divided the speed
  and the evaporating temperature; the maps take `N` [rev/s] and `T_e` [°C] as
  they are ([#247](https://github.com/bet-lab/TMHP/issues/247), merged
  2026-11-23).
- The type-specific semi-empirical compressor models of 2026-11-15
  (`semi-empirical-2026-11-15`: a scroll and two rotary types chosen with
  `compressor_type`, two rotary speed shapes and a separate drive model)
  ([#217](https://github.com/bet-lab/TMHP/issues/217), merged 2026-11-21). The
  correlations of 2026-09-24 (`v2026-09-24`), the older sets (`v2026-09-15`,
  `v2026-09-15b`) and the maps `ossorio-r290-te-2026-11-21` are archives under
  `validation/coefficients/` and are not in the library. The `compressor_type`
  argument of the five models went with them; passing it raises `TypeError`.
  So did, from `tmhp.compressor_efficiency`, `CompressorSpec`,
  `resolve_compressor_type()`, `SemiEmpiricalCompressor`,
  `SemiEmpiricalEfficiency`, `drive_model_zero_speed()`,
  `effective_exponent()`, `suction_state()`, `SuctionState.mep()`,
  `COMPRESSOR_TYPES`, `SEMI_EMPIRICAL_TYPES`, `SEMI_EMPIRICAL_DRIVE`,
  `SEMI_EMPIRICAL_ROTARY_SPEED_VARIANTS` and `ROTARY_SPEED_VARIANTS`.
  `SuctionState` holds `T_evap_K` instead of `p_suc`, `rho_suc` and `dh_isen`;
  `default_efficiencies()` takes no arguments instead of `spec`, `ref` and
  `rps_rated` and returns the maps (`MapEfficiency`); `HullDomain.contains()`
  takes `x` and `y` instead of `pressure_ratio` and `rps`.
- The isentropic-efficiency floor of the compressor envelope
  ([#182](https://github.com/bet-lab/TMHP/issues/182), merged 2026-11-16):
  `ETA_ISEN_MIN` = 0.30, the failure reason `eta_isen_below_min` and the
  binding `capacity_binding == "compressor_efficiency"`, with their names in
  `tmhp.compressor_envelope`: `ETA_ISEN_MIN`, `ETA_ISEN_BELOW_MIN`,
  `BINDING_EFFICIENCY` and the function `efficiency_below_floor()`.
- The `sink_offset_K` field of a validation catalogue, default 0 K
  ([#182](https://github.com/bet-lab/TMHP/issues/182), merged 2026-11-16); a
  file that has the field does not load. The water a catalogue row is
  evaluated with is under *Changed*.
- The Samsung parameter set and `samsung_ehs_parity.py` (merged 2026-10-06).

### Fixed

- The air-source operating-point search no longer misses the least input at
  requests that the compressor meets at its lowest speed
  ([#373](https://github.com/bet-lab/TMHP/issues/373)). The approach
  temperatures that deliver such a request form a line, and the search now
  solves along it. In a sweep of 100 air-to-air units, 38 of 2900 such
  requests took 0.4 to 16 % more than the least input and 12 were reported
  as off. A 7 kW R410A unit asked for 1610 W at 34/27 °C took 590 W; it
  takes 510 W.
- Under pandas 3.1, `tmhp.weather.start_day_of_year`, which the solar
  subsystem calls at every step, and `tmhp.dhw.calc_cold_water_temp` no
  longer raise pandas' `Pandas4Warning` for `dayofyear`; they and
  `tmhp.weather.decompose_ghi_to_poa` read `day_of_year`, which pandas 2.2
  has too and which returns the same integers, so the change leaves their
  results unchanged
  ([#367](https://github.com/bet-lab/TMHP/issues/367), merged 2026-12-20). A
  run with warnings as errors stopped at its first step. pvlib before 0.16.2
  raised the same warning from inside `get_extra_radiation`, which
  `decompose_ghi_to_poa` calls; TMHP now requires 0.16.2 (under *Changed*).
- Run as an FMU, the adapters set `OPENBLAS_NUM_THREADS=1` before numpy
  loads unless the environment already sets it, and keep the error type of
  scipy's `_uarray` extension alive until the process ends
  ([#336](https://github.com/bet-lab/TMHP/issues/336), merged 2026-12-18).
  OMSimulator 2.1.3 could die at its exit, after every call had returned:
  with SIGSEGV when Python's teardown wrote into that freed type, and with
  SIGABRT, most often while numpy's OpenBLAS joined its worker threads. A
  SIGABRT at the exit can still occur, more rarely; what corrupts the heap is
  not known.
- Documentation: the part-load figure stopped at the nameplate and showed only
  the part of each curve at or below the 9 kW duty
  ([#238](https://github.com/bet-lab/TMHP/issues/238), merged 2026-11-30).
- A multi-node GSHPB tank condenses at a level read over the step's run, not
  at the level the step ends on
  ([#156](https://github.com/bet-lab/TMHP/issues/156), merged 2026-11-14). A
  step took the level it ended on whenever the tank warmed by more than the
  coil's approach in it. The constant of that end-of-step solve,
  `tmhp.ground_source_heat_pump_boiler.NODAL_END_CONDUCTANCE`, is removed.
- A multi-node GSHPB step whose coil water reaches the condensing limit stops
  there as a normal row (`hp_stop_reason == "condensing_limit"`;
  [#150](https://github.com/bet-lab/TMHP/issues/150), merged 2026-11-14).
  Each such step was an off row with `condensing_temp_above_max`.
- A boiler step without a draw reports 0 for the mixed-water flow, enthalpy
  flow and exergy flow and NaN for its temperature in all three boilers. ASHPB
  reported the flows of its water streams that do not run as NaN until
  [#147](https://github.com/bet-lab/TMHP/issues/147) (merged 2026-11-14), and
  that heat and exergy as NaN until
  [#155](https://github.com/bet-lab/TMHP/issues/155) (merged 2026-11-14),
  which also gave GSHPB and WSHPB NaN for the temperature instead of the
  valve's set point.
- `hp_on_schedule=[]` has no window, so the heat pump never runs
  ([#150](https://github.com/bet-lab/TMHP/issues/150), merged 2026-11-14).
  GSHPB and WSHPB read `[]` as always.
- ASHP does not return capacity-limited states that starve a coil of air to
  raise the duty ([#135](https://github.com/bet-lab/TMHP/issues/135), merged
  2026-11-14). It ranked capacity-limited candidates by delivered heat.
- GSHP, GSHPB and WSHPB solve the evaporator against the source fluid of the
  current step ([#125](https://github.com/bet-lab/TMHP/issues/125) for GSHPB
  and WSHPB, [#128](https://github.com/bet-lab/TMHP/issues/128) for GSHP,
  both merged 2026-11-13). They used the previous step's outlet, and GSHPB
  still does with an external ground coupler that has no
  `preview_wall_temperature_rise`.
- The ASHPB outdoor-approach band is read from the controlled cycle
  ([#121](https://github.com/bet-lab/TMHP/issues/121), merged 2026-11-13).
  Read from the uncontrolled cycle it left a window of running approaches that
  the scan could step over, and a request was reduced.
- The ASHPB outdoor-approach search solves the narrow band of approaches the
  fan can serve from the coil's capacity margins at the fan flow limits
  ([#109](https://github.com/bet-lab/TMHP/issues/109), merged 2026-11-13). Its
  bounded search over 1 to 20 K could miss that band, and such a request
  failed with `hx_not_converged`.
- Documentation: the validation page attributed the whole parity gap to
  hardware efficiency, one of three causes, and carried the median of the
  coil back-out across without its band (merged 2026-10-06).
- The operating-point search of ASHP and ASHPB ranks candidates by
  electrical input per unit of heat delivered and gives a penalty to those
  that fall more than 2 % short of the request; ASHP still scores a
  candidate already at its top compressor speed on its shortfall in watts
  ([#79](https://github.com/bet-lab/TMHP/issues/79), merged 2026-10-03). It
  minimised absolute electrical input, so it could match a request below the
  speed floor by starving the outdoor coil.
- At a compressor speed bound the ASHPB tank-side condenser is closed on the
  heat the compressor delivers at that speed, not on the request
  ([#79](https://github.com/bet-lab/TMHP/issues/79), merged 2026-10-03). Below
  the speed floor the reported COP rose as the request fell.
- The multi-borehole normalization divides the signed field-total extraction
  by the total active length, `N_1 * N_2 * H_b`, in GSHP and GSHPB
  ([#51](https://github.com/bet-lab/TMHP/issues/51), merged 2026-10-01). It
  divided by the length of one borehole. This changes the temperatures of
  multi-borehole fields.
