.. rst-class:: model-theory

=================
Frost and defrost
=================

Both air-source models account for the frost on their outdoor coil in
heating: ASHP (air-to-air, :class:`tmhp.AirSourceHeatPump`), which heats a
room, and ASHPB (air-to-water, :class:`tmhp.AirSourceHeatPumpBoiler`), which
charges a tank (:doc:`/concepts/models/ashp`, :doc:`/concepts/models/ashpb`).
They share the adjustment, the coil temperature it is evaluated at and the way
a row is averaged over it; the last two sections give what each model adds.

The adjustment
==============

In heating the outdoor coil runs below the outdoor air. Below about 5 °C it is
below freezing and colder than the air's dew point, so frost begins to build on it,
capacity and power fall, and the unit periodically stops heating to melt the
frost. A catalogue figure at 2 °C or −7 °C is a mean over frosting and
defrost; the frost-free cycle the model solves is not such a mean.

``AirSourceHeatPump`` and ``AirSourceHeatPumpBoiler`` therefore apply the frost
adjustment EnergyPlus uses for its DX heating coils
(``Coil:Heating:DX:SingleSpeed``, on-demand reverse-cycle defrost; from
DOE-2.1E), with its published constants unchanged (:mod:`tmhp.defrost` gives
the sources; the EPRI report the Engineering Reference cites for the model was
not obtained), at a coil temperature :math:`T_{coil}`:

.. math::

   \Delta\omega = \max\left(10^{-6},\ \omega_{out} - \omega_{sat}(T_{coil})\right), \qquad
   t_{frac} = \frac{1}{1 + 0.01446/\Delta\omega}

.. math::

   \text{capacity multiplier} = 0.875\,(1 - t_{frac}), \qquad
   \text{power multiplier} = 0.954\,(1 - t_{frac})

at and below an outdoor temperature of 5 °C, and no correction above it.

.. _ashp-frost-coil:

The coil temperature
====================

EnergyPlus estimates it from the outdoor air alone,
:math:`T_{coil} = 0.82\,T_{out} - 8.589`, whatever the load or the airflow
(no source found says under what operating conditions it was fitted). Here
it is the evaporating temperature ``T_ref_evap_sat`` of the
operating point, which carries the load on the coil, the outdoor
airflow and the wet coil's latent heat.
``DefrostModel(coil_temperature="correlation")`` keeps EnergyPlus' estimate at
every operating point.

The operating-point search evaluates the correction for every candidate it
tries (every pair of coil approaches of the ASHP, every outdoor approach of
the ASHPB) at that candidate's coil temperature. The request ``Q`` is a mean
over frosting and defrost, so the search solves each candidate's frost-free
cycle at the larger duty

.. math::

   Q_{\text{frost-free}} = \frac{Q + Q_{\text{defrost}}}{\text{capacity multiplier}},

with the capacity multiplier and ``Q_defrost`` of that candidate's own frost.
It then ranks the candidates by their mean input over frosting and defrost per
unit of the mean heat they deliver. A warmer coil frosts less but costs more
outdoor-fan power or a larger approach; the ranking weighs the two. No frost
state is fixed before the cycle is solved, and there is no loop between the
two.

Two things to keep in mind. EnergyPlus uses the constants 0.01446, 0.875
and 0.954 with its estimated coil temperature; what they were fitted to
is not known, and they are not refitted here, so at the evaporating
temperature they are an extrapolation. And the
evaporating temperature is colder than the fin surface the frost grows on,
by the temperature drop across the refrigerant-side film and the fin. At that
colder temperature the air is further above saturation, so the correction
counts more frost than the surface collects. What the evaporating temperature
assumes: the airflow over the coil is the one the search chooses for the
frost-free cycle, and the frost layer does not change it.

