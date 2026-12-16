====================================
Thermodynamic Models for Heat Pumps
====================================

.. rst-class:: intro

   TMHP is a Python library for simulating heat pumps. Solve the refrigerant
   cycle at one operating point or follow changes in weather and demand over time.

.. container:: start-links

   :doc:`Quick start <getting-started/quickstart>`
   :doc:`Choose a model <models/index>`
   :doc:`Installation <getting-started/installation>`

Heating water with outdoor air
==============================

How much power does an R32 heat pump need to deliver 8 kW of heat
with 5 °C air and a 55 °C tank?

.. raw:: html

   <div class="power-comparison" role="figure" aria-label="Steady-state result. Both bars use the same scale in kilowatts.">
     <div class="power-bars">
       <div><span>Heat to tank 8.00 kW</span><div class="power-bar"></div></div>
       <div><span>Electricity in 3.32 kW</span><div class="power-bar power-input" style="width:41.5%"></div></div>
     </div>
     <div class="power-cop">System COP <strong>2.41</strong></div>
   </div>

.. include:: getting-started/first-point.inc

.. rst-class:: point-note

   **Why the warning?** R32 shifts the default thermostat range to about 53–58 °C.
   The 55 °C point runs as requested. :doc:`Read the output <getting-started/quickstart>`.

Explore the library
===================

.. container:: next-steps

   :doc:`Plot the cycle <tutorials/visualize-the-cycle>` on a pressure–enthalpy chart
   and trace the :doc:`four stages <concepts/cycle-architecture>` of heat transfer.

   :doc:`Simulate a day <getting-started/first-dynamic-simulation>` with a hot-water schedule
   or :doc:`compare refrigerants <tutorials/swap-refrigerant>` at a fixed load.

   :doc:`Check the validation results <validation/index>` against manufacturer
   catalogues for air-to-water and air-to-air units.

   :doc:`Connect to EnergyPlus or export an FMU <integrations/index>`, look up
   :doc:`result keys <concepts/result-keys>` or browse the :doc:`Python API <api/index>`.

.. rst-class:: point-note

   Python 3.11–3.14 · `MIT license <https://github.com/bet-lab/TMHP/blob/main/LICENSE>`_ ·
   `GitHub <https://github.com/bet-lab/TMHP>`_ ·
   Refrigerant properties from `CoolProp <https://coolprop.org/>`_

.. toctree::
   :maxdepth: 2
   :caption: Documentation
   :hidden:

   getting-started/index
   concepts/index
   models/index
   tutorials/index
   integrations/index
   api/index
   validation/index
   developer/reference-operating-limits

.. toctree::
   :maxdepth: 1
   :caption: Project Links
   :hidden:

   GitHub Repository <https://github.com/bet-lab/TMHP>
   Sister project — Energy-Exergy Analysis Engine <https://github.com/bet-lab/enex-analysis-engine>
