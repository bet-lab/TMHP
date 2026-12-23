.. rst-class:: model-theory

===============================
Solar collector, PV and battery
===============================

A composed boiler variant adds a solar thermal collector, or solar power with
a battery, to a base boiler; a UV lamp is attached with ``uv=`` instead
(`UV lamp`_). The ASHPB and GSHPB variants use the same subsystems. The
variants of each family are in the Composed variants sections of
:doc:`/concepts/models/ashpb` and :doc:`/concepts/models/gshpb`, and a day run
through them, with the keys they add, is in :doc:`/models/solar-and-battery`.

.. _ashpb-solar-inputs:

Solar inputs and the collector model
------------------------------------

**Irradiance inputs.** ``I_DN_schedule`` is the **direct-normal**
irradiance (beam on a surface facing the sun) and ``I_dH_schedule`` the
**diffuse-horizontal** irradiance, step averages in W/m². They are not
added: the collector (and the PV array) transposes them to its own plane —
beam ``I_DN·cos θ``, sky diffuse (Perez by default) and ground reflection
(``albedo`` 0.2) — with the sun position of the step. For measured
global-horizontal data (e.g. KMA hourly GHI) split it first with
:func:`tmhp.weather.decompose_ghi_to_poa`, whose ``dni`` / ``dhi`` columns
are these two schedules.

**Site and clock.** The sun position needs where and when:
``latitude`` / ``longitude`` (default Seoul, 37.57 °N 126.98 °E),
``utc_offset_h`` (default 9, KST) and ``start_time``, the local standard
time of simulation second 0 (default 00:00 on 20 March, a year-average sun
path). Set ``start_time`` to the first timestamp of your weather data,
at local midnight so that the boiler's clock schedules agree. A beam given
while the sun is below the horizon for a whole step is dropped with a
warning: it means the site or the clock does not match the data.

**Collector.** :class:`~tmhp.subsystems.SolarThermalCollector` uses the
ISO 9806 / EN 12975 quasi-steady efficiency coefficients. The water gains, over
each piece of the collector it passes,
``ṁ·c_p·dT/dA = η0·(K_b·G_b + K_d·G_d) − a1·ΔT − a2·ΔT·|ΔT|`` with ``ΔT`` its own
temperature above the outdoor air, solved in closed form, and the ASHRAE
incidence-angle modifier is ``K_b = 1 − b0·(1/cos θ − 1)``. The standard writes
the loss once, at the mean of inlet and outlet: at its test flow both give the
same heat, within 0.4 W/m² of the default collector. Along the flow the outlet
also holds at small flows, where it approaches the stagnation temperature and
never passes it; the coefficients stay those of the test flow, so the weaker
heat transfer to slow water is not included. ``T_stc [°C]`` is the uniform
temperature at which the running collector would lose what it loses; on a step it
runs for only a part, ``Q_l_stc [W]`` also holds the idle part, which loses all it
absorbs. ``A_stc`` is the
area the coefficients refer to. The defaults are a representative
single-glazed flat plate (``eta0_stc`` 0.78, ``a1_stc`` 3.6 W/(m²·K),
``a2_stc`` 0.015 W/(m²·K²), ``b0_stc`` 0.10; stagnation about 170 °C at
1000 W/m²); take them from a datasheet for a given product. The pumped
loops circulate the ISO test flow, 0.02 kg/(s·m²) of collector, unless
``dV_stc_w`` is set. The former construction parameters (``A_stc_pipe``,
``alpha_stc``, ``h_o_stc`` …) are accepted with a ``DeprecationWarning``.

**Loop control.** A pumped loop is run by a differential controller. A
stopped pump starts when the idle collector is ``dT_stc_on`` (6 K) above the
sink and its running outlet would also be ``dT_stc_off`` (2 K) above it, so
that the run would not stop at once; a running pump runs on while its outlet
stays ``dT_stc_off`` above the sink. Either way the pump runs only while the
heat it collects exceeds the pump power and the outlet stays below
``T_stc_boil`` (100 °C). Charging the tank
stops at ``T_stc_tank_max`` (85 °C) within the step, and so does circulation
once the outlet reaches ``T_stc_boil`` as the tank warms:
``stc_runtime_fraction [-]`` is the share of the step the loop ran, and the
flow, pump power and delivered heat are step averages. After the tank has
reached its limit a loop charging the tank starts again only once the tank is
2 K below it. A loop charging the ground loop of a GSHPB (the ground variant,
and the routed variant on a step it sends to the ground) has no storage limit:
it runs while the tank is held at its limit, and the tank stays held until it
is 2 K below the limit.
Every step closes ``Q_sol_stc = (Q_stc_w_out − Q_stc_w_in) + Q_l_stc`` with
``Q_stc_w_out − Q_stc_w_in = Q_solar_tank + Q_solar_ground``, a sink a variant
does not report counting as 0: the tank loops and the preheat circuits deliver
the heat to the tank, the GSHPB ground variant to the ground loop, and the
routed variant to the one sink it chooses on the step.

