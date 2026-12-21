============================
Where the defaults come from
============================

TMHP decides a lot on your behalf. Hand it a capacity and a refrigerant and it
produces heat-exchanger LMTDs (and from them conductances), a compressor
displacement, a rated air flow and the efficiency model of a compressor. That convenience is the point of the
library — but it is only worth having if each of those numbers can be traced to
a published document rather than to somebody's judgement, and if you can rerun
the step that produced it.

This page is that trace. Every row links to the source and to the script that
reads it.

.. admonition:: The one rule behind all of it
    :class: important

    Published literature reports the conductance, displacement or efficiency of
    *particular machines*. Nobody publishes a rule expressed per unit of
    capacity — which is exactly what a model that sizes its own components
    needs. So the numbers below are not taken from a paper. They are derived
    from populations: manufacturer catalogues that rate an entire product range
    at one declared condition, which makes models of different capacity
    comparable by construction. The citations are for the *method*, the
    *rating standard* and the *correlation*; the numbers are measured across
    many machines.

    A consequence worth stating plainly: validating against a catalogue is
    never calibrating against it. No parameter below is fitted to any unit in
    :doc:`the validation set <index>`. The heat-pump catalogue that entered
    the choice of the compressor maps' axes did not separate the candidates,
    so the choice was made on the measured compressor
    (:doc:`compressor-maps`, *The comparison that chose the axes*).


Summary
=======

