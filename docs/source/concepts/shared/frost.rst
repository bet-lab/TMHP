.. index:: ! defrost, ! frost, ! icing

.. rst-class:: model-theory

=================
Frost and defrost
=================

In heating the outdoor coil is colder than the outdoor air. Below about 5 °C
outdoors it is below freezing and colder than the air's dew point, so frost
builds on it: capacity and power fall, and from time to time the unit stops
heating to melt the frost. Both air-source models, ASHP (air-to-air,
:class:`tmhp.AirSourceHeatPump`) and ASHPB (air-to-water,
:class:`tmhp.AirSourceHeatPumpBoiler`), include this by default. A heating row
is then the mean over frosting and defrost, as a catalogue figure at 2 or −7 °C
is.

.. chart:: xy-chart
   :data: frost-cop
   :name: frost-cop-chart
   :alt: System COP over the outdoor temperature with and without frost, and the share of time in defrost. At 2 °C and 84 % humidity the ASHP falls from 4.86 to 4.00 and spends 5.6 % of the time defrosting; the ASHPB falls from 3.14 to 2.77 with 5.6 %. Above 5 °C the curves are one.

   The default 4 kW ASHP delivering 3 kW to a 20 °C room and the default 15 kW
   ASHPB delivering 8 kW to a 45 °C tank. The filled gap is what frost and
   defrost cost.

The COP with frost hardly depends on the humidity: at 2 °C the ASHP's is 4.11 at
50 % humidity and 3.91 at 95 %. A coil that collects no frost at all still
carries the fixed losses of the adjustment (:ref:`ashp-frost-dry`), and in humid
air the wet coil runs warmer, which makes up for part of the frost. The step at
5 °C is the limit above which nothing is corrected.

Which settings change it
========================

``defrost`` takes ``True`` (the default), ``False`` for the frost-free cycle, or a
:class:`tmhp.DefrostModel`:

.. list-table::
   :class: stack-narrow stack-term
   :header-rows: 1
   :widths: 34 48 18

   * - Setting of ``DefrostModel``
     - What it changes
     - Default
   * - ``RH_out``
     - The outdoor humidity of a call that gives none (:ref:`below
       <frost-outdoor-humidity>`).
     - 0.84
   * - ``coil_temperature``
     - ``"evaporating"`` follows the operating point, ``"correlation"`` is
       EnergyPlus' estimate from the outdoor air (:ref:`ashp-frost-coil`).
     - ``"evaporating"``
   * - ``frost_point_band_K``
     - A width leaves out the fixed losses in air too dry to frost
       (:ref:`ashp-frost-dry`).
     - ``None``
   * - ``T_out_max``
     - The outdoor temperature above which nothing is corrected.
     - 5 °C
   * - ``transition_K``
     - Spreads the step at that limit over a range below it
       (:ref:`frost-energyplus`).
     - 0 K

.. code-block:: python

   from tmhp import AirSourceHeatPumpBoiler
   from tmhp.defrost import DefrostModel

   ashpb = AirSourceHeatPumpBoiler()                    # frost and defrost, 84 %
   frost_free = AirSourceHeatPumpBoiler(defrost=False)
   drier = AirSourceHeatPumpBoiler(defrost=DefrostModel(RH_out=0.70))

   # The humidity of one call goes before the default:
   row = ashpb.analyze_steady(T_tank_w=45.0, T0=0.0, Q_ref_tank=8000.0, RH_out=0.9)

.. _frost-outdoor-humidity:

Outdoor humidity
----------------

``analyze_steady(..., RH_out=0.7)`` and ``analyze_dynamic(...,
RH_out_schedule=...)`` take a relative humidity as a fraction. Without it the
model uses the ``RH_out`` of its :class:`tmhp.DefrostModel`, 84 % by default, the
humidity of the EN 14511 rating condition A2 (dry bulb 2 °C, wet bulb 1 °C).

Below 0 °C it is relative to saturation over ice
(:func:`tmhp.defrost.humidity_ratio`), where a weather station's relative humidity
and dew point are usually over liquid water: 80 % over water at −20 °C is 97 % over
ice (:ref:`what that is worth <ashp-frost-band>`).

The adjustment
==============

