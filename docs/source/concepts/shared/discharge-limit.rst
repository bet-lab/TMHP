================================
Discharge limit and smaller duty
================================

A discharge gas above its limit does not stop a machine. The model first takes the
superheat out of the suction gas, then lets the suction become slightly wet, and
only then lowers the duty. Every other limit of the compressor envelope lowers the
duty at once. The machine is off, with a reason, when none of the smaller duties it
tries runs either.

.. chart:: xy-chart
   :data: discharge-steps
   :name: discharge-steps-chart
   :alt: Discharge temperature, suction superheat, suction quality and heat delivered of the 15 kW ASHPB over the tank temperature. With R717 at 0 °C outdoor air the discharge gas stays at 135 °C: the superheat falls to zero between 25 and 28 °C, the suction quality falls to 0.9 up to 53 °C, then the duty falls, and above 62 °C the unit is off.

   The default 15 kW ASHPB (air-to-water), asked for 15 kW while its tank warms,
   with each of three refrigerants. Ammonia (R717) has the hottest discharge gas
   and goes through all three steps. R32 needs them in cold air. R290, the default
   of the boilers, does not reach its limit here.

.. _discharge-control:

Discharge-temperature control
=============================

.. list-table::
    :class: stack-narrow stack-term
    :header-rows: 1
    :widths: 24 40 36

    * - Step
      - What changes
      - In the results
    * - 1\. Less superheat
      - The suction superheat falls, at the lowest to 0 K, until the discharge gas is
        at ``T_dis_max``. The duty stays.
      - ``dT_ref_superheat [K]`` below its set value
    * - 2\. Wet suction
      - The suction becomes two-phase. Its quality falls, at the lowest to
        ``x_suction_min``. The duty stays.
      - ``x_ref_cmp_in [-]`` below 1
    * - 3\. Smaller duty
      - The model searches for a duty that runs.
      - ``capacity_clamped == "max"``, ``capacity_binding == "discharge_temperature"``

``discharge_control`` is true in every row in which the control acts. All five model
families have it, and it is on by default. ``T_dis_max`` is 150 °C for R32 and 135 °C
for the other refrigerants, and ``x_suction_min`` is 0.9;
:ref:`Operating limits <discharge-control-stages>` says how to set them or switch the control off.

.. code-block:: python

    from tmhp import AirSourceHeatPumpBoiler

    boiler = AirSourceHeatPumpBoiler(
        ref="R32",
        T_tank_w_lower_bound=50,
        T_tank_w_upper_bound=55,
    )
    row = boiler.analyze_steady(
        T_tank_w=55, T0=-7, Q_ref_tank=15000
    )
    print(row["discharge_control"])  # True
    print(row["T_ref_cmp_out [°C]"])  # 150.0
    print(row["dT_ref_superheat [K]"])  # 0.0
    print(row["x_ref_cmp_in [-]"])  # 0.971
    print(row["Q_ref_tank [W]"])  # 15000

Without the two suction steps (``x_suction_min=None``) the limit would cut the duty of
this point to 7.2 kW. Without the limit (``T_dis_max=None``) its gas would leave the
compressor at 171 °C.

Two assumptions limit what a controlled row can be used for:

* **The order of the steps is the model's.** No manufacturer's control has been
  found that confirms the order, the stop at the driest suction that meets the limit, or
  the floor on the quality. A product may start with liquid injection, or lower the
  speed earlier.
* **Wet suction costs no efficiency.** The efficiency maps were fitted to dry suction
  and are used unchanged, so the COP of a controlled row is optimistic, by an
  amount that is not known. This concerns full-duty points too. On the default
  boiler with R32 the control acts at full duty: it delivers its full 15 kW at A−7
  and A−10 against a 55 °C tank and at A−15 against a 50 °C tank, with suction
  qualities of 0.971, 0.950 and 0.934. A−7 stands for outdoor air of −7 °C.

