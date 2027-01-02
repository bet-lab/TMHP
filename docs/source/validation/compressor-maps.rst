.. _compressor-efficiency-maps:

=============================
Compressor map fit and scores
=============================

The default compressor efficiencies are three maps of one compressor, version
``ossorio-r290-2027-01-01`` (:mod:`tmhp.compressor_efficiency`): a
46 cm³/rev R290 scroll, measured at 134 operating points. The maps have ten
constants in all, and the same ten serve every refrigerant and every
compressor; the library has no compressor type to
choose. To model a particular machine, calibrate the maps to its data
(:func:`tmhp.calibrate_compressor`). This page says what the maps are,
what they were fitted to, how their form was chosen and where they are weak;
:doc:`/concepts/compressor-efficiency` explains what the cycle takes from
them, with an interactive explorer.
The authority for every statement is the archive,
``validation/coefficients/ossorio-r290-2027-01-01/``, and its README.

.. admonition:: Three things to know before the detail
    :class: warning

    * The maps describe **one** compressor, an R290 scroll. Every default
      machine is given these constants, whatever the refrigerant and the
      compressor of the machine (`Limits`_).
    * **Below 30 rev/s there are no data**, and the modelled COP at part load
      runs low against certified units: at the +7 °C point of EN 14825 every
      run is below the certified 10th percentile. With the maps before these
      none was (`Does the map survive both tests?`_).
    * Uncalibrated, the defaults give a COP bias of +1.7 % for the ASHPB units
      and +0.9 % for the ASHP units against their catalogues (:doc:`index`).
      Both are balances of errors that go opposite ways, not a match of every
      unit.

What is modelled, and where each loss sits
------------------------------------------

The maps are fitted on the power the compressor and its inverter draw
together, :math:`W`. Three quantities are computed from each measured point
with CoolProp (propane):

.. math::

    \eta_v = \frac{\dot m}{\rho_1\, V N},
    \qquad
    \eta_{ov} = \frac{\dot m\,(h_{2s} - h_1)}{W},
    \qquad
    f_{loss} = 1 - \frac{\dot m\,(h_2 - h_1)}{W}

with :math:`h_2` from the measured discharge temperature. :math:`\eta_v` is
the delivered fraction of the swept volume, :math:`\eta_{ov}` the overall
efficiency, and :math:`f_{loss}` the share of the electrical input that leaves
the compressor as heat instead of reaching the gas. State 1 is the gas at the
measured suction temperature. The heating of the gas inside the shell, before
it is compressed, is therefore part of :math:`\eta_v` and :math:`\eta_{ov}` and
is not added to the suction superheat of a model
(:doc:`/concepts/shared/compressor`). A model uses the three
maps as they are: :math:`\eta_v` sets the mass flow, :math:`\eta_{ov}` the
electrical input and :math:`f_{loss}` the heat that leaves the shell::

    ṁ      = ρ_1 V N η_v
    E_cmp  = ṁ (h_2s − h_1) / η_ov
    Q_loss = f_loss E_cmp
    h_2    = h_1 + (E_cmp − Q_loss) / ṁ

The discharge enthalpy, and so the heating duty and the discharge
temperature, follows from the energy balance; no isentropic or
electromechanical efficiency is defined, because with heat leaving the shell
the irreversibility of the compression cannot be told apart from the motor
and inverter losses by what is measured outside the compressor.
``E_cmp`` is the power at the **inverter input**. There is no separate drive
model: the inverter loss is the one measured with this compressor. A
model takes no efficiencies of its own; it can scale the maps
(``compressor_scale``, a :class:`~tmhp.compressor_efficiency.CompressorMapScale`:
one factor for each of the three quantities). The heat-loss share is not tied to
the overall efficiency: scaling one leaves the other.

The maps
--------

With the pressure ratio :math:`PR`, the speed :math:`N` in rev/s as
:math:`n = N / 60`, the discharge pressure :math:`p_c` in bar and the isentropic
compression work of 1 m³ of suction gas,
:math:`w = \rho_1\,(h_{2s} - h_1)`, in bar (1 bar = 100 kJ/m³):

.. math::

    \frac{w}{\eta_{ov}} = c \cdot [w,\ p_c,\ p_c/n,\ n^2]

.. math::

    \eta_v = c \cdot [1,\ PR,\ PR/n]