The models solve a frost-free cycle and apply to it the frost adjustment
EnergyPlus uses for its DX heating coils (``Coil:Heating:DX:SingleSpeed``,
on-demand reverse-cycle defrost; from DOE-2.1E), with its published constants
unchanged (:mod:`tmhp.defrost` gives the sources; the EPRI report the Engineering
Reference cites for the model was not obtained). At and below 5 °C outdoors the
humidity the air loses to a coil at :math:`T_{coil}` sets the share of time in
defrost, and both multipliers follow from it:

.. math::

   \Delta\omega &= \max\left(10^{-6},\ \omega_{out} - \omega_{sat}(T_{coil})\right), \\[4pt]
   t_{frac} &= \frac{1}{1 + 0.01446/\Delta\omega},

.. math::

   \text{capacity multiplier} &= 0.875\,(1 - t_{frac}), \\
   \text{power multiplier} &= 0.954\,(1 - t_{frac}).

.. list-table:: Frost adjustment at 2 °C and 84 % relative humidity, by coil temperature
   :name: ashp-frost-adjustment
   :class: fan-flow-cop
   :header-rows: 1
   :widths: 20 20 20 20 20

   * - Coil [°C]
     - Time in defrost
     - Capacity multiplier
     - Power multiplier
     - COP multiplier
   * - 2
     - 0.0001
     - 0.875
     - 0.954
     - 0.917
   * - 0
     - 0.0001
     - 0.875
     - 0.954
     - 0.917
   * - −2
     - 0.031
     - 0.848
     - 0.924
     - 0.887
   * - −4
     - 0.063
     - 0.820
     - 0.894
     - 0.857
   * - −6.9
     - 0.098
     - 0.789
     - 0.860
     - 0.823
   * - −10
     - 0.125
     - 0.765
     - 0.835
     - 0.798

The frost point of that air is −0.4 °C. A coil at or above it collects nothing:
:math:`\Delta\omega` is at its floor of 10\ :sup:`−6`, and only the fixed losses
remain (the COP multiplier 0.917). EnergyPlus corrects only a coil below 0 °C.
That limit would put a step into what the search minimizes, so here the
correction goes on for a warmer coil. −6.9 °C is the estimated coil temperature
at 2 °C.

.. _ashp-frost-coil:

The coil temperature
--------------------

EnergyPlus estimates it from the outdoor air alone,
:math:`T_{coil} = 0.82\,T_{out} - 8.589`, whatever the load or the airflow
(no source found says under what operating conditions it was fitted). Here it is
the evaporating temperature ``T_ref_evap_sat`` of the operating point, which
carries the load on the coil, the outdoor airflow and the wet coil's latent heat.
``DefrostModel(coil_temperature="correlation")`` keeps EnergyPlus' estimate at
every operating point.

At 2 °C the default ASHP, delivering 1 to 3 kW to a 20 °C room, evaporates at −3.50 °C,
3.4 K warmer than the estimated coil temperature: at each of these loads its coil runs at
the smallest approach the superheat admits (:ref:`fixed-superheat`), so the frost is the
same.

Two things to keep in mind:

- **The constants are used outside their origin.** EnergyPlus uses the constants
  0.01446, 0.875 and 0.954 with its estimated coil temperature; what they were
  fitted to is not known, and they are not refitted here. At the evaporating
  temperature, and for ASHPB, which is no air-to-air coil, they are an
  extrapolation.
- **The frost is overcounted.** The evaporating temperature is colder than the
  fin surface the frost grows on, by the temperature drop across the
  refrigerant-side film and the fin, so the correction counts more frost than the
  surface collects. The airflow is the one the search chooses for the frost-free
  cycle, and the frost layer does not change it.

.. _ashp-frost-load:

**Part load.** A unit that delivers less evaporates warmer and collects less
frost, down to the load at which its coil runs at the smallest approach the suction
superheat admits, 5.5 K by default (:ref:`fixed-superheat`). Below that load the coil
temperature no longer changes, and neither does the frost. Nothing else is added for the
load. The fixed losses (12.5 % of the capacity, 4.6 % of the power) apply at every load;
only the deposition follows the coil.

