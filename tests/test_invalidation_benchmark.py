import runpy
from pathlib import Path

import pytest

from revisyn import State

example = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "examples/benchmark_invalidation.py")
)


@pytest.mark.parametrize(
    "shape,invalid,preserved",
    [
        ("chain", {3, 4, 5, 6, 7, 8}, 0),
        ("diamonds", {3, 4, 5, 6, 7, 8}, 0),
        ("alternatives", {3, 4, 6, 7}, 2),
    ],
)
def test_retraction_matches_hand_worked_graph(tmp_path, shape, invalid, preserved):
    spec = example["graph"](shape, 9)
    if shape != "chain":
        assert spec[5][0] == (3, 4)
        assert spec[6] == spec[7] == (((5 if shape == "diamonds" else 0),),)
    expected = [State.INVALIDATED if i in invalid else State.SUPPORTED for i in range(9)]
    expected[0] = State.RETRACTED
    assert example["recompute"](spec) == expected
    result = example["measure"](spec, tmp_path / "bench.db", "sample")
    assert (result["invalidated"], result["preserved"], result["rechecked"]) == (
        len(invalid),
        preserved,
        len(invalid) + preserved,
    )