.. math::

    f_{loss} = c \cdot [1,\ PR,\ PR/n]

:math:`w/\eta_{ov}` is the electrical input per 1 m³ of suction gas. The map
therefore gives the input as a sum of four terms, and :math:`\eta_{ov}` is the
isentropic work over that sum. The 60 rev/s is a fixed number that makes
:math:`n` close to one: the speed is absolute, and no quantity is read relative
to the rated speed of the machine.

:math:`w` and :math:`p_c` are those of the refrigerant in the machine. At one
pressure ratio and speed :math:`\eta_{ov}` therefore differs between
refrigerants and with the evaporating temperature, with the same four constants.
:math:`\eta_v` and :math:`f_{loss}` depend on the pressure ratio and the speed
alone.

Each map is fitted to the 134 points by least squares. The equation of
:math:`\eta_{ov}` is linear in its constants; each row is weighted by
:math:`\eta_{ov}^2 / w`, which makes the sum of squares that of the error of
:math:`\eta_{ov}` itself, to first order. The coefficients are in the archive's
``coefficients.json``, and the constants of the library module are emitted from it.

.. list-table:: Fit of the maps to the 134 points (``coefficients.json``)
    :name: compressor-maps-fit
    :header-rows: 1
    :widths: 20 18 18 26 18

    * - Map
      - Constants
      - RMSE
      - RMSE at a left-out condition
      - Largest error
    * - :math:`\eta_v`
      - 3
      - 0.0158
      - 0.0171
      - 0.049
    * - :math:`\eta_{ov}`
      - 4
      - 0.0236
      - 0.0245
      - 0.070
    * - :math:`f_{loss}`
      - 3
      - 0.0118
      - 0.0123
      - 0.036

Errors are in units of efficiency. A test condition is one pair of evaporating
and condensing temperatures; there are 27, all but one measured at five speeds.
For the error at a left-out condition the maps are fitted without one
condition and judged at it, for each condition in turn.

The data
--------

``ossorio_thesis_r290_134.csv`` holds 134 measured points of a 46 cm³/rev R290
scroll compressor at 30, 50, 70, 90 and 110 rev/s with a superheat of about
10 K, evaporating at −30.2 to 25.1 °C. They are extracted row by row from
R. J. Ossorio Santiago's PhD thesis, `Modelling of Heat Pumps Working with
Variable-Speed Compressors <https://doi.org/10.4995/Thesis/10251/203104>`_
(Universitat Politècnica de València, 2024, Appendix 1, PDF pp. 244–252); the
page and the row of each point are in the file. They are
the tests of Compressor A of `Ossorio & Navarro-Peris (2023)
<https://doi.org/10.1016/j.applthermaleng.2023.120725>`_. The thesis tabulates
the power of the compressor and that of compressor and inverter together; the
maps use the second.

The efficiencies computed from the points (``points.csv``) agree with the
author's tabulated values to 0.005 for :math:`\eta_v` and 0.008 for
:math:`\eta_{ov}`. The correlations of Ossorio, Marchante-Avellaneda &
Navarro-Peris (2024, Appl. Therm. Eng. 244:122666) were fitted to the same
tests (133 points). Every input of the fit is committed.

.. _why-the-evaporating-temperature:

The evaporating temperature and the refrigerant
-----------------------------------------------

The measured :math:`\eta_{ov}` depends on the evaporating temperature
:math:`T_e`: at one pressure ratio and speed it is higher with a warmer
evaporator. The map follows that without a term in :math:`T_e`, because a warmer
evaporator at the same pressure ratio means a higher discharge pressure and more
work per 1 m³ of gas, while the term in :math:`n^2` stays as it is. At a pressure
ratio of 3 and 70 rev/s the map gives R290 an :math:`\eta_{ov}` of 0.64 at
:math:`T_e` = −10 °C and 0.68 at 15 °C. A term in :math:`T_e` does not lower the
error at a left-out condition (0.0257 with it, 0.0245 without), so there is none.

The same holds for the refrigerant. At a pressure ratio of 3, 70 rev/s and
:math:`T_e` = 0 °C the map gives R290 0.66 and R32 0.73: R32 has the higher
pressure and takes more work per 1 m³. That difference follows from the form of
the map. The R290 data cannot test it; the sets of other compressors below can,
because they include five other refrigerants.

.. _the-comparison-that-chose-the-axes:

The comparison that chose the form
----------------------------------

