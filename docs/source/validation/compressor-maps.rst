.. _compressor-efficiency-maps:

=============================
Compressor map fit and scores
=============================

The default compressor efficiencies are three maps of one compressor, version
``ossorio-r290-2026-11-30`` (:mod:`tmhp.compressor_efficiency`): a
46 cm³/rev R290 scroll, measured at 134 operating points. The same maps serve
every refrigerant and every compressor; the library has no compressor type to
choose. To model a particular machine, calibrate the maps to its data
(:func:`tmhp.calibrate_compressor`). This page says what the maps are,
what they were fitted to, how their axes were chosen and where they are weak;
:doc:`/concepts/compressor-efficiency` explains what the cycle takes from
them, with an interactive explorer.
The authority for every statement is the archive,
``validation/coefficients/ossorio-r290-2026-11-30/``, and its README.

.. admonition:: Two things to know before the detail
    :class: warning

    * The maps describe **one** compressor, an R290 scroll. Every default
      machine is given its efficiencies, whatever the refrigerant and the
      compressor of the machine (`Limits`_).
    * Uncalibrated, the defaults run **low** against the ASHP catalogues and
      come close to the ASHPB ones on average: a COP bias of +1.1 % for the
      ASHPB units and −11.9 % for the ASHP units (:doc:`index`). The ASHPB
      mean is close because two errors offset: the COP runs low where the
      outdoor coil frosts and high in warm, humid air.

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
level factors for the three quantities and factors that move and stretch the
:math:`\eta_{ov}` map about its peak). The heat-loss share is not tied to the
overall efficiency: scaling one leaves the other.

The maps
--------

With the pressure ratio :math:`PR`, :math:`l = \ln PR`, the speed :math:`N`
in rev/s and the evaporating saturation temperature :math:`T_e` in °C, both
as they are (no reference speed, no scale):

.. math::

    \eta_v = c \cdot [1,\ PR,\ PR^2,\ N,\ N^2,\ PR\,N,\ T_e]

.. math::

    f_{loss} = c \cdot [1,\ PR,\ PR^2,\ N,\ N^2,\ PR\,N]

.. math::

    \eta_{ov} = c \cdot [1,\ l,\ l^2,\ l^3,\ N,\ N^2,\ l\,N,\ T_e]

:math:`\eta_{ov}` is cubic in :math:`\ln PR` because the measured overall
efficiency rises steeply at low pressure ratios and falls slowly at high ones:
a quadratic in :math:`PR` leaves an error that leans with the pressure ratio
and has 2.3 times the cross-validated error. :math:`\eta_v` and
:math:`f_{loss}` need no logarithm: the quadratic in :math:`PR` does as well
or better with one term fewer (cross-validated RMSE 0.0080 against 0.0081 and
0.0129 against 0.0149 for a cubic in :math:`\ln PR`).

Each map is fitted to the 134 points by least squares. The speed is absolute:
no quantity is read relative to the rated speed of the machine. The coefficients are in the
archive's ``coefficients.json``, and the constants of the library module are
emitted from it.

.. list-table:: Fit of the maps to the 134 points (``coefficients.json``)
    :name: compressor-maps-fit
    :header-rows: 1
    :widths: 25 25 25 25

    * - Map
      - RMSE
      - 10-fold CV RMSE
      - Largest error
    * - :math:`\eta_v`
      - 0.0074
      - 0.0080
      - 0.025
    * - :math:`\eta_{ov}`
      - 0.0206
      - 0.0221
      - 0.075
    * - :math:`f_{loss}`
      - 0.0122
      - 0.0129
      - 0.035

Errors are in units of efficiency; the cross-validation leaves out a tenth of
the points at a time.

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

Why the evaporating temperature
-------------------------------

The measured efficiencies depend on :math:`T_e`. At one pressure ratio and
speed the measured :math:`\eta_{ov}` and :math:`\eta_v` differ with the
evaporating temperature, and without the :math:`T_e` term the residual
follows it (``figures/te_residuals.png`` of the archive). With the term the
cross-validated RMSE falls from 0.034 to 0.022 for :math:`\eta_{ov}` and from
0.015 to 0.008 for :math:`\eta_v`.

The 2024 correlation says the same. Its specific consumption carries
:math:`(P_c + 6.70)/(P_e + 0.51)`, which is not the pressure ratio; at a
pressure ratio of 3 and 70 rev/s its :math:`\eta_{ov}` rises from 0.60 to 0.70
between :math:`T_e` = −10 and 15 °C. The map gives 0.62 and 0.69 there.