With the default flow (the ISO test flow) the running outlet is only a few
kelvin above the inlet, so the 2 K stop threshold decides in both directions;
the start threshold matters for low-flow loops (``dV_stc_w``).

**Freeze protection.** A tank or preheat collector carries water (tank water
or mains water), so the system is a drain-back one: while the idle collector is
below ``T_stc_freeze`` (4 °C) the loop does not run and the collector is
drained. A GSHPB collector on the ground loop circulates the ground-loop fluid
and follows the same rule.
``stc_freeze_protected [-]`` marks those steps (winter nights, and dull
winter days). ``T_stc_freeze=None`` declares a loop filled with antifreeze
and switches the protection off; a separate antifreeze loop with a heat
exchanger is not modelled.

**Stagnation lock-out.** When the tank is at its limit a loop charging the
tank stops and the collector idles at its stagnation temperature (``T_stc_stag [°C]``, 130–160 °C
on a clear day). Pumping tank water into an absorber that hot makes steam,
so a loop that a protection holds off while its idle collector is at or above
``T_stc_lockout`` (130 °C) is locked out: it is not started again, even if a
draw cools the tank, until the collector has cooled 10 K below the lock-out
temperature. ``stc_stagnation_lockout [-]`` marks those steps. On a clear
day that fills the tank before noon a tank loop therefore collects nothing more
until the sun has weakened enough for the idle collector to cool 10 K below the
lock-out temperature; ``T_stc_lockout=None`` switches the lock-out off. The
collector has no heat capacity in the model, so its idle temperature is the
equilibrium one of the step.

The pump latch, the limit hold and the lock-out are state of the run, and a
run starts with all of them cleared. An ASHPB variant carries them in
``DynamicState.subsystem_state`` between ``step()`` calls; a GSHPB variant has
no ``step()`` (its borehole response reads the whole load history) and keeps
them within one ``analyze_dynamic()`` run.

.. _ashpb-stc-preheat:

.. _stc-preheat:

The solar preheat circuit
-------------------------

A :class:`~tmhp.subsystems.SolarThermalCollector` sits in the mains line
that feeds the tank: mains → collector → tank make-up inlet, while the
mixing valve's cold side takes mains water directly. Only the water that
enters the tank passes the collector, so its flow is the tank's make-up
flow; it is solved together with the tank temperature and the preheated
inflow is the reported ``T_tank_w_in [°C]``. The collector is bypassed
outside the ``preheat_start_hour``–``preheat_end_hour`` window, without a
draw and when it would cool the feed; when its outlet reaches
``T_stc_tank_max`` at the flow the end-of-step tank draws, it is bypassed for
the rest of the step. The mains pressure drives it: no pump power. The
freeze protection applies (bypassed and drained below ``T_stc_freeze``); the
stagnation lock-out does not, there being no pump to hold off. Between draws
the collector has no flow, so on a clear day it idles far above 100 °C
(``T_stc_stag [°C]``) and the next draw passes through it: check that column
before relying on this placement where draws are rare.

:doc:`/tutorials/solar-preheat` runs this variant through a clear day
and compares its compressor electricity with the base boiler's. See
:class:`~tmhp.ASHPB_STC_preheat` for the constructor parameters.

.. _stc-tank-loop:

The solar tank loop
-------------------

:class:`~tmhp.ASHPB_STC_tank` circulates water through a solar collector to heat the tank.

UV lamp
-------

