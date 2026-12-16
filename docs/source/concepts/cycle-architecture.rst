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

Select a component to find its equations and API. The diagram follows
the refrigerant in heating mode. The numbers match the state points in
the :ref:`cycle explorer <cycle-explorer>`.

.. raw:: html

   <link rel="stylesheet" href="../_static/css/cycle.css">
   <div id="cy-arch" class="cw-root" role="region" aria-label="Heating cycle architecture">
     <div class="cw-loop" role="group" aria-label="Refrigerant flow"></div>
     <div class="cw-boundaries" role="group" aria-label="Heat flow and solver">
       <button type="button" data-component="source">Heat source<span>Feeds evaporator</span></button>
       <button type="button" data-component="sink">Heat sink<span>Receives condenser heat</span></button>
       <button type="button" data-component="solver">Cycle closure<span>Operating point</span></button>
     </div>
     <div id="cy-arch-info" aria-live="polite">
       <div data-panel="compressor">
         <strong>Compressor · 1 → 2</strong>
         In <code>_calc_state</code>, swept volume, suction density, speed and volumetric efficiency
         set the mass flow. Overall efficiency sets the electrical input. Shell heat loss reduces
         the energy reaching the refrigerant.
         <a href="../api/support/refrigerant-thermo.html#compressor-maps-and-scale-factors">Compressor maps</a>
       </div>
       <div data-panel="condenser" hidden>
         <strong>Condenser · 2 → 3</strong>
         The high-pressure vapour cools, condenses and leaves as a subcooled liquid.
         Its enthalpy drop times the refrigerant mass flow gives the heating duty.
         <a href="../api/support/heat-transfer.html">Heat transfer equations</a>
       </div>
       <div data-panel="valve" hidden>
         <strong>Expansion valve · 3 → 4</strong>
         The throttle preserves enthalpy as pressure falls. In the result,
         <code>h_ref_exp_in</code> and <code>h_ref_exp_out</code> are equal.
         <a href="../api/support/refrigerant-thermo.html#refrigerant-state-points">Refrigerant state points</a>
       </div>
       <div data-panel="evaporator" hidden>
         <strong>Evaporator · 4 → 1</strong>
         The two-phase refrigerant absorbs heat, evaporates and leaves as superheated vapour.
         The source-side heat exchanger couples this duty to the evaporating temperature.
         <a href="../api/support/heat-transfer.html">Heat transfer equations</a>
       </div>
       <div data-panel="source" hidden>
         <strong>Heat source</strong>
         The outdoor coil, ground loop or prescribed water inlet supplies heat
         to the evaporator. Each model uses its own boundary conditions.
         <a href="../models/index.html">Source models</a>
       </div>
       <div data-panel="sink" hidden>
         <strong>Heat sink</strong>
         A hot-water tank or an indoor coil takes the condenser heat.
         Tank models also account for water draws and heat loss.
         <a href="../api/support/subsystems.html#stratified-tank">Tank model</a>
       </div>
       <div data-panel="solver" hidden>
         <strong>Cycle closure</strong>
         The boiler’s <code>_optimize_operation</code> searches for a feasible
         operating point at low compressor power while meeting the heating load.
         <a href="../models/ashpb.html">Air-source boiler model</a>
       </div>
     </div>
   </div>
   <script src="../_static/js/widgets/cycle.js"></script>

For ASHP and GSHP cooling, ``Q_r_iu > 0`` places the indoor unit at the
evaporator and the environmental side at the condenser. Output columns
keep their physical location labels.

.. figure:: ../_static/source_sink_matrix.svg
    :alt: TMHP released source and sink matrix showing DHW boiler
        families for air, ground, and water and space-conditioning
        families for air and ground.
    :align: center
    :width: 90%

    Model-family view of TMHP. The refrigerant-cycle core stays fixed;
    released model families swap the environmental medium, demand
    boundary, and optional subsystems around that core.

The cycle solves four refrigerant state points (compressor in /
out, expander in / out) plus the evaporator and condenser
saturation states. Heat transfer at each heat exchanger is solved
with an |epsilon-ntu| model. The evaporating temperature is left as a
free parameter and chosen by minimizing compressor power, so the
cycle closes on a physical optimum rather than on a fitted
coefficient.

Per-source mechanics — the outdoor coil for ASHP/ASHPB, the g-function
borehole for GSHP/GSHPB, and the prescribed water inlet for WSHPB —
live on each model's page under :doc:`../models/index`. The released
demand boundary (DHW tank or building load) is documented the same way.

Composed subsystems
===================

The ``*_stc_*`` and ``*_pv_ess`` variants reuse the same core cycle
and add one or more subsystems on the demand side:

- **Solar thermal collector (STC) preheat** — STC heats the mains
  water before it reaches the tank. Reduces the tank-charge duty
  the heat pump has to deliver.
- **STC with stratified tank** — STC charges a separate top node
  of a stratified tank; the heat pump charges the bottom.
- **PV + ESS** — photovoltaic generation feeds an energy storage
  system that supplies the compressor and auxiliary loads
  preferentially.

These are documented under :doc:`../api/support/subsystems`.

Why the structure matters
=========================

Because the refrigerant-cycle core is reused across the cycle-resolved
families, a parameter sweep across refrigerants, source types, or
subsystem combinations doesn't require re-implementing the
thermodynamics — it requires picking the appropriate released class and
schedule. The cycle-level invariants (energy balance, |cop| definitions,
:doc:`failure_reason semantics <failure-reason-semantics>`) therefore
hold identically across the family. Results from ASHPB, GSHPB, WSHPB,
ASHP, and GSHP remain comparable when the operating point and
source/sink boundary are matched.