.. list-table:: Frost adjustment at 2 °C and 84 % relative humidity, by coil temperature
   :name: ashp-frost-adjustment
   :header-rows: 1
   :widths: 20 20 20 20 20

   * - Coil [°C]
     - ``defrost_fraction``
     - Capacity multiplier
     - Power multiplier
     - COP multiplier
   * - 2
     - 0.0001
     - 0.875
     - 0.954
     - 0.917
   * - 0
     - 0.0001
     - 0.875
     - 0.954
     - 0.917
   * - −2
     - 0.031
     - 0.848
     - 0.924
     - 0.887
   * - −4
     - 0.063
     - 0.820
     - 0.894
     - 0.857
   * - −6.9
     - 0.098
     - 0.789
     - 0.860
     - 0.823
   * - −10
     - 0.125
     - 0.765
     - 0.835
     - 0.798

The frost point of that air is −0.4 °C. A coil at or above it collects
nothing, and :math:`\Delta\omega` sits on its floor: only the fixed losses
remain (the COP multiplier 0.917), down to the frost point and through
0 °C. EnergyPlus corrects only a coil below 0 °C; at the evaporating
temperature of every candidate that would put a step into the search's
objective, so here the correction goes on, continuous in the coil
temperature. −6.9 °C is the estimated coil temperature at 2 °C.

.. _ashp-frost-load:

**Part load.** A unit that delivers less evaporates warmer and collects less
frost; nothing else is added for the load. The fixed losses (12.5 % of the
capacity, 4.6 % of the power) apply at every load; only the deposition follows
the coil.

The averaged row
================

A row under frost is the mean over frosting and defrost, and both models
average it the same way:

- ``defrost_fraction [-]`` is ``t_frac``; ``frost_capacity_factor [-]`` and
  ``frost_power_factor [-]`` are the two multipliers; ``T_frost_coil [°C]`` is
  the coil temperature they were evaluated at. With the default
  ``coil_temperature="evaporating"`` that is the row's own
  ``T_ref_evap_sat [°C]``; with ``DefrostModel(coil_temperature="correlation")``
  it is the correlation's :math:`0.82\,T_{out} - 8.589`, whatever the row
  evaporates at.
- ``E_cmp [W]`` is the frost-free compressor power times ``power multiplier +
  t_frac`` (heating, then defrosting); ``E_defrost [W]`` is the defrosting
  part. The outdoor fan follows the power multiplier: ``E_ou_fan [W]`` is
  multiplied by ``frost_power_factor [-]``.
- ``Q_defrost [W]`` is the heat a reverse-cycle defrost takes from the room
  (ASHP) or back from the tank water (ASHPB)
  (``0.01 · t_frac · (7.222 − T_out) · hp_capacity / 1.01667``).
- The refrigerant flow ``m_dot_ref`` and, for ASHP, the rates of the indoor
  coil and its air are those of the frost-free cycle times the delivered-heat
  factor, the mean delivered heat over the frost-free heat.
- ``Q_ref_ou [W]``, the heat the outdoor coil takes up, is what the energy
  balance of the row leaves: the delivered heat less ``E_cmp − Q_cmp_loss``.
  The sensible and latent heat of that coil, the water it takes out, its
  airflow ``dV_ou_a`` and, for ASHPB, ``Q_ou_a`` are scaled with it.
- Temperatures, pressures, the compressor speed and efficiencies, and the
  state points are those of the frost-free cycle.

The outdoor heat follows from the balance because EnergyPlus' multipliers set
the delivered heat and the power, and nothing else. Frost lowers the heat by
more than the power, so the coil takes up less than the delivered-heat factor
times its frost-free heat. The default ASHPB delivering 5 kW to a 50 °C tank
at 0 °C and 90 % takes up 3,362 W: 3,442 W while it heats, less 80 W that the
defrost gives back to the coil. On such a row ``Q_ref_ou`` is therefore
smaller than ``m_dot_ref`` times the enthalpy difference across the
evaporator, 3,552 W here: the state points and the flow are not those of a
frosted coil. The exergy balance makes the same choice. The compressor
destroys its shell loss and what the entropy gain of the gas is worth, and the
work the flow does not carry, 190 W here, is destroyed at the outdoor coil:
it is in ``Xc_ou_hx [W]``, not in ``Xc_cmp [W]``.

