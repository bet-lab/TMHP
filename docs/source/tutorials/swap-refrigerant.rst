====================
Compare refrigerants
====================

Compare four refrigerants in an ASHPB (air-to-water)
delivering 8 kW to water at 55 °C with outdoor air at 5 °C. The pressure
levels, electrical input and system COP all come from the same steady
operating point.

Each constructor resolves the default equipment parameters for its
refrigerant. Use this sweep to compare the resulting models. A physical
retrofit would also require checking the compressor and heat exchangers.
See :doc:`../concepts/refrigerant-and-coolprop` for the subcritical cycle
and its limits.

.. note::

   Property values quoted below are nominal engineering values
   from `ASHRAE Standard 34
   <https://www.ashrae.org/technical-resources/standards-and-guidelines>`_
   and CoolProp's REFPROP-grade equations of state. Always
   reconfirm against the EOS at your specific operating point
   before sizing — these tables are screening tools, not design
   data.

Sweep
=====

Keep the model defaults for the wet outdoor coil, frost and defrost.
At this outdoor temperature the defrost fraction is positive for
all four fluids. A constructor warning for R32 or R410A concerns the
upper tank set point during dynamic operation. The steady calculation
below fixes the tank temperature at 55 °C.

.. code-block:: python

   import pandas as pd

   from tmhp import AirSourceHeatPumpBoiler

   T_tank_w   = 55.0   # °C
   T0         = 5.0    # °C
   Q_ref_tank = 8_000  # W

   refrigerants = ["R32", "R290", "R410A", "R134a"]

   rows = []
   for ref in refrigerants:
       ashpb = AirSourceHeatPumpBoiler(ref=ref)
       r = ashpb.analyze_steady(
           T_tank_w=T_tank_w,
           T0=T0,
           Q_ref_tank=Q_ref_tank,
       )
       rows.append({
           "ref": ref,
           "cop_ref [-]": r["cop_ref [-]"],
           "cop_sys [-]": r["cop_sys [-]"],
           "P_evap [MPa]": r["P_ref_evap_sat [Pa]"] / 1e6,
           "P_cond [MPa]": r["P_ref_cond_sat_v [Pa]"] / 1e6,
           "defrost [%]": r["defrost_fraction [-]"] * 100,
           "E_cmp [kW]": r["E_cmp [W]"] / 1_000,
           "T_evap_sat [°C]": r["T_ref_evap_sat [°C]"],
           "T_cond_sat [°C]": r["T_ref_cond_sat_v [°C]"],
           "failure_reason": r["failure_reason"],
       })

   df = pd.DataFrame(rows)
   print(df.to_string(index=False))

The cycles, side by side
========================

Read the upper horizontal segment of each cycle against the common
logarithmic pressure scale. The condensing pressures are **3.88 MPa
for R32**, **2.09 MPa for R290**, **3.79 MPa for R410A** and **1.66 MPa
for R134a**. R290 runs at just over half the R32 pressure. R134a
has the lowest pressure on both sides of this cycle.

.. figure:: ../_static/refrigerant_compare_ph.svg
    :alt: Four pressure–enthalpy cycles. System COP is 2.41 for R32,
        2.48 for R290, 2.31 for R410A and 2.46 for R134a.
    :align: center
    :width: 100%

    ASHPB at 5 °C outdoors, 55 °C tank water and 8 kW of heat to the
    tank. The dashed paths join the running refrigerant states. The
    system COP above each panel includes the default frost and defrost
    corrections.

Compare two cycle diagrams
==========================

The explorer uses a separate 14 kW cycle with fixed heat exchanger
conductances. Use it to study how the state points move with source and
sink temperature. For the 8 kW boiler COP, use the sweep above.

.. raw:: html
   :file: ../_static/html/cycle_widget.html

Reading the result
==================

A few things to look for:

- ``failure_reason`` — should be ``none`` for all four at
  this operating point. If a refrigerant trips
  ``cycle_invalid`` or ``hx_not_converged``, see
  :doc:`/results/failure-reasons`.
- **``cop_ref`` vs ``cop_sys``** — ``cop_ref`` is the cycle COP
  (condenser duty divided by compressor work). ``cop_sys`` also
  accounts for auxiliary electricity, including the outdoor fan.
  Compare catalogue values only at matching test conditions and
  system boundaries.