.. list-table::
    :header-rows: 1
    :widths: 22 26 32 20

    * - Quantity
      - Default
      - Where it comes from
      - Reproduce
    * - Outdoor coil (per role)
      - Rating-point LMTD 5.0 K as a condenser (``LMTD_ou_cond_rated`` of
        ``AirSourceHeatPump``) and 6.5 K as an evaporator
        (``LMTD_ou_evap_rated``, and ``LMTD_ou_rated`` of
        ``AirSourceHeatPumpBoiler``); ``UA = hp_capacity / LMTD`` at the
        rated outdoor airflow
      - The earlier default conductance at 5 to 16 kW, written as
        ``hp_capacity / UA`` and rounded to 0.5 K. That conductance held a
        leaving-end approach of 2.73 K as a condenser and 2.82 K as an
        evaporator, from the saturation temperature at the printed pressure
        of 120 / 87 operating points (11 / 8 product lines, 4 / 2
        manufacturers) of split and air-to-water outdoor units
      - ``default_inputs.hx_approach``
    * - Indoor coil, ASHP (air-to-air)
      - Rating-point LMTD 6.5 K (``LMTD_iu_rated`` of ``AirSourceHeatPump``,
        both modes); ``UA = hp_capacity / LMTD``
      - The earlier fixed ratio of conductance to capacity, 6.25 K as
        ``hp_capacity / UA``, rounded to 0.5 K; not derived from data. The
        wall-mounted indoor-coil rows come from one manufacturer and disagree
        on the leaving approach (`Heat-exchanger conductance`_)
      - ``default_inputs.hx_approach``
    * - Indoor coil, GSHP (water-to-air)
      - Rating-point LMTD 7.5 K (``LMTD_iu_rated`` of
        ``GroundSourceHeatPump``, both modes) at the rated indoor airflow
      - The earlier default conductance at 5 to 16 kW (leaving-end approach
        2.79 K, from 113 operating points of water-to-air units, 5 product
        lines, 2 manufacturers), as ``hp_capacity / UA``, rounded to 0.5 K
      - ``default_inputs.hx_approach``
    * - Liquid–refrigerant exchanger
      - Rating-point LMTD 5.0 K as a condenser and 6.5 K as an evaporator at
        the rated loop flow (``LMTD_ground_cond_rated`` /
        ``LMTD_ground_evap_rated`` of ``GroundSourceHeatPump``; the
        evaporating value is ``LMTD_ground_rated`` of
        ``GroundSourceHeatPumpBoiler`` and ``LMTD_water_rated`` of
        ``WaterSourceHeatPumpBoiler``)
      - The earlier default conductance (leaving-end approach 4.06 K as a
        condenser and 3.47 K as an evaporator, from 117 / 118 operating points
        of the coaxial source exchangers of water-to-air units, 5 product
        lines, 2 manufacturers), as ``hp_capacity / UA``, rounded to 0.5 K
      - ``default_inputs.hx_approach``
    * - Plate condenser of the boilers (``LMTD_tank_hx_rated``)
      - Rating-point LMTD 4.0 K with circulating water at
        ``m_dot_w_rated = hp_capacity / (c_w · dT_w_rated)``, ``dT_w_rated``
        5 K; ``UA_tank_hx = hp_capacity / LMTD_tank_hx_rated``
      - The earlier default conductance (leaving-end approach 2.01 K, from 20
        operating points of the plate condensers of air-to-water units, 3
        product lines, 2 manufacturers), as ``hp_capacity / UA``, 4.0 K
      - ``default_inputs.hx_approach``
    * - Compressor displacement
      - ``V = Q̇ / (ρ₁ · Δh · η_vol·n)`` with ``η_vol·n`` = 53.2 rev/s, so it
        follows the refrigerant (``estimate_displacement``); every family,
        the GSHPB and the WSHPB included
      - 41 catalogue rows of inverter twin-rotary compressors (LG, Mitsubishi
        Electric SCI; 14 families), pooled by dividing out ``ρ₁ · Δh`` at each
        row's own rating point, then evaluated at that rating point
        (7.2 / 54.4 °C)
      - ``default_inputs.compressor_displacement``
    * - Compressor (volumetric efficiency, overall efficiency, heat-loss share)
      - Three maps of one compressor, version ``ossorio-r290-2026-11-30``:
        :math:`\eta_v`, :math:`\eta_{ov}` and :math:`f_{loss}`, polynomials
        in the pressure ratio (quadratic in ``PR`` for :math:`\eta_v` and
        :math:`f_{loss}`, cubic in ``ln PR`` for :math:`\eta_{ov}`), the
        speed ``N`` in rev/s and (for :math:`\eta_v` and :math:`\eta_{ov}`)
        the evaporating temperature ``T_e`` in °C, both as they are. A model
        uses them as they are (``eta_v``, ``eta_ov``, ``f_loss``) and can only
        scale them (``compressor_scale``). The same maps for every
        refrigerant and every compressor; the electrical input is the
        inverter input
      - 134 measured points of a 46 cm³/rev R290 scroll at 30 to 110 rev/s
        (Ossorio's PhD thesis, Appendix 1; Compressor A of Ossorio &
        Navarro-Peris, 2023), power of compressor and inverter together.
        10-fold cross-validated RMSE 0.0080 (:math:`\eta_v`), 0.0221
        (:math:`\eta_{ov}`) and 0.0129 (:math:`f_{loss}`)
        (:doc:`compressor-maps`)
      - ``validation/coefficients/ossorio-r290-2026-11-30/``,
        ``compressor_maps.ossorio_te``
    * - Efficiency guards
      - ``η_v > 0``, ``0 < η_ov ≤ 1``, ``0 ≤ f_loss < 1``; data domain of the maps 30–110 rev/s and the convex
        (PR, T_e) hull of the measured points, which spans PR 1.44–12.67 and
        T_e −30.2 to 25.1 °C
      - A value outside its range makes the point infeasible; nothing is clipped. Outside the data
        domain nothing is held or clamped: the maps are followed as they
        are, and the result row carries ``efficiency_extrapolated``
      - :mod:`tmhp.compressor_efficiency`
    * - Compressor speed range
      - ``rps_min`` 15 rev/s; ``rps_max = max(120, 1.5 × rps_rated)``
      - The ceiling is the upper end of the speed range manufacturers specify
        for inverter rotary compressors of heat-pump size (100 to 130 rev/s);
        a machine rated above 80 rev/s keeps 1.5 times its rated speed. Both
        the floor and the ceiling lie outside the efficiency data, 30 to
        110 rev/s (:doc:`compressor-maps`, *Limits*)
      - :mod:`tmhp.compressor_envelope`
    * - Pressure-ratio limit
      - ``PR_cycle_max`` 11 for ASHP, 11 for ASHPB (air-to-water)
      - Operating points above it are rejected. 11 is the hardware limit of a
        single-stage scroll (self-unloading), kept as the bound for every
        compressor; a default split unit delivering its nameplate heating
        from −15 °C outdoor air reaches 6.1 to 6.8 (6.3 to 7.0 with the dry outdoor coil). Higher ratios are
        two-stage or injection machines; the discharge-temperature limit
        (R32 150 °C, other refrigerants 135 °C, held first by suction
        control) binds before it almost everywhere
      - :mod:`tmhp.compressor_envelope`
    * - Rated outdoor air flow
      - ASHP: ``0.1084·Q + 0.1776`` m³/s (``Q`` in kW, cooling-rated).
        ASHPB: ``0.0864·Q + 0.2208`` m³/s (heating-rated)
      - Largest printed fan step of 128 single-split outdoor units (31
        families, four manufacturers) and of 59 air-to-water outdoor units
        (13 families, 6 manufacturers; the widest scatter of the airflow
        laws, see `Maximum fan airflow`_)
      - ``default_inputs.fan_airflow``
    * - Rated indoor air flow
      - Wall-mounted split: ``0.0320·Q + 0.1035`` m³/s. GSHP:
        ``0.0491·Q + 0.1305`` m³/s (cooling-rated)
      - Largest printed fan step of 130 wall-mounted units (38 families, five
        manufacturers) and 52 water-to-air units (7 families, four
        manufacturers). The validation units publish their own indoor airflow
        and are run at it, so the indoor default does not enter the parity
        results
      - ``default_inputs.fan_airflow``

Every ``Reproduce`` entry is a module under ``validation/extraction/``,
``validation/compressor_maps/`` or ``validation/default_inputs/``::

    uv run python -m validation.extraction.<name>
    uv run python -m validation.compressor_maps.<name>
    uv run python -m validation.default_inputs.<name>.build

The default compressor maps are version ``ossorio-r290-2026-11-30``
(:data:`tmhp.compressor_efficiency.COEFFICIENT_VERSION`).
``validation/coefficients/ossorio-r290-2026-11-30/`` holds the measured
points as extracted, the efficiencies computed from them, the fitted
coefficients with their terms and scores, and a README; the comparison that
chose the axes is in
``validation/coefficients/ossorio-r290-te-2026-11-21/comparison/``.
``validation/compressor_maps/ossorio_te/`` is the pipeline. Three steps
regenerate the archive, the constants of the library module and the
figures::

    uv run python -m validation.compressor_maps.ossorio_te.fit
    uv run python -m validation.compressor_maps.ossorio_te.emit
    uv run python -m validation.compressor_maps.ossorio_te.figures

Every input they read is committed. The other folders under
``validation/coefficients/`` hold coefficient sets the library does not use;
the ``README.md`` there lists them. The maps are described on their own page,
:doc:`compressor-maps`.


Heat-exchanger conductance
==========================