.. dropdown:: How the search weighs frost

   The operating-point search evaluates the correction for every candidate it
   tries (every pair of coil approaches of the ASHP, every outdoor approach of
   the ASHPB) at that candidate's coil temperature. The request ``Q`` is a mean
   over frosting and defrost, so the search solves each candidate's frost-free
   cycle at the larger duty

   .. math::

      Q_{\text{frost-free}} = \frac{Q + Q_{\text{defrost}}}{\text{capacity multiplier}},

   with the capacity multiplier and ``Q_defrost`` of that candidate's own frost.
   It then ranks the candidates by their mean input over frosting and defrost per
   unit of the mean heat they deliver. A warmer coil frosts less but costs more
   outdoor-fan power or a larger approach; the ranking weighs the two.

.. _the-averaged-row:

What the row reports
====================

- **The adjustment.** ``defrost_fraction [-]`` is ``t_frac``;
  ``frost_capacity_factor [-]`` and ``frost_power_factor [-]`` are the two
  multipliers; ``T_frost_coil [°C]`` is the coil temperature they were evaluated
  at. With the default ``coil_temperature="evaporating"`` that is the row's own
  ``T_ref_evap_sat [°C]``; with ``DefrostModel(coil_temperature="correlation")``
  it is the correlation's :math:`0.82\,T_{out} - 8.589`, whatever the row
  evaporates at.
- **Electricity.** ``E_cmp [W]`` is the frost-free compressor power times ``power
  multiplier + t_frac`` (heating, then defrosting); ``E_defrost [W]`` is the
  defrosting part. ``E_ou_fan [W]`` is multiplied by ``frost_power_factor [-]``.
- **Defrost heat.** ``Q_defrost [W]`` is the heat a reverse-cycle defrost takes
  from the room (ASHP) or back from the tank water (ASHPB)
  (``0.01 · t_frac · (7.222 − T_out) · hp_capacity / 1.01667``).
- **Refrigerant flow.** ``m_dot_ref [kg/s]`` and, for ASHP, the rates of the indoor
  coil and its air are those of the frost-free cycle times the delivered-heat
  factor, the mean delivered heat over the frost-free heat.
- **Outdoor heat.** ``Q_ref_ou [W]``, the heat the outdoor coil takes up, is what
  the energy balance of the row leaves: the delivered heat less ``E_cmp −
  Q_cmp_loss``. The sensible and latent heat of that coil, the water it takes out,
  its airflow ``dV_ou_a [m3/s]`` and, for ASHPB, ``Q_ou_a [W]`` are scaled with it.
- **Temperatures, pressures, the compressor speed and efficiencies, and the state
  points** are those of the frost-free cycle.

.. dropdown:: Why the outdoor heat is less than the refrigerant flow takes up

   EnergyPlus' multipliers set the delivered heat and the power, and nothing else.
   Frost lowers the heat by more than the power, so the coil takes up less than the
   delivered-heat factor times its frost-free heat. The default ASHPB delivering
   5 kW to a 50 °C tank at 0 °C and 90 % takes up 3,114 W: 3,315 W while it heats,
   less 201 W that the defrost gives back to the coil.

   On such a row ``Q_ref_ou`` is therefore smaller than ``m_dot_ref`` times the
   enthalpy difference across the evaporator, 3,412 W here: the state points and the
   flow are not those of a frosted coil.

   The exergy balance makes the same choice. The compressor destroys its shell loss
   and what the entropy gain of the gas is worth, and the work the flow does not
   carry, 299 W here, is destroyed at the outdoor coil: it is in ``Xc_ou_hx [W]``,
   not in ``Xc_cmp [W]``.

.. _ashp-frost:

ASHP: heating a room under frost
--------------------------------

- ``Q_ref_iu [W]`` is the mean delivered heat: the request, unless the larger
  frost-free duty runs into the largest heat of the unit. The shortfall is then in
  ``Q_unmet [W]``. The largest heat under frost is the frost-free one times the
  capacity multiplier of that operating point, less ``Q_defrost``.
- The indoor fan's power is averaged with the heat it delivers.
- ``Q_ref_iu_frost_free [W]`` and ``E_tot_frost_free [W]`` are the frost-free
  cycle the row was solved at.
- The room is not cooled in time during a defrost; the effect is in the mean.