- **Saturation temperatures** — the evaporating temperature was
  found by the internal minimiser. It lies within 0.2 K for the four
  fluids, and so does the condensing temperature: the exchangers and the
  duty set the temperatures. The fluids differ in the pressures at these
  temperatures and in the COP.

.. _reference-table:

Refrigerant properties
======================

.. list-table::
    :header-rows: 1
    :widths: 10 16 8 8 8 8 8 34
    :class: refrigerant-table

    * - Refrigerant
      - Type
      - ASHRAE
      - GWP\ :sub:`100`
      - T\ :sub:`crit` [°C]
      - NBP [°C]
      - Glide [K]
      - Primary applications

    * - **R32**
      - HFC, single
      - A2L
      - 675
      - 78
      - −52
      - 0
      - Residential AC and DHW heat pumps; the current R410A successor.

    * - **R290**
      - HC (propane)
      - A3
      - 3
      - 97
      - −42
      - 0
      - Monoblock outdoor heat pumps; commercial and EU-residential.

    * - **R600a**
      - HC (isobutane)
      - A3
      - 3
      - 135
      - −12
      - 0
      - Domestic refrigeration and small (<300 W) heat pumps.

    * - **R454B**
      - HFC/HFO blend
        (R32 / R1234yf, 68.9 / 31.1)
      - A2L
      - 466
      - 78
      - −51
      - ~1.5
      - Newer residential AC/HP; a near drop-in R410A replacement.
        **Not available in TMHP**: CoolProp has no fluid of this name.

    * - **R134a**
      - HFC, single
      - A1
      - 1430
      - 101
      - −26
      - 0
      - Industrial heat pumps, chillers, transport refrigeration.

    * - **R513A**
      - HFC/HFO blend
        (R1234yf / R134a, 56 / 44)
      - A1
      - 631
      - 94
      - −29
      - <0.2
      - Industrial chillers; lower-GWP R134a replacement.
        **Not available in TMHP**: CoolProp has no fluid of this name.

    * - **R410A**
      - HFC blend
        (R32 / R125, 50 / 50)
      - A1
      - 2088
      - 71
      - −51
      - <0.2
      - Legacy residential AC/HP; being phased down under F-gas regulation.

    * - **R1234ze(E)**
      - HFO, single
      - A2L
      - <1
      - 109
      - −19
      - 0
      - High-temperature heat pumps and centrifugal chillers.

    * - **R744**
      - CO\ :sub:`2`
      - A1
      - 1
      - 31
      - −78 (subl.)
      - n/a
      - Transcritical sanitary hot water (60–90 °C), supermarket refrigeration.
        **Not supported by TMHP**: the cycle assumes subcritical
        compression, and the boiler constructors refuse R744 with a
        ``ValueError`` because its critical temperature (31.0 °C) is not
        above the delivery set point (40 °C by default).

    * - **R717**
      - NH\ :sub:`3` (ammonia)
      - B2L
      - 0
      - 132
      - −33
      - 0
      - Large industrial heat pumps and process refrigeration.

The glide column shows the temperature difference between bubble
and dew points at constant pressure inside the two-phase region.
Single-component fluids and near-azeotropes (R410A, R513A) glide
by < 0.5 K; zeotropic blends (R454B) glide by ~1.5 K, which
matters for evaporator design and for fractionation behaviour on
a leak-and-recharge cycle.

Refrigerant catalogue
=====================

