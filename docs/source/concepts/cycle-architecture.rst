================================
Thermodynamic cycle architecture
================================

.. |epsilon-ntu| raw:: html

   <span class="glossary" data-term="epsilon-ntu">ε-NTU</span>

.. |cop| raw:: html

   <span class="glossary" data-term="cop">COP</span>

Air-, ground- and water-source heat pumps share a refrigerant loop.
The source supplies heat to the evaporator. The condenser delivers
heat to the sink. The two boundary models determine which temperatures
and flows the refrigerant sees.

The shared core
===============

Select a component to see its equations, source code and API. The state
numbers follow the refrigerant in heating mode and match those of
:ref:`cycle-explorer`. The examples use ASHPB
(air-to-water). Refrigerant heat rates and power refer to the
running cycle before averaging over frost and defrost.

.. raw:: html

   <div id="cy-arch" class="cw-root" role="region" aria-label="Heating cycle architecture">

.. raw:: html
   :file: ../_static/html/cycle_architecture.html

.. raw:: html

     <div id="cy-arch-info" aria-live="polite" aria-atomic="true">
       <div data-panel="compressor">
         <strong>Compressor · 1 → 2</strong>
         <div>In <code>_calc_state</code>, shell losses reduce the refrigerant’s enthalpy gain.</div>
         <div class="cy-equations">
           <code>m_dot_ref [kg/s] = V_cmp_ref × ρ₁ × η_v × rps</code>
           <code>E_cmp [W] = m_dot_ref × (h₂ₛ − h₁) / η_ov</code>
           <code>Q_cmp_loss [W] = f_loss × E_cmp</code>
         </div>
         <div class="cy-links">
           <a class="cy-source" href="../_modules/tmhp/compressor_efficiency.html#compressor_power">Source · compressor_power</a>
           <a class="cy-api" href="../api/support/refrigerant-thermo.html#tmhp.compressor_efficiency.compressor_power">API · Compressor power</a>
           <a href="../api/support/refrigerant-thermo.html#compressor-maps-and-scale-factors">Efficiency maps</a>
         </div>
       </div>
       <div data-panel="condenser" hidden>
         <strong>Condenser · 2 → 3</strong>
         <div>Condensing vapour heats the tank. <code>_calc_state</code> uses ε-NTU with
           circulating water and the conductance itself without flow, both with
           <code>UA_tank_hx = hp_capacity / LMTD_tank_hx_rated</code>.</div>
         <div class="cy-equations">
           <code>Q_ref_tank [W] = m_dot_ref × (h₂ − h₃)</code>
           <code>dT_ref_tank [K] = Q_ref_tank / K_tank_hx</code>
         </div>
         <div class="cy-links">
           <a class="cy-source" href="../_modules/tmhp/air_source_heat_pump_boiler.html#AirSourceHeatPumpBoiler">Source · AirSourceHeatPumpBoiler</a>
           <a class="cy-api" href="../models/ashpb.html#tmhp.air_source_heat_pump_boiler.AirSourceHeatPumpBoiler.K_tank_hx">API · Tank conductance</a>
         </div>
       </div>
       <div data-panel="valve" hidden>
         <strong>Expansion valve · 3 → 4</strong>
         <div>As pressure drops, some liquid flashes into vapour.
           <code>calc_ref_state</code> holds specific enthalpy constant.</div>
         <div class="cy-equations">
           <code>h_ref_exp_out [J/kg] = h_ref_exp_in [J/kg]</code>
           <code>P_ref_exp_out [Pa] = P_ref_evap_sat [Pa]</code>
         </div>
         <div class="cy-links">
           <a class="cy-source" href="../_modules/tmhp/refrigerant.html#calc_ref_state">Source · calc_ref_state</a>
           <a class="cy-api" href="../api/support/refrigerant-thermo.html#tmhp.refrigerant.calc_ref_state">API · Refrigerant states</a>
         </div>
       </div>
       <div data-panel="evaporator" hidden>
         <strong>Evaporator · 4 → 1</strong>
         <div>In <code>_calc_state</code>, the outdoor coil supplies sensible and latent heat
           within the fan’s airflow limits. A row averaged over frost reports less than the
           first equation gives.</div>
         <div class="cy-equations">
           <code>Q_ref_ou [W] = m_dot_ref × (h₁ − h₄)</code>
           <code>Q_ref_ou [W] = Q_ou_sensible + Q_ou_latent</code>
         </div>
         <div class="cy-links">
           <a class="cy-source" href="../_modules/tmhp/heat_exchanger.html#calc_HX_perf_for_target_heat">Source · calc_HX_perf_for_target_heat</a>
           <a class="cy-api" href="../api/support/simulation.html#tmhp.enex_functions.calc_HX_perf_for_target_heat">API · Coil performance</a>
           <a href="shared/frost.html#the-averaged-row">Averaged row</a>
         </div>
       </div>
       <div data-panel="source" hidden>
         <strong>Heat source</strong>
         <div>ASHPB draws <code>dV_ou_a [m3/s]</code> of air at <code>T0 [°C]</code>.
           Other boilers use a borehole loop or a prescribed water inlet temperature.</div>
         <div class="cy-equations">
           <code>C_ou_a = c_a × air_density(T0) × dV_ou_a</code>
           <code>NTU_ou [-] = UA_ou / C_ou_a</code>
         </div>
         <div class="cy-links">
           <a class="cy-source" href="../_modules/tmhp/air_properties.html#air_heat_capacity_rate">Source · air_heat_capacity_rate</a>
           <a class="cy-api" href="../api/support/heat-transfer.html#tmhp.air_properties.air_heat_capacity_rate">API · Heat capacity rate</a>
           <a href="../models/">Source models</a>
         </div>
       </div>
       <div data-panel="sink" hidden>
         <strong>Heat sink</strong>
         <div>The condenser heats a tank or an indoor coil. ASHPB balances tank heating,
           water draws, make-up water and wall losses at each step.</div>
         <div class="cy-equations">
           <code>Q_loss = UA_tank_wall × (T_next − T_sur_K)</code>
         </div>
         <div class="cy-links">
           <a class="cy-source" href="../_modules/tmhp/dynamic_context.html#tank_mass_energy_residual">Source · tank_mass_energy_residual</a>
           <a class="cy-api" href="../models/ashpb.html#tmhp.air_source_heat_pump_boiler.AirSourceHeatPumpBoiler.step">API · Boiler step</a>
           <a href="shared/tank.html">Tank balance</a>
         </div>
       </div>
       <div data-panel="solver" hidden>
         <strong>Cycle closure</strong>
         <div>ASHPB’s <code>_optimize_operation</code> varies evaporating temperature
           to minimise compressor and fan input per unit of useful heat.</div>
         <div class="cy-equations">
           <code>T_ref_evap_sat [°C] = T0 − dT_ref_ou</code>
           <code>E_tot [W] = E_cmp + E_ou_fan</code>
         </div>
         <div class="cy-links">
           <a class="cy-source" href="../_modules/tmhp/air_source_heat_pump_boiler.html#AirSourceHeatPumpBoiler.analyze_steady">Source · analyze_steady</a>
           <a class="cy-api" href="../models/ashpb.html#tmhp.air_source_heat_pump_boiler.AirSourceHeatPumpBoiler.analyze_steady">API · Steady operation</a>
         </div>
       </div>
     </div>
   </div>