A :class:`~tmhp.subsystems.UVLamp` (``uv=`` on the base boilers and the PV +
ESS variants; the STC variants do not simulate a lamp and refuse ``uv=``)
switches on ``num_switching`` times per ``period_sec`` for
``exposure_sec`` each. Each step reports the lamp's step-average power
``E_uv [W]`` (the schedule integrated over the step, so a 12 s exposure is
12 s of lamp energy at any ``dt_s``) and the heat it gives the tank water,
``Q_uv_tank = heat_to_water_fraction · E_uv``. The default fraction 0.9
assumes the lamp in a quartz sleeve inside the tank (its UV, light and heat
all end in the water) and its ballast (about 90 % efficient) in the control
box outside; set 1.0 when both are inside the tank boundary.

``E_tot [W]`` includes the lamp: ``E_tot = E_cmp + E_ou_fan + E_uv`` on the
base boiler (``E_pmp`` in place of the fan on the ground- and water-source
boilers). The PV + ESS variants route that ``E_tot``, so the lamp is counted
once. COP columns (``cop_ref``, ``cop_sys``) describe the heat-pump cycle and
do not include the lamp.

.. _pv-ess:

Solar power and a battery
-------------------------

:class:`~tmhp.subsystems.PhotovoltaicSystem` generation feeds the
compressor and auxiliaries; an :class:`~tmhp.subsystems.EnergyStorageSystem`
buffers midday surplus for evening load; grid import covers
whatever the two cannot supply.

**No grid export.** DC power that neither the heat pump nor the battery can
take is discarded and reported as ``E_dump [W]``; nothing is sold to the grid
(a large array on a small load dumps a large share of its output).

**Where the efficiencies act.** The charge controller (``eta_ctrl``) sits between
the array output ``E_pv_out`` and ``E_ctrl_out``; the battery efficiencies
(``eta_ess_chg``, ``eta_ess_dis``) act inside the battery; the inverter
(``eta_inv``, ``0 < eta_inv <= 1``) acts on the DC power that reaches it, i.e.
PV direct plus battery discharge. Every loss is a result column, so each step
closes (all in W)::

   E_pv_out  = Q_l_ctrl + E_pv_to_inv + E_ess_chg + E_dump
   E_tot     = E_inv_out + E_grid_import
   E_inv_out = eta_inv * (E_pv_to_inv + E_ess_dis),   Q_l_inv = (1 - eta_inv) * (E_pv_to_inv + E_ess_dis)
   E_ess_chg - E_ess_dis = C_ess_max * dSOC_ess/dt + Q_l_ess

``E_tot`` is the whole electric draw of the system: compressor, the outdoor
fan ``E_ou_fan`` (ASHPB) or the source-loop pump ``E_pmp`` (GSHPB), and the UV
lamp ``E_uv`` when one is attached. ``E_inv_out`` is the
AC power out of the inverter only (it excludes ``E_grid_import``). ``cop_grid`` is
``Q_tank_w_out / E_grid_import`` and is NaN while the import is at most 1 mW
(``tmhp.subsystems.GRID_IMPORT_FLOOR_W``): without a grid draw there is no
meaningful ratio.

The battery state of charge belongs to the run: every ``analyze_dynamic`` starts
from ``ess.SOC_init`` again, so the same model run twice gives the same result.

.. code-block:: python

   from tmhp import ASHPB_PV_ESS
   from tmhp.subsystems import EnergyStorageSystem, PhotovoltaicSystem

   model = ASHPB_PV_ESS(
       pv  = PhotovoltaicSystem(),
       ess = EnergyStorageSystem(),
       ref = "R32",
   )

   # Pass I_DN_schedule + I_dH_schedule to analyze_dynamic exactly
   # as you would for ASHPB_STC_preheat.

.. figure:: ../../_static/pv_ess_energy_balance.svg
    :name: ashpb-pv-ess-balance
    :alt: Two-panel daily energy balance for the PV + ESS scenario.
        Panel (a) is the timeseries of PV generation, HP load, and
        grid import. Panel (b) is the stacked-bar daily ledger of
        where PV ended up and where HP load came from.
    :align: center
    :width: 100%

    24-hour ``ASHPB_PV_ESS`` run with a clear-sky irradiance profile
    and default ``PhotovoltaicSystem`` / ``EnergyStorageSystem`` sizes.
    Panel (b) makes the sizing tradeoff readable: shrinking the ESS
    column on the left would push more of the right-hand bar from
    "PV" to "Grid". Reproduce:
    ``uv run python scripts/visualization/pv_ess_energy_balance.py``.

See :class:`~tmhp.ASHPB_PV_ESS` for the constructor parameters.