.. dropdown:: COP by load, and the smallest and largest heat under frost

   The default 4 kW unit against a 20 °C room:

   .. list-table:: System COP under frost, by load (84 % relative humidity), wet outdoor coil
      :name: ashp-frost-load-cop
      :class: fan-flow-cop
      :header-rows: 1
      :widths: 28 18 18 18 18

      * - Request
        - 2 °C
        - 0 °C
        - −7 °C
        - −15 °C
      * - 3 kW
        - 4.00
        - 3.83
        - 3.30
        - 2.77
      * - 2 kW
        - 4.31
        - 4.14
        - 3.62
        - 3.08
      * - 2 kW, ``coil_temperature="correlation"``
        - 4.09
        - 3.96
        - 3.55
        - 3.07
      * - 1 kW
        - 3.86
        - 3.73
        - 3.37
        - 2.97
      * - 0.5 kW
        - off
        - off
        - off
        - off
      * - ``T_frost_coil [°C]`` at 3 kW
        - −3.50
        - −5.50
        - −12.53
        - −20.50
      * - ``T_frost_coil [°C]`` at 1 kW
        - −3.50
        - −5.50
        - −12.50
        - −20.50

   A 0.5 kW request has no operating point at any of the four temperatures, so
   the unit is off for it (:mod:`tmhp.min_capacity`). The least heat the search
   finds the compressor to deliver at its speed floor, as the mean over its own
   frost (``Q_min [W]``), is 0.84, 0.79, 0.65 and 0.51 kW at 2, 0, −7 and
   −15 °C.

   A unit running at its capacity ceiling frosts, whatever was asked, at the
   evaporating temperature of the ceiling machine by default, and at the
   estimated coil temperature with ``DefrostModel(coil_temperature="correlation")``.
   :meth:`~tmhp.AirSourceHeatPump.max_capacity` reports that ceiling
   (``Q_max [W]``, with the frost-free one as ``Q_max_frost_free [W]`` and its
   coil as ``T_frost_coil [°C]``): at 2 °C a mean of 5.91 kW from a frost-free
   7.47 kW, the coil at −6.43 °C; with the estimated coil temperature, −6.95 °C,
   a mean of 5.88 kW.

.. _ashpb-frost:

ASHPB: charging a tank under frost
----------------------------------

- ``Q_ref_tank [W]`` is the mean heat that reaches the tank: the request, unless
  the larger duty ``(Q_ref_tank + Q_defrost) / frost_capacity_factor`` runs into
  the compressor's speed ceiling or the operating envelope
  (``capacity_clamped == "max"``). The ceiling is then that of the operating point
  at the limit, with its own frost.
- ``Q_ref_tank_frost_free [W]`` and ``E_tot_frost_free [W]`` are the duty and the
  electricity of the frost-free cycle. A request whose frost-free duty has no
  operating point is the off row; its ``Q_min [W]`` is the least heat the
  search found at the minimum speed, as a mean under frost (a diagnostic).
- In a dynamic step the thermostat asks for ``hp_capacity`` and the running cycle
  is that mean, searched the same way; ``E_defrost [W]`` and ``Q_defrost [W]`` are
  step averages like the other rates.
- The condenser approach, the discharge temperature and the envelope checks are
  those of the frost-free cycle at the larger duty, not of a coil with frost on it.

