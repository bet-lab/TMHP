Fans
====

An airflow is a result of these models. The duty and the approach temperature
of a coil fix the air it needs, and the model takes the approach at which the
machine draws the least power
(:doc:`ASHP theory </concepts/models/ashp>`, *Fan flows: the point of least
power*). What you set is the range each fan can turn over and its power at the
rated airflow. ASHP has an indoor and an outdoor fan, ASHPB an outdoor one and
GSHP an indoor one.

WSHPB has no fan, so none of these airflow limits apply to it: the
conductances of its source-water and tank heat exchangers are set at
construction, as ``hp_capacity`` over their rating-point LMTDs
(``LMTD_water_rated`` and ``LMTD_tank_hx_rated``, defaults when they are not
given).

.. _fan-inputs:

Airflow limits and rated airflow
--------------------------------

.. list-table::
    :class: stack-narrow stack-term
    :header-rows: 1
    :widths: 22 39 39

    * - Fan
      - Airflows [m³/s]
      - Power at the rated airflow [W]
    * - ASHP, outdoor
      - ``dV_ou_fan_a_rated``, ``dV_ou_fan_a_min``, ``dV_ou_fan_a_max``
      - ``E_ou_fan_rated``
    * - ASHP and GSHP, indoor
      - ``dV_iu_fan_a_rated``, ``dV_iu_fan_a_min``, ``dV_iu_fan_a_max``
      - ``E_iu_fan_rated``
    * - ASHPB, outdoor
      - ``dV_fan_a_rated``, ``dV_fan_a_min``, ``dV_fan_a_max``
      - ``E_fan_rated``

The rated airflow is also the normalization airflow: the coil UA and the fan
power scale from it. The normalization airflow and the hardware maximum remain
independent inputs. By default the largest airflow is the rated one and the
smallest 15 % of it. Cross-sectional area and the fan power at the
normalization airflow are computed at that fixed airflow, independently of the
solver limits.

.. _fan-power-curve:

Power at part flow
------------------

.. chart:: xy-chart
   :data: fan-power
   :name: fan-power-chart
   :alt: Fan power over the airflow, both as shares of their rated values. The default curve falls from 100 % at full airflow to 15 % at half and stays at its floor of 10 % below about 42 %; the ASHRAE curve gives 30 % at half and 4 % at 15 %.

   Fan power against airflow, both over their rated values, between the
   default airflow limits. The default curve is the single-zone VAV curve of
   PNNL-26917 with an electrical floor of 10 %.

``vsd_coeffs_ou`` and ``vsd_coeffs_iu`` (``vsd_coeffs`` on ASHPB) replace the
curve. The generic ASHRAE Appendix G Method 2 correlation is
used only over 0.15–1.0 of the normalization airflow. Requested limits below or
above that range are intersected with it; incompatible limits raise
``ValueError``. Any other coefficients, or an explicit ``curve_type="custom"``,
mark a custom model whose validity and limits are the caller's responsibility;
that model may turn the fan above its rated airflow.

Constant-speed fans
-------------------

A single-speed (or single-stage) fan is ``min == max``: pass
``dV_*_fan_a_min=dV_*_fan_a_max=<flow>`` and set ``dV_*_fan_a_rated`` to the
same flow, so the coil UA and the fan power are normalised at the flow the fan
runs at. With the generic ASHRAE curve that flow has to lie inside 0.15–1.0 of
the rated airflow.

The coil cannot change its airflow, so a duty is carried only through the
approach temperature. A request the coil cannot carry is answered as for a
variable fan: the unit runs at a smaller duty when its search finds one that
runs (``capacity_clamped == "max"``). ASHPB runs at the duty its search of
smaller duties finds the coil to carry (``capacity_binding ==
"outdoor_coil"``); ASHP and GSHP whose indoor fan is the constant one run at
the duty the indoor coil carries (``capacity_binding == "cycle"``). A coil that
evaporates carries any smaller request: at the smallest approach the superheat admits it
has area to spare (:ref:`fixed-superheat`). A coil that condenses does not, and a
request below the least it carries at its one airflow has no operating point: the unit
is off with ``failure_reason == "hx_not_converged"``.

.. note::

   With a constant-speed fan the approach-temperature search domain is the only
   freedom the coil has, so it can become the capacity limit. The largest duty
   of an ASHP is then what the coil carries at the upper bound of
   ``dT_approach_bounds`` (1–30 K by default; the coil that evaporates starts at
   the approach its superheat needs, 5.5 K), reported with
   ``capacity_binding == "cycle"``. Widen the bounds if the coil is meant to
   run a larger approach.