.. dropdown:: What the literature says about the order, the floor and the penalty

    **Order.** One patent describes a similar order (Daikin, US 6,581,397 B1,
    FIG. 10) without naming the compressor type or the test. Units also hold a
    discharge or discharge-superheat target with the expansion valve, and compressor
    makers bound liquid return by the oil or shell superheat rather than by the
    suction quality.

    **Floor.** Two-phase suction is an experimentally used way to hold the discharge
    temperature of R32 (Wang et al., ICEC 2014, paper 1595; Zheng et al.,
    IRACC 2016, paper 1766; Seong et al., Appl. Sci. 2017). The published bounds lie
    anywhere from a quality of 0.75 (the reliability rating for R32 in a Daikin
    patent) to 0.84–0.91 (where the refrigerant flow of a 3.5 kW R32 unit collapsed).
    The value 0.9 has no quantitative basis and is not a reliability limit. It is set
    for each refrigerant (``X_SUCTION_MIN``), and a number passed as
    ``x_suction_min`` takes precedence.

    **Penalty.** Liquid in the suction or compression chambers raises the compression
    power, by an amount that depends on the heat exchanged with the liquid and that
    is partly recovered through cooler oil and walls (Dutta, Yanagisawa & Fukuta,
    Int. J. Refrig. 24 (2001) 577–587, for a scroll). No relation between suction
    quality and compression efficiency was found that applies to an unspecified
    compressor without a new input, so none is applied. The maps take the pressure
    ratio, the speed and the evaporating temperature. A wet suction changes the
    efficiency only through the operating point it leads to.

.. dropdown:: The state of a wet suction, and how the suction state is found

    Wet suction is a homogeneous two-phase state at the evaporating pressure
    (:func:`tmhp.refrigerant.calc_ref_state`, ``x_suction``). The outlet of the
    evaporator is then two-phase, and its duty is :math:`\dot m\,(h_1 - h_4)` with
    the wet :math:`h_1`. The swept flow follows the homogeneous density
    :math:`1/(x\,v_g + (1-x)\,v_l)`, and the isentropic work is that of the two-phase
    state. The balance of the cycle, condenser = evaporator + refrigerant work,
    closes exactly.

    At a given suction and condensing pressure the discharge enthalpy follows from
    the suction state, ``eta_ov`` and ``f_loss`` alone. The suction state that
    discharges at ``T_dis_max`` is therefore computed from the fluid properties with
    the efficiencies of the state just solved. The cycle is solved there, and the
    estimate is corrected with the efficiencies this solve returns: a denser, wetter
    suction lowers the compressor speed. Two or three solves bring the discharge
    temperature to within 1e-5 K of the limit; one is enough to see that a point
    stays above it at ``x_suction_min``. Root finding on full solves remains for a
    fluid without a property state and for a candidate where a proposed suction state
    has no cycle. Comparisons with the limit use a tolerance of 0.01 K
    (``DISCHARGE_TOL_K``).

.. _discharge-control-against-catalogues:

The control against the catalogues
==================================

Discharge control acts on 18 of the 153 catalogue points of the scored ASHPB
units. It
reduces superheat alone on 2 points, including 1 with R410A. The 16 wet-suction
points all use R32, with suction quality from 0.937 to 1.000. One wet-suction
point falls short of its published duty and is not evaluated.
The other 15 average +3.4 % COP bias against the catalogue. The 2 points with
reduced superheat average −6.0 %, and the 128 scored points without control
average +1.0 %. These groups cover different operating conditions and units,
so their biases describe agreement with the catalogues at those points.

Most of the wet-suction points belong to three Panasonic units. The wettest point of
each, at −15 °C outdoors and 60 °C leaving water, also has the highest COP bias of its
controlled points: +0.0 %, +18.1 % and +23.3 %. The missing
efficiency penalty would act in this direction, but the pressure ratio is highest at
the same points, so the data do not separate the two.
:doc:`/validation/ashpb-parity` (*Capacity*) has the errors by control state.

The duties support the wet step. For example, Panasonic lists 8.7 kW at −15 °C
outdoors and 60 °C leaving
water for its nominal 12 kW WH-MXC12J9E8. The model meets that published duty
with wet suction.

.. _operating-point-search:

Answering a point outside the envelope
======================================

A request is outside the envelope when the control runs out, or when it meets
another limit: the pressure ratio, the condensing temperature, the speed ceiling or
the range of a heat exchanger. The same three answers hold in every family:

.. list-table::
    :class: stack-narrow stack-term
    :header-rows: 1
    :widths: 40 60

    * - Answer
      - In the results
    * - A smaller duty cures it, and the search finds one
      - ``capacity_clamped == "max"``; ``capacity_binding`` names the limit
    * - The search finds no duty that runs
      - Off, with ``failure_reason``
    * - The request is too *small*: at low speed the efficiency falls, and the gas
        gets hotter or the speed floor is reached
      - Off, with ``failure_reason``. No larger duty is run in its place

The search tries a limited number of duties, and the limits do not all tighten
with the duty. Two consequences matter when you read a result:

* The duty it finds is one that runs. It is not always the largest one.
* A machine can be off although some smaller duty would run.