.. dropdown:: The ASHPB at 8 kW, with and without frost

   The default 15 kW unit delivering 8 kW to a 45 °C tank at 84 % relative
   humidity (``defrost=False`` is the frost-free cycle; all with the wet outdoor
   coil, :ref:`ashpb-wet-outdoor-coil`):

   .. list-table:: The default 15 kW unit delivering 8 kW to a 45 °C tank
       :name: ashpb-frost-example
       :class: fan-flow-cop stack-term
       :header-rows: 1
       :widths: 30 12 12 12 12 12 12

       * - Outdoor air
         - 7 °C
         - 4 °C
         - 2 °C
         - 0 °C
         - −7 °C
         - −15 °C
       * - System COP, frost-free
         - 3.43
         - 3.26
         - 3.14
         - 3.03
         - 2.67
         - 2.29
       * - System COP, with frost and defrost
         - 3.43
         - 2.87
         - 2.77
         - 2.67
         - 2.37
         - 2.05
       * - System COP, ``coil_temperature="correlation"``
         - 3.43
         - 2.71
         - 2.63
         - 2.56
         - 2.33
         - 2.04
       * - ``defrost_fraction [-]``
         - 0
         - 0.058
         - 0.056
         - 0.052
         - 0.032
         - 0.017
       * - ``T_ref_evap_sat [°C]``, frost-free
         - 1.50
         - −1.50
         - −3.50
         - −5.50
         - −12.50
         - −20.50
       * - ``T_ref_evap_sat [°C]``, with frost (``T_frost_coil``)
         - 1.50
         - −1.50
         - −3.50
         - −5.50
         - −12.50
         - −20.50
       * - Estimated coil temperature [°C]
         - —
         - −5.31
         - −6.95
         - −8.59
         - −14.33
         - −20.89

   With frost the unit runs a frost-free duty of about 9.7 kW to deliver the mean
   8 kW. Between 0 and 4 °C its outdoor fan then takes more power than in the
   frost-free 8 kW cycle, although both evaporate 5.5 K below the outdoor air, the
   smallest approach the superheat admits (:ref:`fixed-superheat`). The estimated coil
   temperature is 3.1 to 3.8 K colder than
   the evaporating temperature between 0 and 4 °C, and a coil that cold collects much
   more frost; at −15 °C the two are within 1 K.

   At 4 kW the coil evaporates at the same −3.50 °C at 2 °C and frosts as much: the COP
   is 2.39 with frost and 2.61 frost-free (:ref:`part load <ashp-frost-load>`). Frost
   also lowers what the unit can deliver: at A2 against a 35 °C tank the default unit
   reaches its speed ceiling at a frost-free 28.7 kW, a mean of 22.4 kW, which is what a
   25 kW request receives.

.. dropdown:: Charging on the condensing limit

   A dynamic step can charge on the condensing limit past the envelope stop
   (``condensing_limit_control="reduce_duty"``, the default). Over that stretch the duty
   falls along a line in the tank temperature (:ref:`reduced-duty-charging`), and the
   line is straight only with one frost state.
   So the line holds one frost correction and one defrost heat over the whole stretch;
   the stretch's own cycles are solved with their own frost.

.. _ashp-frost-dry:

Dry air
=======

The frosted-coil multipliers 0.875 and 0.954 apply whenever the outdoor air is
below the limit, whatever its humidity, as in EnergyPlus. They are the fractions
of capacity and power that a coil keeps, on average, with the frost it carries
between two defrosts; the rest, 12.5 % and 4.6 %, are the fixed losses. The
conditions of a catalogue rating are humid (EN 14511 puts the wet bulb 1 K below
the dry bulb: 84 % at 2 °C, 75 % at −7 °C).

At −5 °C and 50 % relative humidity the air cannot deposit on the coil of the
default ASHP delivering 3 kW: its frost point, −12.9 °C, is below the coil at
−12.1 °C. The correction still applies its COP multiplier of 0.917, with a defrost
time of 0.01 % of the runtime. The cycle then runs at the larger frost-free duty
that mean needs, so the system COP falls further: 3.52 against 3.99 frost-free.

``DefrostModel(frost_point_band_K=3.0)`` ends the correction where the frost does.
Air whose frost point is at or below the coil is not corrected, and the unit above
draws the frost-free figure. The fixed losses grow linearly to their full size as
the frost point rises 3 K above the coil (:mod:`tmhp.defrost`, *Options*). With a
band a coil at or above 0 °C is not corrected either, so the result can step where
the coil crosses 0 °C in air whose frost point is above it.

The correction is that of a demand defrost. A unit that defrosts on a timer loses
more in dry air than this model says, with or without the band.

.. _ashp-frost-band:

How much the band matters
-------------------------

The width of the frost-point band is an input without a measurement behind it.
The study of it (``validation/frost_band_sensitivity/``) evaluates the frost model
alone at the estimated coil temperature, with the step at 5 °C spread over 3 K.
The band changes the multipliers only where the frost point of the air is within
its width of the coil: air drier than a rating condition, and humid air colder
than about −20 °C.