Until these maps the library used polynomials with 21 constants: cubic in
:math:`\ln PR` with a term in :math:`T_e` for :math:`\eta_{ov}`, quadratic in
:math:`PR` for the two others, with a term in :math:`T_e` for :math:`\eta_v`.
Each form was fitted to the 134 points and judged twice: at the left-out
conditions, and on 11 sets of one other compressor with one refrigerant (5 sets
for :math:`f_{loss}`), where one level factor is fitted so that only the shape of
the map is judged. The sets are measurements from AHRI AREP reports 11, 21, 26
and 39, Cuevas & Lebrun (2009), Ossorio et al. (2019) and Shao et al. (2004):
scroll and rotary compressors with R32, R410A, R404A, R134a, R22 and R290, none
with vapour injection.

.. list-table:: Candidates for the form (``comparison.json``)
    :name: compressor-maps-axis-candidates
    :header-rows: 1
    :widths: 12 42 14 16 16

    * - Map
      - Form
      - Constants
      - RMSE at a left-out condition
      - Error on other compressors
    * - :math:`\eta_{ov}`
      - cubic in :math:`\ln PR`, with :math:`T_e` (before)
      - 8
      - 0.0255
      - 7.06 %
    * - :math:`\eta_{ov}`
      - the same without :math:`T_e`
      - 7
      - 0.0375
      - 6.31 %
    * - :math:`\eta_{ov}`
      - **chosen**
      - 4
      - 0.0245
      - 5.64 %
    * - :math:`\eta_{ov}`
      - chosen, with a term in :math:`T_e`
      - 5
      - 0.0257
      - 5.38 %
    * - :math:`\eta_v`
      - quadratic in :math:`PR`, with :math:`T_e` (before)
      - 7
      - 0.0082
      - 4.65 %
    * - :math:`\eta_v`
      - **chosen**
      - 3
      - 0.0171
      - 4.67 %
    * - :math:`f_{loss}`
      - quadratic in :math:`PR` (before)
      - 6
      - 0.0131
      - 0.0262
    * - :math:`f_{loss}`
      - **chosen**
      - 3
      - 0.0123
      - 0.0268

The error on other compressors is the mean over the sets: of the RMS of the
logarithmic error for :math:`\eta_{ov}` and :math:`\eta_v`, and of the RMSE for
:math:`f_{loss}`.

* :math:`\eta_{ov}`: half the constants and a smaller error in both tests. On the
  other compressors the error is smaller for 10 of the 11 sets; the exception is
  the R290 rotary compressor of Ossorio et al. (2019), 2.01 to 3.15 %.
* :math:`\eta_v`: the error on the R290 scroll doubles, and that on other
  compressors stays as it was. The COP at a given duty hardly depends on
  :math:`\eta_v`, because the speed makes up for it.
* :math:`f_{loss}`: the same errors with half the constants.

Every set starts at 30 rev/s or above. The comparison says nothing about lower
speeds (`Limits`_).

The earlier choices stay in their archives: why the axes were the pressure
ratio, the absolute speed and :math:`T_e` in ``comparison/`` of
``ossorio-r290-te-2026-11-21/``, and why :math:`\eta_v` and :math:`f_{loss}`
became quadratic in the README of ``ossorio-r290-2026-11-30/``.

Limits
------

**One R290 scroll for every machine.** The constants are one compressor's, and
they are applied unchanged to every refrigerant, every compressor and every
capacity: to the rotary and swing compressors of most of the validation set
and to R32, R410A and R134a as much as to R290. On the other measured
compressors the shape of the :math:`\eta_{ov}` map is off by 5.64 % on average
and by up to 9.3 %, after one level factor for each. Injection compressors are
not modelled.

**Uncalibrated, the defaults are right on average and not unit by unit.**
Applied unchanged, the defaults give a COP bias of +1.7 % for the ten
ASHPB units and +0.9 % for the five ASHP units (:doc:`index`). Neither is a
match: the ASHPB units without injection run high and those with injection low,
and the ASHP units run low in cooling with little latent load and high with much
of it, and come out even in heating, where −15 °C reads high and −5 and 0 °C
low. How much of either is the compressor was not separated.