For ASHP (air-to-air) and GSHP cooling, ``Q_r_iu > 0`` places the indoor unit at the
evaporator and the environmental side at the condenser. Output columns
keep their physical location labels.

.. figure:: ../_static/source_sink_matrix.svg
    :alt: Source and sink matrix of the TMHP model families, showing DHW
        boiler families for air, ground, and water and space-conditioning
        families for air and ground.
    :align: center
    :width: 90%

    Model-family view of TMHP. The refrigerant-cycle core stays fixed;
    the model families swap the environmental medium, demand
    boundary, and optional subsystems around that core.

The cycle solves for the inlet and outlet states of the compressor and
expansion valve, plus the saturation states of the evaporator and
condenser. For a flowing air or water stream, the |epsilon-ntu| model
relates heat transfer to flow and temperature difference. ASHPB varies
the evaporating temperature to find a feasible operating point with low
electrical input per unit of useful heat.

Per-source mechanics — the outdoor coil for ASHP/ASHPB, the g-function
borehole for GSHP/GSHPB, and the prescribed water inlet for WSHPB —
live on each model's page under :doc:`../models/index`. The demand
boundary (DHW tank or building load) is documented the same way.

Composed subsystems
===================

ASHPB and GSHPB variants reuse the same cycle and add subsystems.

- **Solar thermal collector (STC) preheat** heats the mains water that
  replaces water drawn from the tank.
- **STC tank loop** uses a pump to circulate water through the collector
  and back to a single mixed tank in ``ASHPB_STC_tank`` and
  ``GSHPB_STC_tank``.
- **PV + ESS** uses photovoltaic generation and battery storage to supply
  the compressor and auxiliaries.

Only the base :doc:`GSHPB <../models/gshpb>` offers
``tank_model="stratified"`` or ``"hybrid"``. Both require an always-full
tank without subsystems. ASHPB has no ``tank_model`` argument.

These are documented under :doc:`../api/support/subsystems`.

Why the structure matters
=========================

Because the refrigerant-cycle core is reused across the cycle-resolved
families, a parameter sweep across refrigerants, source types, or
subsystem combinations doesn't require re-implementing the
thermodynamics — it requires picking the appropriate class and
schedule. The cycle-level invariants (energy balance, |cop| definitions,
:doc:`failure reasons </results/failure-reasons>`) therefore
hold identically across the family. Results from ASHPB, GSHPB, WSHPB,
ASHP, and GSHP remain comparable when the operating point and
source/sink boundary are matched.