Outdoor humidity
================

The outdoor humidity is an optional input: ``analyze_steady(..., RH_out=0.7)``
and ``analyze_dynamic(..., RH_out_schedule=...)`` take a relative humidity as a
fraction. Without it the model uses the ``RH_out`` of its
:class:`tmhp.DefrostModel`, 84 % by default, the humidity of the EN 14511
rating condition A2 (dry bulb 2 °C, wet bulb 1 °C). Below 0 °C it is relative to
saturation over ice (:func:`tmhp.defrost.humidity_ratio`), where a weather
station's relative humidity and dew point are usually over liquid water: 80 %
over water at −20 °C is 97 % over ice (:ref:`what that is worth
<ashp-frost-band>`). ``defrost=None`` switches the
correction off, and a :class:`tmhp.DefrostModel` sets the outdoor limit, the
coil temperature, the options below and the default humidity.

What differs from EnergyPlus
============================

Besides the coil temperature, three things differ from EnergyPlus:

- EnergyPlus asks for a curve of defrost power. Here the compressor draws the
  same power while it defrosts as while it heats, so no curve has to be
  entered.
- The outdoor humidity is an input with a default, where EnergyPlus takes it
  from the weather file, so none has to be entered.
- At the evaporating temperature the correction goes on for a coil at or
  above 0 °C, which EnergyPlus does not correct (:ref:`ashp-frost-coil`).

The onset at 5 °C is EnergyPlus' switch. That limit is a setting of the
defrost controller, not the temperature at which a coil frosts over.
``DefrostModel(transition_K=3)`` spreads the switch over the 3 K below it: the
row is then the mean of a unit that frosts for a share of the runtime, rising
linearly from nothing at 5 °C to all of it at 2 °C, and runs frost-free for
the rest.

.. _ashp-frost-dry:

Dry air
=======

The frosted-coil multipliers 0.875 and 0.954 apply whenever the
outdoor air is below the limit, whatever its humidity, as in EnergyPlus. They
are the fractions of capacity and power that a coil keeps, on average, with the
frost it carries between two defrosts; the rest, 12.5 % and 4.6 %, are the
fixed losses. The conditions of a catalogue rating are humid (EN 14511 puts the
wet bulb 1 K below the dry bulb: 84 % at 2 °C, 75 % at −7 °C). A frost-point
band ends the correction where the frost does:
``DefrostModel(frost_point_band_K=3.0)`` does not
correct air whose frost point is at or below the coil, and grows the fixed
losses linearly to their full size as the frost point rises 3 K above it
(:mod:`tmhp.defrost`, *Options*). The band does not reach above 0 °C: a coil at or above
0 °C is not corrected with it, which at the evaporating temperature puts a
step into the search's objective where the coil crosses 0 °C in air whose
frost point is above it.

.. _ashp-frost-band:

How much the band matters
=========================

The width of the frost-point band is an input
without a measurement behind it. The study of it
(``validation/frost_band_sensitivity/``) evaluates the frost model alone at
the estimated coil temperature, which follows the outdoor air alone, with
the 3 K onset.
The band changes the multipliers only where the frost
point of the air is within its width of the coil: air drier than a rating
condition, and humid air colder than about −20 °C. In air as humid as a test
room (85 % and more) down to −20 °C, bands of 0 K and 3 K give the same
figures, and a band of 6 K differs from them by at most 0.04 in the COP
multiplier. On the whole grid, −30 to 5 °C and 30 to 100 %, the largest
difference from 3 K is 0.08, with a band of 0 K at −18 °C and 60 %: there a
band of zero switches the whole fixed loss on at the frost point.

