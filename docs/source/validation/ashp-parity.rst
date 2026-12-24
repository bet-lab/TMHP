===========
ASHP parity
===========

With the default inputs and compressor maps, the COP of the five Daikin units
runs 11.8 % below their catalogues on average, in cooling more than in heating. The
two Fujitsu units run high: their bias is +13.9 % (all 244).

.. chart:: xy-chart
    :data: parity-ashp
    :name: parity-ashp-chart
    :alt: COP bias of the Daikin points against the outdoor temperature. In heating the mean is +1.8 % at −15 °C, −10.1 % at −10 °C, −12.8 % at 0 °C and −6.4 % at 6 °C, and without the frost adjustment it is +15.5 % at −15 °C and +8.2 % at 0 °C. In cooling it stays between −16.7 and −14.7 % from 20 to 40 °C.

    The 360 points of the five Daikin units: each dot is one point, the lines are
    the means. The dashed line is the same heating points without the frost and
    defrost adjustment.

- **Daikin cooling runs low at every outdoor temperature**, from −16.7 % at
  20 °C to −14.7 % at 40 °C outdoor. The dry indoor coil is part of the reason:
  run with the room humidity of each row, the wet coil is at −5.8 % over the same
  rows (:doc:`indoor-coil`).
- **Daikin heating runs low at every outdoor temperature but the coldest.** The
  frost and defrost adjustment (:ref:`ASHP frost and defrost <ashp-frost>`) acts
  at 0 °C and below. Without it the same rows run high.
- **The points divide by unit more than by condition.** At 0 °C the two smallest
  units run 22 to 29 % low and the three larger ones 4 to 8 % low, though the
  adjustment acts on all five. At the cooling rating point the three smallest
  units, with the highest nameplate EER, sit 15 to 20 % low (①).

**Every ASHP point is evaluated**: the 360 Daikin points are scored, and the 244
Fujitsu points are shown but not scored. No unit of the set has a scroll without
injection, the compressor the maps describe: the Fujitsu units publish a rotary
compressor and the Daikin units a swing compressor. Read each result with the
properties of those maps in :ref:`validation-reading-the-residuals`.

.. dropdown:: Outdoor humidity and load in the heating points

    The outdoor coil is wet (:ref:`ashp-wet-outdoor-coil`), and the harness gives
    no outdoor humidity, so every row is run at the default relative humidity of
    0.84. The frost adjustment is the EnergyPlus DX heating-coil model with its
    constants unchanged, evaluated at the evaporating temperature of each
    operating point (:ref:`the coil temperature <ashp-frost-coil>`), which follows
    the load on the coil. These catalogues are rated at or near full load, so what
    the load changes shows in the part-load trajectory of :doc:`part-load` and
    :doc:`compressor-maps`.

.. note::

    The ASHP COP on this page is the heat delivered to the indoor air,
    with fan heat counted once (:ref:`ASHP fan control <ashp-fan-control>`),
    over the system input; it is not the coil duty over the input
    (``Q_ref_iu / E_tot``).


.. _validation-ashp-offset:

What the offset is made of
==========================

The Fujitsu offset is large in heating, where 88 of the 100 Fujitsu heating
points run high. Comparing each machine at its own **nominal** rating point,
without a forced maximum output, separates three causes. Only the first is a
property of the defaults.

**① Residual hardware efficiency (about 20 points at the heating rating point).**
At the nominal heating rating point Daikin lands between −7 and −2 % and Fujitsu
at +16 to +17 %; at the cooling rating point Daikin spans −20 to −3 %, falling
with nameplate EER, and Fujitsu +10 to +18 %. The two product lines are built to
different efficiency targets, and a rule written per kilowatt cannot tell which
one it is looking at.

**② Dehumidification, cooling half.** The results on this page are those of the
dry indoor coil, which carries the whole published capacity as sensible heat. To
move the same total heat it has to run colder than a coil that also condenses
water, which lowers its COP. Within the Daikin set the bias of the 180 cooling
points correlates with their sensible heat ratio at *r* = −0.76. The wet coil
moves the two Fujitsu units from −1.9 % to +1.8 % and from +6.6 % to +12.6 %.

**③ Maximum-capacity tables, heating half.** Fujitsu's heating grid is
published at maximum capacity, with the compressor pinned at full speed
where its efficiency is worst. The harness asks for that same duty and the
model meets it well below its speed ceiling (median 72 and 75 rev/s of
120). Because the two operating points differ, the comparison flatters
the model.