.. chart:: xy-chart
   :data: frost-band
   :name: ashp-frost-band-figure
   :alt: COP and capacity multipliers of the frost adjustment over the outdoor temperature at four humidities, for a frost-point band of 0, 3 and 6 K and without one. At 70 % and −15 °C the COP multiplier is 0.909 without a band and with 0 K, 0.935 with 3 K and 0.963 with 6 K. At 100 % the curves nearly coincide down to −20 °C.

   The multipliers of the study, with the estimated coil temperature and the
   transition between 2 and 5 °C. Without a band the fixed losses stay in air that
   deposits nothing; a band of zero switches them at the frost point; 3 K and 6 K
   spread that step over the band.

In air as humid as a test room (85 % and more) down to −20 °C, bands of 0 K and
3 K give the same figures, and a band of 6 K differs from them by at most 0.04 in
the COP multiplier. On the whole grid, −30 to 5 °C and 30 to 100 %, the largest
difference from 3 K is 0.08, with a band of 0 K at −18 °C and 60 %: there a band
of zero switches the whole fixed loss on at the frost point.

.. dropdown:: The multipliers as tables

   .. list-table:: COP multiplier at the estimated coil temperature with a frost-point band of 0 / 3 / 6 K
      :name: ashp-frost-band-cop
      :class: fan-flow-cop
      :header-rows: 1
      :widths: 11 22 22 22 22

      * - Outdoor
        - 60 %
        - 70 %
        - 85 %
        - 100 %
      * - 2 °C
        - 0.884 / 0.896 / 0.931
        - 0.858 / 0.858 / 0.880
        - 0.821 / 0.821 / 0.821
        - 0.787 / 0.787 / 0.787
      * - −5 °C
        - 0.902 / 0.935 / 0.960
        - 0.887 / 0.887 / 0.920
        - 0.864 / 0.864 / 0.867
        - 0.842 / 0.842 / 0.842
      * - −10 °C
        - 0.911 / 0.962 / 0.978
        - 0.900 / 0.905 / 0.945
        - 0.885 / 0.885 / 0.900
        - 0.870 / 0.870 / 0.870
      * - −15 °C
        - 0.915 / 0.986 / 0.992
        - 0.909 / 0.935 / 0.963
        - 0.899 / 0.899 / 0.925
        - 0.889 / 0.889 / 0.891
      * - −20 °C
        - 1.000 / 1.000 / 1.000
        - 0.914 / 0.961 / 0.979
        - 0.907 / 0.907 / 0.945
        - 0.901 / 0.901 / 0.915
      * - −25 °C
        - 1.000 / 1.000 / 1.000
        - 0.916 / 0.984 / 0.991
        - 0.912 / 0.927 / 0.962
        - 0.908 / 0.908 / 0.936
      * - −30 °C
        - 1.000 / 1.000 / 1.000
        - 1.000 / 1.000 / 1.000
        - 0.915 / 0.954 / 0.976
        - 0.913 / 0.913 / 0.952

   .. list-table:: Capacity multiplier at the estimated coil temperature with a frost-point band of 0 / 3 / 6 K
      :name: ashp-frost-band-capacity
      :class: fan-flow-cop
      :header-rows: 1
      :widths: 11 22 22 22 22

      * - Outdoor
        - 60 %
        - 70 %
        - 85 %
        - 100 %
      * - 2 °C
        - 0.845 / 0.862 / 0.914
        - 0.821 / 0.821 / 0.852
        - 0.787 / 0.787 / 0.787
        - 0.756 / 0.756 / 0.756
      * - −5 °C
        - 0.861 / 0.909 / 0.947
        - 0.847 / 0.847 / 0.896
        - 0.826 / 0.826 / 0.830
        - 0.807 / 0.807 / 0.807
      * - −10 °C
        - 0.869 / 0.945 / 0.969
        - 0.860 / 0.866 / 0.924
        - 0.846 / 0.846 / 0.866
        - 0.832 / 0.832 / 0.832
      * - −15 °C
        - 0.873 / 0.979 / 0.988
        - 0.867 / 0.905 / 0.948
        - 0.858 / 0.858 / 0.896
        - 0.849 / 0.849 / 0.852
      * - −20 °C
        - 1.000 / 1.000 / 1.000
        - 0.872 / 0.941 / 0.969
        - 0.866 / 0.866 / 0.922
        - 0.860 / 0.860 / 0.881
      * - −25 °C
        - 1.000 / 1.000 / 1.000
        - 0.874 / 0.975 / 0.987
        - 0.871 / 0.892 / 0.944
        - 0.867 / 0.867 / 0.906
      * - −30 °C
        - 1.000 / 1.000 / 1.000
        - 1.000 / 1.000 / 1.000
        - 0.873 / 0.930 / 0.964
        - 0.871 / 0.871 / 0.929

