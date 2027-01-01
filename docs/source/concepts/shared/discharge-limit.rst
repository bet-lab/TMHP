================================
Discharge limit and smaller duty
================================

A machine whose discharge gas would get too hot does not stop. It runs at a smaller
duty, at which the lift is smaller and the gas is cooler. The other limits of the
compressor envelope are answered in the same way. The machine is off, with a reason,
when none of the smaller duties the model tries runs either. Some units cool their
suction gas first and keep more of the duty. An option of the models describes them.

.. chart:: xy-chart
   :data: discharge-steps
   :name: discharge-steps-chart
   :alt: Discharge temperature, suction superheat, suction quality and heat delivered of the 15 kW ASHPB over the tank temperature. With R32 at −15 °C outdoor air and a dry suction, the default, the discharge gas reaches 150 °C at a tank of 39 °C. From there the duty falls, and above 48 °C the unit is off. With a cooled suction the superheat falls to zero between 39 and 43 °C, the suction quality falls up to 56 °C, then the duty falls, and above 64 °C the unit is off.

   The default 15 kW ASHPB (air-to-water), asked for 15 kW while its tank warms,
   with each of three refrigerants. The dashed line beside the heat delivered is the
   same machine with the other suction. Ammonia (R717) has the hottest discharge
   gas. R32 reaches its limit at a tank of 39 °C in air of −15 °C. In air of 0 °C its
   condensing limit lowers the duty from a tank of 56 °C. R290, the default of the
   boilers, does not reach its limit here.

.. _discharge-control:
.. _discharge-temperature-control:

The limit with a dry suction
============================

By default the suction gas is dry in all five model families. It leaves the
evaporator with the superheat ``dT_superheat``, 5 K, at every load
(:ref:`fixed-superheat`). The default efficiency maps were fitted to such gas
(:doc:`/validation/compressor-maps`).

Nothing moves this suction state to hold the limit ``T_dis_max``, which is 150 °C for
R32 and 135 °C for the other refrigerants. A state above it is outside the envelope,
and the model looks for a smaller duty:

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
    print(row["capacity_clamped"])  # max
    print(row["capacity_binding"])  # discharge_temperature
    print(row["Q_ref_tank [W]"])  # 11437.5
    print(row["T_ref_cmp_out [°C]"])  # 149.9

Without the limit (``T_dis_max=None``) the machine would deliver the 15 kW, and its gas
would leave the compressor at 158 °C. Comparisons with the limit allow 0.01 K
(``DISCHARGE_TOL_K``).

A real unit has other means as well: less superheat, a two-phase suction, or liquid or
vapour injection where the compressor has a port. The default represents only a lower
compressor speed. A published duty that a unit reaches by one of the others is
delivered short, or not at all. The next section switches the first two on. Injection is
not modelled.

.. _suction-cooling-option:

Holding the limit with the suction state
========================================

``x_suction_min`` is the lowest vapour quality the suction may have. It is 1.0 by default
for every refrigerant, which leaves the suction dry (``None`` and ``"auto"`` read as
1.0). A value below 1 describes a unit that cools its suction to hold the discharge
temperature, as some R32 rotary units do. A state above ``T_dis_max`` then goes through
three steps:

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
      - ``quality_ref_cmp_in [-]`` below 1
    * - 3\. Smaller duty
      - The model searches for a duty that runs, as it does by default.
      - ``capacity_clamped == "max"``

The model stops at the driest suction that meets the limit. Where it lowers the
superheat, the smallest approach of the evaporator falls with it, to that superheat plus
``dT_hx_min``. ``discharge_control`` is true in the rows whose suction it cooled. A state below the limit is not touched, so
the option changes only the points the limit binds on. For example:

.. list-table:: 15 kW R32 boiler, 55 °C tank, 15 kW requested
   :name: suction-cooling-example
   :class: stack-narrow stack-term
   :header-rows: 1
   :widths: 16 42 42

   * - Outdoor
     - Default (dry suction)
     - ``x_suction_min=0.9``
   * - −7 °C
     - 11.4 kW, COP 2.03, superheat 5.0 K
     - 15.0 kW, COP 1.93, quality 0.999
   * - −10 °C
     - off, ``"discharge_temp_above_max"``
     - 15.0 kW, COP 1.83, quality 0.976
   * - −15 °C
     - off, ``"discharge_temp_above_max"``
     - 15.0 kW, COP 1.67, quality 0.935
   * - −20 °C
     - off, ``"discharge_temp_above_max"``
     - 8.4 kW, COP 1.68, quality 0.952