:math:`f_{loss}` does not need the term: one changes its error by 0.0001.

The comparison that chose the axes
----------------------------------

Four candidates were compared (``comparison/`` of
``ossorio-r290-te-2026-11-21/``, whose three maps are all cubic in
:math:`\ln PR`): a PR–N quadratic fitted to the 2024 correlations; (a) the
PR–N form without :math:`T_e`; (b) the same form with :math:`T_e`, the form
of the maps; and (c) a PR–N map on the terminal basis with the inverter of
Ossorio & Navarro-Peris (2023), Eq. 5. Each was scored against the 134 points
and calibrated to the heating catalogue of the Fujitsu ASYG30LMTA (50 rows) in
three steps: no calibration, then the level :math:`\lambda_{ov}`, then
:math:`\lambda_{ov}` and a shift of the peak (:math:`\alpha_r`,
:math:`\alpha_N`). The calibration is not in the library.

.. list-table:: Candidates for the axes (``comparison/scores.json``)
    :name: compressor-maps-axis-candidates
    :header-rows: 1
    :widths: 34 30 36

    * - Candidate
      - :math:`\eta_{ov}` RMSE, 134 points (10-fold CV)
      - Catalogue COP RMSE: none / :math:`\lambda_{ov}` / :math:`\lambda_{ov}` + shift
    * - PR–N quadratic of the 2024 correlations
      - 0.290 (inside its grid 0.046)
      - 1.228 / 0.979 / 0.695
    * - (a) PR–N
      - 0.033 (0.034)
      - 1.176 / 0.842 / 0.723
    * - (b) PR–N + :math:`T_e`, chosen
      - 0.021 (0.022)
      - 1.142 / 0.812 / 0.696
    * - (c) terminal + inverter
      - 0.032 (0.032)
      - 1.164 / 0.833 / 0.735

The catalogue does not separate the candidates. All four end within 0.04 of
each other, with the same residual pattern over the outdoor temperature. The
axes were therefore chosen on the measured compressor, where (b) has the
smallest error.

The calibration also lifts :math:`\lambda_{ov}` to 1.3–1.7, which puts the
discharge enthalpy below the isentropic one (:math:`f_{loss} > 1 - \eta_{ov}`)
at 15 or 16 of the 50 rows. An inference, not
a result of the comparison: a level that high is not a property of a
compressor, so the calibration takes up gaps that are not the compressor's
(conductances, fans, frost and defrost, the power boundary of the catalogue).

Limits
------

**One R290 scroll for every machine.** The maps are one compressor's, and
they are applied unchanged to every refrigerant, every compressor and every
capacity: to the rotary and swing compressors of most of the validation set
and to R32, R410A and R134a as much as to R290. The refrigerant enters
through the fluid properties, not through the efficiency. Nothing in the
archive says how far another compressor sits from this one. Injection
compressors are not modelled.

**Uncalibrated, the defaults run low against the ASHP catalogues.**
Applied unchanged, the defaults give a COP bias of +1.1 % for the ten
ASHPB units and −11.9 % for the five ASHP units, low in cooling
and in heating (:doc:`index`). The ASHPB mean is a balance, not a
match: those units run low where the coil frosts and high in warm air, where
the wet outdoor coil takes latent heat from air at the default relative
humidity of 0.84. How much of either is the compressor was not separated.

**Over-compression at a low pressure ratio.** A scroll has a built-in volume
ratio and over-compresses below it, so the maps fall steeply at a low
pressure ratio: at 70 rev/s and :math:`T_e` = 10 °C, :math:`\eta_{ov}` is 0.46
at a pressure ratio of 1.5 against 0.69 at 4. A rolling-piston rotary has no
built-in volume ratio (an inference about other machines: the archive holds
no rotary data). It bears on low-lift operation: cooling in mild weather, and
low flow temperatures in mild weather.

**Outside 30–110 rev/s the maps are extrapolated.** The default speed floor is
15 rev/s and the ceiling 120 rev/s or more, so part load below 30 rev/s and
full load in cold weather above 110 rev/s lie outside the data. The speed
terms, a quadratic in :math:`n`, are followed as they are, and
``efficiency_extrapolated`` is set. At a pressure ratio of 3 and
:math:`T_e` = 0 °C the map's :math:`\eta_{ov}` is 0.649 at 70 rev/s, 0.616 at
30 and 0.582 at 15 rev/s, and 0.598 at 110 and 0.572 at 120 rev/s. In a
machine, with frost left out, the default 9 kW R32 ASHPB at −7 °C
outdoor air and 45 °C leaving water has a COP of 2.72 at full load, 2.74 at
75 % load and 2.42 at its lowest step (20 % of the nameplate); at +7 °C and
35 °C it has 4.66, 4.74 and 4.56 (31 %), with the wet outdoor coil at 84 %
outdoor humidity (2.64, 2.69 and 2.41; 4.35, 4.48 and 4.56 with the dry coil).
The lowest step is the most efficient operating point at the speed floor
(:func:`validation.floor.at_lowest_step`).

