import json
from pathlib import Path

import pytest
from gametool.cli import main
from gametool.features.treasure_hunt.solver import Piece, solve
from gametool.features.treasure_hunt.stages import STAGES

# Counts from the public Tatadex solver, including every stage/set on an unopened board.
CASES = json.loads(
    (Path(__file__).parent / "fixtures" / "treasure_hunt_tatadex.json").read_text(),
)


@pytest.mark.parametrize(
    "case",
    CASES,
    ids=[f"stage-{case['stage']}-set-{case['set']}-case-{i}" for i, case in enumerate(CASES)],
)
def test_matches_tatadex(case):
    stage = STAGES[case["stage"] - 1]
    assert (stage.size, stage.cost) == (case["size"], case["cost"])
    cells = ["unknown"] * stage.size**2
    for index, state in case["marked"].items():
        cells[int(index)] = state
    result = solve(
        stage.size,
        stage.sets[case["set"] - 1],
        cells,
        [Piece(*item) for item in case["fixed"]],
    )
    assert result.total == case["total"]
    assert result.counts == tuple(case["counts"])


def test_treasure_hunt_cli(capsys, monkeypatch):
    monkeypatch.setattr("gametool.cli.run_startup_gate", lambda: True)
    assert main(["treasure-hunt", "--stage", "1", "--set", "2"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["total"] == 39979
    assert result["probabilities"][12] == pytest.approx(0.3619, abs=0.00005)
