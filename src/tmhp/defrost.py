"""Frost on the outdoor coil of an air-source heat pump, and its defrost.

In heating the outdoor coil runs below the outdoor air. When its surface is
below 0 degC and colder than the air's dew point, water vapour deposits on it
as frost: the air passages narrow, the evaporating pressure falls, and both
capacity and power drop until the unit stops heating to melt the frost. A
catalogue or a certified rating at 2 degC or -7 degC is the mean over those
frosting and defrosting periods, not the frost-free steady state a cycle model
computes.

The correction here is the one EnergyPlus applies to its DX heating coils
(``Coil:Heating:DX:SingleSpeed``; Engineering Reference, "Frost Adjustment
Factors" and "Defrost Operation"), which it takes from the model in
DOE-2.1E. For that model the Engineering Reference cites the DOE-2.1E source
code (ESTSC 2001) and Miller and Jaster (1985), *Performance of Air-Source
Heat Pumps*, EPRI EM-4226. That report was not obtained (#263), and no
source found says what units, test data or range of temperature and humidity
the constants below were fitted to: they are taken as EnergyPlus publishes
them. For on-demand defrost, with the outdoor coil at ``T_coil``:

.. math::

    \\Delta\\omega &= \\max\\left(10^{-6},\\;
        \\omega_{out} - \\omega_{sat}(T_{coil})\\right)

    t_{frac} &= \\frac{1}{1 + 0.01446 / \\Delta\\omega}

    \\text{heating capacity multiplier} &= 0.875\\,(1 - t_{frac})

    \\text{input power multiplier} &= 0.954\\,(1 - t_{frac})

with no correction when the outdoor dry bulb is above the maximum temperature
for defrost operation (5 degC). ``t_frac`` is the fraction of the compressor's
runtime spent defrosting. Reverse-cycle defrost also cools the room while it
runs, an extra heating load of

.. math::

    Q_{defrost} = 0.01\\,t_{frac}\\,(7.222 - T_{out})\\,Q_{rated} / 1.01667 .

The coil temperature
--------------------
EnergyPlus estimates the coil temperature from the outdoor dry bulb alone,
``T_coil = 0.82 T_out - 8.589``, whatever the load or the airflow; the
sources do not say under what operating conditions it was fitted (#263).
Here it is, by default, the evaporating (saturation) temperature ``T_e`` of the
operating point the model solves (``DefrostModel(coil_temperature=
"evaporating")``, #280). ``T_e`` carries what the correlation cannot: the
load on the coil (a unit at part load evaporates warmer and collects less
frost), the outdoor fan's airflow, the coil's size and the wet coil's latent
heat. ``coil_temperature="correlation"`` keeps the EnergyPlus estimate at
every operating point.

What that assumes, and what it is not:

* **The constants are not refitted.** EnergyPlus uses 0.01446, 0.875 and
  0.954 with the correlation's coil temperature, and what they were fitted
  to is not known (#263); evaluating them at ``T_e`` is an extrapolation,
  not a calibrated model. Nothing here was adjusted to
  catalogue data.
* **``T_e`` is colder than the fin surface,** by the refrigerant-side film
  and the fin's own resistance, and the frost grows on the fin. Read at
  ``T_e`` the air is above saturation by more than at the fin, so the
  correction sees more frost than the surface collects. The default units
  evaporate warmer than the correlation's coil all the same, by 3 to 5 K at
  2 degC: at 2 degC and 84 % relative humidity the COP multiplier is 0.917
  for a coil at or above the frost point of the air (-0.4 degC), 0.887 at
  -2 degC and 0.823 at the correlation's -6.9 degC.

Searched with the operating point
---------------------------------
The models do not fix a frost state before they solve the cycle. Their
operating-point searches (the outdoor approach of the air-to-water boiler,
the approach pair of the air-to-air unit, and the speed ceiling and floor of
both) evaluate the correction for every candidate they try, at that
candidate's ``T_e`` (:class:`FrostCondition`): a request ``Q`` is met by the
mean over frosting and defrost, so the candidate's frost-free cycle is solved
at the duty ``(Q + Q_defrost) / capacity multiplier`` of its own frost, and
candidates are ranked by the mean -- the electrical input of that mean per
unit of the heat it delivers. A warmer coil collects less frost and costs
more fan power or a larger coil approach; the search weighs one against the
other. There is no fixed point to iterate: each candidate's frost follows
from its own evaporating temperature. A unit cycling on its speed floor
frosts at the evaporating temperature of the running floor machine
(:func:`frosted_cycling`), and a unit held at its ceiling at that of the
ceiling machine.

The correction is continuous in ``T_e``, so the objective of a search has no
step: through the frost point of the air, where :math:`\\Delta\\omega`
reaches its floor and only the fixed losses (``1 - 0.875``,
``1 - 0.954``) remain, and through 0 degC. EnergyPlus corrects only a coil
below 0 degC; at the evaporating temperature that would be a cliff in the
objective at ``T_e = 0``, so with the evaporating temperature and no
frost-point band the correction goes on above 0 degC, on the floor of
:math:`\\Delta\\omega`. Its slope changes at the frost point and at the
triple point of water, where the saturation humidity ratio switches from ice
to water (:meth:`FrostCondition.kinks`; the searches evaluate those points
too).

Options
-------
The defaults are EnergyPlus' rules at the evaporating temperature. Two
options of earlier releases remain:

* **Onset with the outdoor temperature** (``transition_K``, default 0). In
  EnergyPlus the correction is a switch at ``T_out_max``: with the
  correlation's coil at 5.0 degC and the default humidity the capacity
  multiplier is 0.771, at 5.1 degC it is 1. ``transition_K`` spreads the
  switch over a ramp below ``T_out_max``, over which the correction applies to
  the share ``w`` of the runtime rising linearly from zero to one (the mean of
  a unit that frosts for that share and runs frost-free for the rest):

  .. math::

      t_{frac} &\\leftarrow w\\,t_{frac}

      \\text{capacity multiplier} &= 1 - w\\,\\left(1 - 0.875\\,(1 - t_{frac})\\right)

      \\text{power multiplier} &= 1 - w\\,\\left(1 - 0.954\\,(1 - t_{frac})\\right)

  3 K (:data:`FROST_TRANSITION_K`) was the default before #280.

* **Air too dry to frost the coil** (``frost_point_band_K``, default None).
  The factors 0.875 and 0.954 are what a coil loses, on average, between two
  defrosts: the frost that builds up on it. EnergyPlus applies them
  wherever the outdoor temperature is below the limit -- also to air that
  cannot deposit on the coil, where :math:`\\Delta\\omega` sits on its floor
  of 1e-6: at -5 degC and 50 % relative humidity the defrost time is 0.01 %
  of the runtime and the COP is still multiplied by 0.917. With a band, a
  coil warmer than the frost point of the air ``T_fp`` is not corrected, and
  the fixed losses grow linearly in the frost point to their full size
  ``frost_point_band_K`` above the coil:

  .. math::

      s &= \\min\\left(1,\\;
          \\frac{\\max(0,\\, T_{fp} - T_{coil})}{\\min(\\Delta T_{band},\\, -T_{coil})}\\right)

      t_{frac} &= \\frac{\\max(0, \\Delta\\omega)}{\\max(0, \\Delta\\omega) + 0.01446}

      \\text{capacity multiplier} &= (1 - 0.125\\,s)(1 - t_{frac}), \\qquad
      \\text{power multiplier} = (1 - 0.046\\,s)(1 - t_{frac})

  No measurement fixes the width; 3 K (:data:`FROST_POINT_BAND_K`) was the
  default before #280. The band ends at 0 degC whatever its width, and a coil
  at or above 0 degC is not corrected, as in EnergyPlus -- at the evaporating
  temperature that is a step in the objective of the search where ``T_e``
  crosses 0 degC with air whose frost point is above it, which the default
  does not have.

Two more things differ from EnergyPlus, so that no input is added:

* **Defrost power.** EnergyPlus asks for a curve of defrost power per unit of
  rated capacity. Here the compressor is taken to draw, while it defrosts,
  the power it draws while it heats: ``E_defrost = t_frac * E_cmp``.
* **Outdoor humidity.** EnergyPlus reads it from the weather file. Here it is
  an optional input; without it the relative humidity is 84 %, the value of
  the EN 14511 rating condition A2 (dry bulb 2 degC, wet bulb 1 degC).

The load weighting of earlier releases is gone (#280). It scaled the frost
drive and the fixed losses with the load ratio of the coil (a share
``phi(r)`` of the rated-load correction) and solved the load ratio and the
correction together; the evaporating temperature carries the load on the
coil without it. ``DefrostModel(load_weighted=...)`` raises ``TypeError``;
``DefrostModel(coil_temperature="correlation", transition_K=3.0,
frost_point_band_K=3.0)`` is the former ``load_weighted=False``.

The wet outdoor coil and the correction
---------------------------------------
The air-source models solve their outdoor coil (the evaporator in heating) as
a wet coil (``outdoor_wet_coil=True``, the default; issue #279): where the
evaporating temperature is below the dew or frost point of the outdoor air,
the coil takes water out of it, the refrigerant takes up its latent heat --
the sublimation heat below the triple point of water -- and the cycle is
solved with it (:func:`tmhp.heat_exchanger.calc_HX_perf_for_target_heat`,
``w_a_in``). The humidity is the one this correction uses
(:func:`outdoor_humidity`). That latent heat is the frost-free steady state
of the coil, the state this correction starts from; it is not counted twice.
The capacity and power multipliers describe the frost layer -- its
resistance and blockage between two defrosts and the defrost itself -- not
the latent heat of the water it is made of: a catalogue check (#279, ten
air-to-water units of two manufacturers, 84 rows at A7, A2 and A-7, the
humidity of each from its EN 14511 wet bulb) found the wet coil raising the
COP by the same 6 % at A7, which does not frost, as at A2, which does, and
every frosting point still below its catalogue value with the wet coil
(COP bias at A2 -12.0 % dry, -6.7 % wet; -2.3 % wet with the #280
approximation). Counting the latent heat twice would have put the frosting
points above the catalogue and made the A2/A7 ratio worse (-14.3 % against
-9.3 %); neither is seen. The check is limited to two manufacturers.

How a result row is averaged
----------------------------
:func:`apply_defrost` turns the frost-free row of the chosen candidate into
the mean over frosting and defrost:

* heat and flow rates are multiplied by ``heat_factor`` (delivered heat over
  frost-free heat), so the delivered heat is the request and the refrigerant
  cycle stays in balance with it. Power that only moves the delivered heat (an
  indoor fan) is averaged with it;
* compressor power is multiplied by ``power multiplier + t_frac`` (heating,
  then defrosting) and outdoor-fan power by the power multiplier;
* temperatures, pressures, speed and efficiencies keep the frost-free values.

The row records the coil temperature the correction was evaluated at as
``T_frost_coil [°C]`` (:data:`FROST_COIL_TEMPERATURE_KEY`): the row's own
``T_ref_evap_sat [°C]`` by default. For a boiler the heat a reverse-cycle
defrost takes comes out of the water it heats.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import InitVar, dataclass
from typing import TYPE_CHECKING, Literal, cast

from .compressor_efficiency import restate_compressor_loss

if TYPE_CHECKING:
    from .cycling import CyclingDegradation, CyclingState

__all__ = [
    "T_OUT_MAX_DEFROST_C",
    "FROST_TRANSITION_K",
    "FROST_POINT_BAND_K",
    "COIL_TEMPERATURES",
    "RH_OUT_DEFAULT",
    "DEFROST_FRACTION_KEY",
    "FROST_CAPACITY_FACTOR_KEY",
    "FROST_POWER_FACTOR_KEY",
    "FROST_COIL_TEMPERATURE_KEY",
    "DEFROST_POWER_KEY",
    "DEFROST_LOAD_KEY",
    "RH_OUT_KEY",
    "DefrostModel",
    "FrostState",
    "FrostCondition",
    "NO_FROST",
    "resolve_defrost",
    "frost_free_keys",
    "apply_defrost",
    "frosted_cycling",
    "saturation_humidity_ratio",
    "humidity_ratio",
    "outdoor_humidity",
    "frost_point",
]

#: Maximum outdoor dry-bulb temperature for defrost operation [degC] (EnergyPlus default).
T_OUT_MAX_DEFROST_C = 5.0
#: Width of the optional outdoor-temperature ramp below ``T_out_max`` over which
#: the frost correction grows to its full size [K] (``DefrostModel(transition_K=...)``):
#: from the EnergyPlus limit (5 degC) to the frosting rating condition of EN 14511
#: (A2, 2 degC dry bulb). The default since #280 is no ramp (0, the EnergyPlus switch).
FROST_TRANSITION_K = 3.0
#: Width of the optional band of frost points above the coil temperature over
#: which the fixed frosted-coil losses grow to their full size [K]
#: (``DefrostModel(frost_point_band_K=...)``; the default since #280 is no band,
#: ``None``: the EnergyPlus rule). No measurement fixes it: it is the width of the
#: temperature ramp above (:data:`FROST_TRANSITION_K`). See "Options" in the
#: module docstring.
FROST_POINT_BAND_K = 3.0
#: Coil temperatures the correction can be evaluated at (``DefrostModel.coil_temperature``):
#: the evaporating temperature of the operating point, or the EnergyPlus correlation.
COIL_TEMPERATURES = ("evaporating", "correlation")
#: Outdoor relative humidity used when none is given [-]: EN 14511 A2 (2 degC dry bulb, 1 degC wet bulb).
RH_OUT_DEFAULT = 0.84
#: Standard atmospheric pressure [Pa].
P_ATM = 101325.0

#: Fraction of the compressor's runtime spent defrosting [-].
DEFROST_FRACTION_KEY = "defrost_fraction [-]"
#: Heating capacity multiplier of the frosted coil, defrost time included [-].
FROST_CAPACITY_FACTOR_KEY = "frost_capacity_factor [-]"
#: Input power multiplier of the frosted coil, defrost time included [-].
FROST_POWER_FACTOR_KEY = "frost_power_factor [-]"
#: Outdoor coil temperature the frost correction was evaluated at [degC]: the
#: evaporating temperature of the row (``T_ref_evap_sat [°C]``) by default; NaN
#: on a row the correction was not evaluated for (off, failed, cooling, no frost model).
FROST_COIL_TEMPERATURE_KEY = "T_frost_coil [°C]"
#: Mean compressor power spent defrosting [W].
DEFROST_POWER_KEY = "E_defrost [W]"
#: Mean heat a reverse-cycle defrost takes from the room [W].
DEFROST_LOAD_KEY = "Q_defrost [W]"
#: Outdoor relative humidity the frost correction used [-].
RH_OUT_KEY = "RH_out [-]"

# EnergyPlus Engineering Reference, Coil:Heating:DX:SingleSpeed, on-demand defrost.
_COIL_SLOPE = 0.82
_COIL_OFFSET_K = -8.589
_DW_MIN = 1.0e-6
# Triple point of water [degC]: CoolProp's saturation switches from ice to water here.
_T_TRIPLE_C = 0.01
_DW_SCALE = 0.01446
_CAPACITY_FROSTED = 0.875
_POWER_FROSTED = 0.954
# ... reverse-cycle defrost load.
_LOAD_COEFFICIENT = 0.01
_LOAD_T_REF_C = 7.222
_LOAD_CAPACITY_DIVISOR = 1.01667


class _Removed:
    """Default of a removed constructor argument: tells "not given" from any value."""

    def __repr__(self) -> str:
        return "<removed>"


_REMOVED = _Removed()


def saturation_humidity_ratio(T_C: float, P_Pa: float = P_ATM) -> float:
    """Humidity ratio of saturated air at ``T_C`` [kg water / kg dry air] (over ice below 0 degC)."""
    return humidity_ratio(T_C, 1.0, P_Pa)


def humidity_ratio(T_C: float, RH: float, P_Pa: float = P_ATM) -> float:
    """Humidity ratio of moist air at dry bulb ``T_C`` and relative humidity ``RH`` (0-1)."""
    from CoolProp.HumidAirProp import HAPropsSI

    if RH <= 0.0:
        return 0.0
    return float(HAPropsSI("W", "T", T_C + 273.15, "P", P_Pa, "R", RH))


@dataclass(frozen=True)
class FrostState:
    """Frost correction at one outdoor condition and coil temperature."""

    #: Whether the outdoor coil frosts here.
    active: bool
    #: Fraction of the compressor's runtime spent defrosting [-].
    defrost_fraction: float
    #: Heating capacity multiplier, ``0.875 (1 - t_frac)`` when frosting all the time [-].
    capacity_multiplier: float
    #: Input power multiplier, ``0.954 (1 - t_frac)`` when frosting all the time [-].
    power_multiplier: float
    #: Outdoor coil temperature the correction used [degC].
    T_coil_C: float = math.nan
    #: Humidity ratio of the outdoor air above saturation at the coil [kg/kg].
    humidity_ratio_difference: float = math.nan
    #: Outdoor relative humidity the correction used [-].
    RH_out: float = math.nan
    #: Share of the runtime the coil frosts [-]: 0 above ``T_out_max``, 1 at and
    #: below it (with a ``transition_K`` ramp, rising to 1 across it). The three
    #: figures above are the mean of frosting for this share and frost-free
    #: operation for the rest.
    frost_share: float = 1.0
    #: Share of the fixed frosted losses the frost point of the air leaves [-]
    #: (``s``, with ``frost_point_band_K``): 0 with a frost point at or below
    #: the coil, 1 with one ``frost_point_band_K`` or more above it, and 1
    #: without the band.
    frost_onset: float = 1.0


#: No frost: nothing is corrected.
NO_FROST = FrostState(
    active=False,
    defrost_fraction=0.0,
    capacity_multiplier=1.0,
    power_multiplier=1.0,
    frost_share=0.0,
    frost_onset=0.0,
)


@dataclass(frozen=True)
class DefrostModel:
    """EnergyPlus / DOE-2.1E frost adjustment with on-demand reverse-cycle defrost.

    Parameters
    ----------
    T_out_max : float
        Outdoor dry-bulb temperature above which the coil does not frost [degC].
    RH_out : float
        Outdoor relative humidity (0-1) used when a call does not give one.
    transition_K : float
        Width of a ramp below ``T_out_max`` over which the correction grows
        linearly from nothing to its full size [K]; in full at and below
        ``T_out_max - transition_K``. ``0``, the default, is the EnergyPlus
        switch at ``T_out_max`` (:data:`FROST_TRANSITION_K`, 3 K, is the
        ramp of earlier releases).
    frost_point_band_K : float | None
        Width of a band of frost points above the coil temperature over which
        the fixed frosted-coil losses (``1 - 0.875``, ``1 - 0.954``) grow
        from nothing to their full size [K]; air whose frost point is at or
        below the coil is then not corrected at all, nor is a coil at or
        above 0 degC. The band ends at 0 degC, so any finite width is valid.
        ``0`` switches the fixed losses at the frost point. ``None``, the
        default, is EnergyPlus: the fixed losses apply whatever the air can
        deposit (:data:`FROST_POINT_BAND_K`, 3 K, is the band of earlier
        releases).
    coil_temperature : {"evaporating", "correlation"}
        The coil temperature the correction is evaluated at.
        ``"evaporating"``, the default, is the evaporating (saturation)
        temperature of the operating point the model solves: the models
        evaluate the correction for every candidate of their operating-point
        search at that candidate's evaporating temperature
        (:meth:`frost_state` then needs ``T_coil_C``). ``"correlation"`` is
        the EnergyPlus correlation ``0.82 T_out - 8.589``, from the outdoor
        dry bulb alone, whatever the operating point.

    The argument ``load_weighted`` of earlier releases is gone (#280): the
    evaporating temperature already carries the load on the coil. Passing it
    raises ``TypeError``.
    """

    T_out_max: float = T_OUT_MAX_DEFROST_C
    RH_out: float = RH_OUT_DEFAULT
    transition_K: float = 0.0
    frost_point_band_K: float | None = None
    coil_temperature: Literal["evaporating", "correlation"] = "evaporating"
    load_weighted: InitVar[object] = _REMOVED

    def __post_init__(self, load_weighted: object) -> None:
        if load_weighted is not _REMOVED:
            raise TypeError(
                "DefrostModel(load_weighted=...) was removed (#280): the frost correction is evaluated at the "
                "coil temperature of each operating point -- its evaporating temperature by default, which "
                "already carries the load on the coil. DefrostModel(coil_temperature='correlation', "
                "transition_K=3.0, frost_point_band_K=3.0) is the former load_weighted=False."
            )
        if isinstance(self.T_out_max, bool) or not math.isfinite(self.T_out_max):
            raise ValueError(f"T_out_max must be a finite temperature [degC], got {self.T_out_max!r}")
        if not _is_width(self.transition_K):
            raise ValueError(f"transition_K must be a finite width >= 0 [K], got {self.transition_K!r}")
        if self.frost_point_band_K is not None and not _is_width(self.frost_point_band_K):
            raise ValueError(
                f"frost_point_band_K must be a finite width >= 0 [K] or None, got {self.frost_point_band_K!r}"
            )
        if self.coil_temperature not in COIL_TEMPERATURES:
            raise ValueError(f"coil_temperature must be one of {COIL_TEMPERATURES}, got {self.coil_temperature!r}")
        _check_humidity(self.RH_out)

    def frost_share(self, T_out_C: float) -> float:
        """Share of the runtime the coil frosts at outdoor dry bulb ``T_out_C`` [-].

        0 above ``T_out_max``, 1 at and below ``T_out_max - transition_K``,
        linear in between. With ``transition_K = 0`` (the default) it is 1 at
        and below ``T_out_max`` (the EnergyPlus switch).
        """
        if T_out_C > self.T_out_max:
            return 0.0
        if self.transition_K <= 0.0:
            return 1.0
        return min(1.0, (self.T_out_max - T_out_C) / self.transition_K)

    def coil_temperature_C(self, T_out_C: float, T_evap_C: float) -> float:
        """Coil temperature [degC] the correction takes for an operating point evaporating at ``T_evap_C``.

        ``T_evap_C`` itself with ``coil_temperature="evaporating"``; the
        EnergyPlus correlation ``0.82 T_out - 8.589`` with ``"correlation"``.
        """
        if self.coil_temperature == "correlation":
            return _COIL_SLOPE * T_out_C + _COIL_OFFSET_K
        return float(T_evap_C)

    def frost_state(
        self,
        T_out_C: float,
        RH_out: float | None = None,
        *,
        T_coil_C: float | None = None,
        P_Pa: float = P_ATM,
        w_out: float | None = None,
    ) -> FrostState:
        """Frost correction at outdoor dry bulb ``T_out_C`` and relative humidity ``RH_out`` (0-1).

        ``T_coil_C`` is the coil temperature [degC]. With
        ``coil_temperature="evaporating"`` it is required (the evaporating
        temperature of the operating point; :meth:`coil_temperature_C`); with
        ``"correlation"`` it defaults to ``0.82 T_out - 8.589`` and a value
        given replaces it. No frost above ``T_out_max``; below it the
        correction applies to the share :meth:`frost_share` of the runtime.
        Without a frost-point band (the default) the correction is the
        EnergyPlus one at every coil temperature the evaporating mode is
        given, 0 degC and above included: :math:`\\Delta\\omega` then sits on
        its floor of 1e-6 and only the fixed losses remain, so the correction
        is continuous in the coil temperature. With ``frost_point_band_K``,
        and with the correlation, a coil at or above 0 degC is not corrected;
        with the band neither is one at or above the frost point of the air,
        and the fixed losses grow to their full size across the band
        (:meth:`_frost_onset`). ``w_out`` is the humidity ratio of the
        outdoor air [kg/kg] where the caller already has it (otherwise it is
        computed from ``RH_out``).
        """
        rh = self.RH_out if RH_out is None else _check_humidity(RH_out)
        if not math.isfinite(T_out_C):
            raise ValueError(f"T_out_C must be finite, got {T_out_C!r}")
        if T_coil_C is None:
            if self.coil_temperature == "evaporating":
                raise ValueError(
                    "coil_temperature='evaporating' evaluates the correction at the evaporating temperature of an "
                    "operating point: give it as T_coil_C (or use coil_temperature='correlation')"
                )
            coil = _COIL_SLOPE * T_out_C + _COIL_OFFSET_K
        else:
            coil = float(T_coil_C)
            if not math.isfinite(coil):
                raise ValueError(f"T_coil_C must be finite, got {T_coil_C!r}")
        share = self.frost_share(T_out_C)
        # EnergyPlus corrects only a coil below 0 degC. Evaluated at the
        # evaporating temperature of every candidate operating point, that
        # step would put a cliff into the objective of the search; without a
        # frost-point band the correction then goes on above 0 degC, where
        # the floor of the humidity difference leaves only the fixed losses.
        continuous = self.coil_temperature == "evaporating" and self.frost_point_band_K is None
        if not share > 0.0 or not (continuous or coil < 0.0):
            return FrostState(False, 0.0, 1.0, 1.0, T_coil_C=coil, RH_out=rh, frost_share=0.0)
        w_air = humidity_ratio(T_out_C, rh, P_Pa) if w_out is None else float(w_out)
        excess = w_air - saturation_humidity_ratio(coil, P_Pa)
        if self.frost_point_band_K is None:
            # EnergyPlus: the floor keeps the expression defined, and the
            # fixed multipliers apply whatever the deposition.
            onset, dw = 1.0, max(_DW_MIN, excess)
        elif not excess > 0.0:
            # The frost point of the air is at or below the coil: no frost.
            return FrostState(False, 0.0, 1.0, 1.0, T_coil_C=coil, RH_out=rh, frost_share=0.0, frost_onset=0.0)
        else:
            onset, dw = self._frost_onset(T_out_C, w_air, coil, P_Pa), excess
        t_frac = 1.0 / (1.0 + _DW_SCALE / dw)
        capacity = (1.0 - onset * (1.0 - _CAPACITY_FROSTED)) * (1.0 - t_frac)
        power = (1.0 - onset * (1.0 - _POWER_FROSTED)) * (1.0 - t_frac)
        # Frosting for the share of the runtime, frost-free for the rest. With
        # a share of one and no band these are the EnergyPlus expressions.
        return FrostState(
            active=True,
            defrost_fraction=share * t_frac,
            capacity_multiplier=1.0 - share * (1.0 - capacity),
            power_multiplier=1.0 - share * (1.0 - power),
            T_coil_C=coil,
            humidity_ratio_difference=dw,
            RH_out=rh,
            frost_share=share,
            frost_onset=onset,
        )

    def _frost_onset(self, T_out_C: float, w_out: float, coil_C: float, P_Pa: float) -> float:
        """Share of the fixed frosted losses air that can frost the coil leaves on it (0-1).

        ``w_out`` is the humidity ratio of the outdoor air, above saturation at
        the coil temperature ``coil_C`` (below 0 degC). The fixed losses are
        those of the frost a coil carries between two defrosts. They grow
        linearly with the frost point of the air, from nothing with a frost
        point on the coil temperature to their full size with one
        ``frost_point_band_K`` above it: a coil is not at one temperature, so
        with a frost point just above its mean temperature only part of it
        frosts. A band of zero switches them at the frost point. The band
        ends at 0 degC whatever its width: air with a dew point at or above
        freezing deposits all the frost a coil can take, so the fixed losses
        are in full there. Only the frost point of the air itself is
        evaluated, which exists wherever its humidity ratio does, at any
        pressure.
        """
        band_K = cast(float, self.frost_point_band_K)
        width = min(coil_C + band_K, 0.0) - coil_C
        if not width > 0.0:
            return 1.0
        return min(1.0, max(0.0, (frost_point(T_out_C, w_out, P_Pa) - coil_C) / width))

    @staticmethod
    def defrost_load(frost: FrostState, T_out_C: float, Q_rated: float) -> float:
        """Mean heat a reverse-cycle defrost takes from the room [W] (>= 0)."""
        if not frost.active:
            return 0.0
        load = _LOAD_COEFFICIENT * frost.defrost_fraction * (_LOAD_T_REF_C - T_out_C)
        return max(0.0, load * abs(Q_rated) / _LOAD_CAPACITY_DIVISOR)

    @staticmethod
    def gross_duty(frost: FrostState, Q_request: float, Q_defrost: float) -> float:
        """Frost-free duty [W] whose mean over frosting and defrost is ``Q_request``."""
        return (abs(Q_request) + Q_defrost) / frost.capacity_multiplier


class FrostCondition:
    """The outdoor air of one operating-point search, and the frost state of each of its candidates.

    An operating-point search of a heating model (the outdoor approach of
    the air-to-water boiler, the approach pair of the air-to-air unit) asks
    for the frost state of every candidate it evaluates: the candidate's
    evaporating temperature is the coil temperature of the correction
    (:meth:`DefrostModel.coil_temperature_C`), and the frost-free cycle of
    the candidate is solved at the duty whose mean over frosting and defrost
    is the request (:meth:`gross_duty`). Nothing about the frost is fixed
    before the cycle is solved.

    Parameters
    ----------
    model : DefrostModel
        The frost model.
    T_out_C : float
        Outdoor dry bulb [degC].
    RH_out : float
        Outdoor relative humidity (0-1).
    Q_rated : float
        Nameplate heating capacity [W] (the reverse-cycle defrost load is
        proportional to it).
    w_out : float | None
        Humidity ratio of the outdoor air [kg/kg] where the caller has it
        (the wet outdoor coil's); otherwise computed once from ``RH_out``.
    """

    def __init__(
        self, model: DefrostModel, T_out_C: float, RH_out: float, Q_rated: float, w_out: float | None = None
    ) -> None:
        self.model = model
        self.T_out_C = float(T_out_C)
        self.RH_out = _check_humidity(RH_out)
        self.Q_rated = abs(float(Q_rated))
        self._w_out = w_out

    @property
    def frosts(self) -> bool:
        """Whether the coil can frost at this outdoor temperature at all (below ``T_out_max``)."""
        return self.model.frost_share(self.T_out_C) > 0.0

    def no_frost(self, T_coil_C: float = math.nan) -> FrostState:
        """The state of a row the correction leaves alone, with this condition's humidity."""
        return FrostState(False, 0.0, 1.0, 1.0, T_coil_C=T_coil_C, RH_out=self.RH_out, frost_share=0.0)

    def state(self, T_evap_C: float) -> FrostState:
        """Frost state of a candidate evaporating at ``T_evap_C`` [degC]."""
        coil = self.model.coil_temperature_C(self.T_out_C, T_evap_C)
        if not self.frosts:
            return self.no_frost(coil)
        if self._w_out is None:
            self._w_out = humidity_ratio(self.T_out_C, self.RH_out)
        return self.model.frost_state(self.T_out_C, self.RH_out, T_coil_C=coil, w_out=self._w_out)

    def kinks(self) -> tuple[float, ...]:
        """Coil temperatures [degC] at which the correction has a kink in the coil temperature.

        The correction is continuous in the coil temperature, but not smooth
        everywhere: its slope changes at the triple point of water, 0.01 degC
        (CoolProp's saturation over ice below, over water above, with a step of
        about 4e-7 kg/kg in the saturation humidity ratio and 3e-6 in the
        multipliers), at the frost point of the air (where the humidity
        difference reaches its floor) and, with a frost-point band, where the
        band's onset reaches its full size. An operating-point search
        evaluates its candidates there too, as a minimum can sit on a kink.
        Empty with the correlation, whose coil temperature does not follow
        the candidate, and above ``T_out_max``.
        """
        if self.model.coil_temperature != "evaporating" or not self.frosts:
            return ()
        if self._w_out is None:
            self._w_out = humidity_ratio(self.T_out_C, self.RH_out)
        points = [_T_TRIPLE_C]
        if self._w_out > 0.0:
            T_frost = frost_point(self.T_out_C, self._w_out)
            points.append(T_frost)
            if self.model.frost_point_band_K is not None:
                points.append(T_frost - float(self.model.frost_point_band_K))
        return tuple(points)

    def defrost_load(self, frost: FrostState) -> float:
        """Mean heat the reverse-cycle defrost of ``frost`` takes from the room [W] (continuous operation)."""
        return self.model.defrost_load(frost, self.T_out_C, self.Q_rated)

    def gross_duty(self, frost: FrostState, Q_request: float) -> float:
        """Frost-free duty [W] of a candidate in state ``frost`` whose mean is ``Q_request`` (``|Q_request|`` without frost)."""
        if not frost.active:
            return abs(float(Q_request))
        return self.model.gross_duty(frost, Q_request, self.defrost_load(frost))

    def mean(self, frost: FrostState, heat: float, E_cmp: float, E_tot: float) -> tuple[float, float]:
        """``(delivered heat, total input)`` [W] of a running frost-free row under ``frost``.

        The mean over frosting and defrost, as :func:`apply_defrost` makes it
        with no power that follows the delivered heat: the heat times the
        capacity multiplier less the defrost load, and the input with the
        compressor's share times ``power multiplier + t_frac`` and the rest
        (the outdoor fan) times the power multiplier.
        """
        if not frost.active:
            return heat, E_tot
        delivered = frost.capacity_multiplier * heat - self.defrost_load(frost)
        power = frost.power_multiplier * E_tot + frost.defrost_fraction * E_cmp
        return delivered, power


def _is_width(value: object) -> bool:
    """Whether ``value`` is a finite, non-negative real number (an integer too large for a float is not)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        number = float(value)
    except OverflowError:
        return False
    return math.isfinite(number) and number >= 0.0


def frost_point(T_C: float, W: float, P_Pa: float = P_ATM) -> float:
    """Frost point (dew point above 0 degC) of moist air at dry bulb ``T_C`` with humidity ratio ``W`` [degC].

    The temperature at which air of this humidity ratio is saturated -- over
    ice below 0 degC, as :func:`saturation_humidity_ratio`.
    """
    from CoolProp.HumidAirProp import HAPropsSI

    return float(HAPropsSI("D", "T", T_C + 273.15, "P", P_Pa, "W", W)) - 273.15


def outdoor_humidity(RH_out: float | None, model: DefrostModel | None) -> float:
    """Outdoor relative humidity (0-1) an air-source model solves with.

    ``RH_out`` when given (checked to be a fraction); otherwise the humidity
    the frost correction uses -- the frost model's ``RH_out`` -- or, with the
    correction off, :data:`RH_OUT_DEFAULT`. The wet outdoor coil and the frost
    correction of one row so see the same air.
    """
    if RH_out is not None:
        return _check_humidity(RH_out)
    return model.RH_out if model is not None else RH_OUT_DEFAULT


def _check_humidity(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.0 <= value <= 1.0:
        raise ValueError(f"Outdoor relative humidity must be a fraction in [0, 1], got {value!r}")
    return float(value)


def resolve_defrost(value: DefrostModel | bool | None) -> DefrostModel | None:
    """Constructor argument -> frost model: ``None`` / ``False`` off, ``True`` the default model."""
    if value is None or value is False:
        return None
    if value is True:
        return DefrostModel()
    if isinstance(value, DefrostModel):
        return value
    raise ValueError(f"defrost must be a DefrostModel, True, False or None, got {value!r}")


def frost_free_keys(result: dict, frost: FrostState = NO_FROST) -> dict:
    """Write the frost keys of a row that was not corrected (in place).

    ``frost`` is the state the correction found for the row (its coil
    temperature and humidity are reported), or :data:`NO_FROST` where none was
    evaluated.
    """
    result[DEFROST_FRACTION_KEY] = 0.0
    result[FROST_CAPACITY_FACTOR_KEY] = 1.0
    result[FROST_POWER_FACTOR_KEY] = 1.0
    result[DEFROST_POWER_KEY] = 0.0
    result[DEFROST_LOAD_KEY] = 0.0
    result[RH_OUT_KEY] = frost.RH_out
    result[FROST_COIL_TEMPERATURE_KEY] = frost.T_coil_C
    return result


def apply_defrost(
    result: dict,
    frost: FrostState,
    *,
    heat_factor: float,
    Q_defrost: float,
    rate_keys: Iterable[str],
    compressor_power_key: str = "E_cmp [W]",
    outdoor_power_keys: Iterable[str] = (),
    delivery_power_keys: Iterable[str] = (),
    total_power_key: str = "E_tot [W]",
) -> dict:
    """Average a frost-free row over frosting and defrost (in place).

    ``rate_keys`` and ``delivery_power_keys`` (power that runs only while heat
    is delivered, such as an indoor fan) are multiplied by ``heat_factor``; the
    compressor power by ``power multiplier + t_frac``; ``outdoor_power_keys``
    by the power multiplier. ``total_power_key`` is reduced by what those
    powers lost. Adds the frost keys. COP columns are left to the caller.
    """

    def scale(keys: Iterable[str], factor: float) -> float:
        """Scale in place; return how much the finite values lost in total."""
        lost = 0.0
        for key in keys:
            value = result.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
                result[key] = float(value) * factor
                lost += float(value) - result[key]
        return lost

    t_frac = frost.defrost_fraction
    compressor = result.get(compressor_power_key)
    running = isinstance(compressor, (int, float)) and not isinstance(compressor, bool) and math.isfinite(compressor)
    defrost_power = t_frac * float(compressor) if running else 0.0  # type: ignore[arg-type]

    scale(rate_keys, heat_factor)
    lost = scale(delivery_power_keys, heat_factor)
    lost += scale((compressor_power_key,), frost.power_multiplier + t_frac)
    lost += scale(outdoor_power_keys, frost.power_multiplier)
    total = result.get(total_power_key)
    if isinstance(total, (int, float)) and not isinstance(total, bool) and math.isfinite(total):
        result[total_power_key] = float(total) - lost

    result[DEFROST_FRACTION_KEY] = t_frac
    result[FROST_CAPACITY_FACTOR_KEY] = frost.capacity_multiplier
    result[FROST_POWER_FACTOR_KEY] = frost.power_multiplier
    result[DEFROST_POWER_KEY] = defrost_power
    result[DEFROST_LOAD_KEY] = float(Q_defrost)
    result[RH_OUT_KEY] = frost.RH_out
    result[FROST_COIL_TEMPERATURE_KEY] = frost.T_coil_C
    restate_compressor_loss(result, compressor_power_key)
    return result


def frosted_cycling(
    cycling: CyclingDegradation, request: float, Q_min_frost_free: float, frost: FrostState, Q_defrost: float
) -> CyclingState:
    """Cycling state of a unit on its speed floor whose coil frosts.

    The unit runs the frost-free floor duty ``Q_min_frost_free`` [W] for the
    capacity ratio ``CR`` of the time it is asked for, and it defrosts only
    while it runs: the heat its defrosts take is ``Q_defrost`` [W] (the
    continuous-operation figure) times the runtime fraction. ``CR`` is the
    root of

        capacity multiplier * CR * Q_min_frost_free - Q_defrost * runtime(CR) = request,

    a scalar balance; for a unit delivering to water the runtime fraction is
    ``CR`` and the root is the request over the mean the running floor
    machine delivers. The returned state is that of ``CR``
    (:meth:`~tmhp.cycling.CyclingDegradation.state` of ``CR * Q_min``):
    applied to the frost-free floor row, which is then averaged over frost
    with that runtime fraction, the delivered mean is the request.
    """
    m = frost.capacity_multiplier
    q_min = abs(float(Q_min_frost_free))
    target = abs(float(request))
    running_mean = m * q_min - Q_defrost
    if not (q_min > 0.0 and running_mean > target > 0.0):
        return cycling.state(min(target, q_min), q_min) if q_min > 0.0 else cycling.state(0.0, 1.0)
    if Q_defrost <= 0.0 or cycling.sink == "water":
        ratio = target / running_mean
    else:
        from scipy.optimize import brentq

        def balance(cr: float) -> float:
            return m * cr * q_min - Q_defrost * cycling.runtime_fraction(cr) - target

        low = target / (m * q_min)
        ratio = float(brentq(balance, low, 1.0, xtol=1e-14, rtol=1e-13)) if balance(low) < 0.0 else low
    return cycling.state(ratio * q_min, q_min)