.. tab-set::

    .. tab-item:: R32

        **Difluoromethane** · single-component HFC

        :bdg-warning:`A2L low-flam` :bdg-success:`GWP 675`
        :bdg-info:`T_crit 78 °C`

        Selected explicitly with ``ref="R32"`` in this guide.
        The ASHPB constructor defaults to R290.

        *Strengths*: high volumetric capacity (smaller
        displacement compressor for the same duty), single-
        component (no glide, no fractionation on a leak), and
        about one-third the GWP of R410A.

        *Watch outs*: A2L flammability triggers charge-limit
        rules in residential applications. Discharge temperatures
        run hotter than R410A — at high condensing temperatures
        an oil cooler or liquid injection may be needed.

        *Typical use*: residential AC and DHW heat pumps up to
        ~70 °C LWT; the current standard for new installations
        in most markets.

    .. tab-item:: R290

        **Propane** · natural hydrocarbon refrigerant

        :bdg-danger:`A3 flammable` :bdg-success:`GWP 3`
        :bdg-info:`T_crit 97 °C`

        The ASHPB default. At the operating point above it has the
        highest system COP of the four models.

        *Strengths*: excellent thermodynamic match for the
        heat-pump envelope, near-zero GWP, low cost, miscible
        with mineral and POE oils, drop-in compatible with most
        copper / brass / steel plumbing.

        *Watch outs*: A3 high flammability brings charge limits
        (~150 g for residential indoor units under IEC 60335-2-40
        Amendment 1; higher for outdoor monoblock), which caps
        DX system size — most R290 heat pumps are sealed monoblock
        outdoor units with a hydronic loop into the building.

        *Typical use*: monoblock air-to-water heat pumps, small
        commercial DHW heat pumps, EU residential.

    .. tab-item:: R600a

        **Isobutane** · natural hydrocarbon refrigerant

        :bdg-danger:`A3 flammable` :bdg-success:`GWP 3`
        :bdg-info:`T_crit 135 °C`

        The dominant refrigerant in domestic refrigeration; rare
        but viable for very small heat pumps.

        *Strengths*: highest critical temperature of any HC,
        which gives headroom for high condenser temperatures.
        Negligible GWP. Very low operating pressures.

        *Watch outs*: low volumetric capacity (about 40 % of
        R290), so the same duty needs a substantially larger
        displacement compressor — economically unattractive above
        a few hundred watts. A3 flammability charge limits apply.

        *Typical use*: domestic refrigerators and freezers; some
        very-small (<300 W) heat-pump products.

    .. tab-item:: R454B

        **R32 / R1234yf zeotropic blend** (68.9 / 31.1) · HFC/HFO

        :bdg-warning:`A2L low-flam` :bdg-warning:`GWP 466`
        :bdg-info:`T_crit 78 °C`

        **Not available in TMHP**: ``ref="R454B"`` raises a
        ``ValueError``, because CoolProp has no fluid of this name.

        Designed as a low-GWP, drop-in-ish replacement for R410A
        in residential AC and heat pumps, with materially similar
        operating pressures.

        *Strengths*: about 78 % lower GWP than R410A while
        keeping similar capacity and pressure levels; compatible
        with R410A-class compressors and brazed-plate heat
        exchangers; lower discharge temperature than pure R32.

        *Watch outs*: A2L flammability constraints. With ~1.5 K
        glide, design the evaporator for a temperature spread.
        Fractionation during a partial leak shifts the composition;
        top off only with new refrigerant from the liquid phase.

        *Typical use*: new residential and light-commercial AC
        and heat pumps in markets where R410A is being retired
        (US, EU).

    .. tab-item:: R134a

        **1,1,1,2-Tetrafluoroethane** · single-component HFC

        :bdg-success:`A1 non-flam` :bdg-danger:`GWP 1430`
        :bdg-info:`T_crit 101 °C`

        The classical industrial-chiller and medium-temperature
        refrigerant. High critical temperature makes it
        well-suited to high-LWT applications.

        *Strengths*: A1 safety, high T\ :sub:`crit` good for hot
        DHW or process heating up to ~80 °C, mature compressor
        and oil ecosystem, very well characterised EOS.

        *Watch outs*: GWP 1430 puts it on F-gas phase-down
        schedules. Lower volumetric capacity than R32 / R410A
        means physically larger compressors for the same duty.

        *Typical use*: industrial heat pumps and chillers, large
        centrifugal chillers, transport refrigeration. Newer
        designs increasingly use R513A or R1234ze(E) instead.

    .. tab-item:: R513A

        **R1234yf / R134a azeotropic blend** (56 / 44) · HFC/HFO

        :bdg-success:`A1 non-flam` :bdg-warning:`GWP 631`
        :bdg-info:`T_crit 94 °C`

        **Not available in TMHP**: ``ref="R513A"`` raises a
        ``ValueError``, because CoolProp has no fluid of this name.

        Direct R134a replacement that preserves the A1
        non-flammable rating while halving the GWP.

        *Strengths*: A1 safety retained (no flammability
        re-engineering); near-azeotropic (glide < 0.2 K), so
        drop-in into existing R134a chillers is usually feasible
        with only minor performance differences.

        *Watch outs*: still F-gas-listed (GWP 631), so
        long-horizon designs may prefer R1234ze(E) or R515B.
        Slightly lower volumetric capacity than R134a.

        *Typical use*: retrofit and new industrial chillers and
        heat pumps where the A1 rating is required.

    .. tab-item:: R410A

        **R32 / R125 zeotropic blend** (50 / 50) · legacy HFC

        :bdg-success:`A1 non-flam` :bdg-danger:`GWP 2088`
        :bdg-info:`T_crit 71 °C`

        The blend a generation of residential and light-
        commercial heat pumps were designed for. Strong precedent
        and tooling, but being phased out.

        *Strengths*: A1 non-flammable, high capacity, mature
        compressor and component ecosystem.

        *Watch outs*: GWP 2088 puts it on aggressive F-gas
        phase-down quotas — new equipment is increasingly
        prohibited (EU F-gas 2024 revision bans most R410A
        single-split AC ≤ 12 kW from 2027, all by 2032).
        Comparatively low T\ :sub:`crit` (71 °C) limits high-LWT
        applications.

        *Typical use*: existing residential AC/HP installed base;
        legacy service. Not recommended for new system design.

    .. tab-item:: R1234ze(E)

        **trans-1,3,3,3-Tetrafluoropropene** · single-component HFO

        :bdg-warning:`A2L low-flam` :bdg-success:`GWP <1`
        :bdg-info:`T_crit 109 °C`

        Modern HFO with very low GWP and a high critical
        temperature. Increasingly common in high-temperature heat
        pumps and centrifugal chillers.

        *Strengths*: GWP under 1, high T\ :sub:`crit` supports
        condenser temperatures up to ~95 °C, A2L only at elevated
        temperature (above ~30 °C), single component.

        *Watch outs*: relatively low volumetric capacity — needs
        a physically larger compressor than R134a for the same
        duty. Higher cost than legacy HFCs. Material compatibility
        with elastomers should be verified.

        *Typical use*: large centrifugal water chillers, district
        heating / industrial water-to-water heat pumps producing
        80–95 °C LWT.

    .. tab-item:: R744

        **Carbon dioxide** · natural inorganic refrigerant

        :bdg-success:`A1 non-flam` :bdg-success:`GWP 1`
        :bdg-info:`T_crit 31 °C — transcritical`

        Operates as a transcritical cycle in heating applications:
        the high side is a supercritical gas cooler, not a
        condenser. Excellent match for very-high-temperature DHW
        (65–90 °C) thanks to the temperature glide of supercritical
        CO\ :sub:`2` along the gas cooler.

        *Strengths*: zero ODP, GWP 1, regulatory-future-proof,
        outstanding performance for hot-DHW heat pumps with cold
        return water (e.g. Japanese EcoCute), supports
        condensing-side temperatures other refrigerants can't
        reach without compromising COP.

        *Watch outs*: very high operating pressures (~100 bar on
        the gas-cooler side) — requires purpose-built compressors,
        heat exchangers, and instrumentation. Sub-cooler /
        expander details dominate COP. TMHP does **not** support it:
        the cycle assumes subcritical single-stage compression. The
        boiler constructors (``AirSourceHeatPumpBoiler`` and the ground-
        and water-source counterparts) raise a ``ValueError`` before any
        point is solved: "ref='R744': its critical temperature (31.0 degC)
        is not above the delivery set point T_mix_w_out=40.0 degC …". The
        space-conditioning constructors raise ``ReferenceStateError``
        because the rating point would condense above the critical
        temperature — see :doc:`../concepts/refrigerant-and-coolprop`.

        *Typical use*: sanitary-water heat pumps (Japan, Europe),
        commercial / supermarket refrigeration, transport
        refrigeration.

    .. tab-item:: R717

        **Ammonia (NH\ :sub:`3`)** · natural inorganic refrigerant

        :bdg-danger:`B2L toxic, low-flam` :bdg-success:`GWP 0`
        :bdg-info:`T_crit 132 °C`

        The classical industrial refrigerant. Exceptional
        thermodynamic performance and zero environmental impact
        from emissions, but operates under strict safety codes.

        *Strengths*: highest cycle efficiency of any common
        refrigerant for typical industrial duties; zero GWP and
        zero ODP; very high T\ :sub:`crit` enables high-LWT
        operation; pungent self-alarming odour aids leak
        detection.

        *Watch outs*: toxic (Class B), incompatible with copper
        and brass alloys (steel and aluminium plumbing only),
        requires trained operators and ammonia-specific safety
        systems (ventilation, gas detection, evacuation
        procedures). Capital costs and footprint reflect the
        safety engineering.

        *Typical use*: large industrial heat pumps, food-process
        refrigeration, cold storage, district heating with
        recovered industrial heat.