The two COPs at −7 °C are at different duties. At −20 °C the pressure-ratio ceiling
holds the duty in place of the discharge temperature.

Where the request just passes the condensing limit, the search with the option can miss
the better state. In outdoor air of 0 °C and against a tank of 56.5 °C, the same boiler
delivers 13.4 kW at its highest speed. With a dry suction it delivers 14.9 kW. This
happens in a band of 0.2 K of the tank temperature, which the chart above leaves out.

The option does not evaluate five things:

* **Whether a compressor tolerates it.** Liquid slugging and the dilution of the oil by
  liquid refrigerant are not modelled. A duty delivered with a wet suction does not
  show that a compressor stands that suction.
* **Which quality is right.** No value of ``x_suction_min`` has an established basis.
* **What the liquid costs.** The efficiency maps were fitted to dry suction and are used
  unchanged, so the COP of a row with a wet suction is optimistic, by an amount that is
  not known.
* **What a manufacturer does.** Neither the order of the steps nor the stop at the
  driest suction has been confirmed against a product.
* **The least input of an air-to-air unit.** Where the option lowers the superheat, the
  model does not compare the states of all condenser airflows. The unit can run in the
  state it gives, but may take a little less input in another.

.. dropdown:: What the literature says about the quality, the penalty and the order

    **Quality.** Two-phase suction is an experimentally used way to hold the discharge
    temperature of R32 (Wang et al., ICEC 2014, paper 1595; Zheng et al.,
    IRACC 2016, paper 1766; Seong et al., Appl. Sci. 2017). The published sources put
    the lowest quality for R32 anywhere from 0.60 (the usable level of a Daikin
    patent, US 6,581,397 B1, which rates the reliability highest from 0.75) to
    0.84–0.91 (where the refrigerant flow of a 3.5 kW R32 unit collapsed).

    **Penalty.** Liquid in the suction or compression chambers raises the compression
    power, by an amount that depends on the heat exchanged with the liquid and that
    is partly recovered through cooler oil and walls (Dutta, Yanagisawa & Fukuta,
    Int. J. Refrig. 24 (2001) 577–587, for a scroll). No relation between suction
    quality and efficiency was found that applies to an unspecified compressor, so
    none is applied. The maps read the speed, the two pressures and the isentropic
    work of the suction gas. None of them has a term for liquid in the suction. A wet
    suction changes the efficiency only through the operating point it leads to.

    **Order.** The Daikin patent describes a similar order (FIG. 10) without naming
    the compressor type or the test. Units also hold a discharge or
    discharge-superheat target with the expansion valve, and compressor makers bound
    liquid return by the oil or shell superheat rather than by the suction quality.

.. dropdown:: How far an air-to-air unit is from its least input

    Where the option lowers the superheat, the evaporating temperature rises until the
    evaporator admits just that superheat, which depends on the condensing temperature.
    The model takes this state at the condenser airflow of least input for one
    evaporator approach. Less condenser airflow, with a higher condensing temperature and
    a lower superheat, can take less input.

    The input was compared with the least over all pairs of approaches, for the 4 kW R32
    unit with ``x_suction_min=0.9``, a dry outdoor coil and no frost: heating at −20 to
    7 °C and cooling at 27 to 43 °C outdoor, 10 to 100 % of the nameplate duty, and
    ``T_dis_max`` at its default and lowered to 80 to 120 °C. At the default ``T_dis_max``
    the option lowered the superheat at one of these points only, and the two agreed there
    within 0.1 %. With the lowered limits and the default superheat the input in heating
    was up to 0.8 % higher at 30 % of the nameplate duty and below, and up to 0.3 % higher
    above it. With ``dT_superheat=8`` it was up to 1.3 % higher above 20 % of the nameplate
    duty, and up to 7 % higher at 20 % and below. In cooling the two agreed within 0.1 %.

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
    has no cycle.

.. _discharge-limit-against-catalogues:
.. _discharge-control-against-catalogues:
.. _the-control-against-the-catalogues:

The limit against the catalogues
================================

