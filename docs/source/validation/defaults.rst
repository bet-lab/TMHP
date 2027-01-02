.. index:: ! heat exchanger UA, ! UA, ! heat exchanger size

============================
Where the defaults come from
============================

Give a model a capacity and a refrigerant and it sizes its own heat exchangers,
compressor and fans. This page gives the rule behind each size and how far a
real machine can lie from it. A size you know and pass is used as given.

The rules come from populations, not from one machine: catalogues, service
manuals and test reports of many products. None is fitted to a unit of
:doc:`the validation set <index>`, so the comparison there tests them.


Summary
=======

.. list-table::
    :header-rows: 1
    :widths: 27 45 28
    :name: defaults-summary

    * - Input
      - Default
      - Typical error
    * - Outdoor coil
      - Rating-point LMTD 5.0 K as a condenser, 6.5 K as an evaporator
      - 2.0 K and 1.5 K in the saturation temperature
    * - Indoor coil, GSHP
      - Rating-point LMTD 7.5 K
      - 2.8 K in the saturation temperature
    * - Indoor coil, ASHP
      - Rating-point LMTD 6.5 K
      - Unknown: the value is not derived from data
    * - Source or loop exchanger
      - Rating-point LMTD 5.0 K as a condenser, 6.5 K as an evaporator
      - 3.1 K and 1.6 K in the saturation temperature
    * - Plate condenser of a boiler
      - Rating-point LMTD 4.0 K at a water rise of 5 K
      - 1.5 K in the saturation temperature
    * - Compressor displacement
      - 3.01 cm³/rev per kilowatt with R32, 5.62 with R290
      - 2.7 % for a compressor of another family
    * - Compressor efficiency
      - Three measured maps, the same constants for every machine and refrigerant
        (:doc:`compressor-maps`)
      - 0.025 in the overall efficiency, for the compressor measured
    * - Compressor speed range
      - 15 to 120 rev/s; the ceiling is 1.5 times the rated speed where that is
        higher
      - A limit, not an estimate
    * - Pressure ratio
      - At most 11
      - A limit, not an estimate
    * - Rated outdoor airflow
      - ASHP: ``0.1084·Q + 0.1776`` m³/s. ASHPB: ``0.0864·Q + 0.2208`` m³/s
        (``Q`` in kW)
      - 14.5 % and 20.2 % for a product of another family
    * - Rated indoor airflow
      - ASHP: ``0.0320·Q + 0.1035`` m³/s. GSHP: ``0.0491·Q + 0.1305`` m³/s
      - 12.9 % and 9.6 % for a product of another family

.. list-table:: The sizes these rules give a machine of 8 kW with R32
    :header-rows: 1
    :widths: 38 13 13 13 23
    :name: defaults-example

    * - Input
      - ASHP
      - ASHPB
      - GSHP
      - GSHPB, WSHPB
    * - Outdoor coil, condensing [W/K]
      - 1600
      - –
      - –
      - –
    * - Outdoor coil, evaporating [W/K]
      - 1231
      - 1231
      - –
      - –
    * - Indoor coil [W/K]
      - 1231
      - –
      - 1067
      - –
    * - Source or loop exchanger, condensing [W/K]
      - –
      - –
      - 1600
      - –
    * - Source or loop exchanger, evaporating [W/K]
      - –
      - –
      - 1231
      - 1231
    * - Plate condenser [W/K]
      - –
      - 2000
      - –
      - 2000
    * - Displacement [cm³/rev]
      - 24.10
      - 24.10
      - 24.10
      - 24.10
    * - Rated compressor speed [rev/s]
      - 53.6
      - 56.1
      - 41.3
      - 66.0, 50.1
    * - Outdoor airflow [m³/s]
      - 1.045
      - 0.912
      - –
      - –
    * - Indoor airflow [m³/s]
      - 0.360
      - –
      - 0.523
      - –

``model.default_input_estimates`` holds the same record for your machine: the
rule, what it rests on, and ``extrapolated`` where the capacity lies outside the
data (for an LMTD, outside 5 to 16 kW).