.. dropdown:: The band over a heating season

   Over a heating season the band matters less than these tables suggest: a
   part-loaded coil, at the evaporating temperature of its operating point, is
   warmer than the estimated coil temperature above about −17 °C outdoor, and where the
   weather file's dew point is taken at its word most cold hours are humid ones. The
   season below is the model's, with the correction at the evaporating temperature, run
   with each band; the default has none (the column *No band*), and every setting is
   compared with a band of 3 K.

   The season is that of the default 4 kW ASHP heating a 20 °C room in three
   cold climates of the United States. The load, counted at the indoor coil, is
   a straight line from nothing at 16 °C outdoor to the nameplate capacity at
   the site's 99.6 % heating design temperature. Each hour of the typical year
   (NREL TMY3) is taken at its own temperature and humidity, in bins of 1 K and
   5 %.

   A load below the least duty the unit runs at is met by cycling. The model
   does not cycle and leaves the unit off for such a load
   (:mod:`tmhp.min_capacity`), so the study adds the cycling itself. The unit
   runs at its floor, just above the least duty the model reports for the hour
   (``Q_min [W]``, at the minimum compressor speed), for the capacity ratio ``CR``
   of the hour, which is the load over the heat delivered there. Its mean power is
   ``CR`` times the power at the floor, divided by the part-load factor
   ``PLF = 1 − C_d(1 − CR)``. The degradation coefficient ``C_d`` stands for the
   loss at every start. The table takes 0.25, the default for heating with a
   variable-speed unit in the United States test procedure
   (`81 FR 36992
   <https://www.federalregister.gov/documents/2016/06/08/2016-12592/energy-conservation-program-test-procedures-for-central-air-conditioners-and-heat-pumps>`_),
   and shows the seasonal COP without that loss, ``C_d = 0``, beside it. With a
   band of 3 K the loads met by cycling are 17 % (Denver), 17 % (Helena) and 10 %
   (Fairbanks) of the season's.

   Resistance heat makes up what the unit does not deliver for any other reason. That is
   at most 2.5 % of the season's load in Fairbanks and below 0.1 % in Denver and Helena.
   With 3 K and the dew-point reading, in Fairbanks the discharge limit begins to hold the
   unit (R32) below the load at −27 °C and stops it at −38 °C, the coldest hours of the
   year, and resistance heat carries 8 % of the load below −20 °C.

   The humidity of such a file can be read in
   two ways that are far apart in cold air, and its two columns do not settle
   which is meant, so the season is computed for both: from the dew point, taken
   as one over liquid water (the meteorological convention) and converted to the
   model's humidity over ice, and from the relative-humidity column as it is.
   Below −20 °C in Fairbanks 82 % of the hours are at 85 % or more under the
   first reading and 7 % under the second.

   .. list-table:: Electricity of a heating season against a band of 3 K, with C_d = 0.25 except where noted (humidity read from the dew point / from the relative-humidity column)
      :name: ashp-frost-season-energy
      :class: stack-narrow stack-term
      :header-rows: 1
      :widths: 20 13 13 17 13 12 12

      * - Site (ASHRAE 169 zone)
        - Heating hours (below −10 °C)
        - Seasonal COP, 3 K
        - Seasonal COP, 3 K, C_d = 0
        - No band (%)
        - 0 K (%)
        - 6 K (%)
      * - Denver, CO (5B, cool and dry)
        - 5,509 (117)
        - 3.72 / 3.75
        - 3.80 / 3.83
        - +2.9 / +3.5
        - +0.8 / +0.8
        - −1.2 / −1.4
      * - Helena, MT (6B, cold and dry)
        - 6,624 (459)
        - 3.46 / 3.50
        - 3.54 / 3.58
        - +1.4 / +2.1
        - +0.7 / +1.1
        - −1.6 / −1.9
      * - Fairbanks, AK (8, subarctic)
        - 7,441 (2,926)
        - 2.72 / 2.77
        - 2.76 / 2.81
        - +1.4 / +2.5
        - +0.9 / +1.3
        - −1.4 / −3.0

   Within a site and a reading, a band of 0 or 6 K moves a season's electricity
   by −3.0 to +1.3 % against 3 K, and dropping the band (the fixed losses
   in any air below 5 °C, the default) by +1.4 to +3.5 %. The default is
   the most pessimistic of the four settings at every site and reading. The
   reading of the weather file's humidity moves it by as much: 0.8 % (Denver),
   1.0 % (Helena) and 1.8 % (Fairbanks) with 3 K.

   The loss at the starts lowers the seasonal COP by up to 0.08 and changes the
   effect of a band by at most 0.1 percentage points. The operating point the unit
   cycles at matters more. At its floor the unit runs in most hours with its indoor
   fan turned down, at a lower COP than with more air at the same compressor speed
   (:doc:`/validation/part-load`), so the electricity of the cycling hours is on the
   high side. With the duty raised from there in steps of 2 % for as long as the COP
   rises and the speed stays within 5 %, cycling at the last point instead would raise
   the seasonal COP by about 0.1 in Fairbanks and by 0.3 to 0.4 in Denver and Helena, and
   change the effect of a band by less than 0.4 percentage points.

   The least duty the model reports is not always the least one the unit runs at. In
   some hours the unit still runs at a duty up to 5 % smaller, with less indoor air and a
   lower COP. Cycling at that duty instead would lower the seasonal COP by 0.01 to 0.05.

