"""Scripts under ``validation/`` on a fresh clone, where their untracked inputs are absent (#398)."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import pytest  # noqa: E402
from validation.auxiliary_power import pto_proxy  # noqa: E402
from validation.extraction import keymark_declared  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
TABLES = ("keymark_pto_air_to_air.csv", "keymark_pto_air_to_water.csv")


def _hplib_file(path: Path, system_type: str) -> None:
    """One certificate in the hplib export's long format, with the fields the extraction needs."""
    rows = [
        ("Manufacturer", "Maker"),
        ("Type", system_type),
        ("title", "Outdoor 35 + Indoor 35"),
        ("EN14825_024", "12"),
        ("EN14511_2_005", "3.5"),
    ]
    lines = ["varName,value,temperature,climate"] + [f"{name},{value},," for name, value in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


@pytest.mark.parametrize(
    ("certificates", "found"),
    [
        pytest.param(None, (0, 0), id="no folder"),
        pytest.param((), (0, 0), id="empty folder"),
        pytest.param(("Outdoor Air/Water",), (0, 1), id="no air-to-air record"),
        pytest.param(("Outdoor Air/Air",), (1, 0), id="no air-to-water record"),
    ],
)
def test_pto_extraction_without_records_keeps_the_committed_tables(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, certificates: tuple[str, ...] | None, found: tuple[int, int]
) -> None:
    hplib = tmp_path / "hplib"
    if certificates is not None:
        hplib.mkdir()
        for i, system_type in enumerate(certificates):
            _hplib_file(hplib / f"{i}.csv", system_type)
    data = tmp_path / "data"
    data.mkdir()
    for name in TABLES:
        shutil.copy(pto_proxy.DATA_DIR / name, data / name)
    before = {name: (data / name).read_bytes() for name in TABLES}
    monkeypatch.setattr(pto_proxy, "HPLIB", hplib)
    monkeypatch.setattr(pto_proxy, "DATA_DIR", data)

    with pytest.raises(FileNotFoundError) as raised:
        pto_proxy.extract()

    assert {name: (data / name).read_bytes() for name in TABLES} == before
    message = str(raised.value)
    assert f"{found[0]} air-to-air and {found[1]} air-to-water models" in message
    assert f"into {hplib}" in message
    assert "github.com/FZJ-IEK3-VSA/hplib" in message
    assert "--only fit fig" in message


def test_pto_extraction_with_both_populations_writes_both_tables(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hplib = tmp_path / "hplib"
    hplib.mkdir()
    _hplib_file(hplib / "a2a.csv", "Outdoor Air/Air")
    _hplib_file(hplib / "a2w.csv", "Outdoor Air/Water")
    data = tmp_path / "data"
    monkeypatch.setattr(pto_proxy, "HPLIB", hplib)
    monkeypatch.setattr(pto_proxy, "DATA_DIR", data)

    pto_proxy.extract()

    for name in TABLES:
        assert len((data / name).read_text(encoding="utf-8").splitlines()) == 2, name


def test_the_fan_model_study_is_a_record_of_a_removed_script() -> None:
    results = REPO_ROOT / "validation" / "results" / "fan_model_sensitivity_once"
    commits = set()
    for name in ("provenance.json", "run_manifest.json"):
        record = json.loads((results / name).read_text(encoding="utf-8"))
        assert not (REPO_ROOT / record["script"]).exists(), name
        commits.add(record["script_at_commit"])
    assert len(commits) == 1
    assert re.fullmatch("[0-9a-f]{40}", commits.pop())


def test_the_lg_catalogue_path_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    from validation.lg_kssjb481a_255 import unit

    monkeypatch.delenv("LG_KSSJB481A_CATALOG", raising=False)
    with pytest.raises(FileNotFoundError, match="LG_KSSJB481A_CATALOG"):
        unit.load_catalogue()


def test_the_lg_catalogue_is_read_from_the_named_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from validation.lg_kssjb481a_255 import unit

    monkeypatch.setenv("LG_KSSJB481A_CATALOG", str(tmp_path / "catalogue.csv"))
    assert unit.catalogue_csv() == tmp_path / "catalogue.csv"


def test_the_lg_figures_are_drawn_from_the_committed_results(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # No catalogue: the figures read results/ only.
    monkeypatch.delenv("LG_KSSJB481A_CATALOG", raising=False)
    from validation.lg_kssjb481a_255 import figures

    # A copy, so that the committed figures are not overwritten.
    results = tmp_path / "validation" / "lg" / "results"
    results.mkdir(parents=True)
    for name in ("points.csv", "head.json"):
        shutil.copy(figures.OUT / name, results / name)
    monkeypatch.setattr(figures, "OUT", results)
    monkeypatch.setattr(figures, "FIG", results / "figures")
    # One of the three fits: each draws the same five figures, and a map takes a while.
    monkeypatch.setattr(figures, "FITS", {"head": figures.FITS["head"]})

    fitted = []
    draw = figures.plot_compressor_map

    def record(before, after, **kwargs):
        fitted.append(after)
        return draw(before, after, **kwargs)

    monkeypatch.setattr(figures, "plot_compressor_map", record)

    figures.main()

    chosen = json.loads((results / "head.json").read_text(encoding="utf-8"))["chosen_params"]
    assert [s.k_ov for s in fitted] == [chosen["kappa_ov"]]
    expected = {"head_map.png", "head_stages.png"} | {f"head_parity_{segment}.png" for segment in figures.SEGMENTS}
    assert {path.name for path in (results / "figures").iterdir()} == expected


def _declared_file(path: Path, system_type: str) -> None:
    """One certificate that declares the four EN 14825 points of the low-temperature application."""
    lines = ["varName,value,temperature,climate", "Manufacturer,Maker,,", f"Type,{system_type},,"]
    lines.append(f"title,{path.stem},,")
    for p_code, cop_code, _, _ in keymark_declared.POINTS.values():
        lines += [f"{p_code},5,4,3", f"{cop_code},4,4,3"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_the_air_to_water_population_is_outdoor_air_units_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every other type declares the same codes, at a source that is not the outdoor air (#411)."""
    types = (
        "Outdoor Air/Water",
        "Brine/Water",
        "Brine/Water and Water/Water",
        "Water/Water",
        "Exhaust Air/Water",
        "Hybrid Air/Water",
    )
    for i, system_type in enumerate(types):
        _declared_file(tmp_path / f"unit{i}.csv", system_type)
    monkeypatch.setattr(keymark_declared, "CSV_DIR", tmp_path)

    assert keymark_declared.build().title.tolist() == ["unit0"]
