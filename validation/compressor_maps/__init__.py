"""Standalone-compressor performance maps -> TMHP compressor-efficiency defaults.

Level 1 of the validation ladder. Everything here works on *compressor*
measurements, never on heat-pump catalogue COP, so that the compressor maps
are identified by the component they describe and the heat-pump catalogues
stay an independent system-level check.

Sub-modules
-----------
ossorio_te  the default maps: the 134 measured points of one R290 scroll ->
            eta_v, eta_ov and f_loss (fit, scores, figures and the constants
            emitted into ``tmhp.compressor_efficiency``)

The pipeline of the 2026-09 maps (fetchers, parsers, derivation, fits and
cross-validation, which split the measured product into isentropic and
electromechanical efficiencies) was removed with those efficiencies (#274);
it is in the history before that change, and its archives stay under
``validation/coefficients/v2026-09-*``.
"""