.. list-table:: COP multiplier at the estimated coil temperature with a frost-point band of 0 / 3 / 6 K
   :name: ashp-frost-band-cop
   :header-rows: 1
   :widths: 16 21 21 21 21

   * - Outdoor
     - 60 %
     - 70 %
     - 85 %
     - 100 %
   * - 2 °C
     - 0.884 / 0.896 / 0.931
     - 0.858 / 0.858 / 0.880
     - 0.821 / 0.821 / 0.821
     - 0.787 / 0.787 / 0.787
   * - −5 °C
     - 0.902 / 0.935 / 0.960
     - 0.887 / 0.887 / 0.920
     - 0.864 / 0.864 / 0.867
     - 0.842 / 0.842 / 0.842
   * - −10 °C
     - 0.911 / 0.962 / 0.978
     - 0.900 / 0.905 / 0.945
     - 0.885 / 0.885 / 0.900
     - 0.870 / 0.870 / 0.870
   * - −15 °C
     - 0.915 / 0.986 / 0.992
     - 0.909 / 0.935 / 0.963
     - 0.899 / 0.899 / 0.925
     - 0.889 / 0.889 / 0.891
   * - −20 °C
     - 1.000 / 1.000 / 1.000
     - 0.914 / 0.961 / 0.979
     - 0.907 / 0.907 / 0.945
     - 0.901 / 0.901 / 0.915
   * - −25 °C
     - 1.000 / 1.000 / 1.000
     - 0.916 / 0.984 / 0.991
     - 0.912 / 0.927 / 0.962
     - 0.908 / 0.908 / 0.936
   * - −30 °C
     - 1.000 / 1.000 / 1.000
     - 1.000 / 1.000 / 1.000
     - 0.915 / 0.954 / 0.976
     - 0.913 / 0.913 / 0.952

.. list-table:: Capacity multiplier at the estimated coil temperature with a frost-point band of 0 / 3 / 6 K
   :name: ashp-frost-band-capacity
   :header-rows: 1
   :widths: 16 21 21 21 21

   * - Outdoor
     - 60 %
     - 70 %
     - 85 %
     - 100 %
   * - 2 °C
     - 0.845 / 0.862 / 0.914
     - 0.821 / 0.821 / 0.852
     - 0.787 / 0.787 / 0.787
     - 0.756 / 0.756 / 0.756
   * - −5 °C
     - 0.861 / 0.909 / 0.947
     - 0.847 / 0.847 / 0.896
     - 0.826 / 0.826 / 0.830
     - 0.807 / 0.807 / 0.807
   * - −10 °C
     - 0.869 / 0.945 / 0.969
     - 0.860 / 0.866 / 0.924
     - 0.846 / 0.846 / 0.866
     - 0.832 / 0.832 / 0.832
   * - −15 °C
     - 0.873 / 0.979 / 0.988
     - 0.867 / 0.905 / 0.948
     - 0.858 / 0.858 / 0.896
     - 0.849 / 0.849 / 0.852
   * - −20 °C
     - 1.000 / 1.000 / 1.000
     - 0.872 / 0.941 / 0.969
     - 0.866 / 0.866 / 0.922
     - 0.860 / 0.860 / 0.881
   * - −25 °C
     - 1.000 / 1.000 / 1.000
     - 0.874 / 0.975 / 0.987
     - 0.871 / 0.892 / 0.944
     - 0.867 / 0.867 / 0.906
   * - −30 °C
     - 1.000 / 1.000 / 1.000
     - 1.000 / 1.000 / 1.000
     - 0.873 / 0.930 / 0.964
     - 0.871 / 0.871 / 0.929

.. figure:: /_static/frost_band_sensitivity.svg
   :name: ashp-frost-band-figure
   :alt: COP and capacity multipliers of the frost adjustment against outdoor temperature at four humidities, for a frost-point band of 0, 3 and 6 K and without one
   :width: 100%

   The multipliers of the tables against the outdoor dry bulb. Without a band
   the fixed losses stay in air that deposits nothing, which is EnergyPlus'
   rule (the rest is the study's frost model: the estimated coil temperature
   and the transition between 2 and 5 °C); a band of zero switches them at the
   frost point; 3 K and 6 K spread that step over the band.

