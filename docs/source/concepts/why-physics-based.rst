==================
Why physics-based?
==================

.. |cop| raw:: html

   <span class="glossary" data-term="cop">COP</span>

.. |epsilon-ntu| raw:: html

   <span class="glossary" data-term="epsilon-ntu">ε-NTU</span>

The name "Thermodynamic Models for Heat Pumps" describes *what*
TMHP is — a library of thermodynamic cycle models. *How* those
models are written is the part this page is about: every cycle is
solved from first principles, not fitted against catalogue data.

Most building-energy simulators take the opposite route. They model
a heat pump as an empirical curve fit — typically a polynomial in
(outdoor temperature, leaving-water temperature) calibrated against
the manufacturer's test points. That approach is cheap and accurate
*inside the calibration envelope*, but it carries three structural
limitations that this library was built to remove.

The three structural limits of curve fits
==========================================

.. list-table::
    :class: stack-narrow stack-term
    :header-rows: 1
    :widths: 30 35 35

    * -
      - Curve-fit models
      - TMHP
    * - **Operating range**
      - Tied to the manufacturer's test points; extrapolation is
        unreliable.
      - Refrigerant properties come from the EOS and hold across its
        range. The compressor efficiencies are maps fitted to 134
        measured points of one compressor: outside 30–110 rev/s and the
        measured range of pressure ratio and evaporating temperature they
        are extrapolated, and the result flags it
        (``efficiency_extrapolated``).
    * - **Refrigerant**
      - Baked into the fitted coefficients. Changing R410A → R290
        requires a new dataset.
      - The refrigerant is a constructor argument (``ref="R290"``). A
        pure or pseudo-pure CoolProp refrigerant works when it condenses
        below its critical temperature at the family's rating point and
        at the condensing temperatures the duty needs. With default
        settings the rating point condenses at about 57 °C in the water
        heaters, 45 °C in ``AirSourceHeatPump`` and 33 °C in
        ``GroundSourceHeatPump``. R41 (critical temperature 44.1 °C) is
        therefore refused by the water heaters although their delivery
        set point is 40 °C; with these settings R744 (31.0 °C) is refused
        by every family. User-defined ``HEOS::`` mixtures are not supported
        (:ref:`refused-outside-models`).
    * - **State visibility**
      - Cycle state is hidden behind the fit. You see |cop|; you
        don't see why.
      - Every cycle node (compressor in/out, expander in/out,
        evaporator / condenser saturation) is in the result frame
        at every step.

Two sources over the same three days
====================================

The figure below runs an air-source and a ground-source water heater,
ASHPB (air-to-water) and GSHPB, through the same three winter days. Both have the same cycle structure,
refrigerant (R290), nominal capacity (8 kW) and duty (6 kW into a
50 °C tank). Otherwise each runs the defaults of its family, which
differ: the air-source unit has 5 K of superheat and 5 K of subcooling,
the ground-source unit 5 K of superheat and 3 K of subcooling. Giving the
ground-source unit the air-source settings changes its COP by less than 0.1,
so the difference
between their COP curves comes mainly from the temperature each one
draws heat from. The outdoor air swings below freezing every
night, and below about 5 °C the outdoor coil frosts and has to be
defrosted (the penalty is deepest around 2 °C), so the air-source COP
falls further than the colder air alone would explain. The ground-loop
fluid dips by a few kelvin only while the heat pump is making hot
water, and recovers between draws. Both curves come out of the cycle,
heat-exchanger, frost and borehole models; no coefficient is fitted to
either machine.

.. figure:: ../_static/source_cop_timeseries.svg
    :alt: Two stacked panels over 72 hours. Panel (a): outdoor air
        swinging between about -8 and +4 °C, and ground-loop fluid
        between about 12.5 and 15.4 °C. Panel (b): system COP of the
        air-source unit between about 2.1 and 2.6, and of the
        ground-source unit between about 3.2 and 3.4.
    :align: center
    :width: 100%

    Source temperature (a) and system COP at the same duty (b) of an
    air-source and a ground-source unit over three winter days. The
    load is hot water only and the ground starts near its undisturbed
    temperature, so the loop stays at 12.5–15.4 °C: in midwinter, with a
    space-heating load drawing on the field, the loop runs colder than
    this. The outdoor air is a synthetic profile (a 5 K daily swing on
    a 3 K cold spell), and each COP is the steady state of the running
    machine at that hour's source temperature — thermostat on and off
    cycles are not included. Reproduce:
    ``uv run python scripts/visualization/source_cop_timeseries.py``.

What gets solved at every time step
====================================

Each model family couples a closed refrigerant cycle to its surrounding
system. Boiler families target tank charge; ASHP (air-to-air) and GSHP
target indoor-unit load, with positive ``Q_r_iu`` selecting cooling
and negative ``Q_r_iu`` selecting heating. The cycle solver then finds a
feasible low-power operating point rather than evaluating fitted
coefficients.

.. list-table::
    :header-rows: 1
    :widths: 35 65

    * - Sub-model
      - Method
    * - Refrigerant state points
      - `CoolProp <http://www.coolprop.org>`_ (REFPROP-grade EOS).
    * - Compressor work
      - Three measured maps — volumetric efficiency η\ :sub:`v`,
        overall efficiency η\ :sub:`ov` (at the inverter input) and
        heat-loss share f\ :sub:`loss` — with ten constants in all, fitted
        to 134 measured points of one 46 cm³ R290 scroll compressor.
        η\ :sub:`v` and f\ :sub:`loss` are evaluated at pressure ratio
        and shaft speed, η\ :sub:`ov` at the isentropic work per m³ of
        suction gas, the discharge pressure and the shaft speed. No
        isentropic or electromechanical efficiency is defined. A specific
        machine is matched with
        :class:`~tmhp.CompressorMapScale` or
        :func:`~tmhp.calibrate_compressor`.
    * - Condenser / evaporator
      - |epsilon-ntu| heat exchanger model.
    * - Outdoor unit fan
      - Single-zone VAV fan power curve of PNNL-26917 with a floor of
        10 % of rated power, air-side ε-NTU.
    * - Borehole (GSHP)
      - g-function via
        `pygfunction <https://github.com/MassimoCimmino/pygfunction>`_.
    * - PV / solar thermal
      - `pvlib <https://pvlib-python.readthedocs.io>`_-driven
        irradiance and power.
    * - Cycle closure
      - Internal minimisation → optimal evaporating temperature.

The model families reuse the same core cycle — what changes is the source boundary (air / ground / water),
the demand boundary (DHW tank or building load), and optional PV / STC /
ESS subsystems.

The compute trade-off
=====================

Solving an EOS state at every cycle node is more expensive than
evaluating a polynomial, and nearly all of the cost is in the steps on
which the compressor runs. On one core, a compressor-on step of an
ASHPB with default settings takes of the order of milliseconds to tens of
milliseconds: a few milliseconds at an unconstrained point, several
tens where an operating limit makes the step search for the largest
duty that runs (an R32 unit charging its tank close to the condensing
limit, for example). A step with the compressor off costs a small
fraction of a millisecond. A day of one-minute steps therefore takes
from a fraction of a second to about a minute, depending on how often
and where the compressor runs, and a year of one-minute steps with the
compressor on a third of the time (about 175,000 compressor-on steps)
takes from about ten minutes to a few hours.

If that is still too slow for your use case, a fitted surrogate is
the right escape hatch. TMHP tracks commercial catalogue data
well enough (see :doc:`../validation/index`) that you can train the
surrogate against this library itself, without collecting fresh
bench data.
