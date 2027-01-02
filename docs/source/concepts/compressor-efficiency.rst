.. index:: ! efficiency map, ! volumetric efficiency, ! overall efficiency

=======================================
How the compressor efficiency maps work
=======================================

Every cycle-resolved model in TMHP needs to know how well its compressor
works at the operating point it is trying: how much refrigerant the
compressor moves, how much electricity it draws, and how much of that
electricity leaves the shell as heat. TMHP takes these from three default maps
of one measured compressor, version ``ossorio-r290-2027-01-01`` of
:mod:`tmhp.compressor_efficiency`. This page explains what the cycle takes
from the maps, where the maps come from, what form they have and why, and
where they stop being trustworthy. An interactive explorer lets you look at
the maps yourself, and the references lead back to the original measurements.
The fit, its scores and its validation are recorded in
:doc:`/validation/compressor-maps`. How a capacity becomes a displacement and
a rated speed is on :doc:`/concepts/shared/compressor`.

What the cycle takes from the compressor
========================================

The maps give three quantities of the compressor:

* :math:`\eta_v`, the **volumetric efficiency**: the fraction of the swept
  volume that is actually delivered.
* :math:`\eta_{ov}`, the **overall efficiency**: the isentropic enthalpy rise
  of the flow divided by the electrical input.
* :math:`f_{loss}`, the **heat-loss share**: the share of the electrical
  input that leaves the compressor as heat instead of reaching the gas.

All three depend on the pressure ratio
:math:`r_p = P_\mathrm{cmp,out} / P_\mathrm{cmp,in}` and the shaft speed
:math:`N` [rev/s]. :math:`\eta_{ov}` also depends on the pressures and the
refrigerant themselves (`Map form and why`_).

The cycle closes the compressor with these three alone. With :math:`V` the
displacement per revolution, :math:`\rho_\mathrm{in}` and
:math:`h_\mathrm{in}` the density and enthalpy at the compressor inlet, and
:math:`h_{\mathrm{out},s}` the enthalpy after an isentropic compression to the
discharge pressure:

.. math::

    \dot m = \rho_\mathrm{in}\, V N\, \eta_v

    E_\mathrm{cmp} = \frac{\dot m\,(h_{\mathrm{out},s} - h_\mathrm{in})}{\eta_{ov}}

    Q_\mathrm{cmp,loss} = f_{loss}\, E_\mathrm{cmp}

    h_\mathrm{out} = h_\mathrm{in}
        + \frac{E_\mathrm{cmp} - Q_\mathrm{cmp,loss}}{\dot m}

The mass flow :math:`\dot m` sets the duty, :math:`E_\mathrm{cmp}` is the
electrical input, and the discharge enthalpy :math:`h_\mathrm{out}`, and so
the discharge temperature and the condenser duty, follows from the energy
balance. For a given mass flow between given states, the electrical input
depends on :math:`\eta_{ov}` alone. At a given speed :math:`\eta_v` moves it
too, through the mass flow. :math:`f_{loss}` only decides how the input is
split between the gas and the surroundings. No isentropic or electromechanical efficiency is defined: with
heat leaving the shell, the irreversibility of the compression cannot be told
apart from the motor and inverter losses by what is measured outside the
compressor. When the heat loss is large (:math:`f_{loss} > 1 - \eta_{ov}`),
:math:`h_\mathrm{out}` lies below :math:`h_{\mathrm{out},s}`.
:math:`E_\mathrm{cmp}` is the power at the **inverter input**: the maps were
fitted on the power of compressor and inverter together, and the library has
no separate drive model (:mod:`tmhp.compressor_efficiency`).

