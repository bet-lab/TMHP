============
ASHPB parity
============

See how the ASHPB (air-to-water) units compare with their catalogues: which
points are not evaluated and why, the error of each unit, how the bias
changes with the outdoor temperature, and the capacity the model reaches.
Every result on this page uses the default compressor maps unchanged. Read
each one with the properties of those maps in
:ref:`validation-reading-the-residuals`, which also gives the group figures
of both families.

**24 ASHPB points are not evaluated: on 17 the model falls short of the
published duty by more than 1 %** (``capacity_short``), **and on 7 it does not
run.** The COP of a short point belongs to a smaller operating point and is
not compared with the catalogue's full-load COP; a point that does not run
has none. Three short points run at the 120 rev/s speed ceiling and
deliver 95 to 98 % of the duty: WH-WXG16 at −15 °C outdoor, at 45, 55 and
65 °C leaving water. All three meet the published duty with the frost and
defrost adjustment switched off (:ref:`ashpb-frost`): the mean over frosting
and defrost needs a larger frost-free duty than the ceiling allows. Ten are
held at 57 to 85 % of the duty by the discharge-temperature limit
(``capacity_binding == "discharge_temperature"``): the three WH-MXC units at
−15 °C outdoor with 45 °C leaving water and at −7 °C with 55 and 60 °C, and
the Samsung unit at −10 °C with 50 °C. The other four are the Samsung unit at
65 °C leaving water, held at 77 to 88 % of the duty by the 65 °C condensing
limit of R32 (``capacity_binding == "condensing_temperature"``). Of the seven
points that do not run, six are the three WH-MXC units at −15 °C outdoor with
55 and 60 °C leaving water, above ``T_dis_max`` at every duty the search
tries, and one is the Samsung unit at −10 °C with 65 °C, which condenses above
the limit from about 78 % of the published duty up and discharges above
``T_dis_max`` at every smaller duty the search tries. All seven report
``discharge_temp_above_max``. The suction stays dry at the set superheat, the
default; :ref:`suction-cooling-option` gives the same points with
``x_suction_min=0.9``.

The ASHPB headline by unit, with the compressor each catalogue
publishes (``compressor_type``, ``injection``; :doc:`/contributing/adding-a-catalogue`).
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
      - 6.4 %
      - −4.0 %
      - 10 / 15
    * - WH-MXC12J9E8
      - R32
      - rotary
      - none
      - 4.6 %
      - +1.4 %
      - 10 / 15
    * - WH-MXC16J9E8
      - R32
      - rotary
      - none
      - 12.5 %
      - +12.5 %
      - 10 / 15
    * - WH-UQ09HE8
      - R410A
      - rotary
      - none
      - 3.9 %
      - −2.9 %
      - 15 / 15
    * - WH-UQ12HE8
      - R410A
      - rotary
      - none
      - 4.5 %
      - +1.4 %
      - 15 / 15
    * - WH-UQ16HE8
      - R410A
      - rotary
      - none
      - 8.9 %
      - +7.3 %
      - 18 / 18
    * - WH-WXG09ME8
      - R290
      - scroll
      - vapor
      - 9.4 %
      - −5.5 %
      - 15 / 15
    * - WH-WXG12ME8
      - R290
      - scroll
      - vapor
      - 4.1 %
      - −1.9 %
      - 15 / 15
    * - WH-WXG16ME8
      - R290
      - scroll
      - vapor
      - 5.1 %
      - +4.9 %
      - 12 / 15
    * - Samsung EHS Mono HT Quiet R32 14 kW
      - R32
      - scroll
      - flash
      - 3.4 %
      - −1.5 %
      - 9 / 15

No validation machine has a scroll without injection, the compressor the
maps describe: the four scrolls of the set have vapour or flash injection,
which the single-stage cycle does not represent, and the six others are
rotaries.