Picking by application
======================

Use the sweep above as a screening step against the constraints
that actually matter for your application. A rough decision
guide:

*Residential AC / heat pump (split or monoblock, ≤ 12 kW, LWT ≤ 65 °C)*
    R32 for split systems; R290 for sealed monoblock outdoor units.
    R410A only for service of existing installs. TMHP cannot model
    R454B.

*Domestic DHW heat pump (LWT 55–65 °C)*
    R32 or R290 for subcritical designs. R744 is the usual choice for
    the very-high-LWT (≥ 65 °C with cold return) hot-water-heat-pump
    pattern, but TMHP cannot model it.

*High-temperature industrial heat pump (LWT 80–95 °C)*
    R1234ze(E) up to a condensing temperature of 90 °C or R600a up to
    100 °C. These are their condensing limits (``T_cond_max``), and the
    tank stays some kelvin below them. R134a stops at 80 °C and R717
    (ammonia) at 70 °C, below this range. Above its limit a point returns
    ``failure_reason == "condensing_temp_above_max"``.

*Very-high-LWT (≥ 90 °C) industrial heat pump*
    R600a, with a condensing limit of 100 °C, is the only refrigerant
    of this page whose default limit lets TMHP heat a tank to 90 °C.

*Transcritical sanitary hot water (≥ 65 °C, cold return)*
    R744 — the only mainstream refrigerant whose cycle is
    optimised for this duty. The cycle is transcritical, which TMHP
    does not support (the boiler constructor raises a ``ValueError``);
    use a dedicated transcritical model and see
    :doc:`../concepts/refrigerant-and-coolprop`.