**Low pressure ratios.** A scroll has a built-in volume
ratio and over-compresses below it, and the maps fall towards a low
pressure ratio: at 70 rev/s and :math:`T_e` = 10 °C, :math:`\eta_{ov}` of R290 is 0.50
at a pressure ratio of 1.5 against 0.67 at 4. A rolling-piston rotary has no
built-in volume ratio (an inference about other machines: this archive's fit
holds no rotary data). It bears on low-lift operation: cooling in mild weather, and
low flow temperatures in mild weather.

.. _compressor-maps-low-speed:

**Outside 30–110 rev/s the maps are extrapolated.** The default speed floor is
15 rev/s and the ceiling 120 rev/s or more, so part load below 30 rev/s and
full load in cold weather above 110 rev/s lie outside the data. The speed
terms are followed as they are, and
``efficiency_extrapolated`` is set. Towards low speed :math:`\eta_{ov}` falls
faster and faster, because one term grows with :math:`1/n`. At a pressure ratio of 3 and
:math:`T_e` = 0 °C the map's :math:`\eta_{ov}` for R290 is 0.664 at 70 rev/s, 0.599 at
30 and 0.456 at 15 rev/s, and 0.592 at 110 and 0.567 at 120 rev/s. The maps
before these gave 0.616 at 30 and 0.582 at 15 rev/s. In a
machine, with frost left out, the default 9 kW R32 ASHPB at −7 °C
outdoor air and 45 °C leaving water has a COP of 2.96 at full load, 3.00 at
75 % load and 2.18 at its lowest step (20 % of the nameplate); at +7 °C and
35 °C it has 5.06, 5.01 and 3.97 (32 %).
The lowest step is the most efficient operating point at the speed floor
(:func:`validation.floor.at_lowest_step`).

No measurement behind this page says which of the two is nearer below
30 rev/s: the lowest speed in every compressor set at hand is 30 rev/s or
more. Fitted without the 30 rev/s rows, the present form reads 0.049 low at
30 rev/s and the earlier one 0.038 high. The certified part-load COP speaks
against the present maps there (next section). Where part load decides the
result, calibrate on part-load points of the machine, or compare with its
certificate. The choice to follow the maps as they are is recorded in
`#442 <https://github.com/bet-lab/TMHP/issues/442>`_.

Does the map survive both tests?
--------------------------------

A compressor description fitted on compressor measurements still has to work
inside a heat pump. Whether it does is a question with two halves:

* **Shape.** EN 14825 lowers the required duty and the flow temperature together
  across four test points, and Heat Pump Keymark publishes what real machines
  declare at each of them. A description can be checked against the
  certified *population* (:doc:`part-load`).
* **Level.** A description can sit on the certified median and still miss
  every individual machine. That is what the catalogue parity set answers
  (:doc:`index`).

The default compressor maps were run through both, with the model code these
pages document. Neither half was used to fit the maps or to choose their axes.

.. figure:: ../_static/validation_en14825_verdict.svg
    :name: compressor-maps-en14825-verdict
    :alt: Three panels: EN 14825 trajectories for the low- and
        medium-temperature applications against the Keymark band for the
        default compressor maps, and a plane placing them against catalogue
        parity error and distance from the certified median.
    :align: center
    :width: 100%

    **(a, b)** The certified trajectory, low- and medium-temperature
    application. **(c)** Both requirements at once.

.. list-table::
    :header-rows: 1
    :widths: 22 36 14 14 14

    * - Description
      - What it is
      - Parity MAPE (ASHPB)
      - Bias
      - Evaluated points (all catalogues)

    * - ``defaults``
      - what TMHP uses by default: the maps ``ossorio-r290-2027-01-01``, the
        same for every unit
      - 6.0 %
      - +1.7 %
      - 742

The parity MAPE and bias are those of the ten scored ASHPB units; the Fujitsu
catalogues, shown but not scored, enter no headline statistic. The row is the
ASHPB row of :doc:`index`: one compressor description on all ten units. A
point at which the model cannot deliver the catalogue's duty, or does not
run, is not evaluated: of the 153 points of the ten units, 138 are evaluated
with the defaults. The row includes the ASHPB frost and defrost adjustment
(:ref:`ashpb-frost`).

**The catalogues speak for the maps, the certificates against them.** The default
maps come to 5.99 % with a +1.69 % bias on the catalogues, against 6.34 % with the maps
before these, and a fit of one factor to a catalogue leaves a smaller error at
the points it did not see (:doc:`calibrated`). On the certified trajectory the
present maps do worse than the earlier ones: 45 of the 120 points of the thirty
runs lie inside the certified band against 90, and 16 runs pass the gradient
criterion against all 30. Part load below 30 rev/s, where the maps have no data, is
what differs (`Limits`_).