.. figure:: ../../../validation/coefficients/ossorio-r290-2027-01-01/figures/cycle_use.svg
    :alt: Flow diagram from the cycle state through the three maps to the mass flow, electrical input, heat loss, discharge enthalpy and COP.

    How the cycle uses the three maps at the operating point the solver
    tries. :math:`\eta_v` and :math:`f_{loss}` are evaluated at its
    :math:`r_p` and :math:`N`, :math:`\eta_{ov}` at its isentropic work
    :math:`w`, its discharge pressure :math:`p_c` and :math:`N`.
    The speed :math:`N` is changed until the duty meets the request;
    the evaporating and condensing temperatures, :math:`T_e` and
    :math:`T_c`, come from the heat-exchanger closure, which is not drawn.
    The figure writes the pressure ratio as PR, the
    compressor inlet, discharge and isentropic-discharge states as 1, 2 and
    2s, and the expansion-valve inlet as 3; :math:`E_\mathrm{aux}` is the
    fan and pump power.

Where the default maps come from
================================

The maps are fitted to a table of measurements, not to a performance-curve
equation and not to heat-pump catalogues. The table is Appendix 1
("Compressor Data 'scroll-R290'", PDF pp. 244–252) of Ossorio Santiago's
doctoral thesis (Ossorio Santiago, 2024): 134 measured points of a
46 cm³/rev R290 scroll compressor at 30, 50, 70, 90 and 110 rev/s, with a
suction superheat of about 10 K. They are the tests of Compressor A in
Ossorio & Navarro-Peris (2023). The electrical input in the table is that of
compressor and inverter together (the column "Wc + Winv"), and the maps use
it as it is. Ossorio et al. (2024) fitted their compact correlations to the
same tests and report 133 points; the thesis table has 134 rows, and TMHP
uses all of them.

From each measured point, with the refrigerant states computed by CoolProp
from the measured temperatures, the three quantities are

.. math::

    \eta_v = \frac{\dot m}{\rho_\mathrm{in}\, V N},
    \qquad
    \eta_{ov} = \frac{\dot m\,(h_{\mathrm{out},s} - h_\mathrm{in})}{W},
    \qquad
    f_{loss} = 1 - \frac{\dot m\,(h_\mathrm{out} - h_\mathrm{in})}{W}

with :math:`\dot m` the measured mass flow, :math:`W` the measured power of
compressor and inverter, and :math:`h_\mathrm{out}` from the measured
discharge temperature. The values of :math:`\eta_v` and :math:`\eta_{ov}`
agree with the author's tabulated ones to 0.005 and 0.008. Each map is then
fitted to the 134 values by least squares. At a test condition left out of the
fit the RMSE is 0.0171 for :math:`\eta_v`, 0.0245 for :math:`\eta_{ov}` and
0.0123 for :math:`f_{loss}`, in units of efficiency
(:ref:`compressor-maps-fit`).

The result is the coefficient set named by ``COEFFICIENT_VERSION =
"ossorio-r290-2027-01-01"``. Its data, fit, scores and figures are kept in
the coefficient archive ``validation/coefficients/ossorio-r290-2027-01-01/``
(see `Code and data`_), and the constants in the library module are emitted
from it.

.. figure:: ../../../validation/coefficients/ossorio-r290-2027-01-01/figures/map_slices.png
    :alt: Nine panels with the overall efficiency, the volumetric efficiency and the heat-loss share over the pressure ratio at 30, 70 and 110 rev/s: the fitted maps as lines and the measured points coloured by evaporating temperature.

    The maps against the measured points at 30, 70 and 110 rev/s. The colour is
    the evaporating temperature :math:`T_e`. :math:`\eta_{ov}` has one curve for
    each of three evaporating temperatures, drawn for R290 and dotted outside
    the data; :math:`\eta_v` and :math:`f_{loss}` have one curve for all of them.

Map form and why
================

The maps have ten constants :math:`c` in all. With :math:`n = N / (60\ \mathrm{rev/s})`:

.. math::

    \eta_{ov} = \frac{w}{c_0\, w + c_1\, p_c + c_2\, p_c / n + c_3\, n^2}

    \eta_v = c_0 + c_1\, r_p + c_2\, r_p / n

    f_{loss} = c_0 + c_1\, r_p + c_2\, r_p / n

Each map has constants of its own. :math:`p_c` is the discharge pressure in bar,
and :math:`w` is the work an isentropic compression of 1 m³ of suction gas takes:

.. math::

    w = \rho_\mathrm{in}\,(h_{\mathrm{out},s} - h_\mathrm{in})

