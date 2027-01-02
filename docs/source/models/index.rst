.. _models:

==============
Choose a model
==============

Choose the source and the demand to find a Python class and a steady-state
example. Temperatures in these examples are in °C and loads are in watts.
For constructor options and method signatures, see the :doc:`/api/index`.

.. raw:: html

   <form class="model-picker" hidden>
     <fieldset>
       <legend>Source</legend>
       <div>
         <label><input type="radio" name="source" value="air" checked><span>Air</span></label>
         <label><input type="radio" name="source" value="ground"><span>Ground</span></label>
         <label><input type="radio" name="source" value="water"><span>Water</span></label>
       </div>
     </fieldset>
     <fieldset>
       <legend>Demand</legend>
       <div>
         <label><input type="radio" name="load" value="dhw" checked><span>Hot water</span></label>
         <label><input type="radio" name="load" value="heating"><span>Heating</span></label>
         <label><input type="radio" name="load" value="cooling"><span>Cooling</span></label>
       </div>
     </fieldset>
     <output class="model-announcement"></output>
   </form>

.. container:: model-example air-dhw

   :doc:`AirSourceHeatPumpBoiler <ashpb>` (ASHPB)

   Charge a 50 °C domestic hot-water (DHW) tank with outdoor air at 7 °C.
   A positive ``Q_ref_tank`` requests heat for the tank.

   .. code-block:: python

      from tmhp import AirSourceHeatPumpBoiler

      model = AirSourceHeatPumpBoiler()
      result = model.analyze_steady(
          T_tank_w=50, T0=7,
          Q_ref_tank=6_000
      )
      print(result["cop_sys [-]"])

.. container:: model-example air-heating

   :doc:`AirSourceHeatPump <ashp>` (ASHP)

   Heat a room at 20 °C. For space heating, ``Q_r_iu`` is negative.

   .. code-block:: python

      from tmhp import AirSourceHeatPump

      model = AirSourceHeatPump()
      result = model.analyze_steady(
          Q_r_iu=-3_000, T0=7, T_a_room=20
      )
      print(result["cop_sys [-]"])

.. container:: model-example air-cooling

   :doc:`AirSourceHeatPump <ashp>` (ASHP)

   Cool a room at 27 °C. For space cooling, ``Q_r_iu`` is positive.
   The room air is at 47 % relative humidity unless ``RH_room`` is given.

   .. code-block:: python

      from tmhp import AirSourceHeatPump

      model = AirSourceHeatPump()
      result = model.analyze_steady(
          Q_r_iu=3_000, T0=35, T_a_room=27
      )
      print(result["cop_sys [-]"])

.. container:: model-example ground-dhw

   :doc:`GroundSourceHeatPumpBoiler <gshpb>` (GSHPB)

   Charge a 50 °C domestic hot-water (DHW) tank with a ground loop entering at 10 °C.
   A positive ``Q_ref_tank`` requests heat for the tank.

   .. code-block:: python

      from tmhp import GroundSourceHeatPumpBoiler

      model = GroundSourceHeatPumpBoiler()
      result = model.analyze_steady(
          T_tank_w=50, T_source=10,
          Q_ref_tank=6_000
      )
      print(result["cop_sys [-]"])

.. container:: model-example ground-heating

   :doc:`GroundSourceHeatPump <gshp>` (GSHP)

   Heat a room at 20 °C. For space heating, ``Q_r_iu`` is negative.
   ``T0`` is the reference (dead-state) temperature for exergy and for the reported air
   energy flows; it does not change ``cop_sys`` or ``E_tot``. The undisturbed ground defaults to 16 °C.

   .. code-block:: python

      from tmhp import GroundSourceHeatPump

      model = GroundSourceHeatPump()
      result = model.analyze_steady(
          Q_r_iu=-3_000, T0=7, T_a_room=20
      )
      print(result["cop_sys [-]"])

.. container:: model-example ground-cooling

   :doc:`GroundSourceHeatPump <gshp>` (GSHP)

   Cool a room at 27 °C. For space cooling, ``Q_r_iu`` is positive.
   ``T0`` is the reference (dead-state) temperature for exergy and for the reported air
   energy flows; it does not change ``cop_sys`` or ``E_tot``. The undisturbed ground defaults to 16 °C.

   .. code-block:: python

      from tmhp import GroundSourceHeatPump

      model = GroundSourceHeatPump()
      result = model.analyze_steady(
          Q_r_iu=3_000, T0=35, T_a_room=27
      )
      print(result["cop_sys [-]"])

.. container:: model-example water-dhw

   :doc:`WaterSourceHeatPumpBoiler <wshpb>` (WSHPB)

   Charge a 50 °C domestic hot-water (DHW) tank with source water entering at 10 °C.
   A positive ``Q_ref_tank`` requests heat for the tank.

   .. code-block:: python

      from tmhp import WaterSourceHeatPumpBoiler

      model = WaterSourceHeatPumpBoiler()
      result = model.analyze_steady(
          T_tank_w=50, T_source=10,
          Q_ref_tank=6_000
      )
      print(result["cop_sys [-]"])

.. container:: model-example water-heating water-cooling

   **Water-source space conditioning is not available.**

   Choose air or ground for a building load. A prescribed water loop
   can supply a :doc:`domestic hot-water tank <wshpb>`.

.. _released-model-families:

Model families
==============

.. list-table::
   :header-rows: 1
   :widths: 34 30 36

   * - Source
     - Hot water
     - Space heating and cooling
   * - Outdoor air
     - :doc:`ASHPB <ashpb>`
     - :doc:`ASHP <ashp>`
   * - Borehole field
     - :doc:`GSHPB <gshpb>`
     - :doc:`GSHP <gshp>`
   * - Water loop
     - :doc:`WSHPB <wshpb>`
     - Unavailable

To add a solar thermal collector, or a PV array with a battery, to an
ASHPB or a GSHPB, use one of the :doc:`solar and battery variants <solar-and-battery>`.

For space conditioning the load sign sets the mode,
``Q_r_iu > 0`` cooling, ``Q_r_iu < 0`` heating. See
:doc:`/getting-started/minimal-input` for the default capacities,
refrigerants and rating conditions.

The ASHPB supports ``analyze_steady()``, ``analyze_dynamic()`` and ``step()``.
All other families support steady and dynamic runs. The GSHPB has no
point-state ``step()``: the borehole temperature depends on its history
(:doc:`/concepts/shared/ground-response`), so run a schedule with ``analyze_dynamic()``.

.. figure:: ../_static/source_sink_matrix.svg
   :name: source-sink-matrix
   :alt: Air and ground sources serve both tank charging and space conditioning. The water loop serves tank charging only.
   :align: center
   :width: 100%

   The five families share the same refrigerant cycle and diagnostics.

The ASHPB (air-to-water) and the ASHP (air-to-air) are compared with
manufacturer catalogues (see :doc:`/validation/index`). The GSHPB, GSHP and
WSHPB solve the same refrigerant cycle; the test suite runs them at
representative operating points, without a catalogue comparison.
:class:`tmhp.GroundSourceHeatPumpEmpirical` is documented on the GSHP page as
a faster EquationFit alternative; it does not solve the refrigerant cycle and
is not one of the families in the table above.

.. toctree::
    :maxdepth: 1
    :hidden:

    ashpb
    gshpb
    wshpb
    ashp
    gshp
    solar-and-battery
