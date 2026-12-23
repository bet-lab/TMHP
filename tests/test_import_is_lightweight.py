"""``import tmhp`` must not load the plotting libraries (#286), nor pvlib and h5py (#317)."""

import importlib.util
import subprocess
import sys

import pytest


def _run(code: str) -> str:
    """Run ``code`` in a fresh interpreter and return its stdout; raises if it exits non-zero."""
    return subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True).stdout


def test_import_tmhp_does_not_load_plotting_libraries():
    """A fresh ``import tmhp`` leaves no matplotlib*/dartwork_mpl* module in ``sys.modules``."""
    out = _run(
        "import sys, tmhp\nprint(sorted(m for m in sys.modules if m.split('.')[0] in ('matplotlib', 'dartwork_mpl')))"
    )
    assert out.strip() == "[]"


_FMU_MODULES = [
    pytest.param(
        "tmhp.integrations.fmu",
        marks=pytest.mark.skipif(importlib.util.find_spec("pythonfmu") is None, reason="pythonfmu not installed"),
    ),
    pytest.param(
        "tmhp.integrations.fmu3",
        marks=pytest.mark.skipif(importlib.util.find_spec("pythonfmu3") is None, reason="pythonfmu3 not installed"),
    ),
]


@pytest.mark.parametrize("module", ["tmhp", *_FMU_MODULES])
def test_import_does_not_load_pvlib_or_h5py(module):
    """A fresh import of ``tmhp`` or of an FMU slave module leaves no pvlib*/h5py* module in ``sys.modules``.

    pvlib imports h5py, and a host that holds its own HDF5 library (MATLAB) cannot load h5py's (#317).
    """
    out = _run(f"import sys, {module}\nprint(sorted(m for m in sys.modules if m.split('.')[0] in ('pvlib', 'h5py')))")
    assert out.strip() == "[]"


def test_irradiance_functions_load_pvlib_on_demand():
    """The pvlib-backed weather functions still work, importing pvlib when a calculation needs it."""
    out = _run(
        "import sys, tmhp\n"
        "from tmhp.weather import plane_of_array_irradiance\n"
        "assert 'pvlib' not in sys.modules\n"
        "poa = plane_of_array_irradiance(700.0, 100.0, zenith=40.0, azimuth=170.0, tilt=35.0, surface_azimuth=180.0)\n"
        "assert 'pvlib' in sys.modules and poa['sky'] > 0.0\n"
        "print('ok')"
    )
    assert out.strip() == "ok"


def test_mollier_diagram_names_stay_importable_and_draw_loads_plotting_lazily():
    """Plotting imports stay lazy, and drawing offsets the suction label from its state point."""
    out = _run(
        "import sys, tmhp\n"
        "from tmhp.mollier_diagram import plot_ph_diagram, plot_th_diagram\n"
        "assert callable(plot_th_diagram) and callable(tmhp.visualization.plot_ts_diagram)\n"
        "assert 'matplotlib' not in sys.modules\n"
        "import matplotlib\n"
        "matplotlib.use('Agg')\n"
        "import matplotlib.pyplot as plt\n"
        "fig, ax = plt.subplots()\n"
        "result = {'P_ref_cmp_in [Pa]': 500_000.0, 'h_ref_cmp_in [J/kg]': 600_000.0}\n"
        "plot_ph_diagram(ax, result, 'R290')\n"
        "assert 'dartwork_mpl' in sys.modules\n"
        "label = next(t for t in ax.texts if t.get_text() == 'cmp,in')\n"
        "point = label.get_position()\n"
        "assert label.get_transform().transform(point)[0] > ax.transData.transform(point)[0]\n"
        "print('ok')"
    )
    assert out.strip() == "ok"
