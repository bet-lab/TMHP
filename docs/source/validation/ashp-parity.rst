===========
ASHP parity
===========

With the default inputs and compressor maps, the COP of the five Daikin units
runs 4.5 % below their catalogues on average, in heating more than in cooling. The
two Fujitsu units run high: their bias is +19.5 % (all 244).

.. chart:: xy-chart
    :data: parity-ashp
    :name: parity-ashp-chart
    :alt: COP bias of the Daikin points against the outdoor temperature. In heating the mean is +3.6 % at −15 °C, −8.1 % at −10 °C, −10.2 % at 0 °C and −4.5 % at 6 °C, and without the frost adjustment it is +17.1 % at −15 °C and +10.2 % at 0 °C. In cooling it stays between −5.5 and −0.4 % from 20 to 40 °C.

    The 360 points of the five Daikin units: each dot is one point, the lines are
    the means. The dashed line is the same heating points without the frost and
    defrost adjustment.

- **Daikin cooling runs low at every outdoor temperature**, from −0.4 % at
  20 °C to −5.5 % at 40 °C outdoor. Each row is run at the indoor wet bulb its
  catalogue prints, so the coil removes water. A dry indoor coil is at −12.8 %
  where this one is at −3.1 % over the same rows (:doc:`indoor-coil`).
- **The cooling error follows the latent load.** The rows with the least latent
  load (sensible heat ratio 0.95 or above, 25 rows) run −15.5 %, and those with
  the most latent load (below 0.75, 79 rows) +7.0 % (②).
- **Daikin heating runs low at every outdoor temperature but the coldest.** The
  frost and defrost adjustment (:ref:`ASHP frost and defrost <ashp-frost>`) acts
  at 0 °C and below. Without it the same rows run high.
- **The points divide by unit more than by condition.** At 0 °C the two smallest
  units run 19 to 25 % low and the three larger ones 2 to 5 % low, though the
  adjustment acts on all five. At the cooling rating point the three smallest
  units, with the highest nameplate EER, sit 6 to 16 % low (①).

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

The Fujitsu offset is large in heating, where 95 of the 100 Fujitsu heating
points run high. Comparing each machine at its own **nominal** rating point,
without a forced maximum output, separates three causes. The first two are
properties of the defaults, the third is one of the source document.

**① Residual hardware efficiency (about 20 points at the heating rating point).**
At the nominal heating rating point Daikin lands between −5 and 0 % and Fujitsu
at +19 to +20 %; at the cooling rating point Daikin spans −16 to +12 %, falling
with nameplate EER, and Fujitsu +20 to +32 %. The two product lines are built to
different efficiency targets, and a rule written per kilowatt cannot tell which
one it is looking at.

**② The size of the indoor coil, cooling half.** The bias of the 180 cooling
points correlates with their sensible heat ratio at *r* = −0.92: the more latent
load, the higher the model's COP against the catalogue's. On the wettest rows the
model's coil removes less water than the published one (a ratio of 0.74 against
0.67). It runs warmer, which lowers the lift. The default indoor conductance is
proportional to the nameplate, and the published ratios say that that of these
units is not: with the conductance they imply, the spread of the unit biases
narrows from 26.1 to 15.3 points (:doc:`indoor-coil`). Dehumidification raises the
two Fujitsu units as well: from the dry coil to the wet one they go from +0.4 %
to +4.0 % and from +8.5 % to +14.4 %.

**③ Maximum-capacity tables, heating half.** Fujitsu's heating grid is
published at maximum capacity, with the compressor pinned at full speed
where its efficiency is worst. The harness asks for that same duty and the
model meets it well below its speed ceiling (median 71 and 74 rev/s of
120). Because the two operating points differ, the comparison flatters
the model.

.. dropdown:: Where each machine sits in the measured band of coils

    Backing the conductance out of each machine's own rating point — "if the
    whole residual were conductance, how much would it be?" — places each one
    against a population of coils. The population is 1,414 component coils
    rated under EN 328 and ENV 327, and the implied conductance is written as
    a ``Q/x`` rule per watt of nameplate; the default itself is a leaving-end
    approach temperature (:doc:`defaults`). The back-out is regenerated with
    the model.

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
          - Q/2.7
          - **outside** (high end)
        * - FTXM42A / RXM42A
          - 4.20
          - Q/4.8
          - inside
        * - FTXM50A / RXM50A
          - 3.68
          - Q/7.4
          - **outside** (low end)
        * - ASUH09LPAS
          - 3.67
          - Q/8.2
          - **outside** (low end)
        * - ASUH12LPAS
          - 3.23
          - Q/10.2
          - **outside** (low end)

    The band is **Q/3.3 to Q/7.1** at p10–p90 of 1,414 component coils, on the
    nameplate-capacity basis. The three smallest Daikin units lie beyond its high
    end: no conductance in Q/2–Q/16 closes the cooling gap of the two smallest,
    and the FTXM35A needs Q/2.7. Only the FTXM42A is inside (Q/4.8). The FTXM50A
    and the Fujitsu pair behave like machines with less coil conductance per
    kilowatt than 90 % of the population (Q/7.4, Q/8.2 and Q/10.2 against
    Q/7.08). A median default under-predicts the machines with the highest
    nameplate EER and over-predicts those with the lowest, which is the residual
    pattern above.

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
the other. The approach-temperature defaults are fixed from an archive of
machine data and a hold-out rule before the parity results are read
(:doc:`defaults`). Changing them afterwards to improve a parity plot would turn
the validation into a calibration, so the spread is reported instead. To follow a particular machine, pass
its own conductances (:doc:`defaults`).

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
    In the ASHPB set the three R-410A units sit at 3.6 to 8.8 % MAPE and the
    seven R-32 and R-290 units at 3.0 to 12.1 % (:doc:`ashpb-parity`).


What the indoor coil changes
============================

:doc:`/validation/indoor-coil` runs the cooling points with a dry indoor coil too, and
with other indoor conductances. Dehumidification brings the mean cooling bias from
−12.8 % to −3.1 %, and the units spread further apart. No conductance tested brings
every unit to its catalogue.


.. _capacity-ashp:

Capacity
========

Every ASHP point delivers its published duty, and on average the units could
deliver 187 to 194 % of it.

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
          - 360 (186.83 %)
          - 0
          - 0
        * - ASHP
          - Shown but not scored
          - 0 / 244
          - 100.00 %
          - 100.00 %
          - 244 (193.68 %)
          - 0
          - 0

    The probe for the maximum uses
    :meth:`~tmhp.air_source_heat_pump.AirSourceHeatPump.max_capacity`, for cooling
    at the room humidity of the row.

    All 360 scored ASHP points run without discharge control (8.5 % MAPE and
    −4.5 % bias).


Citations
=========

- Daikin, *RXM-A engineering data book*, EEDEN24-200.

Full provenance, with checksums, is in ``validation/registry/sources.yaml``.
