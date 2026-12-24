============
ASHPB parity
============

With the default inputs and compressor maps, the COP of the ten ASHPB
(air-to-water) units lies 1.1 % above their catalogues on average, with a mean
absolute error of 6.3 %. The bias changes sign with the outdoor temperature: low
where the coil frosts, high in warm air.

.. chart:: xy-chart
    :data: parity-ashpb
    :name: parity-ashpb-chart
    :alt: COP bias of the ASHPB points against the outdoor temperature. For all units the mean is −6.9 % at −15 °C, −2.8 % at −7 °C, −2.0 % at 2 °C, +2.2 % at 7 °C and +9.6 % at 25 °C. Without the frost adjustment it is +19.4 % at 2 °C. A switch shows the units with and without injection.

    Each dot is one catalogue point. The lines are the means at the outdoor
    temperatures at which nearly all units are rated. The dashed line is the same
    points without the frost and defrost adjustment.

- **Low where the frost and defrost adjustment applies**
  (:ref:`ashpb-frost`). Without the adjustment the same rows run high.
- **High in warm air.** The outdoor coil is wet
  (:ref:`ashpb-wet-outdoor-coil`), and every row is run at the default relative
  humidity of 0.84, since the catalogues state none. At +25 °C that air holds
  three times the water it holds at +7 °C, and the latent heat it gives up on the
  coil raises the evaporating temperature and the COP.
- **The machines with injection run lower than the others in the cold**: −9.8 %
  against −5.0 % at −15 °C. The single-stage cycle does not represent the
  injection.

Read each result with the properties of the compressor maps in
:ref:`validation-reading-the-residuals`.

.. dropdown:: The bias in figures, and what the adjustment follows

    The bias is +5.8 % over the 63 points at +7 °C outdoor and above, where the
    coil does not frost, −2.0 % at +2 °C, −2.8 % at −7 °C and −6.4 % below
    −7 °C. The machines without injection run +7.5 % frost-free, −1.6 % at
    +2 °C, −0.7 % at −7 °C and −5.0 % below −7 °C. The machines with injection
    run +2.9 %, −2.5 %, −5.7 % and −8.2 % in the same four groups. The frost-free
    figure is +2.2 % at +7 °C but +9.6 % over the 27 points at +25 °C and +20.4 %
    over the three at +16 °C.

    The adjustment is evaluated at the evaporating temperature of each operating
    point (:ref:`the coil temperature <ashp-frost-coil>`), which follows the load
    on the coil. These catalogues are rated at or near full load, so what the load
    changes shows in the part-load trajectory of :doc:`part-load` and
    :doc:`compressor-maps`.


Points that are not evaluated
=============================

**24 ASHPB points are not evaluated: on 17 the model falls short of the published
duty by more than 1 %** (``capacity_short``), **and on 7 it does not run.** The COP
of a short point belongs to a smaller operating point and is not compared with the
catalogue's full-load COP.

- Three short points run at the 120 rev/s speed ceiling and deliver 96 to 98 % of
  the duty: WH-WXG16 at −15 °C outdoor, at 45, 55 and 65 °C leaving water. All
  three meet the published duty with the frost and defrost adjustment switched off:
  the mean over frosting and defrost needs a larger frost-free duty than the ceiling
  allows.
- Ten are held at 57 to 85 % of the duty by the discharge-temperature limit
  (``capacity_binding == "discharge_temperature"``): the three WH-MXC units at
  −15 °C outdoor with 45 °C leaving water and at −7 °C with 55 and 60 °C, and the
  Samsung unit at −10 °C with 50 °C.
- The other four are the Samsung unit at 65 °C leaving water, held at 77 to 88 %
  of the duty by the 65 °C condensing limit of R32
  (``capacity_binding == "condensing_temperature"``).
- Of the seven points that do not run, six are the three WH-MXC units at −15 °C
  outdoor with 55 and 60 °C leaving water, above ``T_dis_max`` at every duty the
  search tries, and one is the Samsung unit at −10 °C with 65 °C, which condenses
  above the limit from about 78 % of the published duty up and discharges above
  ``T_dis_max`` at every smaller duty the search tries. All seven report
  ``discharge_temp_above_max``.

Every scored ASHPB point runs with the suction dry at the set superheat
(``dT_ref_superheat [K]``), the default. :ref:`suction-cooling-option` gives the
same points with ``x_suction_min=0.9``.


Each unit
=========

The ASHPB headline by unit, with the compressor each catalogue publishes
(``compressor_type``, ``injection``; :doc:`/contributing/adding-a-catalogue`).
Every unit runs on the same maps:

.. list-table::
    :header-rows: 1
    :widths: 28 12 12 12 11 12 13

    * - Unit
      - COP MAPE
      - Bias
      - Evaluated
      - Refrigerant
      - Compressor
      - Injection
    * - WH-MXC09J3E8
      - 6.4 %
      - −4.0 %
      - 10 / 15
      - R32
      - rotary
      - none
    * - WH-MXC12J9E8
      - 4.6 %
      - +1.4 %
      - 10 / 15
      - R32
      - rotary
      - none
    * - WH-MXC16J9E8
      - 12.5 %
      - +12.5 %
      - 10 / 15
      - R32
      - rotary
      - none
    * - WH-UQ09HE8
      - 3.9 %
      - −2.9 %
      - 15 / 15
      - R410A
      - rotary
      - none
    * - WH-UQ12HE8
      - 4.5 %
      - +1.4 %
      - 15 / 15
      - R410A
      - rotary
      - none
    * - WH-UQ16HE8
      - 8.9 %
      - +7.3 %
      - 18 / 18
      - R410A
      - rotary
      - none
    * - WH-WXG09ME8
      - 9.4 %
      - −5.5 %
      - 15 / 15
      - R290
      - scroll
      - vapor
    * - WH-WXG12ME8
      - 4.1 %
      - −1.9 %
      - 15 / 15
      - R290
      - scroll
      - vapor
    * - WH-WXG16ME8
      - 5.1 %
      - +4.9 %
      - 12 / 15
      - R290
      - scroll
      - vapor
    * - Samsung EHS Mono HT Quiet R32 14 kW
      - 3.4 %
      - −1.5 %
      - 9 / 15
      - R32
      - scroll
      - flash

No validation machine has a scroll without injection, the compressor the
maps describe: the four scrolls of the set have vapour or flash injection,
which the single-stage cycle does not represent, and the six others are
rotaries.

**One unit stands out, and its catalogue explains it.** The 16 kW R32 unit runs
+12.5 % optimistic where the set runs +1.1 % (its 9 and 12 kW siblings −4.0 and
+1.4 %). At every one of the fifteen conditions, the 16 kW machine's *published*
COP is 7.1 to 21.6 % below the 9 kW machine's from the same product line. The
model treats the three units as near-identical machines at different sizes,
which is what a rule per kilowatt says. **The limitation is therefore the
scaling with capacity itself**, and the Fujitsu offset has the same cause
(:ref:`ASHP parity <validation-ashp-offset>`): the defaults do not know that a
manufacturer's 16 kW model is built to a different cost target than its 9 kW
model.

.. dropdown:: The published COP of the three sizes

    The manufacturer's own data says the largest is 15 % worse on average over the
    fifteen conditions. Three of them, against the 9 kW machine's from the same
    product line:

    .. list-table::
        :header-rows: 1
        :widths: 26 18 18 18 20

        * - Condition
          - 9 kW
          - 12 kW
          - 16 kW
          - 16 kW / 9 kW
        * - −7 °C / 45 °C
          - 2.54
          - 2.39
          - 2.04
          - 0.80
        * - +2 °C / 55 °C
          - 2.54
          - 2.42
          - 2.07
          - 0.81
        * - +25 °C / 45 °C
          - 5.99
          - 5.71
          - 5.00
          - 0.83

    Neither published input of the 16 kW unit explains its bias: substituting its
    12 kW sibling's rated airflow moves the bias by 1.4 points, and replacing its
    published displacement with the library default by 2.2 points (the same 10 of the
    15 points evaluated in each run).

**The Samsung high-temperature unit is outside the model boundary.** Its
catalogue names a scroll compressor with flash injection, which the single-stage
cycle does not model, and it publishes no displacement. It is reported in the
injection row of the :ref:`group figures <validation-group-headlines>`, stated
rather than corrected for.


.. _capacity-ashpb:

Capacity
========

Averaged over all points, the units deliver 93.20 % of the published duty.
Compressor speed binds three of the ASHPB points, the discharge-temperature
limit binds ten, and the condensing temperature limit binds four. The seven
points that do not run count as a ratio of 0.

.. dropdown:: Capacity scores and the probe for the maximum

    :ref:`How capacity is scored <validation-capacity-ratio>` defines the ratio and
    the columns.

    .. list-table::
        :header-rows: 1

        * - Model class
          - Scope
          - Short points
          - Mean ratio
          - Minimum ratio
          - Ceilings (mean headroom)
          - Lower bounds
          - No estimate
        * - ASHPB
          - Scored
          - 17 / 153
          - 93.20 %
          - 0.00 %
          - 58 (119.05 %)
          - 84 (150 %)
          - 11

    For the headroom, the probe requests 1.5 times the published duty at the
    same outdoor temperature, entering water temperature and water flow. The
    multiplier allows the probe to reach limits above the published duty with a
    bounded overload request. Meeting the overload within the relative
    validation tolerance of 10⁻⁶ establishes a lower bound at the requested
    multiplier (150 % headroom). A smaller return beyond that tolerance gives a
    ceiling. If the probe returns a lower duty than the ordinary solve within
    the same tolerance, the probe records the duty from the ordinary solve. A
    larger drop or a failed probe leaves the estimate missing.


Citations
=========

- Jo, H. & Choi, W. *"Thermodynamic Modeling of Refrigerant Cycle in an
  Air-Source Heat Pump Boiler and Performance Validation"*, KJACR (2026, in
  press).
- Samsung Electronics, *EHS Mono HT Quiet R32 Technical Data Book* (2024).
- Panasonic, *Aquarea WH-MXC / WH-WXG / WH-UQ service manuals and compressor
  catalogues* (2025).

Full provenance, with checksums, is in ``validation/registry/sources.yaml``.