Over a heating season the band matters less than these tables suggest: a
part-loaded coil, at the evaporating temperature of its operating point, is
warmer than the estimated coil temperature, and where the weather file's dew point is
taken at its word most cold hours are humid ones. The season below is the
model's, with the correction at the evaporating temperature, run with each
band; the default has none (the column *No band*), and every setting is
compared with a band of 3 K.

The season is that of the default 4 kW ASHP heating a 20 °C room in three
cold climates of the United States. The load, counted at the indoor coil, is
a straight line from nothing at 16 °C outdoor to the nameplate capacity at
the site's 99.6 % heating design temperature. Each hour of the typical year
(NREL TMY3) is taken at its own temperature and humidity, in bins of 1 K and
5 %.

A load below the least duty the unit runs at is met by cycling. The model
does not cycle and leaves the unit off for such a load
(:mod:`tmhp.min_capacity`), so the study adds the cycling itself. The unit
runs at its floor, the least duty at the minimum compressor speed, for the
capacity ratio ``CR`` of the hour, which is the load over the heat delivered
there. Its mean power is ``CR`` times the power at the floor, divided by the
part-load factor ``PLF = 1 − C_d(1 − CR)``. The degradation coefficient
``C_d`` stands for the loss at every start. The table takes 0.25, the default
for heating with a variable-speed unit in the United States test procedure
(`81 FR 36992
<https://www.federalregister.gov/documents/2016/06/08/2016-12592/energy-conservation-program-test-procedures-for-central-air-conditioners-and-heat-pumps>`_),
and shows the seasonal COP without that loss, ``C_d = 0``, beside it. With a
band of 3 K the loads met by cycling are 14 % (Denver), 17 % (Helena) and 10 %
(Fairbanks) of the season's.

Resistance heat makes up what the unit does not deliver for any other reason,
such as a load above its capacity. That is at most 0.7 % of the season's load.

The humidity of such a file can be read in
two ways that are far apart in cold air, and its two columns do not settle
which is meant, so the season is computed for both: from the dew point, taken
as one over liquid water (the meteorological convention) and converted to the
model's humidity over ice, and from the relative-humidity column as it is.
Below −20 °C in Fairbanks 82 % of the hours are at 85 % or more under the
first reading and 7 % under the second.

.. list-table:: Electricity of a heating season against a band of 3 K, with C_d = 0.25 except where noted (humidity read from the dew point / from the relative-humidity column)
   :name: ashp-frost-season-energy
   :header-rows: 1
   :widths: 20 13 13 17 13 12 12

   * - Site (ASHRAE 169 zone)
     - Heating hours (below −10 °C)
     - Seasonal COP, 3 K
     - Seasonal COP, 3 K, C_d = 0
     - No band (%)
     - 0 K (%)
     - 6 K (%)
   * - Denver, CO (5B, cool and dry)
     - 5,509 (117)
     - 3.88 / 3.92
     - 3.94 / 3.98
     - +5.1 / +5.9
     - +1.2 / +1.4
     - −1.5 / −1.3
   * - Helena, MT (6B, cold and dry)
     - 6,624 (459)
     - 3.62 / 3.67
     - 3.69 / 3.74
     - +4.0 / +5.2
     - +1.5 / +2.1
     - −2.0 / −1.6
   * - Fairbanks, AK (8, subarctic)
     - 7,441 (2,926)
     - 2.73 / 2.85
     - 2.76 / 2.88
     - +2.6 / +6.5
     - +1.1 / +4.0
     - −3.2 / −1.7