.. dropdown:: Source and archive of each rule

    .. list-table::
        :class: stack-narrow stack-term
        :header-rows: 1
        :widths: 24 46 30

        * - Input
          - Source
          - Archive
        * - Rating-point LMTDs
          - The default conductance of earlier releases at 5 to 16 kW, as
            ``hp_capacity / UA`` rounded to 0.5 K. It came from the saturation
            temperature at the pressure printed for a rated point, for the
            exchangers of split, air-to-water and water-to-air units
          - ``default_inputs.hx_approach``
        * - Displacement
          - 41 catalogue rows of inverter twin-rotary compressors (LG and
            Mitsubishi Electric SCI, 14 families)
          - ``default_inputs.compressor_displacement``
        * - Compressor efficiency
          - 134 measured points of a 46 cm³/rev R290 scroll at 30 to 110 rev/s
            (`Ossorio's PhD thesis <https://doi.org/10.4995/Thesis/10251/203104>`_,
            Appendix 1; Compressor A of Ossorio & Navarro-Peris, 2023), power of compressor and inverter together.
            RMSE at a condition left out of the fit 0.0171 (:math:`\eta_v`),
            0.0245 (:math:`\eta_{ov}`) and 0.0123 (:math:`f_{loss}`)
          - ``validation/coefficients/ossorio-r290-2027-01-01/``
        * - Compressor speed range
          - The ceiling is the upper end of the range manufacturers specify for
            inverter rotary compressors of heat-pump size (100 to 130 rev/s).
            Floor and ceiling lie outside the efficiency data, 30 to 110 rev/s
          - :mod:`tmhp.compressor_envelope`
        * - Pressure ratio
          - The hardware limit of a single-stage scroll (self-unloading), kept
            as the bound for every compressor. A default split unit delivering
            its nameplate heating from −15 °C outdoor air reaches 6.1 to 6.9
            (6.3 to 7.1 with the dry outdoor coil); with R32 the
            discharge-temperature limit (150 °C; 135 °C for other refrigerants)
            usually binds first
          - :mod:`tmhp.compressor_envelope`
        * - Airflows
          - Largest printed fan step of 128 single-split and 59 air-to-water
            outdoor units, 130 wall-mounted and 52 water-to-air indoor units.
            The validation units publish their own indoor airflow and are run
            at it, so the indoor default does not enter the parity results
          - ``default_inputs.fan_airflow``

    An archive named ``default_inputs.<name>`` is a folder of ``validation/``.
    It is rebuilt with::

        uv run python -m validation.default_inputs.<name>.build


Heat-exchanger conductance
==========================

Every exchanger in TMHP is a single-phase fluid against a refrigerant at its
saturation temperature. It takes one input, its **rating-point LMTD**: the mean
temperature difference between the two that carries the nameplate duty while the
fluid runs at its rated flow. The conductance follows from it:

.. math::

    UA = \frac{\dot Q_{\mathrm{nom}}}{\mathrm{LMTD}}

The default is one value for each kind of exchanger and each role of the
refrigerant, the same at every capacity
(:func:`tmhp.default_inputs.estimate_rated_LMTD`).

.. list-table:: Default rating-point LMTD (:data:`tmhp.default_inputs.RATED_LMTD_DEFAULTS_K`)
    :class: stack-narrow stack-term
    :header-rows: 1
    :name: defaults-rated-lmtd
    :widths: 36 48 16

    * - Exchanger and role
      - Input
      - LMTD
    * - Outdoor coil, condensing
      - ASHP ``LMTD_ou_cond_rated``
      - 5.0 K
    * - Outdoor coil, evaporating
      - ASHP ``LMTD_ou_evap_rated``, ASHPB ``LMTD_ou_rated``
      - 6.5 K
    * - Wall-mounted indoor coil
      - ASHP ``LMTD_iu_rated``
      - 6.5 K
    * - Water-to-air indoor coil
      - GSHP ``LMTD_iu_rated``
      - 7.5 K
    * - Plate condenser
      - ``LMTD_tank_hx_rated`` of the three boilers
      - 4.0 K
    * - Coaxial source exchanger, condensing
      - GSHP ``LMTD_ground_cond_rated``
      - 5.0 K
    * - Coaxial source exchanger, evaporating
      - GSHP ``LMTD_ground_evap_rated``, GSHPB ``LMTD_ground_rated``,
        WSHPB ``LMTD_water_rated``
      - 6.5 K