*Industrial refrigeration and process cooling*
    R717 (ammonia) is the workhorse. R744 (CO\ :sub:`2`) is the
    growing alternative, often in CO\ :sub:`2`/NH\ :sub:`3`
    cascade systems for supermarkets and cold storage.

The screening table above narrows the candidate list. Once one
or two refrigerants survive, re-run a full annual simulation
with realistic schedules — see
:doc:`realistic-dynamic-simulation`.

Screening criteria summary
==========================

To recap the levers when picking from the table:

- **Operating-point COP** — what the sweep above reports. The
  refrigerant with the best COP at one operating point is rarely
  the best across an annual envelope; always confirm against
  ``analyze_dynamic`` with a realistic schedule.
- **Flammability class** — A1 (R410A, R134a, R513A, R744) →
  A2L (R32, R454B, R1234ze(E)) → A3 (R290, R600a). B-class
  (R717) is toxic and brings its own code regime.
- **GWP** — for new systems aim for GWP < 700 to align with the
  EU F-gas 2024 phase-down. R744 / R717 / R290 / R600a /
  R1234ze(E) are GWP-future-proof.
- **Critical temperature** — sets the practical condenser
  ceiling for a subcritical cycle. Check the
  ``T_ref_cond_sat_v`` column from the sweep against the
  refrigerant's T\ :sub:`crit` in the table.
- **Glide** — above 1 K (R454B), use a counter-flow
  evaporator and charge the refrigerant from the liquid phase.

Refer to :doc:`../concepts/refrigerant-and-coolprop` for how
CoolProp handles each refrigerant and the cycle-architecture
implications.
