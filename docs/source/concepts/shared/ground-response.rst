===============
Ground response
===============

The ground-source models (:doc:`/models/gshpb`, :doc:`/models/gshp`) turn the heat they take
from the ground into the temperature of the fluid that comes back. They start from a steady
borehole: a wall temperature that follows the load history, and a resistance between wall and
fluid. By default they add what happens inside the borehole, because fluid, pipe and grout
hold heat and the fluid needs minutes to pass through. The addition matters for the first
hours of every run, which for a heat pump that cycles is all of it.


.. _contents:

The steady model
================

``g-function``
    The borehole-wall response of the whole field to a unit load step,
    :math:`g(t)` [m·K/W], computed once by
    `pygfunction <https://github.com/MassimoCimmino/pygfunction>`_ from finite line
    sources (Cimmino and Bernier 2014) and superposed over the load history
    (:class:`tmhp.g_function.GFunction`,
    :class:`tmhp.ground_coupling.AggregateGFunctionCoupler`).

Borehole resistance
    The fluid-to-wall resistance :math:`R_b^*` [m·K/W] from the multipole method, with
    Hellström's (1991) correction for the fluid temperature along the depth
    (:func:`tmhp.borehole.calc_borehole_thermal_resistance`).

Fluid temperatures
    :math:`\bar T_f = T_b - q' R_b^*` and
    :math:`T_{in/out} = \bar T_f \mp Q / (2 \dot m c_p)`, with :math:`T_b` the wall
    temperature and :math:`q'` the extraction per metre of borehole.

"Steady" is the inside of the borehole, a resistance with no heat capacity. The ground is
transient in both models, and the dynamic model uses the same resistance and the same
g-function. ``borehole_dynamics=False`` gives the steady model alone; it moves the fluid by
:math:`q' R_b^*`, about 5 K for the default machine at its rated load, at every start and stop.


Dynamic borehole model
======================

.. drawing:: borehole-as-modelled
   :name: borehole-as-modelled
   :alt: Three views of one borehole. The real cross-section has two pipes in grout. The model replaces it by a cylinder with one node for the fluid, one for the pipes, several for the grout, a wall without heat capacity and nodes in the ground. Along the depth the fluid travels down and up the U-tube and takes up heat on the way.

   The borehole and how the model sees it. The cylinder keeps the heat capacity of the real
   section and its steady resistance :math:`R_b^*`; the U-tube adds the time the fluid needs
   to travel through it. ``T_bhe`` and ``T_bhe_f_in``, ``T_bhe_f_out`` are result columns.

:class:`~tmhp.GroundSourceHeatPumpBoiler` (with its solar and PV variants) and
:class:`~tmhp.GroundSourceHeatPump` use this borehole without further inputs:

.. code-block:: python

   import numpy as np

   from tmhp import GroundSourceHeatPumpBoiler
   from tmhp.borehole_capacity import enable_borehole_dynamics

   model = GroundSourceHeatPumpBoiler(H_b=150.0, dt_s=600.0)
   model.borehole_dynamics                  # 'transit': dynamic borehole, transit resolved
   df = model.analyze_dynamic(              # one hour in 10-minute steps, no draw
       simulation_period_sec=3600,
       dt_s=600,
       T_tank_w_init_C=50.0,
       dhw_usage_schedule=np.zeros(6),      # m³/s per step
       T0_schedule=np.full(6, 5.0),         # outdoor 5 °C
   )

   steady = GroundSourceHeatPumpBoiler(H_b=150.0, dt_s=600.0, borehole_dynamics=False)
   enable_borehole_dynamics(model, rhoc_g=3.0e6)   # the same model with a known grout

The heat capacities of fluid, pipe wall and grout default to water, HDPE (1.8 MJ/(m³·K)) and
a set, saturated grout (3.4 MJ/(m³·K)). The grout is the one input the steady model does not
need. Pass ``rhoc_g`` when it is known: measured values run from 3.0 to 3.6 for seven
commercial grouts (Albers et al. 2024) to 3.84 for a bentonite-based one (Javed 2010), and
between 3.0 and 3.9 the mean fluid temperature after one hour at 30 W/m changes by 0.2 K.