An 8 kW ASHP therefore has an outdoor coil of 1600 W/K for cooling. At its
rating point air enters that coil at 35 °C and leaves it at 43 °C, and the
refrigerant condenses at 46 °C.

The duty in the rule is always the nameplate. The exchanger on the source side
carries another duty, so its own LMTD at the rating point is another one too:
the outdoor coil above rejects 1.24 W per watt of nameplate, at a mean
difference of 6.2 K.

The values come from real machines. Each is the default conductance of earlier
releases for 5 to 16 kW, written as ``hp_capacity / UA`` and rounded to 0.5 K.
That conductance was set by the **leaving approach**: how far the fluid leaving
the exchanger stays from the refrigerant.

.. chart:: range-chart
    :data: hx-approach
    :name: defaults-hx-approach
    :alt: Range and median of the leaving approach of six kinds of exchanger, from 0.7 to 6.6 K.

    Leaving approach at the rated point, from the pressures that service manuals
    and test reports print. A bar runs from the 10th to the 90th percentile.
    Each product line counts once, however many of its units are listed.

How the median is taken matters. Over all 120 points of condensing outdoor coils
the plain median is 2.95 K, because long product lines weigh more in it; with
each line counted once it is 2.73 K, and that is the one the default came from.

A bar this wide is real hardware. At the same duty and airflow, two outdoor
coils at the ends of the first bar condense about 3 K apart. The default
describes a typical machine: it **under-predicts an efficient product line and
over-predicts a poor one**. If you know the machine, pass its rating-point LMTDs
(``LMTD_ou_cond_rated``, ``LMTD_ou_evap_rated``, ``LMTD_iu_rated``,
``LMTD_tank_hx_rated``). One you pass for one role and not the other serves
both; a value you give is never split.

The values were not chosen by catalogue COP. With the compressor maps of the
time and a dry indoor coil, they moved the COP bias of the ASHP units in
:doc:`index` from −10.0 to −11.9 %, and that of the ASHPB units from +0.9 to
+1.1 %. With the present maps and the wet indoor coil the two biases are +0.9 %
and +1.7 %.

The conductance arguments of earlier releases (``UA_ou_rated``, ``UA_iu_rated``,
``UA_tank_hx`` …) still work. A value you give them is used as given, with a
``DeprecationWarning``.

The data do not cover three kinds of exchanger. Pass your own value for them:

* **Wall-mounted indoor coils (ASHP).** The published rows disagree on the
  leaving approach, so ``LMTD_iu_rated`` is the fixed ratio of earlier releases,
  0.16 W/K per watt of nameplate, as an LMTD.
* **Coils immersed in a tank or wrapped around it.** No measured row pairs a
  condensing pressure with a tank temperature, so there is no default. Build the
  boiler with ``m_dot_w_rated=0`` and pass ``LMTD_tank_hx_rated``, the condensing
  temperature less the tank temperature at ``hp_capacity``; without it the
  constructor refuses.
* **Microchannel coils.** The data are for fin-and-tube coils only.