It is an energy per volume and has the unit of a pressure (1 bar = 100 kJ/m³).

**The overall efficiency is written as an input.** :math:`w / \eta_{ov}` is the
electrical input per 1 m³ of suction gas, and the lower line of the fraction is
that input as a sum of four terms. One term is proportional to :math:`w`: with
it alone :math:`\eta_{ov}` would be the same everywhere. The others are not: where
the gas takes little work, at a low pressure ratio, they weigh more and
:math:`\eta_{ov}` falls; the term in :math:`1/n` grows towards low speed and the
one in :math:`n^2` towards high speed. Four constants are enough for that.
The polynomial the library used before needed eight, and its error at a left-out
condition and on other compressors was larger
(:doc:`/validation/compressor-maps`, "The comparison that chose the form").

**The pressures of the machine enter, not only their ratio.** Two operating
points with the same :math:`r_p` and :math:`N` have different :math:`w` and
:math:`p_c` when the evaporating temperature or the refrigerant differs. At
:math:`r_p` = 3 and 70 rev/s the map's :math:`\eta_{ov}` for R290 rises from
0.64 to 0.68 between :math:`T_\mathrm{evap}` = −10 and 15 °C. The correlation of
Ossorio et al. (2024), evaluated at the same condition from its published
coefficients, rises from 0.60 to 0.70. At :math:`T_\mathrm{evap}` = 0 °C the map
gives R290 0.66 and R32 0.73. The map has no term in the temperature itself:
adding one does not lower the error at a left-out condition.

:math:`\eta_v` **and** :math:`f_{loss}` **stay simple.** They depend on
:math:`r_p` and :math:`N` alone. The measured :math:`\eta_v` also rises with the
evaporating temperature, which the figure above shows, and leaving that out
doubles its error on this compressor, from 0.008 to 0.017. The COP at a given duty hardly
changes with it, because the speed makes up for the flow, and on other
compressors the error stays as it was.

The speed is absolute: nothing is read relative to the rated speed of a machine.
The 60 rev/s only makes :math:`n` close to one. Another value would change the
constants and not the fitted function.

Interactive map explorer
========================

Move the evaporating-temperature slider and watch :math:`\eta_{ov}` shift while
:math:`\eta_v` and :math:`f_{loss}` stay put, and change the refrigerant between
R290 and R32. With R290 you can compare the
maps with the measured points whose evaporating temperature lies within
±2.5 K of the slider, drawn at their measured coordinates (pointing at one, or
tapping it, gives its residual against the map at its own temperature); the
region outside the measured data is marked. :math:`\eta_{ov}` is drawn for a
suction superheat of 5 K, the default of the models. The numbers shown are the raw map
values, before the range rule of the cycle (`Limits`_) is applied.

.. raw:: html
   :file: ../_static/html/compressor_map_widget.html

Limits
======

**Data domain.** The measured points span 30 to 110 rev/s and a convex hull
in pressure ratio and evaporating temperature that reaches :math:`r_p`
1.44 to 12.67 and :math:`T_\mathrm{evap}` −30.2 to 25.1 °C. Outside this
domain the maps are followed as they are: nothing is held, clamped or refused
there, and the result only carries the flag ``efficiency_extrapolated``
(:doc:`/results/result-keys`). The flag is common at ordinary operating
points, because the default speed floor is 15 rev/s and the ceiling 120 rev/s
or more: part load below 30 rev/s and full load above 110 rev/s are outside
the data. Towards low speed the maps fall fast and no measurement supports them
there: at :math:`r_p` = 3 and :math:`T_\mathrm{evap}` = 0 °C the map's
:math:`\eta_{ov}` for R290 is 0.60 at 30 and 0.46 at 15 rev/s. Against certified
part-load data the modelled COP is too low there
(:ref:`speeds outside the data <compressor-maps-low-speed>`).

**Range rule of the cycle.** Each evaluated quantity must lie in its range:
:math:`\eta_v > 0`, :math:`0 < \eta_{ov} \le 1` and
:math:`0 \le f_{loss} < 1`, all finite. A value outside makes the operating
point infeasible (``InvalidCompressorEfficiency``); nothing is clipped.
:math:`\eta_v` has no upper bound: it is a measured ratio, and eight of the 134
measured points lie above one. The default map stays below one at every pressure
ratio and speed; a scale can take it higher.

