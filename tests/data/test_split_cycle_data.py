"""Check the browser's per-fluid data against the single grid cached by CI."""

import json
import random
from pathlib import Path

import pytest
from scripts.data import gen_refrigerant_data as generator
from scripts.data.split_cycle_data import split_cycle_data


@pytest.mark.parametrize("profile", ["ci", "full"])
def test_split_preserves_states_and_missing_combinations(tmp_path: Path, profile: str) -> None:
    """A lookup key must still select exactly its source fluid and state in either profile."""
    params = dict(generator.profile_param_axes(profile))
    fluids = [str(fluid) for fluid in params["refrigerant"]]
    rng = random.Random(368)
    states = {}
    for index in range(len(fluids)):
        for _ in range(25):
            key = [index] + [rng.randrange(len(axis)) for name, axis in params.items() if name != "refrigerant"]
            states["_".join(map(str, key))] = [[rng.random() for _ in range(4)] for _ in range(7)]
    saturation = {fluid: {"T": [rng.random()]} for fluid in fluids}
    grid = {
        "params": params,
        "meta": {"profile": profile, "key_axes": list(params)},
        "saturation": saturation,
        "states": states,
    }
    source = tmp_path / "cycle_data.json"
    original = json.dumps(grid)
    source.write_text(original, encoding="utf-8")

    split_cycle_data(source)

    assert source.read_text(encoding="utf-8") == original
    index_data = json.loads((tmp_path / "cycle/index.json").read_text(encoding="utf-8"))
    assert index_data["params"] == params
    assert index_data["meta"] == grid["meta"]
    assert "states" not in index_data and "saturation" not in index_data
    recovered = {}
    for index, fluid in enumerate(fluids):
        part = json.loads((tmp_path / f"cycle/{fluid}.json").read_text(encoding="utf-8"))
        assert part["grid"] == index_data["grid"]
        assert part["refrigerant"] == fluid
        assert part["saturation"] == saturation[fluid]
        assert all(key.split("_")[0] == str(index) for key in part["states"])
        recovered.update(part["states"])
    assert recovered == states