The biases are stated here, not corrected. **ASHPB carries the same frost
and defrost adjustment as ASHP (air-to-air) and runs lowest where it applies**
(:ref:`ashpb-frost`):
the bias is +5.8 % over the 63 points at +7 °C outdoor and above, where the
coil does not frost, -2.0 % at +2 °C, -2.8 % at -7 °C and -6.4 % below
-7 °C. Without the adjustment the same rows run +19.4 % at +2 °C, +15.5 % at
−7 °C and +11.0 % below. The machines without injection run +7.5 %
frost-free, -1.6 % at +2 °C, -0.7 % at -7 °C and -5.0 % below -7 °C. The
machines with injection run +2.9 %, -2.5 %, -5.7 % and -8.2 % in the same
four groups. **The warm rows run
high.** The frost-free figure is +2.2 % at +7 °C but +9.6 % over the 27
points at +25 °C and +20.4 % over the three at +16 °C. The outdoor coil
is wet (:ref:`ashpb-wet-outdoor-coil`), and the
harness gives no outdoor humidity, so every row is run at the default relative
humidity of 0.84. At +25 °C that air holds three times the water it holds at
+7 °C, and the latent heat it gives up on the coil raises the evaporating
temperature and the COP; the catalogues do not state the humidity of these
rows. The adjustment is
evaluated at the evaporating temperature of each operating point
(:ref:`the coil temperature <ashp-frost-coil>`), which follows the
load on the coil; these catalogues are rated at or near full load, so what
the load changes shows in the part-load trajectory of :doc:`part-load` and
:doc:`compressor-maps`.

**The one ASHPB outlier turns out to be the same story as the Fujitsu
offset** (:ref:`ASHP parity <validation-ashp-offset>`). The 16 kW R32
unit runs +12.5 % optimistic where the set runs +1.1 % (its 9 and 12 kW
siblings -4.0 and +1.4 %). Neither of its published inputs explains it:
substituting its 12 kW sibling's rated air flow moves the bias by 1.3 points,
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

This is the Fujitsu finding again, at smaller scale and within a single
manufacturer's range. **The limitation is therefore not one unusual product
line but capacity-normalised scaling itself.** The defaults
describe a typical machine of a given size; they do not know that a
manufacturer's 16 kW model is built to a different cost target than its 9 kW
model.

**The Samsung high-temperature unit is outside the model boundary.** Its
catalogue names a scroll compressor with flash injection, which the
single-stage cycle does not model, and it publishes no displacement. Its five
points at 65 °C leaving water are not evaluated: the 65 °C condensing limit
of R32 holds them at 77 to 88 % of the published duty. It is reported in the
injection stratum of the :ref:`group figures <validation-group-headlines>`,
stated rather than corrected for.


Capacity
========

The capacity ratio is the duty the model delivers at the catalogue request
divided by the published duty. The capacity score includes short points.
A point that falls more than 1 % short contributes to the capacity score and
is excluded from the COP score.
Capacity scores are grouped by catalogue status and model class. In
``summary.csv``, the ``class_`` columns describe
the model class and status of the catalogue on that row. In ``manifest.json``,
``capacity_by_status_and_model_class`` uses the status keys ``adopted``
(scored) and ``hold`` (shown but not scored) for the groups present in the
results.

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

Compressor speed binds three of the ASHPB points, the discharge-temperature
limit binds ten, and the condensing temperature limit binds four. The seven
points that do not run count with a ratio of 0. Probe headroom is the probed duty divided by
the published duty. For
ASHPB, the probe requests 1.5 times the published duty at the same outdoor
temperature, entering water temperature and water flow. The multiplier
allows the probe to reach limits above the published duty with a bounded
overload request. Meeting the overload within the relative validation tolerance of
10⁻⁶ establishes a lower bound at the requested multiplier (150 % headroom).
A smaller return beyond that tolerance gives a ceiling.
If the probe returns a lower duty than the ordinary solve within the same
tolerance, the probe records the duty from the ordinary solve. A larger drop
or a failed probe leaves the estimate missing.

Every scored ASHPB point runs with the suction dry at the set superheat
(``dT_ref_superheat [K]``), the default: a point whose discharge would pass
``T_dis_max`` is run at a smaller duty or not at all, and is counted above.


Citations
=========

- Jo, H. & Choi, W. *"Thermodynamic Modeling of Refrigerant Cycle in an
  Air-Source Heat Pump Boiler and Performance Validation"*, KJACR (2026, in
  press).
- Samsung Electronics, *EHS Mono HT Quiet R32 Technical Data Book* (2024).
- Panasonic, *Aquarea WH-MXC / WH-WXG / WH-UQ service manuals and compressor
  catalogues* (2025).

Full provenance, with checksums, is in ``validation/registry/sources.yaml``.