A constant-speed fan sits at both limits, so both ``ou_fan_flow_min_limit`` and
``ou_fan_flow_max_limit`` (``iu_*`` for an indoor fan) are true. At the rated
airflow it draws 0.998262 of the rated power with the default curve and 0.9991
with the ASHRAE curve. Pass ``vsd_coeffs={"c1": 1, "c2": 0, "c3": 0, "c4": 0,
"c5": 0, "curve_type": "custom"}`` for a power that is exactly the rated value
at every flow.

.. dropdown:: How the ASHP search closes a fixed airflow

    ``AirSourceHeatPump`` has two coils and searches two approach
    temperatures. With one constant-speed fan the feasible approaches lie on a
    curve, with two on a single point, and neither a grid nor a simplex lands
    on a set of zero width. The model therefore nests two band solves: the coil
    with the narrower fan range is closed first (its approach is a root of that
    coil's capacity margin), and the other coil's band is solved at that
    solution and searched for the least electrical input per unit of heat. A
    fan that can modulate over less than 2:1 (``NARROW_FAN_FLOW_RATIO``) uses
    the same search to seed the ordinary one whenever the coarse pre-scan finds
    no operating point. The ceiling is one least-lift solve
    (:meth:`tmhp.AirSourceHeatPump.max_capacity`). The direction in which a
    coil duty misses is in ``capacity_margin_W`` of the coil solve.

Names, functions and sources
----------------------------

.. dropdown:: Older names and the low-level functions

    The older ``*_ref`` names are deprecated aliases of ``*_rated`` and issue a
    ``DeprecationWarning``; when both are given, the older name wins. The
    :doc:`naming rules </contributing/naming>` say what ``rated`` and ``ref``
    mean.

    The common heat-exchanger solver accepts ``dV_fan_ref``, ``dV_fan_min``,
    ``dV_fan_max`` and ``custom_fan_curve``. Equal limits are accepted by
    ``resolve_fan_flow_limits`` for every fan; ``min > max`` and a zero maximum
    are input errors. ``calc_fan_operating_point`` exposes the actual flow, the
    power and ``fan_flow_min_limit`` / ``fan_flow_max_limit``.

    ``calc_UA_from_dV_fan`` takes the normalization airflow as the
    ``dV_fan_ref`` keyword or as its rated positional argument. UA scaling
    stays independent of the fan power bounds and permits ratios above one for
    custom curves. Fan-power dictionaries accept ``fan_ref_flow_rate`` /
    ``fan_ref_power`` plus rated and design aliases, and optional
    ``fan_min_flow_rate`` / ``fan_max_flow_rate``. The heat-exchanger solvers
    report the bounded actual airflow and signed duty residuals. A clamp with
    unmatched heat remains infeasible and cannot enter a finite optimization
    objective.

.. dropdown:: Source and range of the ASHRAE curve

    The empirical equation is

    .. math::

       P^* = 0.0013 + 0.1470x + 0.9506x^2 - 0.0998x^3,\quad
       x=\dot V_{actual}/\dot V_{ref}.

    Source: ANSI/ASHRAE/IES Standard 90.1-2016 Appendix G,
    `Table G3.1.3.15 Method 2 <https://ashrae.org/file%20library/technical%20resources/standards%20and%20guidelines/standards%20addenda/90.1-2016/90_1_2016_be_bm_bn_bo_bp_br_bs_bu_bv_cf_cl_cm_cq_ct_cu_cv_cw_cy_20210324.pdf>`_.
    Method 1's rounded table gives approximately 0.03, 0.30 and 1.00 power at
    0.1, 0.5 and 1.0 airflow. Direct equation values at
    x=0.10/0.15/0.50/1.00 are 0.0254062/0.044401675/0.299975/0.9991, without
    renormalizing coefficients.

    The 0.15–1.0 range is a modelling choice.
    `ASHRAE 2025 Fundamentals Chapter 19 <https://handbook.ashrae.org/Handbooks/F25/IP/F25_Ch19/F25_Ch19_ip.aspx>`_
    describes measured and regressed fan curves and cautions against
    extrapolation below a minimum ratio, with 0.15 as an example; it is not
    universal heat-pump hardware data.
    `90.1-2022 Addendum u <https://www.ashrae.org/file%20library/technical%20resources/standards%20and%20guidelines/standards%20addenda/90_1_2022_u_20241231.pdf>`_
    adds supporting 15 % turndown evidence for multizone VAV. The informative
    foreword discusses 16 % power at 15 % airflow; this is not a normative 16 %
    requirement. Amended Section 6.5.3.2.1(b) deletes the old 30 % power
    sentence without inserting a 16 % sentence. Its minimum-airflow provision
    includes the design minimum outdoor-air rate and is an upper limit on the
    selectable minimum, not a universal command to clamp every fan to at least
    15 %. Single-zone VAV is outside the foreword's described change. No
    universal heat-pump electrical floor is inferred or added.