Each heat exchanger takes one input, its **rating-point LMTD**: the mean
temperature difference that carries the nameplate duty at the rated flow of
its fluid. The model computes the conductance from it,
``UA = hp_capacity / LMTD_<hx>[_<role>]_rated``, stated at that rated flow
(:func:`tmhp.default_inputs.estimate_rated_LMTD`). The defaults are one value
per exchanger kind and refrigerant role
(:data:`tmhp.default_inputs.RATED_LMTD_DEFAULTS_K`; `The rating-point LMTD
the models take`_). Each is the conductance the models used before, which
came from the approach temperatures of real machines, written as
``hp_capacity / UA`` and rounded to 0.5 K. The subsections up to *What the
archive says* describe that archive and the law it chose; they are the
provenance of the values, not the rule the models now follow.

The problem
-----------

Every model generates its heat-exchanger conductances from a single declared
capacity, so what has to be established is a capacity-normalised rule for each
exchanger — not any particular machine's conductance. Real machines do not
publish a conductance either. What their service manuals, installation manuals
and test reports print at a rated point is the refrigerant pressure at a
service or compressor port, next to the entering air or water temperature, the
flow and the capacity. That is evidence at the level of the heat exchanger, and
it is what the cycle needs: the conductance is only the means by which the
model arrives at the saturation temperature the compressor works against.

What the conductance means
--------------------------

Every refrigerant-side exchanger in TMHP is an isothermal refrigerant against
a single-phase fluid, ``ε = 1 − exp(−UA/C)`` and ``Q = ε C |T_in − T_sat|``.
There is no refrigerant pressure drop and no desuperheating or subcooling
zone, so the model's saturation temperature has to be the one at the
compressor's ports for the pressure ratio to be right. A default conductance is
therefore defined as the **effective** conductance that reproduces, at the
rated point, the saturation temperature at the pressure the machine prints.
Line and coil pressure drop and the single-phase zones are inside it; it is not
the ``U·A`` one would compute from the coil geometry.

Which approach temperature transfers
------------------------------------

For one operating point, the inlet temperature difference
``ITD = |T_in − T_sat|``, the leaving-end approach ``ITD − Q/C``, the LMTD and
``UA/Q`` convert into each other exactly. The choice only matters when a value
measured on one machine is carried to another of a different capacity and flow:
what is held fixed? That is a question the data can answer. Per exchanger and
refrigerant role, each candidate law is fitted with one product line held out
(product lines that share hardware count as one) and scored by how well it
predicts the saturation temperature of the held-out units at their own flow and
duty. The rule, fixed before the data were collected: the simplest law within
10 % of the lowest error becomes the default, if the stratum has at least three
product lines and two manufacturers.

.. list-table:: Product-line hold-out error of the predicted saturation temperature (RMSE)
    :header-rows: 1
    :widths: 40 20 20 20

    * - Exchanger and role
      - Fixed leaving approach
      - ``UA ∝ duty``
      - Fixed ``ITD``
    * - Outdoor coil, condensing
      - 1.63 K
      - 1.96 K
      - 3.13 K
    * - Outdoor coil, evaporating
      - 1.37 K
      - 1.49 K
      - 1.84 K
    * - Plate condenser of air-to-water units
      - 1.17 K
      - 1.53 K
      - 2.22 K
    * - Coaxial source exchanger, evaporating
      - 1.58 K
      - 1.61 K
      - 1.99 K
    * - Coaxial source exchanger, condensing
      - 2.87 K
      - 3.14 K
      - 4.73 K
    * - Water-to-air indoor coil, condensing
      - 2.72 K
      - 2.83 K
      - 3.73 K

The leaving-end approach wins or ties in every stratum a model uses, and a
fixed inlet difference — the obvious convention — is the worst everywhere. The
reason shows in the data: manufacturers build several capacities on one
chassis, and on a shared coil the inlet difference grows with the load while
the leaving approach stays put. Holding it fixed gives the conductance in
closed form,

.. math::

    UA = C \ln\!\left(1 + \frac{\dot Q}{C\,\Delta T_{\mathrm{out}}}\right)

with ``C`` the fluid's heat capacity rate at the rated flow and ``Q̇`` the
exchanger's own duty. A solution exists for every positive duty and flow. A
fixed inlet difference has none once ``Q̇ ≥ C · ITD`` — a rated flow 15 %
below the one assumed can be enough — and conductance per unit capacity
ignores the flow altogether.

The duty is the exchanger's, not the nameplate: as a condenser the outdoor coil
of a split unit rejects 1.24 W per watt of cooling nameplate (the nameplate
plus the compressor work), and as an evaporator absorbs 0.76 W per watt of
heating nameplate, both archive medians
(:func:`tmhp.default_inputs.hx_duty_per_nameplate`). The rated flow is the
airflow of the coil (`Maximum fan airflow`_), the loop flow, or the
circulation flow of a plate condenser, each at its rating.

What the archive says
---------------------