.. dropdown:: Data and fit: the approach temperatures behind the values

    .. _the-problem:

    .. _what-the-conductance-means:

    A default stands for an **effective** conductance: one that reproduces, at
    the rated point, the saturation temperature at the pressure the machine
    prints. Pressure drop in lines and coil and the desuperheating and subcooling
    zones are inside it, so it is not the ``U·A`` one would compute from the coil
    geometry.

    .. _which-approach-temperature-transfers:

    For one operating point the inlet temperature difference
    ``ITD = |T_in − T_sat|``, the leaving approach ``ITD − Q/C``, the LMTD and
    ``UA/Q`` convert into each other exactly. The choice matters when a value
    measured on one machine is carried to another of a different capacity and
    flow. Each candidate was fitted with one product line held out (lines that
    share hardware count as one) and scored on the saturation temperature of the
    held-out units.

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

    The leaving approach wins or ties in every row, and a fixed inlet difference
    is the worst everywhere. Manufacturers build several capacities on one
    chassis, and on a shared coil the inlet difference grows with the load while
    the leaving approach stays put. A fixed inlet difference also has no
    solution once ``Q̇ ≥ C · ITD``, which a rated flow 15 % below the one assumed
    can reach.

    The earlier releases held the leaving approach,

    .. math::

        UA = C \ln\!\left(1 + \frac{\dot Q}{C\,\Delta T_{\mathrm{out}}}\right)

    with :math:`C` the heat capacity rate of the fluid at the rated flow,
    :math:`\dot Q` the exchanger's own duty and :math:`\Delta T_{\mathrm{out}}`
    the leaving approach. A rating-point LMTD makes the conductance proportional
    to the duty instead, the middle column of the table; its errors are the ones
    the `Summary`_ quotes.

    .. _what-the-archive-says:

    .. list-table:: The strata the default LMTDs come from (``validation/default_inputs/hx_approach``)
        :header-rows: 1
        :widths: 30 26 16 14 14

        * - Exchanger and role
          - Gave the default of
          - Rows / product lines / manufacturers
          - Leaving approach, median (p10–p90)
          - Inlet difference, median
        * - Outdoor coil, condensing
          - ASHP ``LMTD_ou_cond_rated``
          - 120 / 11 / 4
          - 2.73 K (0.9–3.9)
          - 9.4 K
        * - Outdoor coil, evaporating
          - ASHP ``LMTD_ou_evap_rated``, ASHPB ``LMTD_ou_rated``
          - 87 / 8 / 2
          - 2.82 K (2.0–4.5)
          - 6.8 K
        * - Plate condenser of air-to-water units
          - ``LMTD_tank_hx_rated`` of the three boilers
          - 20 / 3 / 2
          - 2.01 K (0.7–3.3)
          - 7.0 K
        * - Coaxial source exchanger, condensing
          - GSHP ``LMTD_ground_cond_rated``
          - 117 / 5 / 2
          - 4.06 K (1.6–6.5)
          - 10.2 K
        * - Coaxial source exchanger, evaporating
          - GSHP ``LMTD_ground_evap_rated``, GSHPB ``LMTD_ground_rated``,
            WSHPB ``LMTD_water_rated``
          - 118 / 5 / 2
          - 3.47 K (1.0–6.6)
          - 7.7 K
        * - Water-to-air indoor coil, condensing
          - GSHP ``LMTD_iu_rated``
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

    The duty of these rows is the exchanger's, not the nameplate: as a condenser
    the outdoor coil of a split unit rejects 1.24 W per watt of cooling nameplate,
    and as an evaporator absorbs 0.76 W per watt of heating nameplate, both
    archive medians (:func:`tmhp.default_inputs.hx_duty_per_nameplate`). The rated
    flow is the airflow of the coil (`Maximum fan airflow`_), the loop flow, or
    the circulation flow of a plate condenser.

    The same outdoor coil has a smaller effective conductance as an evaporator
    than as a condenser (a median ratio of 0.72 over the units printed in both
    modes), so each role has its own value.

    .. _what-it-means-for-a-default-machine:

    A conductance held by the leaving approach is not quite proportional to the
    capacity: small machines get more outdoor conductance per watt than large ones
    because their rated airflow per watt is larger (the airflow laws have an
    intercept). One LMTD therefore stands for a range:

    .. list-table:: The conductance of earlier releases as ``hp_capacity / UA`` [K]
        :header-rows: 1
        :name: defaults-earlier-conductance
        :widths: 52 16 16 16

        * - Exchanger and role
          - 5 kW
          - 16 kW
          - Default LMTD
        * - ASHP outdoor coil, condensing
          - 4.57
          - 4.97
          - 5.0
        * - ASHP outdoor coil, evaporating
          - 5.68
          - 6.09
          - 6.5
        * - ASHPB outdoor coil
          - 6.27
          - 6.93
          - 6.5
        * - ASHP indoor coil (a fixed ratio to the capacity)
          - 6.25
          - 6.25
          - 6.5
        * - GSHP indoor coil
          - 6.89
          - 7.94
          - 7.5
        * - Plate condenser
          - 4.00
          - 4.00
          - 4.0
        * - GSHP source exchanger, condensing
          - 5.13
          - 5.13
          - 5.0
        * - GSHP source exchanger, evaporating
          - 6.09
          - 6.09
          - 6.5
        * - Source exchanger of GSHPB and WSHPB
          - 6.37
          - 6.37
          - 6.5

    Published rating-point LMTDs were not used to choose the values: they spread
    too widely to choose one temperature from them. The spread of the archive in
    ``UA`` per watt, and so in LMTD, carries the spread of airflow per watt as
    well, and is wider than the bars of the figure.