The discharge-temperature limit binds on 10 of the 153 catalogue points of the scored
ASHPB units, all of them R32. 3 points are delivered short of their published duty
with ``capacity_binding`` ``"discharge_temperature"``: the three Panasonic R32 units at
−7 °C outdoors against 60 °C leaving water. 7 are off with ``failure_reason``
``"discharge_temp_above_max"``: the same units at −15 °C against 55 and 60 °C, and the
Samsung 14 kW unit at −10 °C against 65 °C. None of these points is scored; the 138
scored points average +1.7 % COP bias against the catalogues. For example, Panasonic lists 8.7 kW at −15 °C
outdoors and 60 °C leaving water for its nominal 12 kW WH-MXC12J9E8, and the model
leaves that point off. :doc:`/validation/ashpb-parity` (*Capacity*) has the capacity by
unit.

With ``x_suction_min=0.9``, 9 of the 10 points deliver their published duty at a COP
MAPE of 13.6 % and a bias of +13.2 %: 3 at a smaller superheat and 6 with a wet suction,
at a quality of 0.956 to 0.982. The Samsung point at 65 °C is still short, held by the
condensing temperature. The scored results keep the default.

.. _operating-point-search:

Answering a point outside the envelope
======================================

A request is outside the envelope when it meets a limit: the discharge temperature, the
condensing temperature, the pressure ratio, the speed ceiling or the range of a heat
exchanger. The same three answers hold in every family:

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

The range that runs can be narrow: the 15 kW R290 boiler at A−20 against a
60 °C tank runs from about 1.2 kW, where its speed floor sets the least
duty, to 3.19 kW, where the pressure-ratio ceiling holds it. A−20 stands for
outdoor air of −20 °C.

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
       range that lies between two rungs: R600a at A−5 against a 72 °C tank, asked
       for 15 kW, runs at 2.34 kW, below the 25 % rung, held by the pressure ratio.
    3. When nothing runs, the off state carries the request's own reason, or
       ``discharge_temp_above_max`` or ``condensing_temp_above_max`` when that limit
       refuses the smallest duty tried. No smaller request would run either, whatever
       stopped the larger one.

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
    tank runs at 10,702 W, condensing at 65.00 °C, for requests of 12 to 30 kW, and a
    request of 40 kW, which has no cycle, ends just below the limit, at 10,375 W and
    64.85 °C.

    The tank control also needs the smallest duty that runs. Another search finds it
    (:func:`tmhp.compressor_envelope.raise_duty_within_envelope`): from the bottom,
    5 to 200 % of the nameplate capacity, with the boundary bisected to 0.5 %.

.. dropdown:: Dynamic steps of the boilers

    A step solves its cycle once, at the mean tank temperature of its run
    (:func:`tmhp.dynamic_context.resolve_step_operation`). Inside the envelope it runs
    at the requested duty, otherwise at the duty the same search finds, whose heat
    then sets the run time and the step-average rates: the tank reaches its upper
    bound later. Where no duty runs at the hottest tank of the run, the hottest
    tank at which one does is found, to 1/64 K, and ends the run
    (``hp_stop_reason == "discharge_limit"``). A step in which no tank
    temperature has a duty that runs is an off step with the reason. A step that
    needs the reduction costs one cycle solve for each rung and each bisection
    point, and the search for the stop asks for a duty at several tank
    temperatures: at about ten in each step that ends at the limit, for the R32
    ASHPB in winter air that changes from hour to hour.

.. dropdown:: Air-to-air and ground-source heat pumps (ASHP, GSHP)

    A candidate above the discharge limit is rejected inside the search for the
    operating point, as at the pressure-ratio ceiling, and the search moves to a
    smaller lift if one carries the duty. A request that no candidate carries
    runs at a smaller duty or is off.

    :ref:`ashp-part-load` states the outcomes for ASHP, among them a cooling request
    with a room humidity just under the ceiling, which can run at the ceiling, a
    little above the request.

    With ``x_suction_min`` below 1 the suction is also cooled on a candidate whose
    coils do not carry the cycle, so the coil margins the search reads are those of
    the cooled cycle, here and for ASHPB below.

.. dropdown:: ASHPB: the search for the outdoor approach

    The search ranks its candidates. One that carries the request is first, and one
    that falls short at ``rps_max`` second. A candidate outside the envelope is third,
    before an unphysical state, a coil that cannot carry the duty, and no cycle. Among
    the candidates outside the envelope the order is by how far outside they are, so
    the search moves to the smaller lift that may be inside. With ``x_suction_min``
    below 1 they are compared at the last step of the suction, at ``x_suction_min``.
