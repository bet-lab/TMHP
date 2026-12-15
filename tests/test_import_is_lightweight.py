"""``import tmhp`` must not load the plotting libraries (#286)."""

import subprocess
import sys


def _run(code: str) -> str:
    """Run ``code`` in a fresh interpreter and return its stdout; raises if it exits non-zero."""
    return subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True).stdout


def test_import_tmhp_does_not_load_plotting_libraries():
    """A fresh ``import tmhp`` leaves no matplotlib*/dartwork_mpl* module in ``sys.modules``."""
    out = _run(
        "import sys, tmhp\nprint(sorted(m for m in sys.modules if m.split('.')[0] in ('matplotlib', 'dartwork_mpl')))"
    )
    assert out.strip() == "[]"


def test_mollier_diagram_names_stay_importable_and_draw_loads_plotting_lazily():
    """The plotting names remain reachable without matplotlib, and drawing then imports it on demand."""
    out = _run(
        "import sys, tmhp\n"
        "from tmhp.mollier_diagram import plot_ph_diagram\n"
        "assert callable(tmhp.plot_th_diagram) and callable(tmhp.visualization.plot_ts_diagram)\n"
        "assert 'matplotlib' not in sys.modules\n"
        "import matplotlib\n"
        "matplotlib.use('Agg')\n"
        "import matplotlib.pyplot as plt\n"
        "fig, ax = plt.subplots()\n"
        "plot_ph_diagram(ax, {}, 'R290')\n"
        "assert 'dartwork_mpl' in sys.modules\n"
        "print('ok')"
    )
    assert out.strip() == "ok"