Within a site and a reading, a band of 0 or 6 K moves a season's electricity
by −3.2 to +4.0 % against 3 K, and dropping the band (the fixed losses
in any air below 5 °C, the default) by 2.6 to 6.5 %: the default is
the most pessimistic of the four settings at every site and reading. The
reading of the weather file's humidity moves it by as much: 1.0 % (Denver),
1.3 % (Helena) and 4.0 % (Fairbanks) with 3 K.

The loss at the starts lowers the seasonal COP by up to 0.08 and changes the
effect of a band by at most 0.1 percentage points. The operating point the unit
cycles at matters more. At its least continuous duty the unit runs with its
indoor fan turned down, at a lower COP than with more air at the same
compressor speed (:doc:`/validation/part-load`), so the electricity of the
cycling hours is on the high side. Cycling at the most efficient point at that
speed instead would raise the seasonal COP by about 0.1 in Fairbanks and 0.3 in
Denver and Helena, and change the effect of a band by at most 0.4 percentage
points.

What the literature says about it. No measurement of capacity or COP against
the excess of the frost point over a known coil temperature was found, so 3 K
stays an assumption; what was found bears on where frosting begins. The
frosting map of Zhu et al. (2015, *Applied Thermal Engineering* 90, 782–791)
draws its condensing line, above which frost can form below 6 °C, at a
relative humidity of 40 to 57.8 % (as reported by Zhang et al. 2018,
*Energies* 11, 2642); the frost point reaches the estimated coil temperature at
48 % at 0 °C. The map grades the frosting region into mild, moderate and
severe zones and gives no loss of capacity or COP across them. One
variable-frequency vapour-injection unit in a severe cold region had a
critical humidity of 80.60 % at 1 °C and 62.75 % at −26.5 °C, which its
authors relate to the heating load (Wei et al. 2020, *Renewable Energy* 161,
184–199; abstract only). And a ductless unit monitored in Fairbanks spent 8 to
15 % of the heating run time defrosting in the temperature bins from −17.5 to
−32.5 °C under its factory control, which also defrosts on a timer, while its
authors saw it defrost before any significant frost had built up in their
example below −20 °C (Munk et al. 2026, *Energies* 19, 733, Table 4 and
Figure 1). The correction here is that of a demand defrost: a unit that
defrosts on a timer loses more in dry air than this model says, with or
without the band.

.. _ashp-frost:

ASHP: heating a room under frost
================================

What the room-heating ``AirSourceHeatPump`` adds to the averaged row:

- ``Q_ref_iu [W]`` is the mean delivered heat — the request, unless the larger
  frost-free duty runs into the capacity ceiling, in which case the shortfall
  is in ``Q_unmet [W]``. The ceiling under frost is the frost-free ceiling
  times the capacity multiplier of the ceiling machine's own frost, less
  ``Q_defrost``.
- The indoor fan's power is averaged with the heat it delivers.
- ``Q_ref_iu_frost_free [W]`` and ``E_tot_frost_free [W]`` are the frost-free
  cycle the row was solved at.

At 2 °C the default unit, delivering 1 to 3 kW to a 20 °C room, evaporates
4 to 6 K warmer than the estimated coil temperature.

**By load.** The default 4 kW unit against a
20 °C room:

.. list-table:: System COP under frost, by load (84 % relative humidity), wet outdoor coil
   :name: ashp-frost-load-cop
   :header-rows: 1
   :widths: 28 18 18 18 18

   * - Request
     - 2 °C
     - 0 °C
     - −7 °C
     - −15 °C
   * - 3 kW
     - 3.77
     - 3.60
     - 3.08
     - 2.58
   * - 2 kW
     - 4.24
     - 4.03
     - 3.42
     - 2.84
   * - 2 kW, ``coil_temperature="correlation"``
     - 3.90
     - 3.76
     - 3.30
     - 2.81
   * - 1 kW
     - 4.68
     - 4.43
     - 3.70
     - 3.02
   * - 0.5 kW
     - off
     - off
     - off
     - off
   * - ``T_frost_coil [°C]`` at 3 kW
     - −2.73
     - −4.79
     - −11.93
     - −19.87
   * - ``T_frost_coil [°C]`` at 1 kW
     - −1.09
     - −2.98
     - −9.92
     - −17.80

