=========================
Refrigerants and CoolProp
=========================

Choose a working fluid with the ``ref`` constructor argument. TMHP takes the
properties of every state point from `CoolProp <https://www.coolprop.org>`_, so
a model runs with a pure or pseudo-pure CoolProp refrigerant as long as the
cycle stays subcritical. How hot it can condense is set by the compressor:

.. chart:: range-chart
   :data: refrigerant-limits
   :name: refrigerant-limits-theory
   :alt: Condensing limits of nine refrigerants from 65 °C for R32, R407C and R410A to 100 °C for R600a, each below the critical temperature of the fluid.

   Each bar ends at the default ``T_cond_max``, the condensing temperature of the
   highest pressure the compressors sold for that fluid work at. It always lies
   below the critical temperature, where the cycle of TMHP would end. On the
   right is the highest set point this leaves for the tank of the default ASHPB.

To choose between fluids, see :doc:`/tutorials/swap-refrigerant`. To see how the
state points of two fluids differ, use the
:ref:`Cycle explorer <cycle-explorer>`.

The contract
============

These fluids run without further settings, and so do R407C, R717, R1234yf and
R1234ze(E):

.. code-block:: python

   from tmhp import AirSourceHeatPumpBoiler

   AirSourceHeatPumpBoiler(ref="R32")        # difluoromethane
   AirSourceHeatPumpBoiler(ref="R290")       # propane
   AirSourceHeatPumpBoiler(ref="R410A")      # pseudo-pure blend
   AirSourceHeatPumpBoiler(ref="R134a")
   AirSourceHeatPumpBoiler(ref="R600a")      # isobutane

Swapping the fluid keeps the rated capacity, because the model sizes another
compressor. The default displacement is the one compressor catalogues give for
the capacity, with the fluid's own suction density and enthalpy rise
(:doc:`/validation/defaults`). The rated speed is then solved at the rating
condition of the model (:doc:`/concepts/shared/compressor`) and moves little:

.. list-table:: Default compressor by refrigerant
    :header-rows: 1
    :widths: 40 15 15 15 15

    * - Model
      - R32
      - R290
      - R134a
      - R600a
    * - 15 kW ASHPB: displacement [cm³/rev]
      - 45
      - 84
      - 110
      - 203
    * - 15 kW ASHPB: rated speed [rev/s]
      - 55
      - 57
      - 60
      - 61
    * - 8 kW GSHPB: displacement [cm³/rev]
      - 24
      - 45
      - 59
      - 108
    * - 8 kW GSHPB: rated speed [rev/s]
      - 63
      - 67
      - 72
      - 72

Every rated speed lies inside the 30–110 rev/s of the data behind the default
compressor maps. The machine is thus another one for each fluid. Changing ``ref``
does not predict what happens when an existing heat pump is refilled.

Not supported
-------------

A refrigerant that becomes supercritical at the temperatures it has to heat, and
a mixture you define yourself, are outside the models.

.. dropdown:: How a user-defined mixture fails

   User-defined ``HEOS::`` mixtures. With the reference state left to be
   solved (``rps_rated`` and ``m_dot_ref_rated`` omitted), construction fails
   in one of two ways.

   - With the default compressor displacement, every model raises CoolProp's
     ``ValueError`` while it estimates the displacement at the rating point
     (:func:`tmhp.default_inputs.estimate_displacement`), whatever
     ``T_cond_max`` is: ``Unable to use input parameter [Tcrit]`` for
     ``HEOS::R32[0.7]&R1234yf[0.3]``, whose critical point CoolProp does not
     evaluate, and ``phase envelope must be built to carry out HSU_P_flash
     for mixture`` for ``HEOS::R32[0.5]&R125[0.5]``.
   - With ``V_cmp_ref`` given, ``HEOS::R32[0.7]&R1234yf[0.3]`` fails with
     the same ``Tcrit`` error and ``HEOS::R32[0.5]&R125[0.5]`` raises TMHP's
     own ``ValueError``, ``no default T_cond_max``. With ``T_cond_max=None``
     as well, ``HEOS::R32[0.5]&R125[0.5]`` makes the space-conditioning
     models (``AirSourceHeatPump``, ``GroundSourceHeatPump``) raise
     :class:`~tmhp.reference_state.ReferenceStateError`
     (``reference_capacity_inconsistent``), and the boiler
     constructors (``AirSourceHeatPumpBoiler``,
     ``GroundSourceHeatPumpBoiler``, ``WaterSourceHeatPumpBoiler``) run for
     more than a minute without returning.

   With both given, the constructor does not solve the reference state.
   ``HEOS::R32[0.5]&R125[0.5]`` with ``V_cmp_ref=45e-6``, ``T_cond_max=None``,
   ``rps_rated=60`` and ``m_dot_ref_rated=0.04`` then builds every model,
   and ``analyze_steady`` of ``AirSourceHeatPump`` (cooling and heating) and
   of ``AirSourceHeatPumpBoiler`` returns the off row, with
   ``failure_reason == "cycle_invalid"``, at each of the three points tried
   for each.

.. _subcritical-operation-r32-r290-r410a-r134a:
.. _supercritical-transcritical-operation-r744-not-supported:
.. _mapping-coolprop-errors-to-failure-reason:

The critical temperature is a hard limit
========================================

The cycle condenses: vapour enters the condenser superheated, passes the
two-phase region at one pressure and leaves as subcooled liquid. Above the
critical temperature there is no two-phase region and no condensing temperature
to solve for. For the refrigerants in the chart the compressor's limit is reached
first, so a request that is too hot returns
``failure_reason == "condensing_temp_above_max"``. With a tank above the critical
temperature itself the reason is ``cycle_invalid``. :doc:`/results/failure-reasons`
gives the cause and the remedy of both.

R744 (carbon dioxide) is the refrigerant this excludes. Its critical temperature
is 31 °C, and water at 50–65 °C can only be heated by a transcritical cycle with a
gas cooler in place of the condenser. The boilers refuse a refrigerant whose
critical temperature is not above the delivery set point ``T_mix_w_out``, with or
without ``rps_rated``::

   AirSourceHeatPumpBoiler(ref="R744")
   # ValueError: ref='R744': its critical temperature (31.0 degC) is not above
   # the delivery set point T_mix_w_out=40.0 degC, so no subcritical cycle of
   # R744 can heat the water; ... choose a subcritical refrigerant, for
   # example R290, R32 or R134a

The space-conditioning models, and a boiler asked for colder water than that, fail
while the rating point is solved. The message starts with
``reference_capacity_inconsistent`` and names the condensing and the critical
temperature (:doc:`/concepts/shared/compressor`).

.. _why-coolprop-specifically:

Why CoolProp
============

- **Coverage:** pure and pseudo-pure refrigerants share one call, so the cycle is
  calculated from first principles for each without a curve fit of its own.
- **Quality:** it evaluates published reference equations of state.
- **Licence:** MIT, so it can be installed and redistributed with TMHP.

For the state-point helpers TMHP adds, see :doc:`../api/support/refrigerant-thermo`.