**The volumetric map passes one** at a low pressure ratio and a warm
evaporator (1.008 at a pressure ratio of 1.5, :math:`T_e` = 20 °C and
70 rev/s). It is used as it is: :math:`\eta_v` is a measured ratio with no
upper bound.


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
      - what TMHP uses by default: the maps ``ossorio-r290-2026-11-30``, the
        same for every unit
      - 6.3 %
      - +1.1 %
      - 733

The parity MAPE and bias are those of the ten scored ASHPB units; the Fujitsu
catalogues, shown but not scored, enter no headline statistic. The row is the
ASHPB row of :doc:`index`: one compressor description on all ten units. A
point at which the model cannot deliver the catalogue's duty, or does not
run, is not evaluated: of the 153 points of the ten units, 129 are evaluated
with the defaults. The row includes the ASHPB frost and defrost adjustment
(:ref:`ashpb-frost`).

**The compressor description carries most of the model.** The default maps
come to 6.34 % with a +1.07 % bias. The case for these maps is the
compressor-level evidence of the previous subsections; this table neither
adds to it nor takes from it.

**The shape passes.** Across fifteen combinations of capacity, refrigerant
and sizing ratio the modelled COP rises at every step A → D in all fifteen
runs of each application (96.9 % of the 9,062 certified low-temperature
records and 98.7 % of the 9,044 medium-temperature ones do the same), and the
A-to-D gradient lands inside the certified p10–p90 in all thirty runs: median
2.45 modelled against 2.63 certified for the low-temperature application and
2.92 against 2.86 for the medium-temperature one. Frost lowers point A and so
steepens both; without it the two medians are 2.13 and 2.57. The gradient
criterion is not a sharp one: a compressor description with no speed
dependence at all, its efficiencies frozen at their rated point, met it in
every run, so a pass does not show that the compressor's dependence on speed
is right.

**The level passes in none of the thirty runs.** In every run point B
is below the certified 10th percentile, by 0.11 to 0.32 in COP for the low-temperature
application and by 0.02 to 0.26 for the medium-temperature one; no other point of any
run is outside the band. Two things lower point B, at +2 °C outdoor. The frost
correction weighs most there (see the frost paragraph below). And the outdoor coil is at
the smallest approach the superheat of the suction admits, 5.5 K
(:ref:`fixed-superheat`): the evaporating temperature does not rise further as the duty
falls, although part of the coil area is then unused. The coil is at that approach at
all four points of every run. Read as percentiles of the certified population, the R32 9
kW low-temperature trajectory (design load two thirds of the nameplate) sits at the 46 /
5 / 18 / 27th percentile at points A / B / C / D, and the medium-temperature one at 39 /
4 / 42 / 52. Nothing was adjusted to improve this count.

The part-load points are the ones the compressor runs slowly at. At A it
turns at 42 to 61 rev/s; at B at 20 to 29, below the 30 rev/s where the data
of the maps start, in all 30 runs; at C and D at 15 to 16, the speed floor
(the unit at its lowest step: both points ask for less than it delivers there). The
level at B, C and D therefore rests on the maps followed below their data
(`Limits`_).

Certified COP is measured with defrost, and what the model does about frost
decides this criterion as much as the compressor does. Without any adjustment
the same R32 trajectories sit at 92 / 53 / 18 / 27 and 86 / 70 / 42 / 52,
and eleven of the 15 low-temperature runs and one of the 15
medium-temperature runs are above the 90th percentile at point A, the only point outside
the band; the other 18 runs pass. With the EnergyPlus adjustment at its estimated coil
temperature (``coil_temperature="correlation"``: from the outdoor air alone, whatever
the load) point B is below the 10th percentile in all 30 runs, no
run passing. The adjustment is evaluated at the evaporating temperature of
the operating point (:ref:`the coil temperature <ashp-frost-coil>`; no
constant added): point A keeps 0.89 of the correlation's correction
and point B 0.75 to 0.76 of it, and point B is below the 10th percentile in
all 30 runs too.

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
