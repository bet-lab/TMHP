"""``capacity_binding`` and ``failure_reason`` names that modules below :mod:`tmhp.compressor_envelope` must read.

:mod:`tmhp.compressor_envelope` writes the name of the limit that held a duty
down into a cycle result's ``capacity_binding``, and the name of the limit
that refused every duty into its ``failure_reason``.
:mod:`tmhp.dynamic_context` reads some of those names back: one when it
decides whether a cycle sits on the duty limit of a step, the others when it
finds the tank temperature a limit ends a run at
(:mod:`tmhp._operating_stop`). ``compressor_envelope`` itself imports
``dynamic_context``, so a name both need is defined here, below both, and
``compressor_envelope`` re-exports it at its public path (#284). The other
``BINDING_*`` names stay in ``compressor_envelope``: nothing below it reads them.

This module imports nothing and has no side effects.
"""

#: ``capacity_binding``: the duty was reduced to stay within ``T_cond_max``.
#: Public at :data:`tmhp.compressor_envelope.BINDING_CONDENSING`.
BINDING_CONDENSING = "condensing_temperature"
#: ``capacity_binding``: the duty was reduced to stay within ``T_dis_max``.
#: Public at :data:`tmhp.compressor_envelope.BINDING_DISCHARGE`.
BINDING_DISCHARGE = "discharge_temperature"
#: ``capacity_binding``: the duty was reduced to stay within ``PR_cycle_max``.
#: Public at :data:`tmhp.compressor_envelope.BINDING_PRESSURE_RATIO`.
BINDING_PRESSURE_RATIO = "pressure_ratio"

#: ``failure_reason``: pressure ratio above ``PR_cycle_max``.
#: Public at :data:`tmhp.compressor_envelope.PR_ABOVE_MAX`.
PR_ABOVE_MAX = "pr_above_max"
#: ``failure_reason``: every duty tried exceeds ``T_dis_max``.
#: Public at :data:`tmhp.compressor_envelope.DISCHARGE_TEMP_ABOVE_MAX`.
DISCHARGE_TEMP_ABOVE_MAX = "discharge_temp_above_max"
#: ``failure_reason``: even the smallest duty tried condenses above ``T_cond_max``.
#: Public at :data:`tmhp.compressor_envelope.CONDENSING_TEMP_ABOVE_MAX`.
CONDENSING_TEMP_ABOVE_MAX = "condensing_temp_above_max"
