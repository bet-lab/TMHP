"""
Heat transfer and fluid dynamics calculations.
"""

import math
from typing import Literal, get_args

import numpy as np

from .pump import darcy_friction_factor as darcy_friction_factor

__all__ = [
    "TRIDIAG_MATRIX_ALGORITHM",
    "VERTICAL_PLATE_CORRELATIONS",
    "VerticalPlateCorrelation",
    "calc_LMTD_counter_flow",
    "calc_LMTD_parallel_flow",
    "calc_UA_tank_arr",
    "calc_h_vertical_plate",
    "calc_simple_tank_UA",
    "darcy_friction_factor",
]


#: The correlations :func:`calc_h_vertical_plate` can use, by name.
VerticalPlateCorrelation = Literal[
    "churchill_chu", "churchill_chu_laminar", "mcadams", "alamdari_hammond", "awbi_hatton"
]
VERTICAL_PLATE_CORRELATIONS: tuple[VerticalPlateCorrelation, ...] = get_args(VerticalPlateCorrelation)


def _churchill_chu(Ra: float, Pr: float) -> float:
    return float((0.825 + 0.387 * Ra ** (1 / 6) / (1 + (0.492 / Pr) ** (9 / 16)) ** (8 / 27)) ** 2)


def _churchill_chu_laminar(Ra: float, Pr: float) -> float:
    return float(0.68 + 0.670 * Ra**0.25 / (1 + (0.492 / Pr) ** (9 / 16)) ** (4 / 9))


def _mcadams(Ra: float, Pr: float) -> float:
    # The larger of the two branches: they meet at Ra = 5.9**12 = 1.78e9, so the value has no jump.
    return float(max(0.59 * Ra**0.25, 0.10 * Ra ** (1 / 3)))


#: Mean Nusselt number from the Rayleigh and Prandtl numbers: any fluid.
_PLATE_NUSSELT = {
    "churchill_chu": _churchill_chu,
    "churchill_chu_laminar": _churchill_chu_laminar,
    "mcadams": _mcadams,
}


def _alamdari_hammond(dT: float, L: float, width: float | None) -> float:
    return float(((1.5 * (dT / L) ** 0.25) ** 6 + (1.23 * dT ** (1 / 3)) ** 6) ** (1 / 6))


def _awbi_hatton(dT: float, L: float, width: float | None) -> float:
    if width is None or not width > 0:
        raise ValueError(f"correlation 'awbi_hatton' needs a positive width of the surface [m], got {width!r}")
    D = 2 * L * width / (L + width)  # hydraulic diameter, 4 * area / perimeter
    return float(1.823 * dT**0.293 / D**0.121)


#: Coefficient [W/m2K] from the temperature difference [K] and the height and width [m]: air only.
_PLATE_H_AIR = {"alamdari_hammond": _alamdari_hammond, "awbi_hatton": _awbi_hatton}


