======================
Ground response checks
======================

The ground-source models compute the borehole wall and the loop fluid from the loads on the
ground (:doc:`/concepts/shared/ground-response`). Their dynamic borehole agrees with solutions
that share no code with it: within 0.01 K for the wall and the mean fluid and within 0.03 K for
the fluid entering the heat pump, at the rated load of the default machine. What no such solution
covers is the shape of the cross-section, which was compared with a finite-element model.


Response to a constant load
===========================

.. chart:: xy-chart
   :data: ground-response-checks
   :name: ground-response-checks-chart
   :alt: Temperature drop after a constant extraction of 30 W/m starts, from one minute to ten days: curves of the model and points of an independent solution for the borehole wall, the mean fluid and the fluid entering the heat pump. The points lie on the curves.

   The borehole of the default 8 kW GSHPB, 30 W/m. Wall: heat capacity of the borehole switched
   off, against the analytical hollow-cylinder source. Mean fluid: the section solved with finite
   volumes, against its Laplace solution. Fluid entering the heat pump: the response the model
   uses, against a circulating loop marched in time for six hours.

Wall
    With the heat capacity switched off the wall has an exact solution, the hollow-cylinder source
    (Carslaw and Jaeger 1959). A line source at the borehole radius, which the steady model uses,
    gives a wall that starts later and joins it after hours.

Mean fluid
    The Laplace solution uses the analytical admittance of the continuous section (Bessel
    functions) and shares no code with the finite-volume march. The difference stays below
    0.0002 m·K/W, 0.1 % of :math:`R_b^*`, and shrinks on a finer grid.

Fluid entering the heat pump
    The time-domain loop cuts the fluid path into 120 segments, each with its own radial chain, and
    moves the fluid one segment per step. It has the pass that returns after one transit time, the
    blend into the one-node response between 8 and 24 transit times, and everything after it.


The steady model
================

- The borehole resistance agrees with the closed-form first-order multipole solution within
  0.1 % and with a multipole solution of order 10 within 0.01 %.
- The g-function of a single borehole agrees with a direct integration of the finite line source
  within 0.1 % from one hour to 30 days. After a year the two are 0.3 % apart, because the model
  keeps the wall at one temperature along the depth and the integral keeps the heat uniform.


.. _run-window-errors:

A run that covers part of a step
================================

When the compressor runs for the first share of every step, the models take the response over the
run itself (:ref:`how it works <a-compressor-that-runs-part-of-a-step>`). Its error against the marched loop is
much smaller than with the step-average load, and next to nothing in the first run.

.. list-table:: Largest error of the mean outlet rise while running, per unit load, as a fraction of :math:`R_b^*`: default borehole, several hours of steps
    :name: ground-response-part-step-error
    :header-rows: 1
    :widths: 28 18 18 18 18

    * - Step, run share
      - Run window
      - Step-average load
      - Steady model
      - First run, run window
    * - 600 s, 0.3
      - 0.02
      - 0.53
      - 0.72
      - 0.000
    * - 600 s, 0.7
      - 0.01
      - 0.24
      - 0.72
      - 0.000
    * - 3600 s, 0.3
      - 0.09
      - 0.51
      - 0.62
      - 0.002
    * - 60 s, 0.5
      - 0.04
      - 0.36
      - 0.72
      - 0.000

A thermostat that starts the compressor late in a step starts it from a borehole at rest, for which
the position inside the step does not matter. The step after it sees that start spread over the
whole step, which is the error in the table.


Against models with more physics
================================

The section is the equivalent cylinder of ``geolink.borehole.equivalent_cylinder``, which geolink's
technical note compares with a load-driven two-dimensional finite-element model of the real
cross-section, pipes in place. For most DN32 sections the correction is within 5 % of :math:`R_b`
between 0.5 h and 2 h and within about 2 % after 4 h. The exceptions are a 0.2 m borehole with
low-conductivity grout (7.4 %, on the conservative side) and pipes close to the wall of a 0.2 m
borehole (4.6 %, on the other side). That comparison maps the section to the local resistance; the
models map it to the effective :math:`R_b^*`, which it does not cover.

Against the short-time-step response of GHEDesigner, the same family of model, the section differs
by 2 to 5.5 % of :math:`R_b` at one hour and by less than 0.0006 m·K/W after a day.


References
==========

Carslaw, H. S., & Jaeger, J. C. (1959). *Conduction of Heat in Solids*
(2nd ed.). Oxford University Press.
