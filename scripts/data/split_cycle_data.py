"""Publish an index and one browser asset per fluid from the cached cycle grid.

The grid remains the sole cache input for both profiles. Keep the original keys
so that the index and every fluid share exactly the solver's lookup convention.
"""

import argparse
import hashlib
import json
from pathlib import Path


def _publish(path: Path, payload: dict) -> None:
    """Write compact UTF-8 JSON beside its final path, then publish it atomically."""
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8"
    )
    temporary.replace(path)


def split_cycle_data(source: Path) -> None:
    """Split a generated grid into its sibling cycle/ directory, publishing the index last."""
    raw = source.read_bytes()
    data = json.loads(raw)
    grid = hashlib.sha256(raw).hexdigest()[:16]
    target = source.parent / "cycle"
    target.mkdir(exist_ok=True)
    for index, fluid in enumerate(data["params"]["refrigerant"]):
        if not fluid.isalnum():
            raise ValueError(f"Invalid cycle asset name {fluid!r}")
        prefix = f"{index}_"
        _publish(
            target / f"{fluid}.json",
            {
                "grid": grid,
                "refrigerant": fluid,
                "saturation": data["saturation"][fluid],
                "states": {key: points for key, points in data["states"].items() if key.startswith(prefix)},
            },
        )
    _publish(target / "index.json", {"grid": grid, "meta": data["meta"], "params": data["params"]})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    split_cycle_data(parser.parse_args().source)