.. dropdown:: Why no value for wall-mounted coils, and which rows the data leave out

    * **Wall-mounted indoor coils.** Every row that gives duty, airflow and
      pressure at one point comes from one manufacturer (Mitsubishi Electric,
      six product lines), and the evidence disagrees on the quantity the law
      uses: 6.8 K of leaving approach on the declared duty and airflow, about
      3.6 K on the discharge-air temperature the same tables print, about 3.3 K
      from a second manufacturer's pipe temperatures at an assumed rated load.
      The inlet difference agrees at 22 K.
    * **Frosted operation.** Frosting rows are excluded; frost and defrost are
      handled by the defrost adjustment, not by the conductance.
    * **Wet cooling coils.** Indoor coils run wet in cooling, and the rated
      conductance is that of a dry coil, so those rows are excluded. The indoor
      values come from the dry condensing role and are used in both modes, with
      the same conductance where the coil is wet (:ref:`ashp-wet-coil`).
    * **Water-to-water machines.** The archive's water-to-water rows come from
      one manufacturer whose heating tables print suction pressures below their
      own low-pressure cut-out; the liquid-source boilers borrow the
      water-to-air coaxial evaporator.

The boilers' sink
-----------------

The tank heat exchanger of the three boilers is an external plate condenser that
a pump feeds with tank water, so ``T_tank_w`` is the water entering it. The pump
carries the nameplate duty at a rise ``dT_w_rated`` of 5 K, the rise of the
EN 14511 30/35 °C rating, whatever the rating condition. A catalogue names the
water *leaving* the condenser, and :ref:`its temperature has to be converted
<rating-water-temperature>`.


Compressor displacement
=======================

The compressor has to move enough refrigerant to carry the nameplate duty:

.. math::

    V_{\mathrm{disp}}
        = \frac{\dot Q_{\mathrm{nom}}}
               {\Delta h \; \rho_{1} \; \eta_{\mathrm{vol}} \; n_{\mathrm{rated}}}

The enthalpy difference :math:`\Delta h` and the suction density :math:`\rho_1`
are properties of the refrigerant at the rating point of compressor catalogues,
7.2 / 54.4 °C. What is left, :math:`\eta_{\mathrm{vol}}\,n`, belongs to the
compressor, and the catalogues agree on it: 53.2 rev/s. The displacement is
therefore proportional to the capacity, by a factor that only the refrigerant
sets.

.. chart:: range-chart
    :data: displacement-per-kw
    :name: defaults-displacement
    :alt: Default displacement per kilowatt with R32, R410A, R290 and R134a, and the range of the catalogue compressors for R32 and R410A.

    Default displacement for each kilowatt of nameplate, and the 41 catalogue
    compressors behind it, brought to the same rating point. The values for R290
    and R134a follow from the fluid properties alone.

Predicted from the other families, manufacturers or refrigerants, a compressor's
printed displacement is missed by 2.7, 2.6 and 3.8 %. An error of that size
hardly moves the steady COP, because the model turns the compressor a little
faster or slower. It does move the smallest duty the machine can deliver, which
displacement and ``rps_min`` fix together. If you know the displacement, pass
``V_cmp_ref``.

A GSHPB is rated at a high speed, 66.0 rev/s in the table above and 71.0 with
R134a: its rating point, B0/W55, is harsher than the one catalogues use, so the
compressor turns faster to deliver the nameplate. If you know the compressor of
such a machine, pass ``V_cmp_ref`` and ``rps_max``.

