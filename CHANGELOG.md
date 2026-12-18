# Changelog

Notable changes to TMHP are recorded in this file. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). The package has not
been tagged yet, so every change is listed under *Unreleased*. Figures quoted
in an entry were measured with the defaults of their time unless the entry
says otherwise. Each entry gives
the date its change was merged into the main branch, and within each section
entries are listed newest first by that date.

## Unreleased

### Added

- Charging past the cut-out at reduced duty,
  `condensing_limit_control="reduce_duty"` on ASHPB, GSHPB and WSHPB: a
  dynamic run follows an inverter unit along the condensing limit instead of
  ending the charge at the nameplate cut-out
  ([#204](https://github.com/bet-lab/TMHP/issues/204), merged 2026-11-22).
  - A stretch whose compressor falls short of the nameplate duty at its speed
    ceiling at the knee by more than 0.1 % is withheld (`"compressor"`).
    Measured with the compressor maps of 2026-11-21 (all three cubic in
    `ln PR`) and the dry outdoor coil, the defaults then: accepting such a
    knee, the 15 kW R290 ASHPB with a ceiling of 90 rev/s at −12 and −10 °C
    outdoor, charging for one hour from a 50 °C tank with set points above
    the cut-out, spent 17 and 18 % less time on the condensing limit at
    600 s steps than at 60 s steps, and used 1.1 and 1.0 % less electricity
    at 3600 s steps (heat within 0.05 %). Below the tank temperature at which
    the ceiling's duty meets the condensing limit, a step has one duty for
    its whole full-duty stretch while the ceiling's duty falls as the tank
    warms.

### Changed

- A request below the least duty the speed floor delivers is off; there is no
  on/off cycling mean at the speed floor
  ([#278](https://github.com/bet-lab/TMHP/issues/278), merged 2026-12-16).
  The removed result keys are listed under *Removed*.
  - The least duty at the speed floor is the least the search finds the floor
    to deliver. Before, it was the duty of the most efficient floor machine.
    The tank control of the boilers reads this floor, which moved the
    charging limit of the R32 15 kW ASHPB at 35 °C outdoor from 61.30 to
    62.28 °C. Before, ASHPB's `analyze_steady` ran 0.1 to 1.0 K above that
    charging limit by widening the outdoor coil's approach; for GSHPB and
    WSHPB the two always coincided.
  - Of the boiler sweep of 2026-11-15 (5,796 points, with the efficiency map
    of then), 73 requests refused for the discharge temperature while a
    larger one ran were met by on/off cycling; the unit is off for them now.
  - Part-load study (`validation/fixed_boundary_plr/decompose`, system COP
    `cop_sys`, every model built with `Cd_cycling=None` and `defrost=False`:
    the running cycle, without on/off averaging or frost): with the floor at
    the most efficient floor machine, the COP rose by 7.4 % from full load to
    the last point of the sweep that ran unclamped above the speed floor
    (15.90 rev/s) for the 9 kW R32 air-to-water model at 7 °C air and water
    entering at 42.5 °C, and by +22 to +35 % to that point for the 3.5 kW R32
    air-to-air model, heating at 7 °C outdoor and a 20 °C room and cooling at
    35 °C outdoor and a 27 °C room, at pressure ratios of 2.4 to 2.6 at full
    load (15.30 and 16.74 rev/s). To the 15 rev/s floor itself the rises
    were 7.6 % and +23 to +36 %. In the 9 kW R32 air-to-water sweep under the
    same conditions the outdoor fan stayed above 50 % of rated flow and the
    air-side temperature drop within 3.92 K, and in the air-to-air sweep
    above 41 % and within 6.6 K, when the turned-down points were not run.
- The frost correction of the outdoor coil is evaluated at the evaporating
  temperature of each candidate operating point, not at the coil temperature
  of EnergyPlus' correlation; nothing else is added for the load
  ([#280](https://github.com/bet-lab/TMHP/issues/280), merged 2026-12-15).
  - The load weighting is removed.
  - Defaults before this change: `DefrostModel(transition_K=3)` (the switch
    spread over 3 K below the 5 °C onset) and
    `DefrostModel(frost_point_band_K=3.0)`. The default now has no
    frost-point band.
  - Effects measured with the wet outdoor coil and the correction at the coil
    temperature of the correlation, before this change: air-to-water parity
    bias +0.0 % and Daikin heating bias −7.6 %; high-lift gate unit
    WH-UQ09HE8 at A−7/W55 −8.0 %; four calibrated units adopted `k_ov` and
    WH-MXC16J9E8 a shift of the peak speed as well; on the part-load figure
    point B sat between the 25th percentile and the median of the certified
    population.
  - The number of the 30 EN 14825 runs that meet the level criterion was 25 in
    the results of 14 November 2026, 14 once the default displacement and
    airflow came from catalogues (results of 15 November 2026), 9 with the
    semi-empirical models, the approach-temperature conductances and the
    plate-condenser sink, and 30 with the maps of one R290 scroll (only the
    compressor model changed in that step). With this change it is 19; only
    the frost model changed, and every run it took out of the band is out at
    point B. Which input moved which point in the earlier steps was not
    separated.
- The outdoor coil of ASHP and ASHPB in heating is wet by default
  ([#279](https://github.com/bet-lab/TMHP/issues/279), merged 2026-12-15).
  `outdoor_wet_coil=False` gives the earlier dry coil, result for result; the
  humidity keys then report the humidity with no water taken out.
  - With the dry coil, the air-to-water parity bias was −5.8 % and the Daikin
    heating bias −11.4 %; high-lift gate unit WH-UQ09HE8 was −10.0 %, just
    outside the gate; eight calibrated units adopted `k_ov` and two kept the
    default maps.
- The compressor is described by three maps, the volumetric efficiency
  `eta_v`, the overall efficiency `eta_ov` and the heat-loss share `f_loss`
  ([#274](https://github.com/bet-lab/TMHP/issues/274), merged 2026-12-01). A
  model takes no efficiencies of its own, only scale factors on the default
  maps. The result keys this changed are listed under *Removed*.
  - `eta_v` may exceed one; it was capped at one.
  - The part-load study froze the three efficiencies at their full-load
    values; it no longer does. Frozen, the system COP `cop_sys` of the 9 kW
    R32 air-to-water model at 7 °C air and water entering at 42.5 °C, built
    with `Cd_cycling=None` and `defrost=False` (the running cycle, without
    on/off averaging or frost), rose by
    19.8 % from full load to the last point of the sweep that ran unclamped
    above the speed floor (15.75 rev/s), and by 20.4 % to the 15 rev/s floor:
    the gain of the heat exchangers alone.
  - The constructed dip-compressor case of the reduced-duty charge was an
    isentropic efficiency `0.8 - 0.4 exp(-((rps - 35) / 3) ** 2)` beside the
    maps; it is written on `eta_ov` with the map's `f_loss`.
- `eta_v` and `f_loss` are quadratic in the pressure ratio instead of cubic in
  `ln PR` ([#247](https://github.com/bet-lab/TMHP/issues/247), merged
  2026-12-01): cross-validated RMSE 0.0080 against 0.0081 and 0.0129 against
  0.0149. `eta_ov` stays cubic in `ln PR`.
- The axes of the compressor maps (pressure ratio, speed and evaporating
  temperature) were chosen by comparing four candidate forms against the
  measured compressor and a catalogue
  ([#218](https://github.com/bet-lab/TMHP/issues/218), merged 2026-11-21).
  The candidates were the PR–N quadratic of 2026-11-01
  ([#90](https://github.com/bet-lab/TMHP/issues/90)), fitted to the 2024
  correlations and not to the measured points, and three others; the
  calibration of that comparison (no calibration, then the level, then the
  level and a shift of the peak) is not in the library, and its scripts are in
  [#218](https://github.com/bet-lab/TMHP/issues/218).
- The default compressor is one set of maps for every compressor, fitted to
  134 measured points of one R290 scroll, instead of the type-specific
  semi-empirical models of 2026-11-15
  ([#217](https://github.com/bet-lab/TMHP/issues/217), merged 2026-11-21).
  The removed models are listed under *Removed*. Figures measured with the
  semi-empirical models and not repeated with the maps:
  - Parity: air-to-air 8.5 % MAPE and −5.1 % bias, air-to-water 8.3 % and
    −5.0 % (136 of 153 points evaluated); the Fujitsu units +33.6 % bias.
  - High-lift gate: two of the three points within it (−2.9 and +1.6 %);
    WH-UQ12HE8 fell short of the duty at the speed ceiling.
  - Coil back-out: all five Daikin units lay inside the band of the
    component-coil population (at Q/3.6 to Q/5.3) and both Fujitsu units
    beyond its low end (Q/7.6 and Q/8.4).
  - Part load: the semi-empirical model lost more at low speed, and the
    part-load curves turned over well above the speed floor.
  - Wet suction: for the default R32 15 kW ASHPB, if the efficiency fell
    with the liquid fraction as `eta (1 - k (1 - x))` (`eta` then the
    isentropic efficiency), the model (`k = 0`) overstated the COP of a point
    the discharge control held by a few percent at most: 3.5 % at A−20
    against a 60 °C tank for a 10 % efficiency loss at `x = 0.9`, and 0.8 to
    1.4 % where the suction stayed at 0.98 to 0.99. The points are those
    where the control went to wet suction with those defaults. The tank
    temperature is the water entering the condenser, and every point ran at
    a reduced duty, held by the limit named with the point
    (`capacity_binding`). `cop_ref` (suction quality) and duty delivered of
    15 kW:

    | Point | `k = 0` | `k = 0.5` | `k = 1` | `k = 2` |
    |---|---|---|---|---|
    | A−20, tank 60 °C (pressure ratio) | 1.469 (0.954), 4.3 kW | 1.447 (0.947), 4.3 kW | 1.418 (0.938), 4.3 kW | 1.310 (0.901), 4.4 kW |
    | A−20, tank 55 °C (pressure ratio) | 1.712 (0.981), 7.6 kW | 1.705 (0.979), 7.7 kW | 1.691 (0.976), 7.7 kW | 1.648 (0.964), 7.8 kW |
    | A−15, tank 58 °C (speed ceiling) | 1.728 (0.980), 11.2 kW | 1.717 (0.977), 11.2 kW | 1.703 (0.974), 11.3 kW | 1.654 (0.962), 11.3 kW |
    | A−3, tank 58 °C (speed ceiling) | 1.700 (0.990), 12.2 kW | 1.694 (0.988), 12.2 kW | 1.687 (0.987), 12.2 kW | 1.661 (0.981), 12.2 kW |

    The same points without a discharge limit ran at `cop_ref` 1.430, 1.703,
    1.717 and 1.686: the model credited wet suction with up to 2.7 % where a
    real compressor loses. The control acted only at large lifts, where the
    pressure-ratio ceiling or the speed ceiling already set the duty, so the
    penalty did not reduce what ran at these points. With the quadratic map of
    2026-10-06 and the conductances and tank convention of then, the control
    acted already at A7/W65 and A2/W60, and the penalty took duty away:
    A−3/W58 delivered 12.6 kW with `k = 0` and 8.3 kW with `k = 0.5`.
- The default refrigerant of ASHPB is R290 instead of R134a (merged
  2026-11-16). R134a is being phased out, and its default machine was rated
  above the fitted speed range.
- Default heat-exchanger conductances are set by leaving-end approach
  temperatures from machine data instead of fixed shares of `hp_capacity`
  (merged 2026-11-16).
  - Before: ASHP `UA_ou = hp_capacity / 5` in both roles and indoor
    `0.8 × UA_ou`; the boilers `UA_tank_hx = hp_capacity / 5` without
    circulating water; the ASHPB outdoor coil `0.7 × UA_tank_hx`; the
    ground-source models `0.18 × hp_capacity` on the source side and
    `0.08 × hp_capacity` for the indoor coil.
  - `hp_capacity / 5` came from 1,414 component coils in catalogues rated
    under EN 328 (352 evaporators, median `UA/Q` 0.190) and ENV 327 (1,062
    condensers, 0.146), converted to the nameplate basis with `1 + 1/EER` and
    corroborated by twelve Trane packaged units' coil geometry through the
    Wang, Chi & Chang (2000) air-side correlation. The scripts under
    `validation/extraction/` (`ua_transfer_law`, `en328_inversion`,
    `trane_geometry`, `dt_convention`) reproduce it. It was replaced because
    the rating standards fix the temperature difference at which a component
    coil is rated, and residential mini-splits were outside that evidence. A
    pooled regression of `UA/Q` against air flow (slope −0.020, R² 0.001),
    reported as evidence that the two are unrelated, was withdrawn: inside one
    rating standard they are linked by an identity.
  - Default conductance [W/K] at 3.5 / 8 / 15 kW, before and after:

    | Conductance | Before | After |
    |---|---|---|
    | ASHP `UA_ou_rated` (condensing) | 700 / 1600 / 3000 | 801 / 1677 / 3025 |
    | ASHP `UA_ou_evap_rated` (evaporating) | 700 / 1600 / 3000 | 639 / 1360 / 2470 |
    | ASHP `UA_iu_rated` | 560 / 1280 / 2400 | 560 / 1280 / 2400 |
    | ASHPB `UA_ou_rated` | 490 / 1120 / 2100 | 586 / 1214 / 2173 |
    | `UA_tank_hx` of the three boilers | 700 / 1600 / 3000 | 875 / 1999 / 3749 |
    | GSHP `UA_ground_rated` (condensing) | 630 / 1440 / 2700 | 682 / 1559 / 2923 |
    | GSHP `UA_ground_evap_rated` (evaporating) | 630 / 1440 / 2700 | 575 / 1314 / 2464 |
    | GSHP `UA_iu_rated` | 280 / 640 / 1200 | 544 / 1082 / 1900 |
    | `UA_ground` / `UA_water` of GSHPB and WSHPB | 630 / 1440 / 2700 | 549 / 1255 / 2354 |

  - The ASHP indoor coil keeps `0.16 × hp_capacity`, no longer tied to the
    outdoor coil. The GSHP indoor coil has 1.6 to 1.9 times its earlier
    conductance. Computed with the present library and
    `UA_iu_rated = 0.08 × hp_capacity` passed, that conductance needs an
    indoor approach of 18 K for the default 4 kW unit (supply air at 30 °C
    and condensing at 38 °C in heating from a 20 °C room, supply air at
    17 °C and evaporating at 8.6 °C in cooling from 27 °C) and 20 K at 8 kW
    (supply air at 33 °C in heating and 14 °C in cooling); a larger unit
    moves less air per kW.
  - The boilers' sink is a plate condenser with circulating water.
    `m_dot_w_rated=0` selects the earlier form without circulating water, and
    with `UA_tank_hx = hp_capacity / 5` it is the earlier machine. Catalogue
    comparisons and `operating_range()` hand the model the EN 14511 entering
    and leaving water instead of a tank 2.5 K below the leaving water with no
    flow.
- Default displacement and airflow come from catalogue data instead of
  constants (merged 2026-11-16), and the GSHP loop inputs scale with capacity
  (merged 2026-11-13).
  - Displacement: a catalogue regression per refrigerant instead of
    42 cm³/rev per 9 kW for every refrigerant (16.33, 37.33 and 70.00 cm³/rev
    at 3.5, 8 and 15 kW). The constant was 55 % above the catalogue value for
    R32 and 17 % and 36 % below it for R290 and R134a. On it R600a could not
    reach the rated capacity of a 15 kW ASHPB and was refused at
    construction, and R134a, R1234yf and R1234ze(E) were rated at about 90,
    100 and 121 rev/s. GSHPB and WSHPB were the last models on the constant
    (37 cm³/rev at 8 kW) and moved to the catalogue displacement in the same
    merge.
  - Rated speed of a default machine [rev/s], computed with the library of
    2026-12-01 (after [#247](https://github.com/bet-lab/TMHP/issues/247)) and
    the present one, which agree, with the constant passed as `V_cmp_ref`
    and with the catalogue displacement; only the displacement differs
    between the two figures: ASHP 4 kW R32 30.6 and 46.5; ASHPB 15 kW R290
    69.0 and 57.7; GSHP 4 kW R32 25.0 and 38.1; GSHPB 8 kW R290 79.7 and
    66.7; GSHPB 8 kW R134a 109.7 and 71.8; WSHPB 8 kW R290 60.6 and 50.6.
    With the constant one machine was rated below the 30 rev/s of the
    efficiency data. They are not the speeds at the merge: with the library
    of 2026-11-16 the 8 kW R290 GSHPB was rated at 100.9 rev/s on the
    constant and 83.8 on the catalogue displacement, and an 8 kW R134a GSHPB
    on the constant could not be constructed.
  - Rated airflow: catalogue laws instead of `0.0002 m³/s` per watt
    (720 m³/h per kW) outdoors for air-to-air, `0.00015 m³/s` per watt
    (540 m³/h per kW) outdoors for air-to-water, and `5.37e-5 m³/s` per watt
    (400 cfm per ton, the airflow unitary equipment is rated at) indoors.
    Against the catalogue maxima the air-to-air outdoor figure was 1.26 to
    1.66 times too large, the air-to-water one 1.00 to 1.48 times, and the
    water-to-air indoor figure 0.62 to 0.93 of it. Before 400 cfm per ton the
    ASHP indoor default was 720 m³/h per kW: supply air 5 K from the room, a
    condensing temperature near 30 °C and a rated COP above what such
    equipment declares. On the nine Panasonic units of the validation set the
    air-to-water law misses the published airflow by 14.1 % (8.0 % low on
    average) where the constant missed it by 32.5 %.
  - Rated airflow [m³/s] at 3.5 / 8 / 15 kW, before and after: ASHP outdoor
    0.700 / 1.600 / 3.000 and 0.557 / 1.045 / 1.804; ASHP indoor
    0.188 / 0.430 / 0.805 and 0.216 / 0.360 / 0.584; GSHP indoor
    0.188 / 0.430 / 0.805 and 0.302 / 0.523 / 0.867; ASHPB
    0.525 / 1.200 / 2.250 and 0.523 / 0.912 / 1.517.
  - Before this change no conductance in Q/2 to Q/16 closed the cooling gap
    of the three smallest Daikin units; with the constants (a larger
    displacement, run below the speed range of the efficiency fits of then,
    and a larger outdoor airflow) the gap was 5 to 6 points wider than after.
  - GSHP: the ground loop, pump and borehole field were fixed at the values of
    the 4 kW machine (20.04 L/min, 100 W, one borehole), and the indoor
    airflow was `0.0002 m³/s` per watt (2,880 m³/h for 4 kW), then
    `5.37e-5 m³/s` per watt (773 m³/h for 4 kW). A larger machine ran on the
    small loop: at 30 kW the system COP of rated heating against a 0 °C
    borehole wall fell from 3.8 to 2.1, some rating points had no solution,
    and 100 kW could not be constructed. To reproduce results of the fixed
    defaults, pass `ground_flow_ref_lpm=20.04, E_pmp=100, N_1=1, N_2=1,
    dV_iu_fan_a_rated=0.0002 * hp_capacity, indoor_approach_max_K=20`.
  - With the constants, the 4 kW R32 ASHP (18.7 cm³/rev, 0.8 m³/s outdoors,
    the efficiency map of then) at −25 °C outdoor and 24 °C room had no
    operating point at 2.3 kW and had one at 3.6 kW.
  - With the constants, on the part-load figure of the 9 kW R32 air-to-water
    model (built with `Cd_cycling=None`, the running machine without on/off
    averaging, and with frost and defrost on), point B of the EN 14825
    trajectory (2 °C outdoor air, 30 °C leaving water, the tank at the leaving
    water less 2.5 K, 27.5 °C, 3.24 kW requested) ran on the speed floor and
    delivered 3.45 kW, the mean over frosting and defrost.
- ASHP `dT_approach_bounds` is 1 to 30 K instead of 1 to 20 K (merged
  2026-11-16). At 20 K a default unit reached its nameplate at 35/27 °C only
  up to 8 kW (98 % at 9 kW, 89 % at 15 kW; a floor-standing unit 96 % at any
  capacity), fell short in heating at −7 °C from 6 kW (86 % at 8 kW), and the
  mild-weather ceiling of the 4 kW unit was 126 % at 7/20 °C and 124 % at
  35/27 °C.
- The default speed ceiling `rps_max` is `max(120, 1.5 × rps_rated)` instead
  of `max(min(2 × rps_rated, 120), 1.5 × rps_rated)` (merged 2026-11-16).
- Result keys that differed between the families for the same quantity have
  one name each ([#96](https://github.com/bet-lab/TMHP/issues/96), merged
  2026-11-14). There is no alias; the values are unchanged. Old and new keys:
  `pressure_ratio` (GSHP) to `pr_cmp [-]`; `pr_clamped` (ASHPB) to
  `pr_floor_active`; `Q_ref_tank_request [W]` (ASHPB) and
  `Q_tank_load [W]` (GSHPB, WSHPB) to `Q_request [W]`;
  `ground_flow_ref_ratio` (GSHP, GSHPB) to `ground_flow_ratio`;
  `fan_flow_min_limit` and `fan_flow_max_limit` (ASHPB) to
  `ou_fan_flow_min_limit` and `ou_fan_flow_max_limit`; `cmp_rps [rev/s]`
  (GSHP, GSHPB) removed; `T_cond [°C]` (GSHPB, WSHPB) to
  `T_ref_cond_sat_l [°C]`; `err_Q_evap [W]` (GSHP), `err_Q_ground [W]`
  (GSHPB) and `err_Q_water [W]` (WSHPB) to `source_hx_residual [W]`;
  `X_bhe_in [W]` and `X_bhe_out [W]` (GSHPB, WSHPB) to `X_bhe_f_in [W]` and
  `X_bhe_f_out [W]`; `Xc_ref_ou [W]` and `X_eff_ref_ou [-]` (ASHPB) to
  `Xc_ou_hx [W]` and `X_eff_ou_hx [-]`; `eta_is [-]` and `eta_em [-]` (GSHP,
  GSHPB) to `eta_cmp_isen [-]` and `eta_cmp [-]`; `eta_v [-]` (GSHP) to
  `eta_cmp_vol [-]`. The compressor keys changed again with
  [#274](https://github.com/bet-lab/TMHP/issues/274).
- The air-side heat capacity of ASHP and ASHPB uses the density of the actual
  air instead of 15 °C standard air (1.225 kg/m³) at every temperature
  (merged 2026-11-14). Cold outdoor air carries 16 % more at −25 °C and 6.5 %
  less at 35 °C; ASHPB's COP at nameplate capacity is 0.2 % higher at
  A7/W35, 0.2 to 0.7 % higher at −7 °C, and typically 0.2 to 0.5 % lower from
  25 to 45 °C outdoors.
- The five families share one compressor operating envelope: a
  discharge-temperature limit with discharge-temperature control, a
  condensing limit `T_cond_max`, and `PR_cycle_max` = 11 for every family
  instead of 20 for the boilers and 5 for GSHP (the discharge limit and the
  pressure ratio merged 2026-11-13, the condensing limit 2026-11-14).
  - Before the condensing limit the boilers returned normal operation at
    pressures no compressor is built for: R410A charging a tank to 65 °C at
    70 °C condensing (4.76 MPa, 97 % of the critical pressure), R32 at
    77.9 °C, and a top-coil stratified tank with R134a at 96 °C.
  - Effect on the catalogue parity when introduced (with the efficiency map,
    the conductances and the tank convention of then, and the ASHPB
    outdoor-approach band search of
    [#109](https://github.com/bet-lab/TMHP/issues/109); point-weighted COP
    MAPE; a point that delivers more than 1 % less than the published duty is
    not scored), before / limit without control / limit with control: all 15
    units 513/513, 11.6 % / 473/513, 11.9 % / 496/513, 11.7 %; air-to-air (5)
    360/360, 12.1 % in all three; air-to-water (10) 153/153, 10.3 %, bias
    +5.6 % / 113/153, 11.4 %, bias +7.0 % / 136/153, 10.5 %, bias +5.9 %;
    air-to-water at or below −10 °C outdoor 30/30, 6.4 % / 6/30, 7.3 % /
    19/30, 4.7 %. The control held 30 air-to-water points (2 by superheat
    alone, 28 with wet suction at x 0.90–0.99), of which 23 were scored. Of
    the 17 not scored, 10 were R32 points whose unbounded discharge was
    243–293 °C and would have needed suction quality 0.79–0.86, because the
    map of then gave an isentropic efficiency of 0.37–0.42 at PR 8.2–12.1;
    the other 7, all R32, ran at a reduced duty (42–98 % of the published
    duty) at x 0.90–0.93.
  - With the efficiency map of before November 2026, 24 h of the default R32
    boiler on a cold day (outdoor −8 to 0 °C, 600 s steps; 10 of 22 running
    steps at a reduced duty, 70 called steps with no duty that runs) took
    about half a minute, against one to two seconds on a mild day.
- A boiler request whose condensing temperature would be above the critical
  point reports `condensing_temp_above_max` when a tenth of it is still above
  the limit; it reported `cycle_invalid` (merged 2026-11-14).
- GSHP `indoor_approach_min_K` / `indoor_approach_max_K` default to 1 to 25 K
  instead of 1 to 20 K (merged 2026-11-13): with the indoor airflow of
  400 cfm per ton and the indoor conductance of `0.08 × hp_capacity` that
  were then the defaults, the rated duty of the indoor coil needed 21.6 K.
- The COP of the physics-based ASHP and GSHP space-conditioning models is the
  heat delivered to the indoor air, with fan heat counted once, over the
  system electricity (merged 2026-10-11). Outputs through commit `c5d673e`
  used the coil-duty COP `Q_ref_iu / E_tot`; regenerate them before comparing
  them with the delivered-air COP.
- An omitted GSHP displacement takes the same capacity-based default as the
  other models instead of a fixed 100 cm³/rev, which over-sized the 4 kW
  default once speed bounds were enforced (merged 2026-10-02).

### Removed

- The result keys `capacity_ratio [-]`, `part_load_factor [-]`,
  `E_cycling_loss [W]` (ASHP, GSHP and the steady rows of the boilers),
  `X_cycling_loss [W]` (ASHP, GSHP dynamic) and `runtime_fraction [-]` (ASHP,
  GSHP and the steady rows of the boilers)
  ([#278](https://github.com/bet-lab/TMHP/issues/278), merged 2026-12-16).
  `runtime_fraction` was 1 on every continuous row and below 1 only on the
  cycling mean; a boiler's dynamic step keeps it.
- The isentropic and electromechanical efficiencies of the compressor and
  their result keys `eta_cmp_isen [-]` and `eta_cmp [-]`
  ([#274](https://github.com/bet-lab/TMHP/issues/274), merged 2026-12-01).
  The compressor reports `eta_ov [-]`, `f_loss [-]` and `Q_cmp_loss [W]`, and
  `eta_cmp_vol [-]` is `eta_v [-]` again, GSHP's name before
  [#96](https://github.com/bet-lab/TMHP/issues/96).
  - The comparison descriptions run beside the default compressor were
    dropped: an ideal compressor, the 2026-09-24 correlations frozen at their
    rated point, and the correlations before the standalone-compressor refit.
    Their last parity COP MAPE over the ten adopted air-to-water units was
    35.7, 7.7 and 11.3 %, against 7.9 % for the defaults then (138, 145 and
    140 of the 153 points evaluated, 145 with the defaults; frost and defrost
    adjustment applied); over all catalogues it was 50.2, 16.6 and 17.8 %,
    against 14.4 %. The frozen correlations, which have no speed dependence,
    passed the EN 14825 gradient criterion in all thirty runs.
    `coefficient_ablation_parity.csv` has one row.
- The BITZER compressor data, and the archives and pipeline of the models
  fitted with them: the semi-empirical models of 2026-11-15 and the quadratic
  map of 2026-10-06 ([#222](https://github.com/bet-lab/TMHP/issues/222),
  merged 2026-11-30). They remain in the repository history at commit
  `7a3a9436`.
- The type-specific semi-empirical compressor models of 2026-11-15
  (`semi-empirical-2026-11-15`: a scroll and two rotary types chosen with
  `compressor_type`, two rotary speed shapes and a separate drive model)
  ([#217](https://github.com/bet-lab/TMHP/issues/217), merged 2026-11-21).
  The correlations of 2026-09-24 (`v2026-09-24`), the older sets
  (`v2026-09-15`, `v2026-09-15b`) and the maps `ossorio-r290-te-2026-11-21`
  are archives under `validation/coefficients/` and are not in the library.
- The isentropic-efficiency floor of the compressor envelope (merged
  2026-11-16): `ETA_ISEN_MIN` = 0.30, the failure reason
  `eta_isen_below_min` and the binding
  `capacity_binding == "compressor_efficiency"`. The quadratic map of
  2026-10-06, read outside its data towards low speed, fell to 0.14, and
  points at which it was extrapolated and below 0.30 were refused.
- The `sink_offset_K` field of a validation catalogue (merged 2026-11-16). The
  harness held the tank water that far below the leaving water (2.5 K by
  default); a file that has the field does not load.
- The Samsung parameter set and `samsung_ehs_parity.py` (merged 2026-10-06).
  A parameter set written for that machine (its own displacement,
  conductances and efficiency coefficients) gave MAE 0.35 and MAPE 10.1 %
  over 15 points (leaving water 40, 50 and 65 °C; outdoor −10 to 30 °C), with
  the tank 2.5 K below the leaving water up to 60 °C and 5 K below it above
  60 °C. It is not comparable with the parity of the defaults; the per-point
  table is in the history of `docs/source/validation/index.rst`.

### Fixed

- Documentation: the part-load figure stopped at the nameplate and showed
  only the part of each curve at or below the 9 kW duty (merged 2026-11-30).
- The heat of a hold after cooling is the one the step's closing balance
  needs, so a tank that cools to its stop ends the step at the stop (merged
  2026-11-22). With the heat of the events' hold, the 15 kW R32 ASHPB at
  35 °C outdoor, cooling from 61.8 °C to its stop of 61.3034 °C in a 600 s
  step, ended the step 1.3e-4 K above the stop, and the next step counted a
  stop and a second start. With the fix, at the merge, the hour of that case
  delivered 3624.30, 3624.29, 3624.22 and 3624.22 kJ with 10, 60, 600 and
  3600 s steps (79 J or 0.002 % apart; 458.12 to 458.11 s of run time) and
  ended at the stop with one start in all four. The heat depends on the
  step length as the closing balance does.
- A multi-node GSHPB tank condenses at a level read over the step's run, not
  at the level the step ends on (merged 2026-11-14). A step took the level it
  ended on whenever the tank warmed by more than the coil's approach in it: a
  coil over the whole tank, 55 to 65 °C without a draw, took 0.348 kWh at
  60 s steps against 0.364 kWh at 600 s (+4.7 %).
- A multi-node GSHPB step whose heat would need a condensing temperature
  above the limit is held at the limit as a normal row
  (`hp_stop_reason == "condensing_limit"`; merged 2026-11-14). Each such step
  was an off row with `condensing_temp_above_max` and two or three cycle
  solves, and the results depended on the step (a top coil, R290, 6 h: 353 of
  360 steps at 60 s, 30 of 36 at 600 s); the electricity was 0.0924 and
  0.0953 kWh.
- A boiler step without a draw reports 0 for the mixed-water flow, enthalpy
  flow and exergy flow and NaN for its temperature in all three boilers
  (merged 2026-11-14). ASHPB reported that heat and exergy as NaN, and GSHPB
  and WSHPB the valve's set point as the temperature.
- `hp_on_schedule=[]` has no window, so the heat pump never runs (merged
  2026-11-14). GSHPB and WSHPB read `[]` as always.
- ASHP does not return capacity-limited states that starve a coil of air to
  raise the duty (merged 2026-11-14). It ranked capacity-limited candidates
  by delivered heat and returned such states: the default R290 unit at
  −15 °C / 18 °C with the outdoor fan at 18 % of its airflow and a COP of 1.9
  against 2.8.
- GSHP, GSHPB and WSHPB solve the evaporator against the source fluid of the
  current step (merged 2026-11-13). They used the previous step's outlet,
  which could put the evaporating temperature above the row's own fluid;
  after an off period the first GSHP step ran on undisturbed ground, and the
  first WSHPB step on the constructor's `Ts`.
- The ASHPB outdoor-approach band is read from the controlled cycle (merged
  2026-11-13). Read from the uncontrolled cycle it left a window of running
  approaches that the scan could step over: a request of 15 kW at A−6/W50 was
  reduced to 14.7 kW, and to 8.4 kW one step earlier.
- The ASHPB outdoor-approach search solves the narrow band of approaches the
  fan can serve from the coil's capacity margins at the fan flow limits
  (merged 2026-11-13). It probed only the ends of its range and missed that
  band, and the requests at the bottom of the range failed with
  `hx_not_converged`.
- Documentation: the validation page attributed the whole parity gap to
  hardware efficiency, one of three causes, and carried the median of the
  coil back-out across without its band (merged 2026-10-06).
- The operating-point search of ASHP and ASHPB ranks candidates by
  electrical input per unit of heat delivered and gives a penalty to those
  that fall more than 2 % short of the request (merged 2026-10-03). It
  minimised absolute electrical input, so among candidates at the speed
  floor the one that delivered less heat won: it matched a request below the
  floor by starving the outdoor coil, with the outdoor fan at its 5 % bound
  and an air-side temperature drop of 17 K against a catalogue maximum near
  8 K. Point C of the medium-temperature EN 14825 trajectory was such a
  point.
- At a compressor speed bound the ASHPB tank-side condenser is closed on the
  heat the compressor delivers at that speed, not on the request (merged
  2026-10-03). The condenser's approach came from the requested duty, so
  below the speed floor the condensing temperature followed a request the
  machine could not meet and the reported COP rose as the request fell.
- The multi-borehole normalization divides the signed field-total extraction
  by the total active length, `N_1 * N_2 * H_b`, in all ground-flow modes
  (merged 2026-10-01). This changes the temperatures of multi-borehole
  fields.
