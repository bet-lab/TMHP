==========
Validation
==========

Compare ASHPB (air-to-water) and ASHP (air-to-air) with 757 catalogue
operating points. 498 points are scored. 244 more, from two catalogues
rated to another standard, are shown but not scored. 15 points are not
evaluated: on 8 the model falls short of the published capacity and on 7 it
does not run, so they have no comparable COP.

.. container:: next-steps

   :doc:`ashpb-parity`. How close each ASHPB unit comes to its catalogue,
   which points are not evaluated, and how the bias changes with the outdoor
   temperature.

   :doc:`ashp-parity`. How close the ASHP units come in cooling and heating,
   and what the offset is made of.

   :doc:`indoor-coil`. What dehumidification and the indoor conductance do to
   the cooling COP and the sensible heat ratio.

   :doc:`calibrated`. How the error changes when the compressor maps are
   calibrated to each ASHPB catalogue.

   :doc:`part-load`. Whether the COP of an inverter heat pump falls away at
   low load, in certified data and in the model.

   :doc:`defaults`. Which published document and which script each default
   value is traced to.

.. toctree::
    :hidden:

    ashpb-parity
    ashp-parity
    indoor-coil
    calibrated
    part-load
    defaults
    compressor-maps
    ground-response

Parity
======

The bias is the mean of the signed COP errors, and the mean absolute error
(MAPE) counts every error as positive. Where the two are equally large, all
points err to the same side.

.. _validation-group-headlines:

.. chart:: range-chart
    :data: parity-groups
    :name: parity-groups-chart
    :alt: COP bias and mean absolute error of each group. ASHPB +1.7 and 6.0 %, without injection +4.3 and 6.2 %, with injection −2.4 and 5.7 %. ASHP, Daikin +0.9 and 8.2 %, in cooling +1.6 and 10.4 %, in heating +0.3 and 6.0 %. ASHP, Fujitsu, not scored, +25.1 and 27.7 %.

    COP error of the default model against the catalogues. The ten ASHPB units are
    split by the injection circuit of the compressor, the five Daikin units by
    mode. The two Fujitsu units are rated to another standard and are not scored.

.. dropdown:: What each group is, with the points evaluated

    .. list-table::
        :header-rows: 1
        :widths: 30 12 12 14 32

        * - Group
          - COP MAPE
          - Bias
          - Evaluated
          - What it is
        * - ASHPB, 10 units
          - 6.0 %
          - +1.7 %
          - 138 / 153
          - Low at −15 °C, high from −10 to +16 °C; the units without injection
            run high and those with injection low
        * - ASHPB, no injection, 6 units
          - 6.2 %
          - +4.3 %
          - 84 / 93
          - Rotary compressors without injection: the machines the single-stage
            cycle represents
        * - ASHPB, injection, 4 units
          - 5.7 %
          - −2.4 %
          - 54 / 60
          - Scroll compressors with vapour or flash injection, which the
            single-stage cycle does not represent; reported, not corrected
        * - ASHP, Daikin, 5 units
          - 8.2 %
          - +0.9 %
          - 360 / 360
          - EN 14511; even on average in both modes, not unit by unit
        * - Daikin cooling
          - 10.4 %
          - +1.6 %
          - 180 / 180
          - Run at the indoor wet bulb of each row; low where the latent load is
            small, high where it is large
        * - Daikin heating
          - 6.0 %
          - +0.3 %
          - 180 / 180
          - High at −15 °C and low from −10 to 0 °C, where the frost adjustment
            acts; within 2 % at +6 and +10 °C
        * - Daikin heating at or below −7 °C
          - 7.4 %
          - +5.2 %
          - 60 / 60
          - High at −15 °C, low at −10 °C
        * - ASHP, Fujitsu, 2 units
          - 27.7 %
          - **+25.1 %**
          - 244 / 244
          - Shown but not scored: AHRI 210/240, COP boundary not stated;
            +15.7 % in cooling, +38.5 % in heating

The explorer below shows every point. Choose a unit to see its errors.

