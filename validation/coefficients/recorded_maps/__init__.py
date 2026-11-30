"""Compressor efficiency maps of library releases, recorded outside the library for reproduction (#164).

The library ships one set of efficiency models, the maps of
:mod:`tmhp.compressor_efficiency` (``COEFFICIENT_VERSION``). The records here
are not part of the package. They keep a release's maps number for number for
two uses only:

* validation studies that compare the present models against an earlier map
  (a contrast arm labelled with that map's release name);
* tests whose scenario -- a limit reached at a stated duty, a number recorded
  from an earlier commit -- was recorded on a machine built with a recorded
  map (``tests/conftest.py``, marker ``earlier_defaults``), so that the
  scenario does not move when the library's maps change.

==================================  ====================================  =====================
release                             module                                fit archive
==================================  ====================================  =====================
``ossorio-r290-te-2026-11-21``      :mod:`.ossorio_r290_te_2026_11_21`    the folder of that name
``v2026-09-24``                     :mod:`.v2026_09_24`                   the folder of that name
==================================  ====================================  =====================

The quadratic map of 2026-10-06 (``BITZER-three-C3-absolute-N-2026-10-06``) was
recorded here until #222; BITZER data are not used in TMHP (the record and its
archive are in the history at commit ``7a3a9436``).

Each module provides ``make_eta_vol``, ``make_eta_isen`` and ``make_eta_em``.
The models are user-style callables (``model(PR, rps)`` for ``v2026-09-24``,
``model(PR, rps, state)`` with ``needs_state`` for the Ossorio maps); a
heat-pump model takes them as ``eta_cmp_isen`` / ``eta_cmp_vol`` / ``eta_cmp``
like any efficiency a caller supplies::

    from validation.coefficients.recorded_maps import recorded_efficiencies

    hp = AirSourceHeatPump(**recorded_efficiencies("ossorio-r290-te-2026-11-21", rps_rated=60.0))
"""

from __future__ import annotations

from collections.abc import Callable

from . import ossorio_r290_te_2026_11_21, v2026_09_24

__all__ = ["RELEASES", "ossorio_r290_te_2026_11_21", "recorded_efficiencies", "v2026_09_24"]

#: Release name -> the module that records its map.
RELEASES = {
    ossorio_r290_te_2026_11_21.COEFFICIENT_VERSION: ossorio_r290_te_2026_11_21,
    v2026_09_24.COEFFICIENT_VERSION: v2026_09_24,
}


def recorded_efficiencies(release: str, rps_rated: float) -> dict[str, Callable]:
    """The three efficiency models of ``release`` for a machine rated at ``rps_rated`` [rev/s].

    Keys are the constructor arguments ``eta_cmp_isen``, ``eta_cmp_vol`` and
    ``eta_cmp``. The 2026-09-24 correlations are written in speed relative to
    ``rps_rated``; the Ossorio maps use the absolute speed and do not read it.
    """
    try:
        module = RELEASES[release]
    except KeyError:
        raise ValueError(f"no recorded map {release!r}; recorded: {sorted(RELEASES)}") from None
    return {
        "eta_cmp_isen": module.make_eta_isen(rps_rated),
        "eta_cmp_vol": module.make_eta_vol(rps_rated),
        "eta_cmp": module.make_eta_em(rps_rated),
    }