**The shape passes in 16 of the thirty runs.** Across fifteen combinations of capacity, refrigerant
and sizing ratio the modelled COP rises at every step A → D in all fifteen
runs of each application (96.9 % of the 9,062 certified low-temperature
records and 98.7 % of the 9,044 medium-temperature ones do the same). The
A-to-D gradient lands inside the certified p10–p90 in all 15 medium-temperature
runs and in one of the 15 low-temperature runs; the other 14 rise too little.
The median is 1.98 modelled against 2.63 certified for the low-temperature application and
2.38 against 2.86 for the medium-temperature one. Frost lowers point A and so
steepens both; without it the two medians are 1.74 and 2.09. The gradient
criterion is not a sharp one: a compressor description with no speed
dependence at all, its efficiencies frozen at their rated point, met it in
every run, so a pass does not show that the compressor's dependence on speed
is right.

**The level passes in none of the thirty runs.** Point A is inside the certified
band in every run, and points B and C are below the certified 10th percentile in
every run: in COP by 0.07 to 0.59 at B and 0.39 to 0.56 at C for the low-temperature
application, and by 0.06 to 0.48 and 0.14 to 0.32 for the medium-temperature one.
Point D is below it in 12 low-temperature and 3 medium-temperature runs, by at most
0.15. Three things lower these points. The compressor turns below 30 rev/s at all
of them, where the :math:`\eta_{ov}` of the maps falls without data behind it. The frost
correction weighs most at point B, at +2 °C outdoor (see the frost paragraph below). And
the outdoor coil is at
the smallest approach the superheat of the suction admits, 5.5 K
(:ref:`fixed-superheat`): the evaporating temperature does not rise further as the duty
falls, although part of the coil area is then unused. The coil is at that approach at
all four points of every run. Read as percentiles of the certified population, the R32 9
kW low-temperature trajectory (design load two thirds of the nameplate) sits at the 85 /
6 / 2 / 9th percentile at points A / B / C / D, and the medium-temperature one at 75 /
4 / 7 / 13. Nothing was adjusted to improve this count.

The part-load points are the ones the compressor runs slowly at. At A it
turns at 42 to 62 rev/s; at B at 20 to 29, below the 30 rev/s where the data
of the maps start, in all 30 runs; at C and D at 15.5 to 15.7, next to the speed floor
(the unit at its lowest step: both points ask for less than it delivers there). The
level at B, C and D therefore rests on the maps followed below their data
(`Limits`_).

Certified COP is measured with defrost, and what the model does about frost
moves points A and B. Without any adjustment
the same R32 trajectories sit at 94 / 27 / 2 / 9 and 94 / 36 / 7 / 13:
all 15 low-temperature runs and 12 of the 15 medium-temperature runs are then above
the 90th percentile at point A, point B is below the 10th in 11 of the thirty, and no
run passes. With the EnergyPlus adjustment at its estimated coil
temperature (``coil_temperature="correlation"``: from the outdoor air alone, whatever
the load) points B and C are below the 10th percentile in all 30 runs, no
run passing. The adjustment is evaluated at the evaporating temperature of
the operating point (:ref:`the coil temperature <ashp-frost-coil>`; no
constant added): point A keeps 0.88 to 0.90 of the correlation's correction
and point B 0.71 to 0.73 of it.

Reproduce both halves with::

    uv run python -m validation.en14825_seasonal_trend.air_to_water --jobs 6
    uv run python -m scripts.validation.en14825_verdict_figure

or regenerate everything with ``scripts/regen-validation.sh``. The study reads
the certified population from ``validation/data/keymark_en14825_declared.csv``,
which is not committed; ``validation.extraction.keymark_declared`` builds it
from the hplib archive listed in ``validation/registry/sources.yaml``. The
study writes ``en14825_trend_verdict.csv``, ``en14825_trend_points.csv`` and
``coefficient_ablation_parity.csv`` (the parity of the description, one row)
under ``validation/data/``. The figures without frost and with the
estimated coil temperature are not committed outputs: they were measured
with the study's own functions on models built with ``defrost=False`` and
``DefrostModel(coil_temperature="correlation")``.
