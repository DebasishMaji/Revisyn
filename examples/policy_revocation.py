"""Run with: uv run python examples/policy_revocation.py"""

import json
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from revisyn import MemoryStore, State, UnsupportedMemory


@dataclass(frozen=True)
class PolicyTable:
    role_bound: bool
    policy_allows: bool
    emergency_bound: bool = False
    emergency_allows: bool = False

    def allows(self, *, alternatives: bool = False) -> bool:
        primary = self.role_bound and self.policy_allows
        emergency = self.emergency_bound and self.emergency_allows
        return primary or (alternatives and emergency)


def demonstrate(directory: Path) -> dict[str, str]:
    report: dict[str, str] = {}
    with MemoryStore(directory / "memory.db", namespace="synthetic-review") as store:
        role = store.observe("role", True, source="role-table/1").memory
        policy = store.observe("policy", True, source="policy-table/1").memory
        emergency_role = store.observe("emergency-role", True, source="role-table/1").memory
        emergency_policy = store.observe("emergency-policy", True, source="policy-table/1").memory
        unrelated = store.observe("documentation", "unchanged", source="manual/1").memory
        primary = store.derive(
            "primary-plan", "allow", supports=((role.ref, policy.ref),), rule="review/1"
        ).memory
        alternative = store.derive(
            "alternative-plan",
            "allow",
            supports=((role.ref, policy.ref), (emergency_role.ref, emergency_policy.ref)),
            rule="review-with-alternative/1",
        ).memory
        incomplete = store.derive(
            "omitted-policy", "allow", supports=((role.ref,),), rule="review/1"
        ).memory
        assert PolicyTable(True, True, True, True).allows()

        revoked = store.observe("policy", False, source="policy-table/2", replaces=policy.ref)
        assert revoked.invalidated == (primary.ref,)
        assert alternative.ref in revoked.preserved
        assert unrelated.ref not in revoked.rechecked
        table = PolicyTable(True, False, True, True)
        assert not table.allows() and table.allows(alternatives=True)
        try:
            store.recall("primary-plan")
        except UnsupportedMemory:
            report["primary_after_revocation"] = "blocked"
        else:
            raise AssertionError("The primary proof used the revoked policy.")
        assert store.recall("alternative-plan").ref == alternative.ref
        report["alternative_after_revocation"] = "allow"
        assert store.recall("omitted-policy").ref == incomplete.ref
        assert incomplete.content == "allow" and not table.allows()
        report["omitted_dependency"] = "supported_but_not_authorized"

        withdrawn = store.retract(emergency_role.ref, reason="Synthetic emergency role revoked.")
        assert withdrawn.invalidated == (alternative.ref,)
        assert not PolicyTable(True, False, False, True).allows(alternatives=True)
        with_no_alternative = store.get(alternative.ref)
        assert with_no_alternative.state is State.INVALIDATED
        report["alternative_after_role_revocation"] = "blocked"

        restored = store.observe(
            "policy", True, source="policy-table/3", replaces=revoked.memory.ref
        ).memory
        assert store.get(primary.ref).state is State.INVALIDATED
        assert PolicyTable(True, True).allows()
        rebuilt = store.derive(
            "primary-plan",
            "allow",
            supports=((role.ref, restored.ref),),
            rule="review/1",
            replaces=primary.ref,
        ).memory
        assert store.recall("primary-plan", expected_ref=rebuilt.ref).ref == rebuilt.ref
        assert store.get(primary.ref).content == "allow"
        assert store.get(primary.ref).supports == (tuple(sorted((role.ref, policy.ref))),)
        assert store.recall("documentation").ref == unrelated.ref
        report["explicit_rebuild"] = "allow"
        report["unrelated_branch"] = "supported"
    return report


if __name__ == "__main__":
    with TemporaryDirectory(prefix="revisyn-policy-") as directory:
        print(json.dumps(demonstrate(Path(directory)), sort_keys=True))