.. raw:: html

   <div id="per-unit-results">
     <div id="validation-table-mount" class="tmhp-validation" role="region" aria-label="Validation explorer" hidden>
       <div id="vt-family" role="radiogroup" aria-label="Heat pump type">
         <label><input type="radio" name="vt-family" value="all" checked>All</label>
         <label><input type="radio" name="vt-family" value="ASHP">ASHP</label>
         <label><input type="radio" name="vt-family" value="ASHPB">ASHPB</label>
       </div>
       <details class="vt-options">
         <summary id="vt-unit-summary">Unit filters</summary>
         <div class="vt-filters">
           <label for="vt-manufacturer">Manufacturer<select id="vt-manufacturer"></select></label>
           <label for="vt-refrigerant">Refrigerant<select id="vt-refrigerant"></select></label>
           <label for="vt-capacity">Rated capacity<select id="vt-capacity"></select></label>
           <button type="button" id="vt-clear">Clear unit filters</button>
         </div>
       </details>
       <div class="vt-heading">
         <label for="vt-unit">Catalogue / unit</label>
         <select id="vt-unit" aria-describedby="vt-matches"></select>
         <span id="vt-matches" role="status"></span>
       </div>
       <details class="vt-options">
         <summary id="vt-summary">Point filters and search</summary>
         <div class="vt-filters">
           <label for="vt-status">Status<select id="vt-status"></select></label>
           <label for="vt-mode">Mode<select id="vt-mode"></select></label>
           <label for="vt-source">Source air<select id="vt-source"></select></label>
           <label for="vt-search">Search<input type="search" id="vt-search" placeholder="Unit or condition"></label>
         </div>
         <button type="button" id="vt-reset">Reset point filters</button>
       </details>
       <div id="vt-count" role="status"></div>
       <div class="vt-comparison">
         <div id="vt-plots">
           <svg id="vt-parity" role="img" aria-label="Predicted versus catalogue COP"></svg>
         </div>
         <div class="vt-inspection">
           <div id="vt-guide">
             <div class="vt-key">
               <span class="vt-water">ASHPB</span>
               <span class="vt-air">ASHP</span>
               <span class="vt-held">Shown but not scored</span>
             </div>
             <div class="vt-caption">The dashed line marks equal COP. Shading shows ±10% of catalogue COP. Select a point or table row to inspect it.</div>
           </div>
           <div id="vt-detail" aria-live="polite"></div>
         </div>
       </div>
       <div id="vt-list">
         <div class="vt-paging">
           <label for="vt-sort">Sort by</label>
           <select id="vt-sort"></select>
           <button type="button" id="vt-order">Ascending</button>
           <span id="vt-page"></span>
         </div>
         <table aria-label="Operating points">
           <thead>
             <tr>
               <th scope="col">Unit</th><th scope="col">Air / sink<br>°C</th>
               <th scope="col">COP<br>catalogue</th><th scope="col">COP<br>model</th>
               <th scope="col">Error<br>%</th>
             </tr>
           </thead>
           <tbody id="vt-results"></tbody>
         </table>
         <div class="vt-nav">
           <button type="button" id="vt-prev">Previous</button>
           <button type="button" id="vt-next">Next</button>
         </div>
       </div>
     </div>
     <div id="vt-error" role="status" hidden></div>
   </div>

.. figure:: ../_static/validation_parity.svg
    :figclass: validation-static
    :alt: Predicted against published COP for every catalogue point, split into
        ASHPB (air-to-water) and ASHP (air-to-air) panels, coloured by
        refrigerant and sized by nominal capacity, with ±10 % and ±20 % bands.
        Units shown but not scored are hollow grey rings.
    :align: center
    :width: 100%

    Predicted against published COP. Colour is refrigerant, marker size is
    nominal capacity. A model quietly tuned to one unit would show one tight
    cluster on the diagonal and the rest scattered. The statistics on each
    panel are those of the scored units; the two units shown but not scored
    are drawn as hollow grey rings.

.. dropdown:: What the catalogues cover
    :name: catalogue-coverage

    .. list-table::
        :header-rows: 1
        :widths: 30 70

        * - Dimension
          - Span
        * - Families
          - ASHPB (``AirSourceHeatPumpBoiler``), ASHP (``AirSourceHeatPump``)
        * - Refrigerants
          - R32, R410A, R290
        * - Nominal capacity
          - 2.0 – 16.0 kW, a factor of eight
        * - Manufacturers
          - Panasonic, Samsung, Daikin, Fujitsu
        * - Points
          - 757 attempted, 742 evaluated
        * - Modes
          - Heating and cooling
        * - Source temperature
          - −15 to +46.1 °C (scored units −15 to +40 °C)
        * - Sink temperature
          - 15 to 65 °C leaving water / indoor dry bulb

**Nothing here is fitted to anything here.** Every unit is run with the
library's default values, unchanged. The only per-unit inputs are values the
manufacturer publishes about the machine itself: nameplate capacity,
refrigerant and, where published, compressor displacement and rated airflow.
:doc:`defaults` states where the evidence for each default value comes from.

**A point is not evaluated** when the model delivers more than 1 % less than the
published duty: its COP then describes a different operating point. The
explorer lists these points too, and the results record ``capacity_short``. A point
that the model does not run has no COP either, and carries the reason it is off.

