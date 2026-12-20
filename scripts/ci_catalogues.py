"""Rerun the published catalogue checks and retain every result and difference."""

import argparse
import platform
from importlib.metadata import version
from pathlib import Path

import pandas as pd


def reproduce(out: Path, baseline: Path | None) -> int:
    """Write catalogue reruns and return 1 if any differ from a reference."""
    from tests.test_validation_results_current import _committed, _mismatches, _rerun, _slugs

    slugs = _slugs()
    if not slugs:
        raise ValueError("No catalogues found")
    out.mkdir(parents=True, exist_ok=True)
    versions = ", ".join(f"{name} {version(name)}" for name in ("CoolProp", "numpy", "scipy", "pandas"))
    print(f"### {out.name} on Python {platform.python_version()} with {versions}\n", flush=True)
    differences = {"published": 0}
    if baseline is not None:
        differences["locked"] = 0
    points = 0
    for slug in slugs:
        fresh = _rerun(slug)
        if fresh.empty:
            raise ValueError(f"{slug}: empty reproduction")
        points += len(fresh)
        fresh.to_csv(out / f"{slug}.csv", index=False)
        references = {"published": _committed(slug)}
        if baseline is not None:
            references["locked"] = pd.read_csv(baseline / f"{slug}.csv")
        for name, reference in references.items():
            found = _mismatches(fresh, reference, slug)
            if found:
                differences[name] += len(found)
                print(f"- {slug} vs {name}: {len(found)} differences. First: {found[0]}", flush=True)
                (out / f"{slug}-vs-{name}.txt").write_text("\n".join(found) + "\n", encoding="utf-8")
    totals = ", ".join(f"{count} vs {name}" for name, count in differences.items())
    print(f"\n{len(slugs)} catalogues, {points} points. Differences: {totals}.\n")
    return int(any(differences.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    raise SystemExit(reproduce(args.out, args.baseline))