def calc_h_vertical_plate(
    T_s: float,
    T_inf: float,
    L: float,
    fluid: str = "Air",
    is_active: bool = True,
    *,
    correlation: VerticalPlateCorrelation = "churchill_chu",
    width: float | None = None,
) -> float:
    """Calculate the mean natural convection heat transfer coefficient of a vertical plate.

    Parameters
    ----------
    T_s : float
        Surface temperature [K].
    T_inf : float
        Fluid temperature away from the surface [K].
    L : float
        Height of the plate [m].
    fluid : str, optional
        CoolProp fluid name, at 101325 Pa. Default is 'Air'. No correlation
        here describes water around 4 °C, where its density has a maximum.
    is_active : bool, optional
        If False, returns np.nan.
    correlation : str, optional
        One of :data:`VERTICAL_PLATE_CORRELATIONS`, described below.
    width : float, optional
        Width of the surface [m]. Only ``"awbi_hatton"`` uses it, and needs it.

    Returns
    -------
    float
        Heat transfer coefficient [W/m2K].

    Raises
    ------
    ValueError
        For an unknown ``correlation``, for one of the two air-only
        correlations with another ``fluid``, or for ``"awbi_hatton"`` without a
        positive ``width``.

    Notes
    -----
    Every choice is continuous in the surface temperature. With
    ``dT = |T_s - T_inf|`` and the properties at the film temperature:

    ``"churchill_chu"`` (default)
        ``Nu = {0.825 + 0.387 Ra^(1/6) / [1 + (0.492/Pr)^(9/16)]^(8/27)}^2``
        for any ``Ra`` up to 1e12 and any ``Pr`` [1]_.  One equation through
        laminar and turbulent flow.
    ``"churchill_chu_laminar"``
        ``Nu = 0.68 + 0.670 Ra^(1/4) / [1 + (0.492/Pr)^(9/16)]^(4/9)`` for
        ``Ra < 1e9`` [1]_.  Closer than the default for a laminar layer in
        still fluid; above 1e9 it lies on the low side of the data [2]_.
    ``"mcadams"``
        ``Nu = 0.59 Ra^(1/4)`` (``Ra`` from 1e4 to 1e9) and
        ``0.10 Ra^(1/3)`` (to 1e12) [3]_.  The two differ by 4.7 % at 1e9;
        the larger one is taken, so the change is where they meet,
        ``Ra = 1.78e9``.
    ``"alamdari_hammond"``
        ``h = {[1.5 (dT/L)^(1/4)]^6 + [1.23 dT^(1/3)]^6}^(1/6)`` for air
        [4]_.  Made for the surfaces of rooms from data of free-standing
        plates.
    ``"awbi_hatton"``
        ``h = 1.823 dT^0.293 / D^0.121`` for air, ``Gr`` (with ``D``) from 9e8
        to 6e10 [5]_.  Measured on heated walls of a room-sized chamber and a
        smaller box, with the air temperature 0.1 and 0.05 m from the wall, so
        it includes the air movement of the enclosure.  ``D = 2 L width /
        (L + width)`` is the hydraulic diameter of the whole surface; for a
        heated plate on a wall the authors take the height and width of the
        wall.

    No choice is exact where the layer turns turbulent, ``Ra`` from about 1e8
    to 1e10: published correlations for isolated vertical surfaces differ by
    up to a factor of 2 [6]_.  For a plate 0.8 m high and 1 m wide at 70 °C in
    air at 20 °C (``Ra = 1.8e9``) the five give 5.12, 3.70, 4.23, 4.93 and
    5.82 W/m2K.

    References
    ----------
    .. [1] S.W. Churchill, H.H.S. Chu, Int. J. Heat Mass Transfer 18 (1975)
       1323-1329, doi:10.1016/0017-9310(75)90243-4.
    .. [2] J.H. Lienhard V, J.H. Lienhard IV, A Heat Transfer Textbook, 6th
       ed. (2024), section 8.3.
    .. [3] W.H. McAdams, Heat Transmission, 3rd ed. (1954), for the laminar
       branch; C.Y. Warner, V.S. Arpaci, Int. J. Heat Mass Transfer 11 (1968)
       397-406, for the turbulent one in air.
    .. [4] F. Alamdari, G.P. Hammond, Build. Serv. Eng. Res. Technol. 4 (1983)
       106-112, doi:10.1177/014362448300400304.
    .. [5] H.B. Awbi, A. Hatton, Energy Build. 30 (1999) 233-244,
       doi:10.1016/S0378-7788(99)00004-3; the range of ``Gr`` is in their
       Energy Build. 32 (2000) 153-166, doi:10.1016/S0098-8472(99)00063-5.
    .. [6] A.J.N. Khalifa, Energy Convers. Manag. 42 (2001) 491-504,
       doi:10.1016/S0196-8904(00)00042-X.
    """
    if correlation not in VERTICAL_PLATE_CORRELATIONS:
        raise ValueError(f"correlation must be one of {', '.join(VERTICAL_PLATE_CORRELATIONS)}, got {correlation!r}")
    if correlation in _PLATE_H_AIR and fluid.lower() != "air":
        raise ValueError(f"correlation {correlation!r} holds for air only, got fluid {fluid!r}")
    if not is_active:
        return np.nan

    dT = abs(T_s - T_inf)
    if correlation in _PLATE_H_AIR:
        return _PLATE_H_AIR[correlation](dT, L, width)

    import CoolProp.CoolProp as CP

    T_f = (T_s + T_inf) / 2
    P = 101325

    # Properties at the film temperature
    beta, mu, rho, c_p, k = (
        CP.PropsSI(name, "T", T_f, "P", P, fluid) for name in ("isobaric_expansion_coefficient", "V", "D", "C", "L")
    )
    nu = mu / rho
    alpha = k / (rho * c_p)

    g = 9.81
    Ra = g * abs(beta) * dT * L**3 / (nu * alpha)  # beta < 0 for water below 4 °C: the flow is reversed
    return float(_PLATE_NUSSELT[correlation](Ra, nu / alpha) * k / L)