.. dropdown:: How capacity is scored
    :name: validation-capacity-ratio

    The capacity ratio is the duty the model delivers at the catalogue request
    divided by the published duty. The capacity score includes short points. A
    point that falls more than 1 % short contributes to the capacity score and is
    excluded from the COP score.

    The headroom is the largest duty found by a probe divided by the published
    duty. Where the probe finds the maximum, the point is a ceiling; where the
    unit meets the largest request of the probe, its headroom is a lower bound.
    Below the minimum continuous duty the model switches the unit off and reports
    ``failure_reason == "compressor_min_speed"``; no catalogue point falls below
    that minimum.

    Capacity scores are grouped by catalogue status and model class. In
    ``summary.csv``, the ``class_`` columns describe the model class and status of
    the catalogue on that row. In ``manifest.json``,
    ``capacity_by_status_and_model_class`` uses the status keys ``adopted``
    (scored) and ``hold`` (shown but not scored) for the groups present in the
    results. The tables are on :ref:`the ASHPB page <capacity-ashpb>` and
    :ref:`the ASHP page <capacity-ashp>`.


.. _validation-reading-the-residuals:

Reading the residuals
=====================

There is no single headline number. The two families answer different questions,
and the set mixes rating standards (EN 14511 and AHRI 210/240) that define COP
differently, so each family is reported on its own.

Every unit runs on the same default compressor maps,
``ossorio-r290-2027-01-01``, inside the compressor operating envelope
(:doc:`/results/operating-limits`). Read every figure above and on the parity
pages with three properties of those maps:

- **They are one compressor's**, an R290 scroll, whatever the refrigerant and the
  compressor of the unit (:doc:`compressor-maps`). To model a particular
  machine, calibrate the maps to its data (:func:`tmhp.calibrate_compressor`).
  No figure on this page, on :doc:`ashpb-parity` or on :doc:`ashp-parity` is
  calibrated; :ref:`validation-calibrated-parity` calibrates the maps for the
  ASHPB units.
- **Outside their data they are followed as they are.** The data cover 30 to
  110 rev/s and a hull in pressure ratio and evaporating temperature; outside
  it the result carries ``efficiency_extrapolated``.
- **The electrical input is taken at the inverter input.** The maps are
  fitted on the power of compressor and inverter together; there is no
  separate drive model.


Scope
=====

.. admonition:: What has and has not been benchmarked
    :class: note

    ASHPB (``AirSourceHeatPumpBoiler``) and ASHP (``AirSourceHeatPump``) are
    benchmarked against manufacturer catalogues here. The ground-source and
    water-source families, GSHPB
    (:class:`~tmhp.ground_source_heat_pump_boiler.GroundSourceHeatPumpBoiler`),
    WSHPB
    (:class:`~tmhp.water_source_heat_pump_boiler.WaterSourceHeatPumpBoiler`),
    GSHP (:class:`~tmhp.ground_source_heat_pump.GroundSourceHeatPump`) and the
    subsystem-augmented variants, share the same refrigerant-cycle core. The
    test suite only checks that the three base models solve a representative
    operating point (``tests/test_models_smoke.py``: one tank-heating point for
    each boiler, a heating and a cooling point for the ground-source unit; each
    must converge and deliver the requested duty). That shows they run, not that
    their numbers are right: none has been compared against unit-specific data.
    Their liquid-coupled faces take the rating-point LMTDs of the coaxial and
    plate exchangers of real machines (:doc:`defaults`), not the air-coil
    values.

    The default compressor displacement of every family, the GSHPB and the WSHPB
    included, is the one a compressor catalogue gives for the capacity and the
    refrigerant (:func:`tmhp.default_inputs.estimate_displacement`,
    :doc:`defaults`). For the liquid-source families no unit data exist to judge
    it.


Reproduce
=========

.. code-block:: bash

    uv sync --locked --all-groups
    scripts/regen-validation.sh --parity-only   # every catalogue: unit results, summary, manifest
    scripts/regen-validation.sh                 # also the studies, the site data and these figures
    # one catalogue on its own, into a directory outside the repository
    uv run python -m validation.parity.run --unit <slug> --no-summary --results-dir <scratch directory>

``--parity-only`` needs nothing outside the repository. To add a catalogue,
follow :doc:`/contributing/adding-a-catalogue`: on the model side it is a
transcription and nothing else.

.. dropdown:: What the full run needs, and what each run records

    The full run needs the evidence archive: its EN 14825 study reads
    ``validation/data/keymark_en14825_declared.csv``, which is built from hplib's
    certificate records under ``validation/evidence/data/hplib/csv/`` and is not
    committed.

    Each unit run records what produced it in
    ``validation/results/provenance/<slug>.json`` — the commit, any uncommitted
    edits, the ``src/tmhp`` and harness tree hashes, the coefficient version,
    the Python, CoolProp and platform. The summary refuses units whose records
    disagree, and ``validation/results/manifest.json`` carries what they share.
    ``tests/test_validation_results_current.py`` reruns every committed point
    and fails when the model no longer reproduces it.


Citations
=========

The sources of each family are listed on :doc:`ashpb-parity` and
:doc:`ashp-parity`. Full provenance, with checksums, is in
``validation/registry/sources.yaml``.
