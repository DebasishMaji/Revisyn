import runpy
from pathlib import Path

import pytest

from revisyn import MemoryStore, State, UnsupportedMemory

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "policy_revocation.py"
policy = runpy.run_path(str(EXAMPLE))
PolicyTable, demonstrate = policy["PolicyTable"], policy["demonstrate"]


@pytest.mark.parametrize(
    ("role", "policy", "emergency_role", "emergency_policy", "primary", "alternative"),
    [
        (True, True, False, False, True, True),
        (True, False, True, True, False, True),
        (True, False, False, True, False, False),
        (False, True, True, False, False, False),
    ],
)
def test_independent_policy_table_requires_a_complete_application_proof(
    role: bool,
    policy: bool,
    emergency_role: bool,
    emergency_policy: bool,
    primary: bool,
    alternative: bool,
) -> None:
    table = PolicyTable(role, policy, emergency_role, emergency_policy)
    assert table.allows() is primary
    assert table.allows(alternatives=True) is alternative


def test_revocation_rebuild_and_omitted_dependency_have_distinct_decisions(tmp_path: Path) -> None:
    assert demonstrate(tmp_path) == {
        "primary_after_revocation": "blocked",
        "alternative_after_revocation": "allow",
        "omitted_dependency": "supported_but_not_authorized",
        "alternative_after_role_revocation": "blocked",
        "explicit_rebuild": "allow",
        "unrelated_branch": "supported",
    }
    with MemoryStore(tmp_path / "memory.db", namespace="synthetic-review", read_only=True) as store:
        current = store.recall("primary-plan")
        original = next(
            memory
            for memory in store.memories(include_history=True)
            if memory.key == "primary-plan" and memory.ref != current.ref
        )
        assert original.state is State.SUPERSEDED
        assert original.content == current.content == "allow"
        assert original.supports != current.supports
        with pytest.raises(UnsupportedMemory):
            store.recall("alternative-plan")
        assert store.recall("omitted-policy").content == "allow"