.. list-table:: The ``borehole_dynamics`` argument of the models
    :header-rows: 1
    :widths: 18 82

    * - Value
      - Borehole
    * - ``None`` (default)
      - Dynamic wherever the model can use it, steady where it cannot (below).
        Nothing is raised or warned: ``model.borehole_dynamics`` is
        ``"transit"`` or ``"off"``, and ``model.borehole_dynamics_note`` says
        why it is off.
    * - ``True``
      - Dynamic, or :class:`ValueError` with the reason.
    * - ``False``
      - Steady: the borehole as a resistance with no heat capacity (the
        steady model above).

.. dropdown:: When the default keeps the steady borehole

   The response is built for one borehole resistance and one loop flow
   (:ref:`limits <ground-response-limits>`), so the default keeps the steady borehole when

   - ``variable_Rb`` or a variable ground flow (``ground_flow_control`` other than
     ``"constant"``) is used;
   - the model was given its own ``ground_coupler``, which owns the response;
   - the flow is so low that the loop temperature difference alone,
     :math:`H / (2 \dot m c_p)`, is not below :math:`R_b^*` (a trickle against a supplied
     resistance);
   - the cross-section cannot be mapped onto the equivalent cylinder (pipes that fill the
     borehole, a supplied :math:`R_b` below the fluid-to-pipe resistance).


How long the difference lasts
=============================

.. chart:: xy-chart
   :data: ground-step-response
   :name: ground-step-response-chart
   :alt: Temperature drop after a constant extraction starts, on a time axis from one minute to 30 days. The steady borehole drops the fluid entering the heat pump by 3.5 K at once. The dynamic borehole holds it for 7 minutes and reaches the steady one after about a day. Below, the share of the heat that came out of the borehole itself falls from 100 % to 15 % after a day.

   Drop below the undisturbed ground after a constant extraction of 30 W per metre starts, the
   rated load of the default 8 kW GSHPB. Half the loop flow is 15 L/min; the third borehole
   has a radius of 55 mm in rock with 3.0 W/(m·K) and 2.2 MJ/(m³·K).

Until the first pass through the U-tube returns, after 6.9 minutes at the default flow, the
heat pump gets the fluid it started with. The fluid then falls behind the steady one because
the heat comes out of the borehole first: the default borehole holds 68 kJ/(m·K), twice the
heat of the soil it replaces. The mean fluid temperature is 1.5 K above the steady one after an
hour, 0.6 K after six hours and 0.2 K after a day. The tail is long, since a borehole that lags
by a fixed time :math:`\Delta t` stays :math:`q' \Delta t / (4 \pi k_s t)` behind, but after 30
days only 0.01 K is left. A narrow borehole in rock settles sooner, a low loop flow later.

Treating the fluid as one node instead of a travelling column (``transit=False``) misplaces the
first minutes: the fluid leaving the borehole then starts *above* the undisturbed ground,
because the loop temperature difference appears at once. The models never choose it by
themselves.


What changes in a run
=====================

A heat pump that starts and stops runs on a borehole that has not settled. With the
dynamic borehole the fluid that enters it is warmer in heating and cooler in cooling than
the steady borehole gives, and the COP is higher.

.. chart:: run-chart
   :data: ground-cycling
   :name: ground-cycling-chart
   :alt: Fluid entering the heat pump and COP over three hours of cycling, with the steady and the dynamic borehole. In heating with 10 minutes on and 20 minutes off the steady model drops the fluid to about 11 °C at every start; the dynamic model keeps it near 14 °C.

   The default machines in one-minute steps, the last three of twelve hours of cycling; the
   compressor runs in the shaded periods. Hot water is the 8 kW GSHPB on a 500 L tank with a
   draw of 1.4 L/min, which keeps the tank between 52 and 62 °C. Heating and cooling are the
   4 kW GSHP at full load, with the room at 20 °C and 5 °C outdoors, or at 26 °C and 32 °C
   outdoors. The COP counts the compressor, the pump and the fans.

The steady model moves the fluid the moment the compressor starts. In the dynamic model the
fluid holds until the first pass through the U-tube returns, and the run ends long before the
borehole has caught up. While the compressor is off, the curves are the fluid of a loop that
keeps circulating; the model does not use them.

With 10 min on and 20 min off, the fluid entering the running heat pump is on average 2.5 K
warmer for hot water, 3.1 K warmer in heating and 4.3 K cooler in cooling, and the COP is 5,
7 and 14 % higher. With 1 h on and 2 h off the COP is 3, 5 and 10 % higher. A day of the
default boiler and its 101 L tank, with 4 L/min drawn from 6 to 9 h and from 17 to 22 h, gains
1.3 K and 2 %. Cooling gains the most because the ground then takes up the load and the heat of
the compressor, while in heating it gives only the load less that heat.