.. list-table:: The strata the default LMTDs come from (``validation/default_inputs/hx_approach``)
    :header-rows: 1
    :widths: 30 26 16 14 14

    * - Exchanger and role
      - Gave the default of
      - Rows / product lines / manufacturers
      - Leaving approach, median (p10–p90)
      - Inlet difference, median
    * - Outdoor coil, condensing
      - ``AirSourceHeatPump`` ``LMTD_ou_cond_rated``
      - 120 / 11 / 4
      - 2.73 K (0.9–3.9)
      - 9.4 K
    * - Outdoor coil, evaporating
      - ``AirSourceHeatPump`` ``LMTD_ou_evap_rated``;
        ``AirSourceHeatPumpBoiler`` ``LMTD_ou_rated``
      - 87 / 8 / 2
      - 2.82 K (2.0–4.5)
      - 6.8 K
    * - Plate condenser of air-to-water units
      - ``LMTD_tank_hx_rated`` of the three boilers
      - 20 / 3 / 2
      - 2.01 K (0.7–3.3)
      - 7.0 K
    * - Coaxial source exchanger, condensing
      - ``GroundSourceHeatPump`` ``LMTD_ground_cond_rated``
      - 117 / 5 / 2
      - 4.06 K (1.6–6.5)
      - 10.2 K
    * - Coaxial source exchanger, evaporating
      - ``GroundSourceHeatPump`` ``LMTD_ground_evap_rated``;
        ``GroundSourceHeatPumpBoiler`` ``LMTD_ground_rated``;
        ``WaterSourceHeatPumpBoiler`` ``LMTD_water_rated``
      - 118 / 5 / 2
      - 3.47 K (1.0–6.6)
      - 7.7 K
    * - Water-to-air indoor coil, condensing
      - ``GroundSourceHeatPump`` ``LMTD_iu_rated``
      - 113 / 5 / 2
      - 2.79 K (1.5–6.6)
      - 15.9 K

The 59 sources are manufacturer service and installation manuals (Mitsubishi
Electric, ClimateMaster, WaterFurnace, Carrier, Bosch, Toshiba, Gree), the
AHRI low-GWP AREP system test reports, an ORNL mini-split test and a KTH
air-to-water prototype; the archive's README lists them with their hosts, the
conversions and the anomalies the documents contain. Outdoor coils are pooled
across product classes: split and air-to-water outdoor coils are one
construction and their leaving approaches agree (as condensers 2.5 K for
wall-mounted splits, 2.3 K for ducted splits and 3.7 K for air-to-water units).
Indoor coils are not pooled — 6.8 K for wall-mounted units, 2.6 K for ducted
ones, 2.8 K for water-to-air units — and each model takes the stratum of its
own kind of indoor unit, where one exists.

The same outdoor coil has a smaller effective conductance as an evaporator than
as a condenser (a median ratio of 0.72 over the units printed in both modes),
so each role has its own value: ``AirSourceHeatPump`` has
``LMTD_ou_cond_rated`` for cooling and ``LMTD_ou_evap_rated`` for heating, and
``GroundSourceHeatPump`` ``LMTD_ground_cond_rated`` and
``LMTD_ground_evap_rated``. An LMTD you pass for one role and not the other
serves both roles; a value you give is never split.

The rating-point LMTD the models take
-------------------------------------

.. list-table:: Default rating-point LMTD (:data:`tmhp.default_inputs.RATED_LMTD_DEFAULTS_K`)
    :header-rows: 1
    :name: defaults-rated-lmtd
    :widths: 34 40 26

    * - Exchanger and role
      - Input
      - Rating-point LMTD
    * - Outdoor coil, condensing
      - ``AirSourceHeatPump`` ``LMTD_ou_cond_rated``
      - 5.0 K
    * - Outdoor coil, evaporating
      - ``AirSourceHeatPump`` ``LMTD_ou_evap_rated``;
        ``AirSourceHeatPumpBoiler`` ``LMTD_ou_rated``
      - 6.5 K
    * - Wall-mounted indoor coil
      - ``AirSourceHeatPump`` ``LMTD_iu_rated``
      - 6.5 K
    * - Water-to-air indoor coil
      - ``GroundSourceHeatPump`` ``LMTD_iu_rated``
      - 7.5 K
    * - Plate condenser of the boilers
      - ``LMTD_tank_hx_rated`` of the three boilers
      - 4.0 K
    * - Coaxial source exchanger, condensing
      - ``GroundSourceHeatPump`` ``LMTD_ground_cond_rated``
      - 5.0 K
    * - Coaxial source exchanger, evaporating
      - ``GroundSourceHeatPump`` ``LMTD_ground_evap_rated``;
        ``GroundSourceHeatPumpBoiler`` ``LMTD_ground_rated``;
        ``WaterSourceHeatPumpBoiler`` ``LMTD_water_rated``
      - 6.5 K

Each value is the earlier default conductance at 5 to 16 kW nameplates,
written as ``hp_capacity / UA`` and rounded to 0.5 K. That conductance moved a
little with the capacity where it came from a leaving-end approach at the
rated airflow, so one value stands for a range:

.. list-table:: The earlier default conductance as ``hp_capacity / UA`` [K], 5 and 16 kW
    :header-rows: 1
    :name: defaults-earlier-conductance
    :widths: 52 16 16 16

    * - Earlier conductance
      - 5 kW
      - 16 kW
      - Rating-point LMTD
    * - ``AirSourceHeatPump`` outdoor coil, condensing
      - 4.57
      - 4.97
      - 5.0 K
    * - ``AirSourceHeatPump`` outdoor coil, evaporating
      - 5.68
      - 6.09
      - 6.5 K
    * - ``AirSourceHeatPumpBoiler`` outdoor coil
      - 6.27
      - 6.93
      - 6.5 K
    * - ``AirSourceHeatPump`` indoor coil (a fixed ratio to the capacity)
      - 6.25
      - 6.25
      - 6.5 K
    * - ``GroundSourceHeatPump`` indoor coil
      - 6.89
      - 7.94
      - 7.5 K
    * - Plate condenser of the boilers
      - 4.00
      - 4.00
      - 4.0 K
    * - ``GroundSourceHeatPump`` source exchanger, condensing
      - 5.13
      - 5.13
      - 5.0 K
    * - ``GroundSourceHeatPump`` source exchanger, evaporating
      - 6.09
      - 6.09
      - 6.5 K
    * - Source exchanger of the liquid-source boilers
      - 6.37
      - 6.37
      - 6.5 K

