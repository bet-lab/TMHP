"""Filters for the warnings a test provokes without testing them.

Many tests build a machine with a refrigerant whose compressor envelope is narrower than the default tank
set point (``ref="R32"`` or ``"R410A"`` with the default 65 °C), or drive a model into a point where it
reports that the compressor does not run. The library is right to warn there; the test is about something
else. Each constant below is one ``pytest.mark.filterwarnings`` string that ignores exactly one such message,
matched by category **and** message, so that a warning the test did not expect still reaches the report. Use
them as ``pytestmark = pytest.mark.filterwarnings(ENVELOPE_BELOW_SET_POINT, ...)`` and list only the messages
the module actually emits. A test that is about a warning asserts it with ``pytest.warns(..., match=...)``
instead. There is deliberately no blanket ``ignore`` of a category, here or in ``pyproject.toml``.
"""

from __future__ import annotations

_LIMIT = "tmhp.operating_limits.OperatingLimitWarning"

#: ``<Model>: T_tank_w_upper_bound=65 °C is above the tank temperature the compressor envelope of R32 allows ...``
ENVELOPE_BELOW_SET_POINT = f"ignore:.*T_tank_w_upper_bound=.* is above the tank temperature the compressor envelope of .* allows at the (nameplate duty|smallest continuous duty on its condensing limit):{_LIMIT}"
#: ``<Model>: reaching T_tank_w_upper_bound=65 °C at hp_capacity needs a condensing temperature ... critical temperature``
SET_POINT_AT_CRITICAL_POINT = (
    f"ignore:.*reaching T_tank_w_upper_bound=.* needs a condensing temperature.*critical temperature:{_LIMIT}"
)
#: ``<Model>.analyze_steady(...): the compressor does not run at this point, so the result is the off state ...``
STEADY_COMPRESSOR_OFF = f"ignore:.*analyze_steady.*the compressor does not run at this point:{_LIMIT}"
#: ``<Model>.analyze_steady(...): the heat pump delivers 3840 W of the 6400 W requested ...``
STEADY_DUTY_CLAMPED = f"ignore:.*analyze_steady.*the heat pump delivers .* W of .*requested:{_LIMIT}"
#: ``<Model>.analyze_dynamic: the compressor was called but did not run on 3 of 4 steps ...``
DYNAMIC_COMPRESSOR_OFF = (
    rf"ignore:\w+\.analyze_dynamic\x3a the compressor was called but did not run on [^;]*\. (Tank|Unmet):{_LIMIT}"
)
#: ``<Model>.analyze_dynamic: it ran below the requested duty on 2 of 48 steps ...``
DYNAMIC_BELOW_DUTY = (
    rf"ignore:\w+\.analyze_dynamic\x3a it ran below the requested duty on [^;]*\. (Tank|Unmet):{_LIMIT}"
)
#: ``<Model>.analyze_dynamic: the compressor was called but did not run on 42 of 1440 steps ...; it ran below ...``
DYNAMIC_OFF_AND_BELOW_DUTY = (
    rf"ignore:\w+\.analyze_dynamic\x3a the compressor was called but did not run on [^;]*; "
    rf"it ran below the requested duty on [^;]*\. (Tank|Unmet):{_LIMIT}"
)
#: ``<Model>: hot-water demand was not fully met on 1 of 4 draw steps ...``
DHW_DEMAND_UNMET = "ignore:.*hot-water demand was not fully met on:tmhp.dhw.DHWUnmetWarning"
#: ``GroundSourceHeatPump(UA_cond=...) is deprecated; use LMTD_ground_cond_rated and LMTD_iu_rated instead. ...``
#: (``UA_evap``, ``UA_cond_design`` and ``UA_evap_design`` alike)
DEPRECATED_UA_CYCLE_ROLE = (
    r"ignore:\w+\(UA_(cond|evap)(_design)?=\.\.\.\) is deprecated; use LMTD_ground_cond_rated and LMTD_iu_rated instead"
    ":DeprecationWarning"
)
#: ``dV_b_f_lpm/ground_flow_min_ratio/ground_flow_max_ratio are deprecated ...`` from the flow helper, and
#: ``GroundSourceHeatPump(ground_flow_min_ratio=...) is deprecated ...`` from a model constructor.
DEPRECATED_GROUND_FLOW_RATIOS = (
    r"ignore:(dV_b_f_lpm/ground_flow_min_ratio/ground_flow_max_ratio are deprecated"
    r"|\w+\((dV_b_f_lpm|ground_flow_min_ratio|ground_flow_max_ratio)=\.\.\.\) is deprecated):DeprecationWarning"
)
#: ``ground_flow_ratio is deprecated; use ground_flow_lpm ...``
DEPRECATED_GROUND_FLOW_RATIO = "ignore:ground_flow_ratio is deprecated:DeprecationWarning"
#: ``dp_common is deprecated and now denotes auxiliary loss at reference flow ...`` from the pump helper, and
#: ``GroundSourceHeatPump(dp_common=...) is deprecated ...`` from a model constructor.
DEPRECATED_DP_COMMON = (
    r"ignore:(dp_common is deprecated and now denotes auxiliary loss|\w+\(dp_common=\.\.\.\) is deprecated)"
    ":DeprecationWarning"
)
#: ``direct-normal irradiance given while the sun is below the horizon at this site and time ...``
BEAM_BELOW_HORIZON = "ignore:direct-normal irradiance given while the sun is below the horizon:UserWarning"