.. _ground-response-limits:

Limits
======

- **One flow, one resistance.** The response holds for the loop flow it was built with. With
  ``variable_Rb`` or a variable ground flow the models keep the steady borehole, and
  ``enable_borehole_dynamics`` refuses them. It accepts ``transit=False`` with a variable flow,
  with the error at every start that the chart above shows.
- **A loop that keeps circulating.** The fluid is taken to circulate also while the heat pump is
  off. A pump that stops leaves the fluid standing, and the outlet then moves less than the model
  says: after six hours of 10 min on / 20 min off, the mean over a run is 3 % of :math:`R_b^*`
  smaller, and 12 % smaller (0.6 K at 30 W/m) in the first minute after a restart. The model is on the cold side for extraction.
- **Runs inside a step.** The history holds step-average loads. A run that covers part of a step
  is resolved for that step only; in the steps after it the fluid is off by up to
  0.09 :math:`R_b^*` per unit load (0.4 K at 30 W/m).
- **One-dimensional section.** The pipe layout enters through the resistance only. Against a
  finite-element model of the real section the correction is within about 5 % of :math:`R_b` for
  most boreholes (:doc:`/validation/ground-response`).
- **Borehole only.** The fluid in headers, in horizontal runs and in the heat pump adds heat
  capacity and transit time that are not modelled. In a field the transit uses the mean circuit.
- **Constant ground temperature.** As in the steady model: no seasonal surface wave and no
  geothermal gradient.

Fields other than a rectangle of equal boreholes, other pipes and the g-function of a field
are on :doc:`/concepts/shared/bore-fields`. The comparisons with independent solutions are on
:doc:`/validation/ground-response`.


How it works
============

.. dropdown:: The section, the long-time g-function and the transit
   :name: ground-response-transit

   **Section.** The cross-section is mapped onto the equivalent cylinder of Xu and Spitler
   (2006): a fluid node, the pipes lumped at the radius :math:`r_{eq} = \sqrt{n}\, r_{po}` that
   keeps the grout cross-section, and so its heat capacity, exact, a grout annulus whose
   conductivity makes the steady resistance the :math:`R_b^*` of the model, and the ground. It is
   solved with log-spaced finite volumes and backward Euler
   (:class:`tmhp.borehole_capacity.EquivalentCylinderBorehole`).

   **Splice.** A g-function built from line sources behaves at short times like an infinite line
   source at :math:`r_b`, which has already filled the borehole with soil. The dynamic fluid
   response to a unit load step is therefore (Yavuzturk and Spitler 1999)

   .. math::

      S_{dyn}(t) = g(t) - G_{ILS}(r_b, t) + S_{cap}(t),

   with :math:`S_{cap}` the response of the section and
   :math:`G_{ILS} = E_1(r_b^2 / 4 \alpha t) / (4 \pi k_s)`. Since
   :math:`S_{cap} \to R_b^* + G_{ILS}`, the correction vanishes at long times. In a field every
   borehole responds alone at these time scales, so the same correction is added to the field
   g-function.

   **Transit.** The fluid is in plug flow along the U-tube and exchanges heat with the section at
   every depth. In the Laplace domain one pass multiplies the fluid temperature by
   :math:`E(s) = \exp[-(s C_f + Y(s)) H / \dot m c_p]`, where :math:`Y(s)` is the admittance of
   the section, so the outlet response to a load step is
   :math:`\frac{H}{\dot m c_p} \frac{1}{s} \sum_{k \ge 1} E^k`: nothing before one transit time
   :math:`t_{tr} = C_f H / \dot m c_p`, and the :math:`k`-th pass arriving at
   :math:`k\, t_{tr}`. The series is inverted numerically (fixed Talbot). It is used alone for the
   first eight transit times and blended into the one-node response by 24
   (:func:`tmhp.borehole_capacity.loop_outlet_response`).

   **Drop-in kernel.** :class:`tmhp.borehole_capacity.DynamicGFunction` tabulates
   :math:`K(t) = S_{dyn}(t) - R_b^*`, referred to the outlet. It is callable like the g-function,
   so the steady relations of the models return the dynamic temperatures, exactly for
   piecewise-constant loads. ``T_bhe_f_out`` and ``T_bhe_f_in`` are then the dynamic outlet and
   inlet and ``T_bhe_f`` their mean. ``T_bhe`` is the physical borehole wall, the superposition of
   the same loads with the wall response; the solar ground-charging variants read it as the
   collector inlet.