The duty in ``UA = hp_capacity / LMTD`` is the nameplate for every exchanger.
The value is therefore the exchanger's own LMTD at the rating point only where
the exchanger carries the nameplate there, on the load side. A source-side
exchanger carries its duty per nameplate times that
(:func:`tmhp.default_inputs.hx_duty_per_nameplate`, 0.76 to 1.25 in the
archive), and its LMTD at the rating point is that ratio times the value.
Published rating-point LMTDs were not used to choose the values: they spread
too widely to choose one temperature from them (#310).

These values were not chosen by catalogue COP. They are the earlier
conductances rounded, and they were not tuned to the comparison of
:doc:`index` (#311). Against the earlier conductances the comparison
under-predicts the ASHP units more, a COP bias of −11.5 % where it was
−9.3 %, and the ASHPB bias moves from +1.2 % to +1.3 %.

Every default LMTD is recorded in ``model.default_input_estimates["LMTD_…"]``
with its value, the exchanger kind and role it stands for (``key``), the
nameplates it was checked over (5 to 16 kW; a capacity outside them is flagged
``extrapolated``) and the rule ``UA = hp_capacity / LMTD``. An LMTD you pass
is used as given and has no entry there. The conductance arguments of earlier
releases (``UA_ou_rated``, ``UA_iu_rated``, ``UA_tank_hx`` …) still work, are
used as given and issue a ``DeprecationWarning``.

What it means for a default machine
-----------------------------------

.. list-table:: Default conductance [W/K] (``Q`` = ``hp_capacity``)
    :header-rows: 1
    :widths: 46 18 18 18

    * - Conductance
      - 3.5 kW
      - 8 kW
      - 15 kW
    * - ``AirSourceHeatPump`` ``UA_ou_rated`` (condensing)
      - 700
      - 1600
      - 3000
    * - ``AirSourceHeatPump`` ``UA_ou_evap_rated`` (evaporating)
      - 538
      - 1231
      - 2308
    * - ``AirSourceHeatPump`` ``UA_iu_rated``
      - 538
      - 1231
      - 2308
    * - ``AirSourceHeatPumpBoiler`` ``UA_ou_rated``
      - 538
      - 1231
      - 2308
    * - ``UA_tank_hx`` of the three boilers
      - 875
      - 2000
      - 3750
    * - ``GroundSourceHeatPump`` ``UA_ground_rated`` (condensing)
      - 700
      - 1600
      - 3000
    * - ``GroundSourceHeatPump`` ``UA_ground_evap_rated`` (evaporating)
      - 538
      - 1231
      - 2308
    * - ``GroundSourceHeatPump`` ``UA_iu_rated``
      - 467
      - 1067
      - 2000
    * - ``UA_ground`` / ``UA_water`` of the liquid-source boilers
      - 538
      - 1231
      - 2308

Every conductance is proportional to the nameplate: its value per watt is
one over the LMTD at every size. An outdoor coil as an evaporator has
5.0 / 6.5 = 0.77 of its condensing conductance. For the boilers, what the
cycle sees is not ``UA_tank_hx`` by itself but ``K_tank_hx`` (`The boilers'
sink`_).

.. admonition:: How wide the band is, and what that costs you
    :class: warning

    The values stand for a population. The leaving approach of the archive's
    strata, from which they come, spans between the 10th and 90th percentile
    of the product lines 0.9–3.9 K for outdoor coils as condensers, 2.0–4.5 K
    as evaporators, 0.7–3.3 K for plate condensers, 1.0–6.6 K and 1.6–6.5 K
    for coaxial source exchangers as evaporators and condensers, and
    1.5–6.6 K for water-to-air indoor coils. That width is real hardware, not
    measurement noise: at the same duty and flow, two machines at either end
    of the outdoor condensing band condense about 3 K apart. Even the best law
    misses the saturation temperature of a held-out product line by 1.2 to
    2.9 K (RMSE).

    So a single vendor-neutral default describes a typical machine, and **will
    under-predict a high-efficiency product line and over-predict a
    lower-efficiency one**. If you know the machine, pass its rating-point
    LMTDs (``LMTD_ou_cond_rated``, ``LMTD_ou_evap_rated``, ``LMTD_iu_rated``,
    ``LMTD_tank_hx_rated`` …). :doc:`ashp-parity` backs the conductance out
    of each ASHP unit's own rating point, and decomposes the rest of the
    residual, which is not all conductance.

    .. note::

        Quote the band on the same basis as the rule it came from. The
        archive's spread is a spread of leaving approach; its spread in
        ``UA`` per watt, and so in LMTD, also carries the spread of airflow
        per watt, and is wider.

.. admonition:: Where this does not apply
    :class: warning

    * **Wall-mounted indoor coils.** The archive issues no value. Every row
      that gives duty, airflow and pressure at one point comes from one
      manufacturer (Mitsubishi Electric, six product lines), and the evidence
      disagrees on the quantity the law uses: 6.8 K of leaving approach on
      the declared duty and airflow, about 3.6 K on the discharge-air
      temperature the same tables print, about 3.3 K from a second
      manufacturer's pipe temperatures at an assumed rated load. The inlet
      difference agrees at 22 K. So ``AirSourceHeatPump`` takes
      ``LMTD_iu_rated`` = 6.5 K, the earlier fixed ratio of conductance to
      capacity rounded to 0.5 K; it is not derived from data.
    * **Frosted operation.** Frosting rows are excluded; frost and defrost are
      handled by the defrost adjustment, not by the conductance.
    * **Microchannel coils.** The archive has none; the strata are
      fin-and-tube coils.
    * **Wet cooling coils.** Indoor coils run wet in cooling and TMHP's coils
      are dry, so those rows are excluded. The indoor
      values come from the dry condensing role and are used in both modes.
    * **Immersed or wrapped tank coils.** No measured row pairs a condensing
      pressure with a tank temperature, so no value is issued. Build the
      boiler with ``m_dot_w_rated=0`` and pass ``LMTD_tank_hx_rated``, the
      condensing temperature less the tank temperature at ``hp_capacity``;
      without it the constructor refuses.
    * **Water-to-water machines.** The archive's water-to-water rows come from
      one manufacturer whose heating tables print suction pressures below
      their own low-pressure cut-out; the liquid-source boilers borrow the
      water-to-air coaxial evaporator.

The boilers' sink
-----------------

The tank heat exchanger of ``AirSourceHeatPumpBoiler``,
``GroundSourceHeatPumpBoiler`` and ``WaterSourceHeatPumpBoiler`` is an
external plate condenser fed with tank water by a circulation pump, the
structure of monobloc air-to-water units. ``T_tank_w`` is the water entering
the condenser. The rated circulation flow is
``m_dot_w_rated = hp_capacity / (c_w · dT_w_rated)`` with ``dT_w_rated``
5 K, the rise of the EN 14511 30/35 °C rating. It does not follow the rating
condition: at A7/W55 the default flow still carries the nameplate duty at a
5 K rise, where the standard's rise is 8 K (below). The heat the exchanger
carries per kelvin of condensing temperature above the entering water is
``K_tank_hx = C_w (1 − exp(−UA_tank_hx / C_w))``, with
``UA_tank_hx = hp_capacity / LMTD_tank_hx_rated``. ``AirSourceHeatPumpBoiler``
takes a per-call ``m_dot_w``; the liquid-source boilers run at
``m_dot_w_rated``. ``m_dot_w_rated=0`` selects a sink without circulating
water, ``UA_tank_hx`` working against the tank temperature directly.

A rating condition names the *leaving* water (``W35``, ``W55``). The catalogue
comparisons and ``operating_range()`` hand a boiler the water EN 14511 enters
with — the leaving water less the standard's rise, 5 K up to 45 °C, 8 K at
55 °C, 10 K at 65 °C — and, for ``AirSourceHeatPumpBoiler``, the flow that
carries the duty at that rise (:func:`tmhp.standard_conditions.en14511_water_rise`,
:func:`tmhp.standard_conditions.en14511_condenser_water`).


Compressor displacement
=======================

The machine has to move enough refrigerant to carry the nameplate duty at the
nameplate condition:

.. math::

    V_{\mathrm{disp}}
        = \frac{\dot Q_{\mathrm{nom}}}
               {\Delta h \; \rho_{1} \; \eta_{\mathrm{vol}} \; n_{\mathrm{rated}}}

Both :math:`\Delta h` and :math:`\rho_1` come from CoolProp at a declared
rating point, so the dependence on the working fluid is pure fluid property
rather than a tabulated coefficient. That dependence is not small: per kilowatt
of nameplate the displacement runs from about 3.0 cm³/rev for R32 to 7.3 for
R134a.

What is left, :math:`\eta_{\mathrm{vol}}\, n`, belongs to the compressor, and
compressor catalogues print it. Each row gives a displacement and a capacity at
a declared rating point, so
:math:`\eta_{\mathrm{vol}}\, n = \dot Q / (V \rho_1 \Delta h)` row by row.
Across 41 rows of inverter twin-rotary compressors from two manufacturers (LG
and Mitsubishi Electric SCI; 14 families, R32 and R410A, 2.9 to 14.9 kW) it is
53.2 rev/s — 0.887 of the 60 rev/s the rows are published at. Predicting a
family, a manufacturer or a refrigerant from the others misses the printed
displacement by 2.7, 2.6 and 3.8 %.

The default displacement is that relation at the catalogues' own rating point
(evaporating 7.2 °C, condensing 54.4 °C, suction 18.3 °C, liquid 46.1 °C), with
the nameplate capacity standing in for the compressor's catalogue capacity
(:func:`tmhp.default_inputs.estimate_displacement`). Every model —
``AirSourceHeatPump``, ``GroundSourceHeatPump``, ``AirSourceHeatPumpBoiler``,
``GroundSourceHeatPumpBoiler`` and ``WaterSourceHeatPumpBoiler`` — uses it when
``V_cmp_ref`` is left out, and says so: ``model.default_input_estimates["V_cmp_ref"]``
holds the value, the version of the data, the capacity range of the catalogue rows,
whether the capacity lies outside that range (``extrapolated``) and the source
documents. A ``V_cmp_ref`` you pass is used as given and has no entry there.

.. list-table:: Default displacement [cm³/rev]
    :header-rows: 1
    :widths: 20 20 20 20 20

    * - Nameplate
      - R32
      - R410A
      - R290
      - R134a
    * - 3.5 kW
      - 10.55
      - 11.64
      - 19.68
      - 25.60
    * - 8 kW
      - 24.10
      - 26.61
      - 44.98
      - 58.51
    * - 15 kW
      - 45.20
      - 49.90
      - 84.34
      - 109.70

The speed solver sets the rated speed — the speed at which the machine
delivers its nameplate at its rating condition — from the displacement:

.. list-table:: Rated speed of a default machine [rev/s]
    :header-rows: 1
    :widths: 60 40

    * - Machine
      - Rated speed
    * - ``AirSourceHeatPump``, 4 kW, R32
      - 47.2
    * - ``AirSourceHeatPumpBoiler``, 15 kW, R290
      - 57.3
    * - ``GroundSourceHeatPump``, 4 kW, R32
      - 39.0
    * - ``GroundSourceHeatPumpBoiler``, 8 kW, R290
      - 66.6
    * - ``GroundSourceHeatPumpBoiler``, 8 kW, R134a
      - 71.8
    * - ``WaterSourceHeatPumpBoiler``, 8 kW, R290
      - 50.8

Every machine of the table is rated inside the speed range of the efficiency
data, 30 to 110 rev/s (:doc:`compressor-maps`).

One limit belongs to the rule. A GSHPB is rated high — at
8 kW, 63.3 rev/s with R32, 65.5 with R410A, 66.6 with R290 and 71.8 with
R134a, above the 60 rev/s the catalogue rows are published at —
because its nameplate condition, B0/W55, is harsher than the catalogue rating
point (7.2 / 54.4 °C) at which the rule reads the nameplate: a compressor
sized to deliver the nameplate there has to turn faster to deliver it from
brine at 0 °C. Its speed ceiling, 120 rev/s, lies above the 110 rev/s the
efficiency data reach, as that of every default machine does. If you
know the compressor of such a machine, pass ``V_cmp_ref`` and ``rps_max``.

The class rating points
-----------------------

:func:`tmhp.compressor_speed.refrigerant_aware_displacement` evaluates the same
relation at any declared rating point and rated speed. Two are declared per
equipment class — EN 14511 A7/W35 for ASHPB, ISO 5151 T1 for ASHP — and
their rated speed is the one quantity that carries real
uncertainty, since the result is exactly inversely proportional to it. They are
not what the default uses; they bound the rated speed of each class from the
published data of whole units rather than from compressor catalogues.

For ASHPB the rated speed rests on published data. Inverting the relation
against the nine Panasonic Aquarea units whose compressor displacement is
published by the manufacturer's compressor division gives a median rated
speed of 42 rev/s, and

.. list-table::
    :header-rows: 1
    :widths: 20 26 26 28

    * - Nameplate
      - R32
      - R290
      - R410A
    * - 9 kW
      - 33.6 rev/s
      - 32.8
      - 36.2
    * - 12 kW
      - 44.9
      - 43.7
      - 48.3

— at a fixed capacity the three refrigerants agree within 5 %. The physics
carries the fluid dependence on its own. The scatter that remains is the
manufacturers' practice of sharing one compressor across adjacent capacity
steps: in all three of those product lines the 9 and 12 kW units use the same
machine, which no continuous rule can reproduce.

For ASHP the evidence is thinner. Daikin's SL-series service manual
publishes rated compressor frequency in place of displacement — 52 rev/s
cooling for the 2.5 kW class, 72 for the 3.5 kW class — and no displacement is
published anywhere to check the result against. A search of five data books,
three service manuals and two specification sheets, about 90 MB, returned no
displacement for any Daikin, Fujitsu or Trane unit; every ``cm³`` in those
documents is an oil charge. This is the weakest link in the chain and is
treated as such.

.. tip::

    A displacement error is second order for steady-state COP: the speed solver
    absorbs it into speed, and the result moves only through the speed
    dependence of the efficiencies. Where it matters is the modulation envelope
    — displacement and ``rps_min`` jointly fix the lowest duty the machine can
    deliver. If you know your machine's displacement, pass ``V_cmp_ref``.


Maximum fan airflow
===================

A fan default has to say *which* airflow it is. Catalogues print several fan
steps, and the one the model needs is the largest: the rated airflow is where
the fan stops (``dV_*_fan_a_max`` defaults to it), where the coil conductance
is stated and where the fan power is anchored. So the default is the largest
fan step a product publishes, fitted against the capacity of the same duty —
cooling airflow against cooling capacity, heating against heating — with one
law per product class. Families are weighted equally, and of a proportional, a
linear and a power law the simplest within 2 % of the best family-hold-out
error is kept (:func:`tmhp.default_inputs.estimate_max_airflow`; ``Q`` is the
capacity in kW, the result m³/s).

.. list-table:: Catalogue airflow laws the constructors use
    :header-rows: 1
    :widths: 34 22 16 14 14

    * - Input left out
      - Law [m³/s]
      - Rows / families / manufacturers
      - Capacity [kW]
      - Family hold-out MAPE
    * - ``AirSourceHeatPump`` outdoor, cooling-rated
      - ``0.1084·Q + 0.1776``
      - 128 / 31 / 4
      - 1.5–13.6
      - 14.5 %
    * - ``AirSourceHeatPump`` outdoor, heating-rated
      - ``0.1224·Q``
      - 125 / 30 / 4
      - 2.0–16.0
      - 16.4 %
    * - ``AirSourceHeatPump`` indoor wall-mounted, cooling-rated
      - ``0.0320·Q + 0.1035``
      - 130 / 38 / 5
      - 1.5–9.7
      - 12.9 %
    * - ``AirSourceHeatPump`` indoor wall-mounted, heating-rated
      - ``0.0312·Q + 0.0950``
      - 131 / 37 / 5
      - 2.0–11.2
      - 12.4 %
    * - ``AirSourceHeatPump`` indoor floor-standing, cooling-rated
      - ``0.0425·Q``
      - 26 / 7 / 3
      - 2.4–13.6
      - 12.8 %
    * - ``AirSourceHeatPump`` indoor floor-standing, heating-rated
      - ``0.0330·Q + 0.0402``
      - 26 / 7 / 3
      - 3.2–16.0
      - 10.9 %
    * - ``GroundSourceHeatPump`` indoor, cooling-rated
      - ``0.0491·Q + 0.1305``
      - 52 / 7 / 4
      - 4.7–21.6
      - 9.6 %
    * - ``GroundSourceHeatPump`` indoor, heating-rated
      - ``0.1158·Q^0.824``
      - 52 / 7 / 4
      - 3.4–16.9
      - 8.2 %
    * - ``AirSourceHeatPumpBoiler`` outdoor, heating-rated
      - ``0.0864·Q + 0.2208``
      - 59 / 13 / 6
      - 3.0–16.0
      - 20.2 %

The duty is the one the nameplate names: the mode of the rating condition
(cooling unless ``rated_condition={"mode": "heating"}`` is given).
``indoor_unit_type="floor_standing"`` selects that class for
``AirSourceHeatPump``; cassette and ducted units have no stratum and need
their own ``dV_iu_fan_a_rated``. A capacity outside the catalogue rows still
gets a value, flagged ``extrapolated`` in
``model.default_input_estimates["dV_iu_fan_a_rated"]`` (and
``["dV_ou_fan_a_rated"]``) — the default 4 kW ``GroundSourceHeatPump`` is such
a case, below the smallest water-to-air row.

.. list-table:: Default rated (= maximum) airflow [m³/s]
    :header-rows: 1
    :widths: 40 20 20 20

    * - Input
      - 3.5 kW
      - 8 kW
      - 15 kW
    * - ``AirSourceHeatPump`` ``dV_ou_fan_a_rated``
      - 0.557
      - 1.045
      - 1.804
    * - ``AirSourceHeatPump`` ``dV_iu_fan_a_rated``
      - 0.216
      - 0.360
      - 0.584
    * - ``GroundSourceHeatPump`` ``dV_iu_fan_a_rated``
      - 0.302
      - 0.523
      - 0.867
    * - ``AirSourceHeatPumpBoiler`` ``dV_fan_a_rated``
      - 0.523
      - 0.912
      - 1.517

.. admonition:: Where the catalogue airflow meets the dry-coil model
    :class: note

    The indoor laws give 150 to 160 m³/h per kW for wall-mounted units of
    9 kW and above and for floor-standing units of any size. TMHP's coils are
    dry, so the whole nameplate is sensible heat, and at that airflow the room
    air has to change by about 20 K: the refrigerant then stands 20 to 25 K
    from the room air at nameplate capacity (a 15 kW unit condenses at 42 °C
    in a 20 °C room and evaporates at 4.5 °C in a 27 °C one).

    That is why the approach-temperature search box of ``AirSourceHeatPump``
    (``dT_approach_bounds``) is 1 to 30 K, the box the catalogue parity runs
    use. With it every default unit from 1.5 to 50 kW, of either indoor class
    and either rated duty, delivers its nameplate at both rating points. In
    mild weather the ceiling of the default 4 kW unit is 187 % of the
    nameplate at 7/20 °C, where a coil is at the edge of the search, and
    164 % at 35/27 °C, where the compressor sets it.

The air-to-water outdoor stratum is the weakest of the airflow laws and says
so. It has 59 rows from 13 families and 6 manufacturers (Daikin, LG,
Mitsubishi Electric, Samsung, Toshiba, Vaillant), and the manufacturers
differ: predicting each from the other five misses by 22.7 % on average,
between −27 % and +25 % by manufacturer, and a family held out by 20.2 % —
both a little over the 20 % the other strata were held to. It is the default
as a central value with that spread stated: a default is chosen by the
evidence for the input. Against the nine Panasonic units of the validation
set, which are not in the stratum, the law misses the published airflow by
14.1 % (8.0 % low on average).
``model.default_input_estimates["dV_fan_a_rated"]`` carries the sources, the
hold-out errors and the spread between manufacturers (a unit's own airflow
can differ from the default by about ±23 %); a published airflow passed as
``dV_fan_a_rated`` replaces it.


Provenance
==========

The source documents are archived locally but **not** committed: publisher PDFs
and supplementary datasets are not redistributable. The tracked half is
``validation/registry/sources.yaml``, which records what each document is,
where to obtain it and the SHA-256 of the copy the scripts were run against. A
reader who obtains the same document from the manufacturer and gets the same
checksum is running on identical bytes, and everything under
``validation/data/`` follows from those bytes by the scripts in
``validation/extraction/``.

.. seealso::

    :doc:`index`
        Catalogue parity results, unit by unit.

    :doc:`part-load`
        The part-load trend, and the certified data it is judged against.

    :doc:`/contributing/adding-a-catalogue`
        How to add a unit and have all of it update.


.. note::

   The compressor maps of :doc:`compressor-maps` are the
   default ones, version ``ossorio-r290-2026-11-30``. Their archive is
   ``validation/coefficients/ossorio-r290-2026-11-30/``; the three commands
   under the `Summary`_ regenerate it and the constants of
   :mod:`tmhp.compressor_efficiency`. The comparison on that page (*Does the map
   survive both tests?*) and the results on :doc:`index` are for the defaults.