A 0.5 kW request has no operating point at any of the four temperatures, so
the unit is off for it (:mod:`tmhp.min_capacity`). The least heat the search
finds the compressor to deliver at its speed floor, as the mean over its own
frost (``Q_min [W]``), is 0.83, 0.79, 0.67 and 0.55 kW at 2, 0, −7 and
−15 °C. A unit running at its capacity ceiling frosts, whatever was asked, at
the evaporating temperature of the ceiling machine by default, and at the
estimated coil temperature with ``DefrostModel(coil_temperature="correlation")``.
:meth:`~tmhp.AirSourceHeatPump.max_capacity` reports that ceiling (``Q_max [W]``, with the frost-free one as
``Q_max_frost_free [W]`` and its coil as ``T_frost_coil [°C]``): at 2 °C a
mean of 6.05 kW from a frost-free 7.55 kW, the coil at −5.53 °C; with the
estimated coil temperature, −6.95 °C, a mean of 5.94 kW.

At the 5 °C onset the COP of the default unit steps from 3.56 to 4.56 between
5.0 and 5.5 °C at nameplate capacity.

**Dry air.** At −5 °C and
50 % relative humidity the air cannot deposit on the coil of the default unit
delivering 2 kW — its frost point, −12.9 °C, is below the coil at −10.1 °C —
and the correction still applies its COP multiplier of 0.917, with a defrost
time of 0.01 % of the runtime. The cycle then runs at the larger frost-free
duty that mean needs, so the system COP falls further: 3.62 against 4.02
frost-free. With the band that unit draws the frost-free figure.

What it leaves out: the room is not cooled in time during a defrost — its
effect is in the mean.

.. _ashpb-frost:

ASHPB: charging a tank under frost
==================================

The tank-charging ``AirSourceHeatPumpBoiler`` applies the adjustment by
default, in ``analyze_steady`` and in the cycle of every dynamic step. What it
adds to the averaged row:

- ``Q_ref_tank [W]`` is the mean heat that reaches the tank: the request,
  unless the larger duty ``(Q_ref_tank + Q_defrost) / frost_capacity_factor``
  runs into the compressor's speed ceiling or the operating envelope
  (``capacity_clamped == "max"``); the ceiling is then that of the ceiling
  machine's own frost.
- The frost-free cycle's duty and input are ``Q_ref_tank_frost_free [W]`` and
  ``E_tot_frost_free [W]``. A
  request whose frost-free duty has no operating point is the off row; its
  ``Q_min [W]`` is the mean the least floor delivery makes under frost (a
  diagnostic).
- In a dynamic step the thermostat asks for ``hp_capacity`` and the running
  cycle is that mean, searched the same way; ``E_defrost [W]`` and
  ``Q_defrost [W]`` are step averages like the other rates.
- With ``condensing_limit_control="reduce_duty"`` a step can charge on the
  condensing limit past the envelope stop. Over that stretch the duty falls
  along a line in the tank temperature
  (:ref:`ashpb-reduced-duty-charging`), and the line is straight only with
  one frost state. So the line holds one frost correction and one defrost
  heat over the whole stretch; the stretch's own cycles are solved with
  their own frost.

.. code-block:: python

   from tmhp import AirSourceHeatPumpBoiler
   from tmhp.defrost import DefrostModel

   AirSourceHeatPumpBoiler()                                   # frost and defrost, 84 % RH
   AirSourceHeatPumpBoiler(defrost=False)                      # the frost-free steady state
   AirSourceHeatPumpBoiler(defrost=DefrostModel(RH_out=0.70))  # another default humidity
   AirSourceHeatPumpBoiler(defrost=DefrostModel(coil_temperature="correlation"))  # the estimated coil temperature
   AirSourceHeatPumpBoiler(defrost=DefrostModel(frost_point_band_K=3.0))  # no fixed losses in dry air

   # Humidity per call, per step, or as a schedule (fraction, 0-1):
   # model.analyze_steady(T_tank_w=45.0, T0=0.0, Q_ref_tank=8000.0, RH_out=0.9)
   # model.analyze_dynamic(..., RH_out_schedule=rh)      # one value per step
   # model.step(state, {..., "RH_out": 0.9}, dt_s)

