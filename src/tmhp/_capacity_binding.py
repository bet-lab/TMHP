"""``capacity_binding`` names that modules below :mod:`tmhp.compressor_envelope` must read.

:mod:`tmhp.compressor_envelope` writes the name of the limit that held a duty
down into a cycle result's ``capacity_binding``; :mod:`tmhp.dynamic_context`
reads one of those names back when it decides whether a cycle sits on the
duty limit of a step. ``compressor_envelope`` itself imports
``dynamic_context``, so a name both need is defined here, below both, and
``compressor_envelope`` re-exports it at its public path (#284). The other
``BINDING_*`` names stay in ``compressor_envelope``: nothing below it reads them.

This module imports nothing and has no side effects.
"""

#: ``capacity_binding``: the duty was reduced to stay within ``T_cond_max``.
#: Public at :data:`tmhp.compressor_envelope.BINDING_CONDENSING`.
BINDING_CONDENSING = "condensing_temperature"
