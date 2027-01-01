====================================
Thermodynamic Models for Heat Pumps
====================================

.. rst-class:: intro

   TMHP solves heat pump cycles in Python. Inspect temperature, pressure,
   enthalpy and entropy at seven refrigerant states. Tune a boiler and
   reuse the model in EnergyPlus or an FMI simulation.

.. container:: start-links

   :doc:`Quick start <getting-started/quickstart>`
   :doc:`Choose a model <models/index>`
   :doc:`Install <getting-started/installation>`

Heating water with outdoor air
==============================

With 5 °C outdoor air and a 55 °C tank, an air-source heat pump boiler
delivers 8 kW of heat. R290 enters the compressor at **4.50 °C** and
leaves at **82.42 °C**.

.. raw:: html

   <div class="power-comparison" role="figure" aria-label="Steady-state result. Both bars use the same scale in kilowatts.">
     <div class="power-bars">
       <div><span>Heat to tank 8.00 kW</span><div class="power-bar"></div></div>
       <div><span>Electricity in 3.39 kW</span><div class="power-bar power-input"
       style="width:42.3%"></div></div>
     </div>
     <div class="power-cop">System COP <strong>2.36</strong></div>
   </div>

.. include:: getting-started/first-point.inc

.. rst-class:: point-note

   :ref:`See all seven states <first-cycle-states>` of the refrigerant.

Explore the library
===================

.. container:: next-steps

   :ref:`Tune the tank heat exchanger <first-cycle-tuning>` with
   ``LMTD_tank_hx_rated=5`` and compare discharge temperatures at the same load.

   Use this boiler in an :doc:`EnergyPlus plant loop <integrations/energyplus-python>`
   or :doc:`export an FMU <integrations/fmu>` for FMI co-simulation with a dynamic tank.

   :doc:`Plot the refrigerant cycle <tutorials/visualize-the-cycle>` at 14 kW on a pressure–enthalpy
   chart and trace the :doc:`four stages <concepts/cycle-architecture>` of heat transfer.

   :doc:`Simulate a day <getting-started/first-dynamic-simulation>` with a hot-water schedule
   or :doc:`compare refrigerants <tutorials/swap-refrigerant>` at a fixed load.

   :doc:`Check the validation results <validation/index>` against manufacturer
   catalogues for air-to-water and air-to-air units.

   Look up :doc:`result keys </results/result-keys>`, :doc:`diagnose an unexpected result <results/index>`
   or browse the :doc:`Python API <api/index>`.

.. rst-class:: point-note

   Python 3.12–3.14 · `MIT license <https://github.com/bet-lab/TMHP/blob/main/LICENSE>`_ ·
   `GitHub <https://github.com/bet-lab/TMHP>`_ ·
   `Cite <https://github.com/bet-lab/TMHP#cite>`_ ·
   Refrigerant properties from `CoolProp <https://coolprop.org/>`_

.. toctree::
   :maxdepth: 2
   :caption: Documentation
   :hidden:

   Getting started <getting-started/index>
   Models <models/index>
   How-to guides <tutorials/index>
   results/index
   integrations/index
   concepts/index
   api/index
   validation/index

.. toctree::
   :maxdepth: 1
   :caption: Project
   :hidden:

   contributing/index
   GitHub Repository <https://github.com/bet-lab/TMHP>
   Sister project — Energy-Exergy Analysis Engine <https://github.com/bet-lab/enex-analysis-engine>