The default 15 kW unit delivering 8 kW to a 45 °C tank at 84 % relative
humidity (``defrost=False`` is the frost-free cycle; all with the wet outdoor
coil, :ref:`ashpb-wet-outdoor-coil`):

.. list-table:: The default 15 kW unit delivering 8 kW to a 45 °C tank
    :name: ashpb-frost-example
    :header-rows: 1
    :widths: 30 12 12 12 12 12 12

    * - Outdoor air
      - 7 °C
      - 4 °C
      - 2 °C
      - 0 °C
      - −7 °C
      - −15 °C
    * - System COP, frost-free
      - 3.64
      - 3.40
      - 3.25
      - 3.10
      - 2.64
      - 2.23
    * - System COP, with frost and defrost
      - 3.64
      - 2.96
      - 2.84
      - 2.71
      - 2.35
      - 2.01
    * - System COP, ``coil_temperature="correlation"``
      - 3.64
      - 2.72
      - 2.64
      - 2.55
      - 2.28
      - 1.99
    * - ``defrost_fraction [-]``
      - 0
      - 0.037
      - 0.036
      - 0.034
      - 0.022
      - 0.011
    * - ``T_ref_evap_sat [°C]``, frost-free
      - 2.39
      - −0.52
      - −2.40
      - −4.29
      - −11.24
      - −19.07
    * - ``T_ref_evap_sat [°C]``, with frost (``T_frost_coil``)
      - 2.39
      - −0.35
      - −2.26
      - −4.19
      - −11.25
      - −19.18
    * - Estimated coil temperature [°C]
      - —
      - −5.31
      - −6.95
      - −8.59
      - −14.33
      - −20.89

With frost the unit runs a frost-free duty of about 9.5 kW to deliver the
mean 8 kW, yet evaporates no colder than the frost-free 8 kW cycle near
freezing: the search buys a lighter frost with more outdoor air. The
estimated coil temperature is 4 to 5 K colder than the evaporating temperature
between 0 and 4 °C, and a coil that cold collects much more frost; at −15 °C
the two are within 2 K. At 4 kW the unit frosts less (2.92 at 2 °C, evaporating at
−1.14 °C, against 3.26 frost-free), and the fixed losses stay
(:ref:`part load <ashp-frost-load>`). Frost also lowers what the unit can deliver:
at A2 against a 35 °C tank the default unit reaches its speed ceiling at a
frost-free 27.8 kW, a mean of 21.6 kW -- what a 25 kW request receives.

**Dry air.** At −5 °C and 50 % relative
humidity the default 15 kW unit delivering 10 kW to a 40 °C tank draws
3,734 W, where the frost-free cycle draws 3,391 W; with a frost-point band
(``DefrostModel(frost_point_band_K=3.0)``) the air,
whose frost point is below the coil, is not corrected and the unit draws the
frost-free figure. At 60 % it draws 3,737 W against 3,391 W with the band,
and at the rating humidity, 84 %, 3,787 W either way.

.. note::

   The multipliers are those EnergyPlus applies to air-to-air DX coils with
   its coil-temperature correlation, and what they were fitted to is not
   known; at the evaporating temperature they are an extrapolation
   (:ref:`the coil temperature <ashp-frost-coil>`). The condenser approach, the discharge temperature
   and the envelope checks are those of the frost-free cycle at the larger
   duty, not of a coil with frost on it. See
   :doc:`/concepts/scope-and-limits`.
