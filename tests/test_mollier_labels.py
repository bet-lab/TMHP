"""The labels of the Mollier diagrams keep their distance in points, whatever the figure's resolution."""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pytest

from tmhp.mollier_diagram import plot_ph_diagram, plot_th_diagram, plot_ts_diagram

STATE = {
    "P_ref_cmp_in [Pa]": 500_000.0,
    "h_ref_cmp_in [J/kg]": 600_000.0,
    "s_ref_cmp_in [J/(kg·K)]": 2_400.0,
    "T_ref_cmp_in [°C]": 12.0,
}


def _shift_in_points(ax, text, base) -> np.ndarray:
    """Distance of ``text`` from its anchor under the transform ``base`` [pt]."""
    at = text.get_position()
    return (text.get_transform().transform(at) - base.transform(at)) * 72.0 / ax.figure.dpi


@pytest.mark.parametrize("dpi", [72, 100, 300])
@pytest.mark.parametrize("draw", [plot_ph_diagram, plot_th_diagram, plot_ts_diagram])
def test_the_suction_label_stands_4_points_right_of_its_state(draw, dpi):
    fig, ax = plt.subplots(dpi=dpi)
    try:
        draw(ax, STATE, "R290")
        (label,) = (t for t in ax.texts if t.get_text() == "cmp,in")
        np.testing.assert_allclose(_shift_in_points(ax, label, ax.transData), [4.0, 0.0], atol=1e-6)
    finally:
        plt.close(fig)


@pytest.mark.parametrize("dpi", [72, 300])
@pytest.mark.parametrize("draw", [plot_th_diagram, plot_ts_diagram])
def test_the_bound_labels_stand_above_and_below_their_lines(draw, dpi):
    fig, ax = plt.subplots(dpi=dpi)
    try:
        draw(
            ax,
            STATE,
            "R290",
            T_cond_bound={"val": 60.0, "label": "hot"},
            T_evap_bound={"val": 5, "label": "cold", "dy": -3},
        )
        texts = {t.get_text().split(":")[0]: t for t in ax.texts}
        base = ax.get_yaxis_transform()
        np.testing.assert_allclose(_shift_in_points(ax, texts["hot"], base), [4.0, 2.0], atol=1e-6)
        np.testing.assert_allclose(_shift_in_points(ax, texts["cold"], base), [4.0, -3.0], atol=1e-6)
    finally:
        plt.close(fig)
