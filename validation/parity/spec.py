"""The catalogue file format, and what may and may not go in it.

One YAML file per outdoor unit under ``validation/catalogs/``. The schema is
deliberately narrow: it can express what a manufacturer publishes and it cannot
express a tuned parameter, because the moment a catalogue file can carry a
free coefficient the parity plot stops meaning anything.

Fields
------
``slug``
    File-name stem; also the results file name.
``model_class``
    ``ASHPB`` (air-to-water, nameplate is a heating capacity) or ``ASHP``
    (air-to-air, nameplate is a cooling capacity).
``refrigerant``
    CoolProp fluid name, or a mixture specification for a blend CoolProp does
    not know by name.
``nominal_capacity_kW``
    The nameplate figure, as printed.
``published_inputs``
    Values the manufacturer publishes *about this machine*. Allowed:
    ``displacement_cc``, ``rated_air_flow_m3_s``, ``rated_indoor_air_flow_m3_s``,
    ``rated_indoor_air_flow_heating_m3_s``, ``compressor_type`` and
    ``injection``. These are specification inputs, not tuning -- the same
    status as the nameplate capacity. Anything absent falls back to the library
    default, which is the case the derivation work is really about.

    ``compressor_type`` is the compressor kind the manufacturer documents
    (:data:`PUBLISHED_COMPRESSOR_TYPES`: ``rotary``, ``scroll``, ``swing``). It
    is a reporting fact: the library has one default efficiency map for every
    compressor (#217), so it never reaches the model. ``injection`` (:data:`INJECTION_KINDS`: ``none``, ``vapor``,
    ``flash``) records whether the circuit injects vapour into the
    compressor. The single-stage model has no injection, so it is never passed
    to the model; it only splits the reported headline into the machines the
    cycle represents and those it does not.
``points``
    The operating grid. ``t_source_C`` is outdoor air; ``t_sink_C`` is leaving
    water (ASHPB) or indoor dry bulb (ASHP); ``q_kW`` is the published duty;
    ``cop`` and/or ``power_kW`` are the published targets. An air-to-water
    point is run as EN 14511 states the rating (``run.py``): the water enters
    at ``t_sink_C - dT_w`` and leaves at ``t_sink_C``, at the flow
    ``q / (c_w dT_w)``, with ``dT_w`` 5 K up to 45 degC leaving, 8 K at 55 degC
    and 10 K at 65 degC, linear in between
    (:func:`tmhp.standard_conditions.en14511_water_rise`, the same convention
    the models' ``operating_range()`` uses).

    ``note`` carries what the table prints beside the point. Of an air-to-air
    **cooling** point it must state the indoor wet bulb, and it may state the
    sensible heat ratio after it: ``"WB 19 C, SHR 0.82, wet coil"``. The point
    is run at the room humidity of its dry and wet bulb
    (:attr:`OperatingPoint.room_RH`), so a cooling point without a wet bulb is
    refused when the file is read: the library's default humidity
    (:data:`tmhp.standard_conditions.RH_ROOM_COOLING_DEFAULT`) is a rating
    condition, not what another row of the table was measured at.
``mode``
    ``heating`` or ``cooling``; may be set per point.

Deliberately absent: every efficiency coefficient, every UA, every approach
temperature. If a unit cannot be matched without one of those, that is a
finding to report, not a field to add.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
CATALOG_DIR = REPO_ROOT / "validation" / "catalogs"

ALLOWED_PUBLISHED_INPUTS = frozenset(
    {
        "displacement_cc",
        "rated_air_flow_m3_s",
        "rated_indoor_air_flow_m3_s",
        "rated_indoor_air_flow_heating_m3_s",
        "compressor_type",
        "injection",
    }
)
#: Compressor kinds a catalogue may publish (``published_inputs.compressor_type``).
PUBLISHED_COMPRESSOR_TYPES = frozenset({"rotary", "scroll", "swing"})
#: Injection kinds a catalogue may publish (``published_inputs.injection``).
#: Reporting only: the single-stage model has no injection port.
INJECTION_KINDS = frozenset({"none", "vapor", "flash"})
#: Rating standards a catalogue may declare. They define the test conditions
#: and the COP boundary (net vs gross capacity, indoor fan heat), so results are
#: never pooled across them -- ``run.py`` reports one headline per standard.
RATING_STANDARDS = frozenset({"EN 14511", "AHRI 210/240", "ISO 5151", "unknown"})
#: ``adopted`` catalogues form the validation set; ``hold`` catalogues are still
#: run and written (they are diagnostics) but never enter a headline figure.
CATALOG_STATUSES = frozenset({"adopted", "hold"})

#: Pressure of the room air a catalogue row is run at [Pa]: one standard atmosphere, as the rating standards state it.
P_ATM = 101325.0

_WET_BULB = re.compile(r"\bWB\s+(-?\d+(?:\.\d+)?)\s*C\b")
_SHR = re.compile(r"\bSHR\s+(\d+(?:\.\d+)?)")


def room_humidity(t_db_C: float, t_wb_C: float) -> float:
    """Relative humidity (0-1) of air at dry bulb ``t_db_C`` and wet bulb ``t_wb_C``, one standard atmosphere."""
    from CoolProp.HumidAirProp import HAPropsSI

    return float(HAPropsSI("R", "T", t_db_C + 273.15, "B", t_wb_C + 273.15, "P", P_ATM))


@dataclass(frozen=True)
class OperatingPoint:
    id: int
    t_source_C: float
    t_sink_C: float
    q_kW: float
    cop: float | None = None
    power_kW: float | None = None
    mode: str = "heating"
    note: str = ""

    @property
    def indoor_wet_bulb_C(self) -> float | None:
        """Indoor wet bulb the row was published at [degC], from its ``note``; ``None`` where it states none."""
        match = _WET_BULB.search(self.note)
        return float(match.group(1)) if match else None

    @property
    def published_shr(self) -> float | None:
        """Sensible heat ratio the row publishes [-], from its ``note``; ``None`` where it states none."""
        match = _SHR.search(self.note)
        return float(match.group(1)) if match else None

    @property
    def room_RH(self) -> float | None:
        """Relative humidity (0-1) of the room the row was published at, or ``None`` without an indoor wet bulb."""
        wet_bulb = self.indoor_wet_bulb_C
        return None if wet_bulb is None else room_humidity(self.t_sink_C, wet_bulb)

    def target_cop(self) -> float:
        if self.cop is not None:
            return float(self.cop)
        if self.power_kW:
            return float(self.q_kW / self.power_kW)
        raise ValueError(f"point {self.id}: neither cop nor power_kW given")


@dataclass(frozen=True)
class Catalog:
    slug: str
    name: str
    manufacturer: str
    model_class: str
    refrigerant: str
    nominal_capacity_kW: float
    points: tuple[OperatingPoint, ...]
    source: dict[str, Any] = field(default_factory=dict)
    published_inputs: dict[str, Any] = field(default_factory=dict)
    cop_definition: str = ""
    notes: str = ""
    #: Test standard the published grid was rated under (see RATING_STANDARDS).
    rating_standard: str = "unknown"
    #: ``adopted`` or ``hold`` (see CATALOG_STATUSES); ``hold_reason`` says why.
    status: str = "adopted"
    hold_reason: str = ""

    def __post_init__(self) -> None:
        if self.model_class not in ("ASHP", "ASHPB"):
            raise ValueError(f"{self.slug}: model_class must be ASHP or ASHPB")
        if self.rating_standard not in RATING_STANDARDS:
            raise ValueError(f"{self.slug}: rating_standard must be one of {sorted(RATING_STANDARDS)}")
        if self.status not in CATALOG_STATUSES:
            raise ValueError(f"{self.slug}: status must be one of {sorted(CATALOG_STATUSES)}")
        if self.status == "hold" and not self.hold_reason:
            raise ValueError(f"{self.slug}: a held catalogue must say why (hold_reason)")
        unknown = set(self.published_inputs) - ALLOWED_PUBLISHED_INPUTS
        if unknown:
            raise ValueError(
                f"{self.slug}: published_inputs may only carry manufacturer "
                f"specifications {sorted(ALLOWED_PUBLISHED_INPUTS)}; got {sorted(unknown)}. "
                "A tuned coefficient does not belong in a validation catalogue."
            )
        kind = self.published_inputs.get("compressor_type")
        if kind is not None and kind not in PUBLISHED_COMPRESSOR_TYPES:
            raise ValueError(
                f"{self.slug}: compressor_type must be one of {sorted(PUBLISHED_COMPRESSOR_TYPES)}; got {kind!r}"
            )
        injection = self.published_inputs.get("injection")
        if injection is not None and injection not in INJECTION_KINDS:
            raise ValueError(f"{self.slug}: injection must be one of {sorted(INJECTION_KINDS)}; got {injection!r}")
        if self.model_class == "ASHP":
            unstated = [p.id for p in self.points if p.mode == "cooling" and p.indoor_wet_bulb_C is None]
            if unstated:
                raise ValueError(
                    f"{self.slug}: cooling points {unstated} state no indoor wet bulb. The indoor coil condenses "
                    'water out of the room air, so the note must give it as printed ("WB 19 C, SHR 0.82"); the '
                    "library's default humidity is not used for a published row."
                )

    @property
    def injected(self) -> bool | None:
        """Whether the published circuit injects vapour; ``None`` when not published."""
        injection = self.published_inputs.get("injection")
        return None if injection is None else injection != "none"


def load(path: Path) -> Catalog:
    import yaml

    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    points = tuple(OperatingPoint(**p) for p in raw.pop("points"))
    return Catalog(points=points, **raw)


def load_all(slug: str | None = None, *, include_hold: bool = True) -> list[Catalog]:
    paths = sorted(CATALOG_DIR.glob("*.yaml"))
    if slug:
        paths = [p for p in paths if p.stem == slug]
        if not paths:
            available = ", ".join(sorted(p.stem for p in CATALOG_DIR.glob("*.yaml")))
            raise SystemExit(f"no catalogue {slug!r}; available: {available or '(none)'}")
    catalogs = [load(p) for p in paths]
    if not include_hold:
        catalogs = [c for c in catalogs if c.status == "adopted"]
    return catalogs
