===========
Quick start
===========

Use an air-source heat pump boiler to find the electricity needed to
deliver 8 kW of heat to a 55 °C tank when the outdoor air is 5 °C.

.. container:: setup-command

   **Install TMHP** with :doc:`uv and Python 3.11–3.14 <installation>`.
   Skip this step if you already have the repository and its dependencies.

   .. code-block:: bash

      git clone https://github.com/bet-lab/TMHP.git
      cd TMHP
      uv sync --locked

.. _a-single-steady-state-operating-point:

Run the example
===============

Save this as ``first.py`` in the TMHP directory and run ``uv run first.py``.
Temperatures are in °C and heat rates in watts.

.. include:: first-point.inc

**Expected output**

.. code-block:: text

   System COP 2.41
   Heat to tank 8.00 kW

The system coefficient of performance (COP) divides heat delivered to
the tank by total electrical input. Here the compressor and outdoor fan
draw **3.32 kW** together. The heat pump also draws heat from the air.

Why you see a warning
=====================

``OperatingLimitWarning`` appears when you create the R32 model. At rated
duty, the compressor's 65 °C condensing limit leaves about 58 °C for the
tank after a 7 K temperature difference across the heat exchanger. TMHP
shifts the default thermostat range from 60–65 °C to about **53–58 °C**.

``analyze_steady`` holds the water at the specified 55 °C. At this point
the compressor runs and meets the full request. When you try other
conditions, check ``result["failure_reason"]`` and
``result["capacity_clamped"]`` before comparing efficiencies.
See :doc:`/concepts/result-keys` for the units and meaning of each output.

By default the result is a dictionary. Pass ``return_dict=False`` to
``analyze_steady`` for a single-row ``pandas.DataFrame`` with the same keys
as column names.

Swapping the refrigerant
========================

Change the refrigerant in the constructor. TMHP recalculates the rated
compressor speed for the new fluid. Any CoolProp pure or pseudo-pure refrigerant whose cycle stays
subcritical works at a suitable :doc:`rating condition </models/reference-state>`. R744 and
user-defined ``HEOS::`` mixtures are not supported
(:doc:`/concepts/refrigerant-and-coolprop`).

.. code-block:: python

   from tmhp import AirSourceHeatPumpBoiler

   AirSourceHeatPumpBoiler(ref="R290")     # propane
   AirSourceHeatPumpBoiler(ref="R410A")
   AirSourceHeatPumpBoiler(ref="R134a")

Next steps
==========

.. container:: next-steps

   :doc:`Run a 24-hour simulation <first-dynamic-simulation>` to follow the tank temperature through a day of hot-water use.

   :doc:`Choose a model </models/index>` for a different source or demand and check its :doc:`required inputs <minimal-input>`.

   :doc:`Browse the API </api/index>` for class signatures, subsystems and helpers.