.. dropdown:: Data and fit: the 41 compressors

    Compressor catalogues print a displacement and a capacity at a declared
    rating point, so :math:`\eta_{\mathrm{vol}}\, n = \dot Q / (V \rho_1 \Delta h)`
    row by row. Across 41 rows of inverter twin-rotary compressors from two
    manufacturers (LG and Mitsubishi Electric SCI; 14 families, R32 and R410A,
    2.9 to 14.9 kW) it is 53.2 rev/s, 0.887 of the 60 rev/s the rows are
    published at. The archive holds 139 usable rows; the other 98 are fixed-speed
    compressors rated at 50 Hz and stay out of the fit.

    The default is that relation at the catalogues' own rating point
    (evaporating 7.2 °C, condensing 54.4 °C, suction 18.3 °C, liquid 46.1 °C),
    with the nameplate capacity standing in for the catalogue capacity
    (:func:`tmhp.default_inputs.estimate_displacement`). Every model uses it when
    ``V_cmp_ref`` is left out. The rated speed is then the speed at which the
    machine delivers its nameplate at its rating condition.

.. dropdown:: Rated speeds that published data of whole units imply

    .. _the-class-rating-points:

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
          - 32.8 rev/s
          - 36.2 rev/s
        * - 12 kW
          - 44.9 rev/s
          - 43.7 rev/s
          - 48.3 rev/s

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

Maximum fan airflow
===================

The default airflow of a fan is the largest fan step that products of its class
and capacity print. That step is where the fan stops (``dV_*_fan_a_max``), where
the coil conductance is stated and where the fan power is anchored.

.. chart:: xy-chart
    :data: fan-airflow
    :name: defaults-fan-airflow
    :alt: Largest printed airflow of catalogue units against their capacity on logarithmic axes, with the default as a line through them.

    Catalogue units and the default. Capacity and airflow are those of cooling,
    for the ASHPB those of heating. Each line ends where its units do.

A product of another family lies 8 to 20 % from the line on average. The
air-to-water outdoor units scatter most, because their manufacturers differ:
predicted from the other makers, the average of one maker's units is missed by
−27 % to +25 %. If a machine publishes its airflow, pass it
(``dV_ou_fan_a_rated``, ``dV_iu_fan_a_rated``, ``dV_fan_a_rated``).

Cassette and ducted indoor units have no default law and need their own
``dV_iu_fan_a_rated``. A capacity outside the data still gets a value, marked
``extrapolated``; the default 4 kW ``GroundSourceHeatPump`` is such a case, below
the smallest water-to-air unit.

.. dropdown:: Data and fit: the nine airflow laws

    Cooling airflow is fitted against cooling capacity and heating against
    heating, with one law per product class. Families are weighted equally, and
    of a proportional, a linear and a power law the simplest within 2 % of the
    best family-hold-out error is kept
    (:func:`tmhp.default_inputs.estimate_max_airflow`; ``Q`` is the capacity in
    kW, the result m³/s).

    .. list-table:: Catalogue airflow laws the constructors use
        :name: defaults-airflow-laws
        :header-rows: 1
        :widths: 34 22 16 14 14

        * - Input left out
          - Law [m³/s]
          - Rows / families / manufacturers
          - Capacity [kW]
          - Family hold-out MAPE
        * - ASHP outdoor, cooling-rated
          - ``0.1084·Q + 0.1776``
          - 128 / 31 / 4
          - 1.5–13.6
          - 14.5 %
        * - ASHP outdoor, heating-rated
          - ``0.1224·Q``
          - 125 / 30 / 4
          - 2.0–16.0
          - 16.4 %
        * - ASHP indoor wall-mounted, cooling-rated
          - ``0.0320·Q + 0.1035``
          - 130 / 38 / 5
          - 1.5–9.7
          - 12.9 %
        * - ASHP indoor wall-mounted, heating-rated
          - ``0.0312·Q + 0.0950``
          - 131 / 37 / 5
          - 2.0–11.2
          - 12.4 %
        * - ASHP indoor floor-standing, cooling-rated
          - ``0.0425·Q``
          - 26 / 7 / 3
          - 2.4–13.6
          - 12.8 %
        * - ASHP indoor floor-standing, heating-rated
          - ``0.0330·Q + 0.0402``
          - 26 / 7 / 3
          - 3.2–16.0
          - 10.9 %
        * - GSHP indoor, cooling-rated
          - ``0.0491·Q + 0.1305``
          - 52 / 7 / 4
          - 4.7–21.6
          - 9.6 %
        * - GSHP indoor, heating-rated
          - ``0.1158·Q^0.824``
          - 52 / 7 / 4
          - 3.4–16.9
          - 8.2 %
        * - ASHPB outdoor, heating-rated
          - ``0.0864·Q + 0.2208``
          - 59 / 13 / 6
          - 3.0–16.0
          - 20.2 %

    The duty is the one the nameplate names: the mode of the rating condition
    (cooling unless ``rated_condition={"mode": "heating"}`` is given).
    ``indoor_unit_type="floor_standing"`` selects that class for
    ``AirSourceHeatPump``.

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

