==========
Validation
==========

Compare the shipped models with 757 catalogue operating points.
The adopted units contribute 505 usable points. Another 244 come
from two held catalogues with a different rating standard. Eight
points fall short of the published capacity and have no comparable COP.

.. toctree::
    :hidden:

    defaults
    part-load
    adding-a-catalogue


Parity
======

.. raw:: html

   <div id="per-unit-results">
     <div id="validation-table-mount" class="tmhp-validation" role="region" aria-label="Validation explorer" hidden>
       <div id="vt-family" role="radiogroup" aria-label="Heat pump type">
         <label><input type="radio" name="vt-family" value="all" checked>All</label>
         <label><input type="radio" name="vt-family" value="ASHP">Air-to-air</label>
         <label><input type="radio" name="vt-family" value="ASHPB">Air-to-water</label>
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
               <span class="vt-water">Air-to-water</span>
               <span class="vt-air">Air-to-air</span>
               <span class="vt-held">Held (unscored)</span>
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
        air-to-water and air-to-air panels, coloured by refrigerant and sized
        by nominal capacity, with ±10 % and ±20 % bands. Units on hold are
        hollow grey rings.
    :align: center
    :width: 100%

    Predicted against published COP. Colour is refrigerant, marker size is
    nominal capacity. A model quietly tuned to one unit would show one tight
    cluster on the diagonal and the rest scattered. The statistics on each
    panel are those of the adopted units; the two units on hold are drawn as
    hollow grey rings and not scored.

.. list-table:: Coverage
    :header-rows: 1
    :widths: 30 70

    * - Dimension
      - Span
    * - Families
      - Air-to-water (``AirSourceHeatPumpBoiler``), air-to-air
        (``AirSourceHeatPump``)
    * - Refrigerants
      - R32, R410A, R290
    * - Nominal capacity
      - 2.0 – 16.0 kW, a factor of eight
    * - Manufacturers
      - Panasonic, Samsung, Daikin, Fujitsu
    * - Points
      - 757 attempted, 749 evaluated
    * - Modes
      - Heating and cooling
    * - Source temperature
      - −15 to +46.1 °C (adopted units −15 to +40 °C)
    * - Sink temperature
      - 15 to 65 °C leaving water / indoor dry bulb


.. admonition:: How to read these numbers
    :class: important

    **Nothing here is fitted to anything here.** Every unit is run with the
    library defaults exactly as shipped. The only per-unit inputs are values the
    manufacturer publishes about the machine itself — nameplate capacity,
    refrigerant, and, where the manufacturer publishes them at all, compressor
    displacement and rated air flow. Those have the same status as the
    nameplate: specification, not tuning. Where the evidence for a default came
    from is a separate page, :doc:`defaults`.

    **The explorer lists every attempted point.** If the model delivers more
    than 1 % less than the published duty, its COP describes a different
    operating point. The comparison excludes that point and records
    ``capacity_short``. Below the minimum continuous duty, the model switches
    the unit off and reports ``failure_reason == "compressor_min_speed"``.
    These points are also excluded from scoring. None of the current
    catalogue points falls below that minimum.


Reading the residuals
=====================

There is no single headline number: the two families answer different
questions, and the set mixes rating standards (EN 14511 and AHRI 210/240) that
define COP differently, so each family is reported on its own and nothing is
pooled across standards. The two held catalogues are run and written but never
enter a headline. The compressor efficiencies are the shipped
``ossorio-r290-2026-11-30`` maps (:doc:`defaults`), the same for every
unit, applied unchanged, inside the compressor operating envelope
(:doc:`/developer/reference-operating-limits`). Three properties of those
maps are read with every figure below:

- **They are one compressor's.** The maps are fitted to 134 measured points
  of one 46 cm³/rev R290 scroll. Every unit runs on them, whatever its
  refrigerant and its compressor: the rotary and swing compressors of the set
  as much as its scrolls. A particular machine is followed by calibrating the
  maps (:func:`tmhp.calibrate_compressor`, #189), which no figure on this page
  does; :ref:`validation-calibrated-parity` does it for the air-to-water units.
- **Outside their data they are followed as they are.** The data cover 30 to
  110 rev/s and a hull in pressure ratio and evaporating temperature; outside
  it the result carries ``efficiency_extrapolated``.
- **The electrical input is taken at the inverter input.** The maps are
  fitted on the power of compressor and inverter together; there is no
  separate drive model.

The previous release (the semi-empirical models of 2026-11-15, committed
results of before #217) gave the air-to-air set 8.5 % MAPE and −5.1 % bias,
and the air-to-water set 8.3 % and −5.0 % (136 of 153 points evaluated).

**8 air-to-water points are not evaluated, all of them because the model
delivers more than 1 % less than the published duty** (``capacity_short``);
their COP belongs to a smaller operating point and is not compared with the
catalogue's full-load COP. Three run at the 120 rev/s speed ceiling and
deliver 95 to 98 % of the duty: WH-WXG16 at −15 °C outdoor, at 45, 55 and
65 °C leaving water. All three meet the published duty with the frost and
defrost adjustment switched off (:ref:`ashpb-frost`): the mean over frosting
and defrost needs a larger frost-free duty than the ceiling allows. The other
five are the Samsung unit at 65 °C leaving water, held at 77 to 88 % of the
duty by the 65 °C condensing limit of R32
(``capacity_binding == "condensing_temperature"``). No point stops on the
discharge-temperature limit; other air-to-water points are evaluated under
the discharge-temperature control, with wet suction or reduced superheat
where it acts.

**Every air-to-air point is evaluated**, the held Fujitsu grids included.

.. list-table::
    :header-rows: 1
    :widths: 34 12 12 12 30

    * - Group
      - COP MAPE
      - Bias
      - Evaluated
      - What it is
    * - Air-to-water, 10 units
      - 6.4 %
      - +1.2 %
      - 145 / 153
      - Low at and below +2 °C, most below −7 °C, where frost and defrost are
        adjusted; high at +7 °C and above, most at +16 and +25 °C
    * - Air-to-water, no injection, 6 units
      - 6.9 %
      - +2.4 %
      - 93 / 93
      - Rotary compressors without injection: the machines the single-stage
        cycle represents
    * - Air-to-water, injection, 4 units
      - 5.4 %
      - −1.1 %
      - 52 / 60
      - Scroll compressors with vapour or flash injection, which the
        single-stage cycle does not represent; reported, not corrected
    * - Air-to-air, Daikin, 5 units
      - 10.1 %
      - −9.3 %
      - 360 / 360
      - EN 14511; low in cooling and in heating
    * - Daikin cooling
      - 12.8 %
      - −12.8 %
      - 180 / 180
      - Low at every outdoor temperature, least at 40 °C
    * - Daikin heating
      - 7.4 %
      - −5.9 %
      - 180 / 180
      - Low at every outdoor temperature but −15 °C, frosting or not
    * - Daikin heating at or below −7 °C
      - 6.7 %
      - −2.2 %
      - 60 / 60
      - Low at −10 °C, optimistic at −15 °C
    * - Air-to-air, Fujitsu, 2 units
      - 23.7 %
      - **+16.7 %**
      - 244 / 244
      - Held: AHRI 210/240, COP boundary not stated; +4.4 % in cooling,
        +34.4 % in heating

The air-to-water headline by unit, with the compressor each catalogue
publishes (``compressor_type``, ``injection``; :doc:`adding-a-catalogue`).
Every unit runs on the same maps:

.. list-table::
    :header-rows: 1
    :widths: 28 11 12 13 12 12 12

    * - Unit
      - Refrigerant
      - Compressor
      - Injection
      - COP MAPE
      - Bias
      - Evaluated
    * - WH-MXC09J3E8
      - R32
      - rotary
      - none
      - 6.5 %
      - −4.8 %
      - 15 / 15
    * - WH-MXC12J9E8
      - R32
      - rotary
      - none
      - 5.2 %
      - +1.7 %
      - 15 / 15
    * - WH-MXC16J9E8
      - R32
      - rotary
      - none
      - 12.1 %
      - +12.1 %
      - 15 / 15
    * - WH-UQ09HE8
      - R410A
      - rotary
      - none
      - 3.6 %
      - −2.3 %
      - 15 / 15
    * - WH-UQ12HE8
      - R410A
      - rotary
      - none
      - 4.5 %
      - +1.2 %
      - 15 / 15
    * - WH-UQ16HE8
      - R410A
      - rotary
      - none
      - 8.8 %
      - +6.0 %
      - 18 / 18
    * - WH-WXG09ME8
      - R290
      - scroll
      - vapor
      - 8.9 %
      - −4.8 %
      - 15 / 15
    * - WH-WXG12ME8
      - R290
      - scroll
      - vapor
      - 4.0 %
      - −1.7 %
      - 15 / 15
    * - WH-WXG16ME8
      - R290
      - scroll
      - vapor
      - 4.9 %
      - +4.8 %
      - 12 / 15
    * - Samsung EHS Mono HT Quiet R32 14 kW
      - R32
      - scroll
      - flash
      - 3.0 %
      - −1.8 %
      - 10 / 15

No validation machine has a scroll without injection, the compressor the
maps describe: the four scrolls of the set have vapour or flash injection,
which the single-stage cycle does not represent, and the six others are
rotaries. The held Fujitsu units publish a rotary compressor; their bias went
from +33.6 % in the previous release to +16.7 % (all 244). The Daikin units
publish a swing compressor.

The biases are stated here, not corrected. **Air-to-air cooling runs low at
every outdoor temperature**, from −13.5 % at 20 °C to −12.3 % at 40 °C
outdoor. The dry indoor coil (see `Cooling and latent load`_) does not make it
optimistic: the cooling rows with the least latent load (sensible heat ratio
0.95 or above, 25 rows) run −17.1 %, and those with the most latent load
(below 0.75, 79 rows) −8.8 %. It is part of what holds cooling low: run with
the room humidity of each row, the wet coil is at −3.1 % over the same rows,
+7.0 % on the wettest and −15.5 % on the driest (② below). At
the rating point the three smallest Daikin units, with the highest nameplate
EER, sit 12 to 16 % low (①). **Air-to-air heating runs low at every outdoor
temperature but the coldest**, the frost-free ones included: with the frost
and defrost adjustment (the EnergyPlus DX heating-coil model, its constants
unchanged; :ref:`ASHP frost and defrost <ashp-frost>`) the bias is −10.2 % at 0 °C, −11.3 % at
−5 °C, −8.1 % at −10 °C and +3.6 % at −15 °C outdoor, against −4.5 % and
−4.6 % at 6 and 10 °C, where the coil does not frost. Without the adjustment
the same rows run +10.2 %, +5.7 %, +6.5 % and +17.1 %. **Air-to-water carries
the same adjustment and runs lowest where it applies** (:ref:`ashpb-frost`):
the bias is +5.6 % over the 63 points at +7 °C outdoor and above, where the
coil does not frost, −2.2 % at +2 °C, −1.8 % at −7 °C and −2.9 % below
−7 °C. Without the adjustment the same rows run +19.3 % at +2 °C, +15.5 % at
−7 °C and +10.9 % below. Split by injection, the machines without it run
+7.3 % frost-free, −2.1 % at +2 °C, +0.1 % at −7 °C and −1.1 % below, the
injection machines +3.0 %, −2.4 %, −5.4 % and −7.0 %. **The warm rows run
high.** The frost-free figure is +2.1 % at +7 °C but +9.5 % over the 27
points at +25 °C and +19.4 % over the three at +16 °C. Both outdoor coils
are wet (:ref:`ashpb-wet-outdoor-coil`, :ref:`ashp-wet-outdoor-coil`), and the
harness gives no outdoor humidity, so every row is run at the default relative
humidity of 0.84. At +25 °C that air holds three times the water it holds at
+7 °C, and the latent heat it gives up on the coil raises the evaporating
temperature and the COP; the catalogues do not state the humidity of these
rows. The wet coil and the frost correction at the evaporating temperature
moved the headline: with the dry outdoor coil the air-to-water bias was
−5.8 % and the Daikin heating bias −11.4 %, and with the wet coil but the
coil temperature of the correlation (before #280) +0.0 % and −7.6 %.
The adjustment is
evaluated at the evaporating temperature of each operating point
(:ref:`the coil temperature <ashp-frost-coil>`, #280), which follows the
load on the coil; these catalogues are rated at or near full load, so what
the load changes shows in the part-load trajectory of :doc:`part-load` and
:doc:`defaults`.

The Fujitsu offset, large and of one sign in heating, was checked before
being published rather than after.

.. admonition:: The offset is three things, not one
    :class: important

    An earlier version of this page attributed the whole gap to hardware
    efficiency. That was one of three causes presented as the explanation, and
    this is the correction. Comparing each machine at its own **nominal**
    rating point -- no forced maximum output, the cleanest comparison
    available -- separates them. The cooling rating rows are not free of
    latent load (sensible heat ratio 0.66 for the Fujitsu units, 0.69 to 1.00
    for the five Daikin units); that is the second cause below.

    **① Residual hardware efficiency (about 20 points at the heating rating
    point).** At the nominal heating rating point Daikin lands between −5 and
    0 % and Fujitsu at +19 to +20 %; at the cooling rating point Daikin spans
    −16 to −1 %, falling with nameplate EER, and Fujitsu +14 to +21 %. That part is real and it is
    the defaults' responsibility: the two product lines are built to different
    efficiency targets and a rule written per kilowatt cannot tell which one
    it is looking at.

    **② Dehumidification, cooling half.** The results on this page are those
    of the dry indoor coil, which carries the whole published capacity as
    sensible heat. At its rating point the Fujitsu removes 34 % of its duty as
    latent heat (SHR 0.66) against 2 % for the Daikin RXM25A (SHR 0.98; the
    five Daikin units go from 1.00 for the 2.0 kW unit to 0.69 for the 5.0 kW
    one). Within the Daikin set alone, the bias of the 180 cooling points
    correlates with their
    sensible heat ratio at *r* = −0.73: the more latent load, the higher the
    model's COP against the catalogue's. The dry coil is not what raises it.
    To move the same total heat it has to run colder than a coil that also
    condenses water, which costs lift and COP; run with the wet coil, the
    Daikin rows are higher in every band, the wettest most, and the
    correlation is stronger (`Cooling and latent load`_). The held Fujitsu
    rows, run the same way at the indoor wet bulb their tables print, go the
    same direction: from +0.4 % to +4.0 % and from +8.5 % to +14.4 %.

    **③ Maximum-capacity tables, heating half.** Fujitsu's heating grid is
    published at maximum capacity, with the compressor pinned at full speed
    where its efficiency is worst. The harness asks for that same duty and the
    model meets it well below its speed ceiling (median 71 and 74 rev/s of
    120). Different operating point; the comparison flatters the model.

    Only ① is a property of the defaults. ② is a stated model boundary and ③ is
    a property of the source document.

.. admonition:: Where each machine sits in the measured band
    :class: note

    Backing the conductance out of each machine's own rating point — "if the
    whole residual were conductance, how much would it be?" — places each one
    against the population the default came from. The population and the
    ``Q/x`` rules below are those of the outdoor-coil default before November
    2026 (``Q/5`` from component-coil catalogues, :doc:`defaults`, *The
    previous rule*); the shipped default is now an approach temperature, and
    this back-out is regenerated with it.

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
          - Q/2.7
          - **outside** (high end)
        * - FTXM50A / RXM50A
          - 3.68
          - Q/4.5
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
    nameplate-capacity basis, and the previous default ``Q/5.0`` sits inside it.
    Four of the five Daikin units now lie beyond its high end: no conductance
    in Q/2–Q/16 closes the cooling gap of the three smallest, and the FTXM42A
    needs Q/2.7. Only the FTXM50A is inside (Q/4.5). Of the Fujitsu pair, the
    ASUH09LPAS is inside (Q/6.6) and the ASUH12LPAS behaves like a machine with
    less coil per kilowatt than 90 % of it (Q/7.6 against Q/7.08). With the
    semi-empirical models of the previous release all five Daikin units lay
    inside the band (Q/3.6 to Q/5.3) and both Fujitsu units beyond its low end
    (Q/7.6 and Q/8.4): the present maps run these machines lower at their
    rating points, and the back-out reads that as more coil. A median default
    under-predicts the most efficient machines and over-predicts the Fujitsu
    pair, which is the residual pattern above. (Until the catalogue default
    inputs of November 2026 no conductance in Q/2–Q/16 closed the cooling gap
    of the three smallest Daikin units either: with the constants of then -- a
    larger displacement, run below the speed range the efficiency fits of then
    covered, and a larger outdoor airflow -- the gap was 5 to 6 points wider
    than in the release that followed.)

    .. note::

        The band must be quoted on the same basis as the rule. Component
        catalogues report conductance per unit of *coil* duty; the rule is
        written against the *nameplate*, and the two differ by ``1 + 1/EER``
        = 1.307. An earlier version of this page carried the median across but
        not the band, which made the default look better placed in its own
        population than it is.

.. figure:: ../_static/validation_residuals.svg
    :alt: Three panels: the conductance back-out per machine, those machines
        placed against the 1,414-coil measured band, and model bias at each
        machine's rating point sorted by nameplate EER.
    :align: center
    :width: 100%

    Reproduce with ``uv run python -m validation.analysis.residual_decomposition``
    and ``uv run python -m scripts.validation.residual_figure``.

.. admonition:: Why the default was not moved
    :class: note

    Moving the conductance away from ``Q/5`` would have improved the numbers on
    this page for the machines at one end of the band at the cost of the other.
    It was not done. The value was derived from
    the catalogue population before any parity result existed, and changing it
    afterwards to improve a parity plot is calibration wearing validation's
    clothes — the exact thing this harness is built to prevent. The spread is
    reported instead. The approach-temperature defaults that replaced ``Q/5``
    in November 2026 were fixed the same way, from an archive of machine data
    and a hold-out rule, before the parity results were read.

Three smaller patterns, also named rather than left for a reader to find:

**The air-to-water set rests on published displacements; the air-to-air set
does not.** Those units publish compressor displacement, which no air-to-air
unit in the set does — neither Daikin nor Fujitsu prints one, and a search of
five data books, three service manuals and two specification sheets found no
displacement for any of them. So the air-to-air panel is also a test of the
library's *default* displacement rather than of a specification input.

**Both air-to-air refrigerants are present for a reason.** Daikin's
pair-application range is entirely R-32. Without the Fujitsu R-410A units that
panel would say nothing about whether the physics carries across working
fluids. It is worth being explicit that the offset above is *not* a refrigerant
effect: the three R-410A air-to-water units sit at 3.6 to 8.8 % MAPE, within
the 3.0 to 12.1 % spread of the air-to-water set.

**The one air-to-water outlier turns out to be the same story.** The 16 kW R32
unit runs +12.1 % optimistic where the set runs +1.2 % (its 9 and 12 kW
siblings −4.8 and +1.7 %). Neither of its published inputs explains it:
substituting its 12 kW sibling's rated air flow moves the bias by 2.0 points,
and replacing its published displacement with the library default by
1.8 points (all 15 points evaluated in each run).
What explains it is the catalogue itself. At every one of the fifteen
conditions, the 16 kW machine's *published* COP is 7.1 to 21.6 % below the
9 kW machine's from the same product line:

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

Efficiency is not constant per kilowatt as you go up a product line, and a rule
written per kilowatt cannot know that. The model treats the three units as
near-identical machines at different sizes, which is what the rules say; the
manufacturer's own data says the largest is 15 % worse on average over the
fifteen conditions. The residual is that gap.

This is the Fujitsu finding again at smaller scale and inside a single
manufacturer's range, which is worth noticing: **the limitation is not one
unusual product line, it is capacity-normalised scaling itself.** The defaults
describe a typical machine of a given size; they do not know that a
manufacturer's 16 kW model is built to a different cost target than its 9 kW
model.

**The Samsung high-temperature unit is outside the model boundary.** Its
catalogue names a scroll compressor with flash injection, which the
single-stage cycle does not model, and it publishes no displacement. Its five
points at 65 °C leaving water are not evaluated: the 65 °C condensing limit
of R32 holds them at 77 to 88 % of the published duty. It is reported in the
injection stratum above, stated rather than corrected for.

.. note::

    An earlier published figure for the Samsung unit — MAE 0.35, MAPE 10.1 % —
    came from a parameter set written for that machine, including its own
    displacement, conductances and efficiency coefficients. It is not
    comparable to the number here, which is the shipped defaults applied
    without adjustment. Removing that divergence between the published
    validation script and the library default is part of what this work did.
    The deleted ``samsung_ehs_parity.py`` is not a reproduction route; the
    table is kept only as the historical record.

    .. list-table:: Historical Samsung comparison — superseded parameter set
        :header-rows: 1
        :widths: 8 14 12 18 16 16 8 8

        * - ID
          - LWT [°C]
          - T0 [°C]
          - Q_ref,cond [kW]
          - COP target
          - COP predicted
          - AE
          - APE
        * - 1
          - 40
          - −10
          - 13.45
          - 2.30
          - 2.37
          - 0.07
          - 3.0 %
        * - 2
          - 40
          - 2
          - 12.42
          - 3.04
          - 3.83
          - 0.79
          - 25.8 %
        * - 3
          - 40
          - 12
          - 14.65
          - 5.07
          - 4.67
          - 0.40
          - 7.9 %
        * - 4
          - 40
          - 20
          - 15.69
          - 6.48
          - 5.65
          - 0.83
          - 12.8 %
        * - 5
          - 40
          - 30
          - 16.98
          - 7.68
          - 7.43
          - 0.25
          - 3.2 %
        * - 6
          - 50
          - −10
          - 13.89
          - 2.00
          - 1.84
          - 0.16
          - 7.8 %
        * - 7
          - 50
          - 2
          - 13.27
          - 2.56
          - 3.04
          - 0.48
          - 18.9 %
        * - 8
          - 50
          - 12
          - 14.76
          - 3.86
          - 3.71
          - 0.15
          - 3.9 %
        * - 9
          - 50
          - 20
          - 15.97
          - 4.78
          - 4.34
          - 0.44
          - 9.2 %
        * - 10
          - 50
          - 30
          - 17.48
          - 5.95
          - 5.37
          - 0.58
          - 9.8 %
        * - 11
          - 65
          - −10
          - 13.97
          - 1.73
          - 1.42
          - 0.31
          - 17.7 %
        * - 12
          - 65
          - 2
          - 13.71
          - 2.04
          - 2.37
          - 0.33
          - 16.1 %
        * - 13
          - 65
          - 12
          - 16.38
          - 2.84
          - 2.73
          - 0.11
          - 3.7 %
        * - 14
          - 65
          - 20
          - 17.48
          - 3.34
          - 3.17
          - 0.17
          - 5.1 %
        * - 15
          - 65
          - 30
          - 18.84
          - 4.04
          - 3.79
          - 0.25
          - 6.1 %
        * -
          -
          -
          -
          -
          - **Mean**
          - **0.35**
          - **10.1 %**

    LWT is leaving-water temperature and T0 the outdoor (dead-state)
    temperature; AE and APE are the absolute and absolute percentage error.
    That comparison set the tank temperature 2.5 K below LWT up to 60 °C and
    5 K below it above 60 °C; the harness now hands the model the EN 14511
    entering and leaving water instead (:doc:`adding-a-catalogue`).

    Physics-based space-conditioning ASHP/GSHP outputs through commit
    ``c5d673e`` used coil-duty COP (``Q_ref_iu / E_tot``); results on this page
    use final indoor-air delivery with fan heat counted once
    (:ref:`ASHP fan control <ashp-fan-control>`).


Capacity
========

The capacity ratio is the duty the model delivers at the catalogue request
divided by the published duty. The capacity score includes short points.
A point that falls more than 1 % short contributes to the capacity score and
is excluded from the COP score.
Capacity scores are grouped by catalogue status and model class. The held
group is diagnostic. In ``summary.csv``, the ``class_`` columns describe
the model class and status of the catalogue on that row. In ``manifest.json``,
``capacity_by_status_and_model_class`` uses the status keys ``adopted``
and ``hold`` for the groups present in the results.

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
    * - Air-to-water
      - Adopted
      - 8 / 153
      - 99.37 %
      - 76.89 %
      - 60 (125.39 %)
      - 92 (150 %)
      - 1
    * - Air-to-air
      - Adopted
      - 0 / 360
      - 100.00 %
      - 100.00 %
      - 360 (168.88 %)
      - 0
      - 0
    * - Air-to-air
      - Held
      - 0 / 244
      - 100.00 %
      - 100.00 %
      - 244 (169.52 %)
      - 0
      - 0

Compressor speed binds three of the air-to-water points, and the condensing
temperature limit binds five. Probe headroom is the probed duty divided by
the published duty. For air-to-air, the probe uses
:meth:`~tmhp.air_source_heat_pump.AirSourceHeatPump.max_capacity`. For
air-to-water, it requests 1.5 times the published duty at the same outdoor
temperature, entering water temperature and water flow. The multiplier
allows the probe to reach limits above the published duty with a bounded
overload request. Meeting the overload within the relative validation tolerance of
10⁻⁶ establishes a lower bound at the requested multiplier (150 % headroom).
A smaller return beyond that tolerance gives a ceiling. For either model,
if the probe returns a lower duty than the ordinary solve within the same
tolerance, the probe records the duty from the ordinary solve. A larger drop
or a failed probe leaves the estimate missing.

Among scored air-to-water points, COP MAPE and bias were 6.2 % and +1.0 %
without discharge control (128 points), 6.0 % and −6.0 % with reduced
superheat (2 points), and 8.1 % and +3.4 % with wet suction (15 points).
All 360 scored air-to-air points ran without discharge control (10.1 % MAPE
and −9.3 % bias).
Scored adopted points with a missing control flag, or with control active
and missing suction quality, are counted in the ``unknown`` stratum.


Cooling and latent load
=======================

The parity results on this page are those of the dry indoor coil: the model
carries the whole published cooling capacity as sensible heat. Manufacturer
cooling grids publish total capacity, part of which is dehumidification, and
each cooling point in the catalogue files records its sensible heat ratio for
this reason, and its indoor wet bulb with it. The catalogues print the
sensible and the total capacity; the ratio in the files is their quotient,
rounded to two decimals. Heating points have no latent component.

``AirSourceHeatPump`` can also be given the room humidity, and its indoor coil
then condenses water below the room's dew point (:ref:`ashp-wet-coil`). A
one-off study runs the 180 Daikin cooling points both ways — dry, and wet at
the indoor dry bulb and wet bulb each row is published at
(``validation/wet_coil_shr/simulate.py``, results in
``validation/results/wet_coil_shr_once/``). Its dry pass is the shipped one,
row for row. The model's sensible heat ratio is taken net of the indoor fan's
heat, as the published capacities are. The two held Fujitsu units are run the
same way and reported apart, at the end of this section.

.. list-table:: Daikin cooling points with the dry and the wet indoor coil, by published sensible heat ratio
    :header-rows: 1
    :widths: 22 12 16 16 17 17

    * - Published SHR
      - Points
      - Published SHR, mean
      - Model SHR, wet coil
      - COP bias, dry coil
      - COP bias, wet coil
    * - below 0.75
      - 79
      - 0.67
      - 0.74
      - −8.8 %
      - +7.0 %
    * - 0.75 to 0.95
      - 76
      - 0.85
      - 0.84
      - −15.6 %
      - −9.5 %
    * - 0.95 and above
      - 25
      - 0.98
      - 0.95
      - −17.1 %
      - −15.5 %
    * - all
      - 180
      - 0.79
      - 0.81
      - −12.8 %
      - −3.1 %

**Sensible heat ratio.** The wet coil gives 0.81 against the published 0.79 on
average, with a mean absolute difference of 0.047 and a correlation of
*r* = 0.95 over the 180 rows; single rows differ by −0.15 to +0.10. It moves
less with the size of the unit than the catalogue does: 0.04 low for the
2.0 kW unit (0.90 against 0.94), 0.08 high for the 5.0 kW unit (0.74 against
0.66). Put as a temperature: over the 172 rows that publish a ratio below 1,
the model's evaporating temperature is on average 1.0 K above the coil
temperature at which its own coil line gives the published ratio (−2.0 to
+3.7 K by row; 0.4 K below it for the 2.0 kW unit, 3.0 K above for the 5.0 kW
unit). The band at 0.95 and above is not a dry band: 17 of its 25 rows publish
a ratio below 1, and the model's coil condenses water on 24 of them.

**COP.** Over these rows the wet coil runs its evaporator 3.1 K warmer than
the dry one for the same total heat and draws 9.5 % less — less on 180 of the
180 rows, which is what these conditions give and not a property of a wet coil
(:ref:`ashp-wet-coil`). The bias goes from −12.8 % to −3.1 % and the mean
absolute error from 12.8 % to 9.6 %. The gain is not even. It grows with the
latent load — 15.8 points where the published ratio is below 0.75, 1.5 points
at 0.95 and above — so the wet coil passes the catalogue at one end and stays
low at the other: +7.0 % where the published ratio is below 0.75, −15.5 % at
0.95 and above, and the correlation of the bias with the ratio goes from
*r* = −0.73 to −0.92. By unit the dry coil runs from −16.8 % (2.0 kW) to
−5.0 % (5.0 kW) and the wet coil from −13.4 % to +12.6 %: closer to the
catalogue for four units, further from it for the largest. The dry coil
therefore holds the cooling results of this page low, by 9.7 points on
average, and it is not the whole of their low bias: the rows with the least
latent load run 15 to 17 % low with either coil. The study does not say where
that comes from, nor why the wettest rows pass the catalogue: the indoor
conductance rule (0.16 W/K per W of nameplate, provisional, not derived for a
wet coil), the compressor level and the airflow all enter. The size trend at
least is the rule's: a conductance solved from each row's published ratio is
nearly constant within a unit (1.8–3.3 % scatter over its rows) and runs from
382 W/K (2.0 kW) to 337 W/K (5.0 kW), where the rule gives 320 to 800 W/K;
with it the spread of the unit biases goes from 26.1 to 15.3 points (#220,
#237). As a sensitivity,
not a calibration: with the indoor coil's rated conductance halved the
wet-coil bias is −9.4 % and the ratio 0.71 (0.08 low); doubled, −1.0 % and
0.86 (0.07 high). A smaller coil runs colder, which lowers the ratio and the
COP together: the three values show that trade-off, and none of them is a
best one.

**The capacity the comparison runs at.** The harness passes the published
capacity as the request, which the model takes as the heat of the coil, before
the indoor fan's heat; the published capacity is the net one. Over the wet
rows the room therefore receives 20.4 W (0.62 %) less than published on
average, and more than 1 % less on 1 row. With the request raised until the
net delivery is the published capacity (20.4 W more on average) the COP is
0.19 % lower: the bias is −13.2 % dry and −3.3 % wet, on all 180 rows, and
nothing above turns on the difference. The coil temperature a published ratio
implies is computed with that ratio taken as the coil's own; putting the
ratio on the coil's boundary with the model's fan heat raises it by 0.04 K on
average.

**The held Fujitsu units.** The manual prints the indoor condition of its
cooling tables as six dry bulb / wet bulb pairs, so the 144 cooling rows of
the two units are run wet as well. They are held catalogues (AHRI 210/240; the
manual states neither what its input power includes nor whether its capacities
are net of the indoor fan's heat), and nothing of theirs enters a figure
above.

.. list-table:: Held Fujitsu cooling points with the dry and the wet indoor coil
    :header-rows: 1
    :widths: 22 12 16 16 17 17

    * - Unit
      - Points
      - Published SHR, mean
      - Model SHR, wet coil
      - COP bias, dry coil
      - COP bias, wet coil
    * - ASUH09LPAS
      - 72
      - 0.66
      - 0.77
      - +0.4 %
      - +4.0 %
    * - ASUH12LPAS
      - 72
      - 0.69
      - 0.75
      - +8.5 %
      - +14.4 %

The wet coil raises these as well, from a dry-coil bias that is already above
zero: here it moves the model away from the catalogue (mean absolute error
16.2 % dry, 20.2 % wet). The published ratio is not reproduced: it lies
between 0.58 and 0.74 on 138 of the 144 rows and hardly follows the room
state, where the model's does (*r* = 0.31, mean absolute difference 0.133),
and 18 rows publish a ratio a straight coil line cannot give at their room
state: 10 lie below its lowest ratio and 8 inside the step it takes at the
triple point, below which the water leaves as frost with the latent heat of
sublimation.

The wet indoor coil is an option of the model, not the basis of this page:
every other figure here, and the parity results (the per-unit files and
``summary.csv`` under ``validation/results/``), are the dry indoor coil's.
(The outdoor coil in heating is wet by default since #279, and the parity
results carry it.) The
wet-coil study keeps its own results in
``validation/results/wet_coil_shr_once/``.


Indoor coil conductance
=======================

The indoor coil's rated conductance defaults to 0.16 W/K per watt of nameplate
(``INDOOR_UA_PER_CAPACITY``), a rule kept provisionally and not derived for a
wet coil. A one-off study reads that conductance from the catalogues instead
(``validation/indoor_ua_wet_coil/simulate.py``, results in
``validation/results/indoor_ua_wet_coil_once/``). The model's wet coil has one
surface temperature, the evaporating temperature, and its sensible heat ratio
depends on the room state and that temperature alone. A cooling row's
published total capacity, sensible heat ratio, indoor dry bulb and wet bulb
therefore fix the coil temperature at which the model prints that ratio, and
with the published indoor airflow the conductance that carries the row's heat
there. No compressor enters that step. The published capacities are net of the
indoor fan's heat and are put on the coil's boundary with the model's rated
indoor fan power (17 to 23 W), the catalogues printing none. The study then
runs the 180 Daikin cooling rows with the wet coil and the 180 heating rows
with that conductance, tests five candidate rules for it, and runs each rule
as the default. It changes no default; the two held Fujitsu units are an
out-of-family check of the ratio only.

.. list-table:: Indoor conductance at which the model's wet coil prints the published sensible heat ratio
    :header-rows: 1
    :widths: 22 11 15 12 15 13 12

    * - Unit
      - Nameplate
      - Published indoor airflow
      - Rows solved
      - Conductance of the published ratio
      - Shipped rule
      - Shipped / solved
    * - FTXM20A / RXM20A
      - 2.0 kW
      - 0.172 m³/s
      - 29 of 36
      - 382 W/K
      - 320 W/K
      - 0.84
    * - FTXM25A / RXM25A
      - 2.5 kW
      - 0.198 m³/s
      - 35 of 36
      - 444 W/K
      - 400 W/K
      - 0.90
    * - FTXM35A / RXM35A
      - 3.5 kW
      - 0.207 m³/s
      - 36 of 36
      - 432 W/K
      - 560 W/K
      - 1.30
    * - FTXM42A / RXM42A
      - 4.2 kW
      - 0.223 m³/s
      - 36 of 36
      - 359 W/K
      - 672 W/K
      - 1.87
    * - FTXM50A / RXM50A
      - 5.0 kW
      - 0.233 m³/s
      - 36 of 36
      - 337 W/K
      - 800 W/K
      - 2.37

**The conductance.** 172 of the 180 rows publish a ratio below 1 and are
solved; the other 8 publish 1.00, a dry coil, which fixes no coil temperature.
A unit's value is the median of its rows. Within a unit the rows give one
value to the rounding of the ratio: its rows spread by 1.8 to 3.3 %, less than
the 2.7 to 4.9 % that half of the ratio's last printed digit leaves, and the
value does not move with the outdoor temperature (a slope within 0.06 % per
kelvin). Across the units it is not proportional to the nameplate: 337 to
444 W/K over 2.0 to 5.0 kW, where the shipped rule gives 320 to 800 W/K —
0.84 of the solved value for the smallest unit and 2.37 times it for the
largest.

**Cooling with that conductance.** With each unit's solved conductance in the
wet coil the mean absolute difference between the model's and the published
sensible heat ratio falls from 0.047 to 0.005. The COP bias goes from −3.1 % to
−6.2 % and the mean absolute error from 9.6 % to 8.2 %: the mean moves away
from the catalogue, the rows towards it. By unit the bias runs from −13.4 %
(2.0 kW) to +12.6 % (5.0 kW) with the shipped conductance and from −12.5 % to
+2.9 % with the solved one, so the run with the size of the unit narrows from
26.1 to 15.3 points, 41 % of it. The two smaller units stay 12 % low, and none
of the conductances the study runs brings them to the catalogue: over a scan
of 10 conductances from half to a hundred times the shipped one, with every
row at the conductance that gives it its highest COP, their bias is −9.3 % and
−9.0 %. Passing the conductance alone also re-solves the model's rated speed,
from 51.5 to 64.1 rev/s for the 5.0 kW unit; the COP, the evaporating
temperature and the pressure ratio of every row are the same as with the
rated speed held (the efficiency map takes the speed in rev/s).

**Where the rest lies.** With the solved conductance, 13 of the 180 rows lie
outside the data of the efficiency map
(:doc:`/developer/reference-operating-limits`): below its lowest
pressure ratio at their evaporating temperature, 9 of them on the cycle's
pressure-ratio floor of 1.5; none is outside its speed range of 30 to
110 rev/s. Their bias is −3.1 % against −6.4 % for the rows inside, and they
carry 0.2 of the 6.2 points. Along the pressure ratio the bias stays between
−2.5 % and −7.4 % over five bands from the floor to above 2.3, and along the
evaporating temperature it is not ordered. It differs by unit, and within
every unit it rises with the indoor condition: over all units from −11.6 % at
20 °C dry bulb / 14 °C wet bulb to +0.2 % at 32 °C / 24 °C, where the dry
coil's rows stay between −14.9 % and −10.9 %. A least-squares fit on the unit
and the indoor condition as categories accounts for 91 % of the variance of
the rows' bias, and a linear fit on the three axes of the map for 65 %; the
axes move with the unit and the room, so the two figures are not shares of
one total. At the model's own delivery and fan powers, its compressor draws
17 % more than the published COP leaves for it for the 2.0 kW unit and 3 %
less for the 5.0 kW unit. The study varies the indoor conductance only: the
outdoor coil and fan and the compressor displacement, which these catalogues
do not publish and the model sets by its default rules, are not varied, and
nothing here says which of them the difference between the units comes from.

**Heating.** The indoor coil is the condenser in heating, and the heating
grids publish no ratio to solve a conductance from. With the conductance of
the cooling ratio the heating bias goes from −5.9 % to −9.3 %, and 7 rows of
the two largest units fall short of the published capacity. By unit it runs
from −8.5 % (2.0 kW) to −3.8 % (5.0 kW) with the shipped conductance, and
from −6.9 % to −14.1 % with the solved one: closer for the two units whose
conductance rises, further for the three whose conductance falls. Over the
scan, with every row at its best conductance, the heating bias is −2.2 %,
between −3.2 % and −1.4 % by unit.

**Candidate rules.** Five rules are fitted on four units and tested on the
fifth: proportional to the nameplate, proportional to the airflow, a power of
the airflow, one conductance for every size, and one heat per kelvin of
driving difference. The last two give the left-out unit's ratio most closely,
within 0.019 and 0.020 on average, where the shipped rule has 0.047 and a
refitted nameplate rule 0.070; one conductance for every size is 389 W/K when
fitted on all five. Each fit rests on four values. On the two held Fujitsu
units the rules do not reproduce the ratio: their tables imply 145 and
226 W/K, the rules give 315 to 420 W/K, and the ratio is 0.11 to 0.12 off with
any rule.

**As the default.** Each rule, fitted on the five units, is run in place of
the default on the two paths of the parity results above. With one conductance
for every size the cooling rows with the dry coil go from −12.8 % to −18.1 %
and the heating rows from −5.9 % to −9.3 %; over the two together the bias
goes from −9.3 % to −13.7 % and the mean absolute error from 10.1 % to
14.2 %, with 358 of the 360 rows scored. The five rules end between
−13.0 % and −14.2 %. On the wet cooling path the same rule moves the bias from
−3.1 % to −5.8 % (mean absolute error 9.6 % to 8.7 %). No rule is adopted and
the default is kept. On these five units every rule lowers both parity paths.
Over the scan, with every row at the conductance that gives it its highest
COP, the dry-coil cooling rows are still −7.7 % and the heating rows −2.2 %,
low for every unit: none of the conductances run brings those results to the
catalogue, and a rule that lowers the conductance of the larger units moves
them further from it. That figure is a bound over the conductances of the
scan, not over every conductance. A row's COP is not always highest at the
largest one (it is not on 9 of the 180 rows of a path at most), and from
five times the shipped conductance up the bias at a single conductance is
within 0.01 point of the figure.

**Limits.** One family of five wall-mounted units of one manufacturer. The
ratio is published to two decimals. One value per unit to that rounding is
also what a table computed with a fixed bypass factor would give; the study
cannot tell that from a measured one. The fan heat is the model's rated fan
power, not a published one, and on 20 of the 180 rows the model runs its
indoor fan below the published airflow. The coil of the model has one surface
temperature, equal to the evaporating temperature, and the tables print no
refrigerant temperature to test that with. The heating tables print nothing
to solve a heating conductance from.


.. _validation-calibrated-parity:

Calibrated parity
=================

Everything above runs the default maps unchanged. A particular machine is
followed by calibrating the maps to its catalogue
(:ref:`ashpb-compressor-calibration`, #189). ``validation/calibration/run.py``
fits :func:`tmhp.calibrate_compressor`, with its defaults and the provisional
adoption rule of #272, to each adopted air-to-water catalogue on the model the
parity harness builds, and writes the records, a summary and the fixed figures
of :mod:`tmhp.compressor_plots` to ``validation/results/calibration/``. The
tables print no discharge temperature and no speed, so only ``k_ov`` and the
shape factors are free; ``k_v`` and ``k_f`` are unidentified on every unit.

.. list-table:: COP after calibration, on the rows the default maps solve (MAPE and bias in %, ln-RMSE cross-validated 5-fold)
    :header-rows: 1
    :widths: 24 8 9 22 13 13 11

    * - Unit
      - Rows fitted
      - Stage
      - Adopted factors
      - MAPE
      - Bias
      - CV ln-RMSE
    * - WH-MXC09J3E8
      - 15/15
      - L0
      - ``k_ov`` 0.817
      - 6.52 → 5.56
      - -4.84 → +0.00
      - 0.080 → 0.070
    * - WH-MXC12J9E8
      - 15/15
      - default
      - --
      - 5.24 → 5.24
      - +1.70 → +1.70
      - 0.066 → 0.066
    * - WH-MXC16J9E8
      - 15/15
      - default
      - --
      - 12.13 → 12.13
      - +12.13 → +12.13
      - 0.126 → 0.126
    * - WH-UQ09HE8
      - 15/15
      - default
      - --
      - 3.59 → 3.59
      - -2.32 → -2.32
      - 0.047 → 0.047
    * - WH-UQ12HE8
      - 15/15
      - default
      - --
      - 4.50 → 4.50
      - +1.21 → +1.21
      - 0.052 → 0.052
    * - WH-UQ16HE8
      - 18/18
      - L0
      - ``k_ov`` 1.269
      - 8.85 → 7.60
      - +6.03 → -0.57
      - 0.106 → 0.087
    * - WH-WXG09ME8
      - 15/15
      - default
      - --
      - 8.89 → 8.89
      - -4.84 → -4.84
      - 0.102 → 0.102
    * - WH-WXG12ME8
      - 15/15
      - default
      - --
      - 3.99 → 3.99
      - -1.71 → -1.71
      - 0.052 → 0.052
    * - WH-WXG16ME8
      - 12/15
      - M1
      - ``k_ov`` 1.019, ``delta_N`` +33.8 rev/s
      - 4.94 → 2.70
      - +4.78 → +0.09
      - 0.072 → 0.040
    * - Samsung EHS Mono HT Quiet R32 14 kW
      - 10/15
      - default
      - --
      - 3.04 → 3.04
      - -1.77 → -1.77
      - 0.045 → 0.045

Pooled over the 145 fitted rows, MAPE falls from 6.36 to 5.92 % and the bias
goes from +1.16 to +0.45 %; the cross-validated ln-RMSE from 0.081 to 0.075.
The MAPE and bias are of the fit to all rows of a unit; the cross-validated
value is the one that judges a stage. Two units adopt the level ``k_ov``
alone (WH-MXC09J3E8, WH-UQ16HE8); WH-WXG16ME8 adopts a shift of the peak
speed as well; the other seven keep the default maps (cross-validated gain
below 10 %, or no factor identified). WH-MXC16J9E8, the outlier at +12.1 %,
is among them: a level ``k_ov`` of 1.36 fits its rows to 5.2 % MAPE, but in
one of the five folds the factor fitted without its A−15/W60 row (1.45)
leaves that row short of its published duty, and the fixed residual of the
failed row puts the cross-validated ln-RMSE above the default maps' (0.138
against 0.126). With the wet coil and the frost correction at the coil
temperature of the correlation (before #280) four units adopted ``k_ov`` and
WH-MXC16J9E8 a shift of the peak speed as well; with the dry outdoor coil
before #279 eight units adopted ``k_ov`` and two kept the default maps. Each
step moved the defaults' bias towards zero on most units, which leaves less
for a level factor to gain. Shift stages are mostly refused because ``delta_N`` runs to
its bound or gains little: a heating table of 15 rows at a few duties locates the level of
``eta_ov`` well and its shape hardly. The air-to-air catalogues are not
calibrated here (their adapter is #193). The rows a unit's default model does
not solve (a published duty above its ceiling) are left out, as in the parity
tables.


Scope
=====

.. admonition:: What has and has not been benchmarked
    :class: note

    ``AirSourceHeatPumpBoiler`` and ``AirSourceHeatPump`` are benchmarked
    against manufacturer catalogues here. The ground-source and water-source
    families (:class:`~tmhp.ground_source_heat_pump_boiler.GroundSourceHeatPumpBoiler`,
    :class:`~tmhp.water_source_heat_pump_boiler.WaterSourceHeatPumpBoiler`,
    :class:`~tmhp.ground_source_heat_pump.GroundSourceHeatPump`, and the
    subsystem-augmented variants) share the same refrigerant-cycle core. The
    test suite only checks that the three base models solve a representative
    operating point (``tests/test_models_smoke.py``: one tank-heating point for
    each boiler, a heating and a cooling point for the ground-source unit; each
    must converge and deliver the requested duty). That shows they run, not that
    their numbers are right: none has been compared against unit-specific
    data. Their liquid-coupled faces take the approach temperatures of the
    coaxial and plate exchangers of real machines (:doc:`defaults`), not the
    air-coil values.

    The default compressor displacement of every family, the ground- and
    water-source boilers included, is the one a compressor catalogue gives for
    the capacity and the refrigerant
    (:func:`tmhp.default_inputs.estimate_displacement`, :doc:`defaults`). For
    the liquid-source families no unit data exist to judge it.


Reproduce
=========

.. code-block:: bash

    uv sync --locked --all-groups
    scripts/regen-validation.sh --parity-only   # every catalogue: unit results, summary, manifest
    scripts/regen-validation.sh                 # also the studies, the site data and these figures
    # one catalogue on its own, into a directory outside the repository
    uv run python -m validation.parity.run --unit <slug> --no-summary --results-dir <scratch directory>

The full run needs the evidence archive: its EN 14825 study reads
``validation/data/keymark_en14825_declared.csv``, which is built from hplib's
certificate records under ``validation/evidence/data/hplib/csv/`` and is not
committed. ``--parity-only`` needs nothing outside the repository.

Each unit run records what produced it in
``validation/results/provenance/<slug>.json`` — the commit, any uncommitted
edits, the ``src/tmhp`` and harness tree hashes, the coefficient version, the
Python, CoolProp and platform. The summary refuses units whose records
disagree, and ``validation/results/manifest.json`` carries what they share.
``tests/test_validation_results_current.py`` reruns every committed point and
fails when the model no longer reproduces it.

On the model side, adding a machine is a transcription and nothing else; the
results are then regenerated and the figures quoted on this page updated — see
:doc:`adding-a-catalogue`.


Citations
=========

- Jo, H. & Choi, W. *"Thermodynamic Modeling of Refrigerant Cycle in an
  Air-Source Heat Pump Boiler and Performance Validation"*, KJACR (2026, in
  press).
- Samsung Electronics, *EHS Mono HT Quiet R32 Technical Data Book* (2024).
- Panasonic, *Aquarea WH-MXC / WH-WXG / WH-UQ service manuals and compressor
  catalogues* (2025).
- Daikin, *RXM-A engineering data book*, EEDEN24-200.

Full provenance, with checksums, is in ``validation/registry/sources.yaml``.
