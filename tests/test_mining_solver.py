import json
from pathlib import Path

from sc_signature.mining_solver import SolverInput, evaluate, solve


ROOT = Path(__file__).resolve().parents[1]


def test_shared_vectors_match_python_equation():
    vectors = json.loads((ROOT / "shared/scmdb/live/mining_solver_vectors.json").read_text())["cases"]
    globals_ = {"ship": {"decayPerMass": 0.2}}
    for case in vectors:
        actual = evaluate({"power": case["power"], "resistanceFactor": case["resistanceFactor"]},
                          SolverInput(case["mass"], case["resistancePct"]), globals_)
        assert actual["possible"] is case["possible"]
        assert actual["powerNeeded"] == case["powerNeeded"]
        assert actual["effectiveResistancePct"] == case["effectiveResistancePct"]


def test_solver_never_guesses_a_missing_mass_and_has_viable_loadouts():
    equipment = json.loads((ROOT / "shared/scmdb/live/equipment.json").read_text())
    assert solve(equipment, SolverInput(None, 20.0))[0]["possible"] is None
    recipes = solve(equipment, SolverInput(1000.0, 10.0))
    assert recipes and recipes[0]["possible"] is True