**One compressor for every machine.** The maps describe one R290 scroll, and
every default machine gets them, whatever its refrigerant, compressor type and
capacity. No constant depends on the refrigerant. It enters through the fluid
properties: those of the cycle, and the :math:`w` and :math:`p_c` that
:math:`\eta_{ov}` reads. Applied without calibration, the defaults give a COP bias of
+1.7 % for the ten scored air-to-water units (ASHPB) and +0.9 % for the five
scored air-to-air units (ASHP), all rated to EN 14511, whose test conditions
are in EN 14511-2 (CEN, 2022a); see :doc:`/validation/index`. The ASHPB mean
is close because errors offset: the machines without vapour injection run high
and those with it low. Two air-to-air units rated to
AHRI 210/240 are shown there but not scored. How much of the bias comes from
the compressor was not separated. The part-load shape is checked separately
against EN 14825 declarations (CEN, 2022b; :doc:`/validation/part-load`).
Neither standard is a source of the compressor data.

Following a target machine
==========================

A model takes no efficiencies of its own: the maps are the same for every
machine, and a target machine is followed by scaling them. The constructor
argument ``compressor_scale`` takes a
:class:`~tmhp.compressor_efficiency.CompressorMapScale`, with one factor for
each of the three quantities. :func:`tmhp.calibrate_compressor` finds
the level factor of :math:`\eta_{ov}`, ``k_ov``, from a product's published
operating points (:ref:`ashpb-compressor-calibration`);
:doc:`/validation/calibrated` shows how the error changes when it is fitted to
each ASHPB catalogue. The explorer above shows the maps unscaled.

References
==========

CEN. (2022a). *EN 14511-2:2022 — Air conditioners, liquid chilling packages
and heat pumps … — Part 2: Test conditions*. European
Committee for Standardization.

CEN. (2022b). *EN 14825:2022 — Air conditioners, liquid chilling packages and
heat pumps, with electrically driven compressors, for space heating and
cooling, commercial and process cooling — Testing and rating at part load
conditions and calculation of seasonal performance*. European Committee for
Standardization.

Ossorio, R., & Navarro-Peris, E. (2023). Testing of variable-speed scroll
compressors and their inverters for the evaluation of compact energy
consumption models. *Applied Thermal Engineering*, 230, 120725.
https://doi.org/10.1016/j.applthermaleng.2023.120725 (open access:
https://riunet.upv.es/handle/10251/204963)

Ossorio, R., Marchante-Avellaneda, J., & Navarro-Peris, E. (2024).
Development of compact empirical models for variable-speed compressors for
the prediction of energy consumption, mass flow and discharge temperature.
*Applied Thermal Engineering*, 244, 122666.
https://doi.org/10.1016/j.applthermaleng.2024.122666 (open access:
https://riunet.upv.es/handle/10251/209349)

Ossorio Santiago, R. J. (2024). *Modelling of heat pumps working with
variable-speed compressors* [Doctoral thesis, Universitat Politècnica de
València]. https://doi.org/10.4995/Thesis/10251/203104 — the measured
points are in "Appendix 1: Compressor Data 'scroll-R290'", PDF pp. 244–252
(not the "Appendix 1: Electro-mechanical losses" of §3.10).

Code and data
-------------

* :mod:`tmhp.compressor_efficiency` — the maps, the data domain, the range
  rule and the scale factors
  (`source <https://github.com/bet-lab/TMHP/blob/main/src/tmhp/compressor_efficiency.py>`_).
* `Coefficient archive README
  <https://github.com/bet-lab/TMHP/blob/main/validation/coefficients/ossorio-r290-2027-01-01/README.md>`_
  — the data, the fit, its scores, the figures and how to reproduce them.
* `points.csv
  <https://github.com/bet-lab/TMHP/blob/main/validation/coefficients/ossorio-r290-2027-01-01/points.csv>`_
  — the 134 measured points with their three quantities, as fitted.