def calc_UA_tank_arr(
    arr_D_in: list[float],
    arr_D_out: list[float],
    arr_L: list[float],
    arr_k: list[float],
    h_in: float,
    h_out: float,
) -> float:
    """Calculate thermal conductance (UA) of a multi-layer cylindrical tank.

    Parameters
    ----------
    arr_D_in : array_like or list
        Inner diameters of layers [m].
    arr_D_out : array_like or list
        Outer diameters of layers [m].
    arr_L : array_like or list
        Lengths of layers [m].
    arr_k : array_like or list
        Thermal conductivities of layers [W/mK].
    h_in : float
        Inner convection coefficient [W/m2K].
    h_out : float
        Outer convection coefficient [W/m2K].

    Returns
    -------
    float
        Thermal conductance [W/K].
    """
    R_in = 1 / (max(h_in, 1e-10) * math.pi * arr_D_in[0] * arr_L[0])
    R_out = 1 / (max(h_out, 1e-10) * math.pi * arr_D_out[-1] * arr_L[-1])

    R_cond = 0.0
    for i in range(len(arr_D_in)):
        R_cond += math.log(arr_D_out[i] / arr_D_in[i]) / (2 * math.pi * max(arr_k[i], 1e-10) * arr_L[i])

    return 1 / (R_in + R_cond + R_out)


def calc_simple_tank_UA(
    r0: float = 0.2,
    H: float = 0.8,
    x_shell: float = 0.01,
    x_ins: float = 0.10,
    k_shell: float = 25.0,
    k_ins: float = 0.03,
    h_o: float = 10.0,
) -> float:
    """Calculate simple tank UA value.

    Parameters
    ----------
    r0 : float
        Tank radius [m]
    H : float
        Tank height [m]
    x_shell : float
        Shell thickness [m]
    x_ins : float
        Insulation thickness [m]
    k_shell : float
        Shell thermal conductivity [W/mK]
    k_ins : float
        Insulation thermal conductivity [W/mK]
    h_o : float
        External convective heat transfer coefficient [W/m²K]

    Returns
    -------
    float
        Tank UA value [W/K]
    """
    r1 = r0 + x_shell
    r2 = r1 + x_ins

    # Tank surface areas [m²]
    A_side = 2 * math.pi * r2 * H
    A_base = math.pi * r0**2
    R_base_unit = x_shell / k_shell + x_ins / k_ins  # [m2K/W]
    R_side_unit = math.log(r1 / r0) / (2 * math.pi * max(k_shell, 1e-10)) + math.log(r2 / r1) / (
        2 * math.pi * max(k_ins, 1e-10)
    )  # [mK/W]

    # Thermal resistances [K/W]
    R_base = R_base_unit / max(A_base, 1e-10)  # [K/W]
    R_side = R_side_unit / max(H, 1e-10)  # [K/W]

    # External thermal resistances [K/W]
    R_base_ext = 1 / (max(h_o, 1e-10) * max(A_base, 1e-10))
    R_side_ext = 1 / (max(h_o, 1e-10) * max(A_side, 1e-10))

    # Total thermal resistances [K/W]
    R_base_tot = R_base + R_base_ext
    R_side_tot = R_side + R_side_ext

    # U-value [W/K]
    UA_tank_wall = 2 / max(R_base_tot, 1e-10) + 1 / max(R_side_tot, 1e-10)

    return float(UA_tank_wall)