.. dropdown:: Where each machine sits in the measured band of coils

    Backing the conductance out of each machine's own rating point — "if the
    whole residual were conductance, how much would it be?" — places each one
    against a population of coils. The population is 1,414 component coils
    rated under EN 328 and ENV 327, and the implied conductance is written as
    a ``Q/x`` rule per watt of nameplate; the default itself is a rating-point LMTD,
    ``UA = hp_capacity / LMTD``, and its 5.0 K for the outdoor coil as a condenser is
    the rule ``Q/5.0`` (:doc:`defaults`). The back-out is regenerated with the model.

    .. list-table::
        :header-rows: 1
        :widths: 34 22 22 22

        * - Unit
          - Nameplate EER
          - Implied rule
          - In the band?
        * - FTXM20A / RXM20A
          - 5.41
          - none in Q/2–Q/16
          - **outside** (high end)
        * - FTXM25A / RXM25A
          - 5.21
          - none in Q/2–Q/16
          - **outside** (high end)
        * - FTXM35A / RXM35A
          - 4.61
          - none in Q/2–Q/16
          - **outside** (high end)
        * - FTXM42A / RXM42A
          - 4.20
          - Q/2.6
          - **outside** (high end)
        * - FTXM50A / RXM50A
          - 3.68
          - Q/4.4
          - inside
        * - ASUH09LPAS
          - 3.67
          - Q/6.6
          - inside
        * - ASUH12LPAS
          - 3.23
          - Q/7.6
          - **outside** (low end)

    The band is **Q/3.3 to Q/7.1** at p10–p90 of 1,414 component coils, on the
    nameplate-capacity basis. Four of the five Daikin units lie beyond its high
    end: no conductance in Q/2–Q/16 closes the cooling gap of the three
    smallest, and the FTXM42A needs Q/2.6. Only the FTXM50A is inside (Q/4.4).
    Of the Fujitsu pair, the ASUH09LPAS is inside (Q/6.6) and the ASUH12LPAS
    behaves like a machine with less coil conductance per kilowatt than 90 % of
    the population (Q/7.6 against Q/7.08). A default near the median of the band
    (``Q/5.0``) under-predicts the most efficient machines and over-predicts the Fujitsu
    pair, which is the residual pattern above.

    .. note::

        The band must be quoted on the same basis as the rule. Component
        catalogues report conductance per unit of *coil* duty; the rule is
        written against the *nameplate*, and the two differ by ``1 + 1/EER``
        = 1.307. Carrying the median across without the band makes a default
        look better placed in its population than it is.

    .. figure:: ../_static/validation_residuals.svg
        :name: validation-residual-figure
        :alt: Three panels: the conductance back-out per machine, those machines
            placed against the 1,414-coil measured band, and model bias at each
            machine's rating point sorted by nameplate EER.
        :align: center
        :width: 100%

        Reproduce with
        ``uv run python -m validation.analysis.residual_decomposition`` and
        ``uv run python -m scripts.validation.residual_figure``.

**Why the default is not moved.** Moving the default conductance would improve
the numbers on this page for the machines at one end of the band at the cost of
the other. The rating-point LMTD defaults are the earlier approach-temperature
conductances, rounded to 0.5 K. Those were fixed from an archive of machine data
and a hold-out rule before the parity results were read (:doc:`defaults`). Changing
the defaults afterwards to improve a parity plot would turn the validation into a
calibration, so the spread is reported instead. To follow a particular machine, pass
its own rating-point LMTDs (:doc:`defaults`).

.. dropdown:: What this set of units can and cannot separate

    **The ASHPB (air-to-water) set rests mostly on published displacements; the
    ASHP set does not.** The nine Panasonic ASHPB units publish compressor
    displacement; the Samsung ASHPB unit and every ASHP unit run on the library's
    default displacement. Neither Daikin nor Fujitsu prints a displacement, and a
    search of five data books, three service manuals and two specification sheets
    found none for any of their units. So the ASHP panel is also a test of the
    library's *default* displacement rather than of a specification input.

    **Both ASHP refrigerants are present for a reason.** Daikin's
    pair-application range is entirely R-32. Without the Fujitsu R-410A units that
    panel would say nothing about whether the physics carries across working
    fluids. In the ASHP set, though, refrigerant goes with manufacturer and rating
    standard: all 360 R-32 points are Daikin's, rated to EN 14511, and all 244
    R-410A points are Fujitsu's, rated to AHRI 210/240. The ASHP panel therefore
    cannot separate a refrigerant effect in the offset above from the other two.
    In the ASHPB set the three R-410A units sit at 3.9 to 8.9 % MAPE and the
    seven R-32 and R-290 units at 3.4 to 12.5 % (:doc:`ashpb-parity`).


What the indoor coil changes
============================

:doc:`/validation/indoor-coil` runs the cooling points with the wet indoor coil and
with other indoor conductances. The wet coil brings the mean cooling bias from
−15.6 to −5.8 %, and the units spread further apart. Neither the wet coil nor
any conductance tested brings every unit to its catalogue.


.. _capacity-ashp:

Capacity
========

Every ASHP point delivers its published duty, and on average the units could
deliver 164 to 167 % of it.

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
        * - ASHP
          - Scored
          - 0 / 360
          - 100.00 %
          - 100.00 %
          - 360 (164.06 %)
          - 0
          - 0
        * - ASHP
          - Shown but not scored
          - 0 / 244
          - 100.00 %
          - 100.00 %
          - 244 (166.73 %)
          - 0
          - 0

    The probe for the maximum uses
    :meth:`~tmhp.air_source_heat_pump.AirSourceHeatPump.max_capacity`.

    Every scored ASHP point runs with the suction dry at the set superheat
    (``dT_ref_superheat [K]``), the default.


Citations
=========

- Daikin, *RXM-A engineering data book*, EEDEN24-200.

Full provenance, with checksums, is in ``validation/registry/sources.yaml``.