.. dropdown:: What the literature says about the band

   No measurement of capacity or COP against
   the excess of the frost point over a known coil temperature was found, so 3 K
   stays an assumption; what was found bears on where frosting begins. The
   frosting map of Zhu et al. (2015, *Applied Thermal Engineering* 90, 782–791)
   draws its condensing line, above which frost can form below 6 °C, at a
   relative humidity of 40 to 57.8 % (as reported by Zhang et al. 2018,
   *Energies* 11, 2642); the frost point reaches the estimated coil temperature at
   48 % at 0 °C. The map grades the frosting region into mild, moderate and
   severe zones and gives no loss of capacity or COP across them. One
   variable-frequency vapour-injection unit in a severe cold region had a
   critical humidity of 80.60 % at 1 °C and 62.75 % at −26.5 °C, which its
   authors relate to the heating load (Wei et al. 2020, *Renewable Energy* 161,
   184–199; abstract only). And a ductless unit monitored in Fairbanks spent 8 to
   15 % of the heating run time defrosting in the temperature bins from −17.5 to
   −32.5 °C under its factory control, which also defrosts on a timer, while its
   authors saw it defrost before any significant frost had built up in their
   example below −20 °C (Munk et al. 2026, *Energies* 19, 733, Table 4 and
   Figure 1).

.. _frost-energyplus:

What differs from EnergyPlus
============================

- **Coil temperature.** It is the evaporating temperature of the operating point,
  not the estimate from the outdoor air (:ref:`ashp-frost-coil`).
- **A coil at or above 0 °C.** At the evaporating temperature the correction goes
  on there; EnergyPlus does not correct such a coil.
- **Defrost power.** EnergyPlus asks for a curve of defrost power. Here the
  compressor draws the same power while it defrosts as while it heats, so no curve
  has to be entered.
- **Outdoor humidity.** It is an input with a default, where EnergyPlus takes it
  from the weather file.

The onset at 5 °C is EnergyPlus' switch, a setting of the defrost controller and
not the temperature at which a coil frosts over. The COP of the default ASHP at
nameplate capacity steps from 3.74 to 4.88 between 5.0 and 5.5 °C.
``DefrostModel(transition_K=3)`` spreads the switch over the 3 K below it: the row
is then the mean of a unit that frosts for a share of the runtime, rising linearly
from nothing at 5 °C to all of it at 2 °C, and runs frost-free for the rest.