.. dropdown:: How far the refrigerant stands from the room air at the default indoor airflow

    Among units rated in cooling, the larger a wall-mounted one, the less air the
    default law gives it per kilowatt of nameplate: 209 m³/h at 4 kW, 157 at 9 kW
    and 123 at 50 kW. A floor-standing one has 153 at any size. The rated state is
    solved with a dry coil, so the whole nameplate is sensible heat. The less air
    there is to carry it, the farther the refrigerant stands from the room air at
    nameplate capacity: 16 K at 4 kW, 20 K at 9 kW and 25 K at 50 kW, and 20 to
    21 K for the floor-standing units (a wall-mounted 15 kW unit condenses at
    42 °C in a 20 °C room and evaporates at 4.5 °C in a 27 °C one). An ASHP of that
    size evaporates at 10.6 °C there at the default room humidity, where part of
    the duty is latent.

    That is why the approach-temperature search box of ``AirSourceHeatPump``
    (``dT_approach_bounds``) is 1 to 30 K, the box the catalogue parity runs
    use. With it every default unit from 1.5 to 50 kW, of either indoor class
    and either rated duty, delivers its nameplate at both rating points. In
    mild weather the ceiling of the default 4 kW unit is 7.47 kW at
    7/20 °C, where a coil is at the edge of the search, and 7.86 kW at
    35/27 °C (6.60 kW with the coil dry), where the compressor sets it.

Provenance
==========

The source documents are archived locally but **not** committed: publisher PDFs
and supplementary datasets are not redistributable. The tracked half is
``validation/registry/sources.yaml``, which records what each document is, where
to obtain it and the SHA-256 of the copy the scripts were run against. Everything
under ``validation/data/`` follows from those copies by the scripts in
``validation/extraction/``.

.. dropdown:: Rebuild the compressor maps

    The default compressor maps are version ``ossorio-r290-2027-01-01``
    (:data:`tmhp.compressor_efficiency.COEFFICIENT_VERSION`).
    ``validation/coefficients/ossorio-r290-2027-01-01/`` holds the measured
    points, the efficiencies computed from them, the fitted coefficients with
    their terms and scores, and a README. Four steps regenerate the archive, the
    constants of the library module, the comparison with the earlier form and
    the figures::

        uv run python -m validation.compressor_maps.ossorio_te.fit
        uv run python -m validation.compressor_maps.ossorio_te.emit
        uv run python -m validation.compressor_maps.ossorio_te.compare
        uv run python -m validation.compressor_maps.ossorio_te.figures

    Every input they read is committed. ``comparison.json`` of the same folder
    holds the comparison that chose the form (:doc:`compressor-maps`, *The
    comparison that chose the form*). The other folders under
    ``validation/coefficients/`` hold coefficient sets the library does not use.

.. seealso::

    :doc:`index`
        Catalogue parity results, unit by unit.

    :doc:`part-load`
        The part-load trend, and the certified data it is judged against.

    :doc:`/contributing/adding-a-catalogue`
        How to add a unit and have all of it update.