The range that runs can be narrow: the 15 kW R32 boiler at A−20 against a
60 °C tank runs from about 1.7 kW, where its speed floor sets the least
duty, to 4.45 kW, where the pressure-ratio ceiling holds it.

:doc:`/results/failure-reasons` lists the reasons and the order in which several
limits are named, and :doc:`/results/operating-limits` the limits and how to change
them.

.. dropdown:: Boilers (ASHPB, GSHPB, WSHPB): the ladder of duties

    The solved operating point is checked for a physical state first. A request
    refused for a reason that a smaller duty cures
    (:func:`tmhp.compressor_envelope.duty_reduction_binding`) goes through these
    steps:

    1. It is retried at 80/60/40/25/10 % and the boundary is bisected to 1 % of the
       request; the duty this search finds is the one returned.
    2. When no rung runs, two neighbouring rungs refused for different reasons are
       bisected by reason: above the duties that run it is the pressure ratio or the
       heat exchanger that refuses, below them the discharge temperature. This finds a
       range that lies between two rungs: R1234yf at A−15 against a 65 °C tank, asked
       for 15 kW, runs at 3.61 kW, below the 25 % rung, held by the pressure ratio.
    3. When nothing runs, the off state carries the request's own reason, or
       ``condensing_temp_above_max`` when the smallest duty tried condenses above the
       limit, as every larger one then does.

    Two short cuts save solves. A request refused by the pressure ratio, the
    condensing temperature or a coil short at full airflow has its 10 % rung solved
    first. If such a limit refuses that rung too, nothing in between is tried,
    because these limits only tighten with the duty. And a rung at which every
    approach has the compressor on its speed floor ends the ladder: smaller requests
    are the same cycles.

    ``capacity_binding`` names the limit active at the returned point: the
    pressure-ratio ceiling, then the speed ceiling (``"compressor"``), then the limit
    the next larger duty ran into. ``Q_max [W]`` is the duty found and
    ``Q_request [W]`` the one asked for.

    A request with no cycle at all condenses at or above the critical point. It is
    reduced onto the condensing limit only: the R32 boiler at A10 against a 60 °C
    tank runs at 10,701 W, condensing at 65.00 °C, for requests of 12 to 30 kW, and a
    request of 40 kW, which has no cycle, ends just below the limit, at 10,375 W and
    64.85 °C.

    The tank control also needs the smallest duty that runs. Another search finds it
    (:func:`tmhp.compressor_envelope.raise_duty_within_envelope`): from the bottom,
    5 to 200 % of the nameplate capacity, with the boundary bisected to 0.5 %.

.. dropdown:: Dynamic steps of the boilers

    A step solves its cycle once, at the mean tank temperature of its run
    (:func:`tmhp.dynamic_context.resolve_step_operation`). Where the control holds the
    limit, it runs at the requested duty, otherwise at the duty the same search finds,
    whose heat then sets the run time and the step-average rates: the tank reaches its
    upper bound later. A step for which the search finds no duty that runs is an off
    step with the reason. When the step has to be solved again at the tank
    temperature it starts from, the same reduction applies. A step that needs the
    reduction costs one cycle solve for each rung and each bisection point.

.. dropdown:: Air-to-air and ground-source heat pumps (ASHP, GSHP)

    A candidate above the discharge limit is rejected inside the search for the
    operating point, as at the pressure-ratio ceiling, and the search moves to a
    smaller lift if one carries the duty. A request that no candidate carries
    runs at a smaller duty or is off.

    :ref:`ashp-part-load` states the outcomes for ASHP, among them a cooling request
    just under the ceiling with a wet indoor coil, which can run at the ceiling, a
    little above the request.

    The control also acts on a candidate whose coils do not carry the cycle, so the
    coil margins the search reads are those of the controlled cycle.

.. dropdown:: ASHPB: the search for the outdoor approach

    The search ranks its candidates. One that carries the request is first, and one
    that falls short at ``rps_max`` second. A candidate outside the envelope after
    the control is third, before an unphysical state, a coil that cannot carry the
    duty, and no cycle. Among the candidates outside the envelope the order is by how
    far outside they are at the last stage of the control, with the suction at
    ``x_suction_min``, so the search moves to the smaller lift that may be inside.

    The control also acts on a candidate whose coil does not carry the cycle, so the
    band of approaches the fan can serve is that of the controlled cycle. Wet suction
    adds about 100 W to the evaporator duty of the 15 kW machine and moves the lower
    edge of the band up by a few hundredths of a kelvin. Above the band the control
    runs out at ``x_suction_min``.