.. dropdown:: Local and effective resistance

   :math:`R_b` is the resistance of the two-dimensional cross-section. The fluid temperature
   needs the effective :math:`R_b^*`, which also contains what happens along the depth: the fluid
   temperature changes on its way down and up, and the two legs exchange heat. The section and the
   loop both settle to :math:`R_b^*`. What differs is when the part along the depth appears. The
   loop builds it up as the fluid travels round: the inlet follows the load at once, so the mean
   of inlet and outlet drops by :math:`q' H / (2 \dot m c_p)` immediately. The one-node section
   treats it as part of the grout resistance, which is slower.

   At the default flow :math:`R_b^*` is 5 % above :math:`R_b`; at half of it 19 %. The two
   responses meet within 2.5 % of :math:`R_b^*` at eight transit times for 6 to 24 L/min per
   borehole. Inside a field with unequal depths or series circuits the depth-resolved fluid and
   wall temperatures are pygfunction's (:ref:`mixed inlet temperature <bore-field-boundary>`).

.. _a-compressor-that-runs-part-of-a-step:

.. dropdown:: A compressor that runs part of a step

   The boilers let the thermostat switch inside a step: a row can report a compressor that ran for
   a fraction :math:`f` of it. The ground history keeps the step-average load
   :math:`f\,q'_{run}`, while the fluid the compressor sees carries the running load
   :math:`q'_{run}`. With the step-average response only the share :math:`f` of the steady terms
   would be cancelled, and :math:`(1 - f)\, q'_{run} (R_b^* - H / 2 \dot m c_p)` would appear at
   the first instant: 70 % of the steady model's drop for a compressor that runs 30 % of the step.

   The models therefore ask the coupler for the response over the run itself,
   :math:`[t_n, t_n + f\,\Delta t]`, under the running load
   (``preview_wall_temperature_rise(n, time, q_run, window_s=f * dt)``):

   .. math::

      \bar T_{out,run} = T_s &- \sum_{i<n} \Delta q_i\, \bar K(t_n - t_i;\, f \Delta t)
          - (q'_{run} - q'_{n-1})\, \bar K(0;\, f \Delta t) \\
          &- q'_{run} \left(R_b^* - \frac{H}{2 \dot m c_p}\right),

   with :math:`\bar K(\tau; w)` the mean of the kernel over :math:`[\tau, \tau +
   w]`. The running fluid is then continuous in :math:`f`: it tends to the fluid
   at :math:`t_n` as the run vanishes and equals the whole-step value at
   :math:`f = 1`. Pulses of the last six hours are integrated exactly over the
   window; older ones use the step-mean table with a correction that takes the
   response as linear across one step (error under 0.001 K).

   The run is taken as one block at the start of the step. The first run is exact; what is left
   afterwards is the history, which records a run as its step average
   (:ref:`size of that error <run-window-errors>`).


References
==========

Albers, A., Huttenloch, P., Zorn, R., Steger, H., & Blum, P. (2024).
Determination of thermal properties of grouting materials for borehole heat
exchangers (BHE). *Geothermal Energy*, 12, 36.
https://doi.org/10.1186/s40517-024-00316-3

Cimmino, M., & Bernier, M. (2014). A semi-analytical method to generate
g-functions for geothermal bore fields. *International Journal of Heat and
Mass Transfer*, 70, 641-650.

Hellström, G. (1991). *Ground Heat Storage: Thermal Analyses of Duct Storage
Systems*. University of Lund.

Javed, S. (2010). *Design of ground source heat pump systems: Thermal
modelling and evaluation of boreholes* (Licentiate thesis, Technical report
D2010:02). Chalmers University of Technology.

Xu, X., & Spitler, J. D. (2006). Modeling of vertical ground loop heat
exchangers with variable convective resistance and thermal mass of the fluid.
*Proceedings of Ecostock 2006*.

Yavuzturk, C., & Spitler, J. D. (1999). A short time step response factor
model for vertical ground loop heat exchangers. *ASHRAE Transactions*, 105(2),
475-485.


API
===

The classes and functions of :mod:`tmhp.borehole_capacity`,
:mod:`tmhp.g_function` and :mod:`tmhp.ground_coupling` are documented on
:doc:`/api/support/heat-transfer`.