def calc_LMTD_counter_flow(Th_in: float, Th_out: float, Tc_in: float, Tc_out: float) -> float:
    """Calculate Log-Mean Temperature Difference for counter-flow heat exchanger.

    Parameters
    ----------
    Th_in : float
        Hot stream inlet temp [K].
    Th_out : float
        Hot stream outlet temp [K].
    Tc_in : float
        Cold stream inlet temp [K].
    Tc_out : float
        Cold stream outlet temp [K].

    Returns
    -------
    float
        LMTD [K].
    """
    dT1 = Th_in - Tc_out
    dT2 = Th_out - Tc_in

    if dT1 <= 0 or dT2 <= 0:
        return np.nan

    if abs(dT1 - dT2) < 1e-5:
        return dT1

    return (dT1 - dT2) / math.log(dT1 / dT2)


def calc_LMTD_parallel_flow(Th_in: float, Th_out: float, Tc_in: float, Tc_out: float) -> float:
    """Calculate Log-Mean Temperature Difference for parallel-flow heat exchanger.

    Parameters
    ----------
    Th_in : float
        Hot stream inlet temp [K].
    Th_out : float
        Hot stream outlet temp [K].
    Tc_in : float
        Cold stream inlet temp [K].
    Tc_out : float
        Cold stream outlet temp [K].

    Returns
    -------
    float
        LMTD [K].
    """
    dT1 = Th_in - Tc_in
    dT2 = Th_out - Tc_out

    if dT1 <= 0 or dT2 <= 0:
        return np.nan

    if abs(dT1 - dT2) < 1e-5:
        return dT1

    return (dT1 - dT2) / math.log(dT1 / dT2)


def TRIDIAG_MATRIX_ALGORITHM(
    a_M: list[float],
    a_P: list[float],
    a_E: list[float],
    a_W: list[float],
    b_P: list[float],
) -> list[float]:
    """Solve tridiagonal matrix system using Thomas algorithm.

    Parameters
    ----------
    a_M : list[float]
        Main diagonal (a_P in standard notation).
    a_P : list[float]
        Not used directly, maintained for signature compatibility.
    a_E : list[float]
        Upper diagonal.
    a_W : list[float]
        Lower diagonal.
    b_P : list[float]
        RHS vector.

    Returns
    -------
    list[float]
        Solution vector.
    """
    n = len(b_P)
    c_star = np.zeros(n)
    d_star = np.zeros(n)
    phi = np.zeros(n)

    c_star[0] = a_E[0] / a_M[0]
    d_star[0] = b_P[0] / a_M[0]

    for i in range(1, n - 1):
        inv_denom = 1.0 / (a_M[i] - a_W[i] * c_star[i - 1])
        c_star[i] = a_E[i] * inv_denom
        d_star[i] = (b_P[i] + a_W[i] * d_star[i - 1]) * inv_denom

    d_star[n - 1] = (b_P[n - 1] + a_W[n - 1] * d_star[n - 2]) / (a_M[n - 1] - a_W[n - 1] * c_star[n - 2])

    phi[n - 1] = d_star[n - 1]
    for i in range(n - 2, -1, -1):
        phi[i] = c_star[i] * phi[i + 1] + d_star[i]

    return [float(x) for x in phi]
