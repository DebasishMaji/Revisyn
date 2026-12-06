"""An application-owned freshness gate with an injected synthetic integer clock."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from revisyn import Memory, MemoryNotFound, MemoryStore, State


@dataclass(frozen=True)
class AcceptedObservation:
    version: int
    observed_at: int
    value: str

    def __post_init__(self) -> None:
        if type(self.version) is not int or self.version <= 0:
            raise ValueError("Observation version must be a positive integer.")
        if type(self.observed_at) is not int or self.observed_at < 0:
            raise ValueError("Observation time must be a nonnegative integer.")
        if not isinstance(self.value, str) or not self.value.strip():
            raise ValueError("Observation value must be a nonempty string.")


class FreshnessGate:
    def __init__(self, store: MemoryStore, clock: Callable[[], int], *, budget: int) -> None:
        if type(budget) is not int or budget <= 0:
            raise ValueError("Freshness budget must be a positive integer.")
        self.store, self.clock, self.budget = store, clock, budget
        self.last_now: int | None = None
        self.accepted: AcceptedObservation | None = None
        self.evidence: Memory | None = None

    def _withdraw(self, reason: str) -> None:
        if self.evidence is not None and self.store.get(self.evidence.ref).state is State.SUPPORTED:
            self.store.retract(self.evidence.ref, reason=reason)

    def _now(self) -> int:
        now = self.clock()
        if type(now) is not int or now < 0:
            raise ValueError("The injected clock must return nonnegative integer ticks.")
        if self.last_now is not None and now < self.last_now:
            self._withdraw("Application clock moved backward; freshness is not established.")
            raise ValueError("Clock moved backward.")
        self.last_now = now
        if self.accepted is not None and now >= self.accepted.observed_at + self.budget:
            self._withdraw("Application freshness budget expired.")
        return now

    def refresh(self, observation: AcceptedObservation | None) -> Memory:
        now = self._now()
        if observation is None:
            raise ConnectionError("Refresh returned no validated observation.")
        if self.accepted is not None:
            if observation.version == self.accepted.version:
                if observation != self.accepted:
                    raise ValueError("Duplicate version changed observation content or time.")
                assert self.evidence is not None
                return self.store.recall("evidence", expected_ref=self.evidence.ref)
            if observation.version < self.accepted.version:
                raise ValueError("Refresh is older than the accepted observation.")
            if observation.observed_at < self.accepted.observed_at:
                raise ValueError("A newer observation cannot move source time backward.")
        if not observation.observed_at <= now < observation.observed_at + self.budget:
            raise ValueError("Observation is future-dated or already expired.")
        evidence = self.store.observe(
            "evidence",
            {
                "version": observation.version,
                "observed_at": observation.observed_at,
                "value": observation.value,
            },
            source=f"synthetic-observation/{observation.version}",
            replaces=self.evidence.ref if self.evidence is not None else None,
        ).memory
        self.accepted, self.evidence = observation, evidence
        return evidence

    def current_evidence(self) -> Memory:
        self._now()
        if self.evidence is None:
            raise MemoryNotFound("No accepted observation.")
        return self.store.recall("evidence", expected_ref=self.evidence.ref)

    def rebuild_plan(self) -> Memory:
        evidence = self.current_evidence()
        try:
            old_plan = self.store.inspect_current("plan")
        except MemoryNotFound:
            old_plan = None
        assert self.accepted is not None
        return self.store.derive(
            "plan",
            self.accepted.value,
            supports=((evidence.ref,),),
            rule="freshness-plan/1",
            replaces=old_plan.ref if old_plan is not None else None,
        ).memory

    def recall_plan(self) -> Memory:
        evidence = self.current_evidence()
        plan = self.store.recall("plan")
        if plan.supports != ((evidence.ref,),):
            raise ValueError("The saved plan does not use the accepted evidence revision.")
        return plan


def demonstrate(directory: Path) -> dict[str, str]:
    from revisyn import UnsupportedMemory

    now = [100]
    with MemoryStore(directory / "memory.db", namespace="synthetic-freshness") as store:
        independent = store.observe("documentation", "unchanged", source="manual/1").memory
        gate = FreshnessGate(store, lambda: now[0], budget=10)
        original = AcceptedObservation(1, 100, "route-A")
        gate.refresh(original)
        saved = gate.rebuild_plan()
        now[0] = 109
        assert gate.recall_plan().ref == saved.ref
        now[0] = 110
        try:
            gate.refresh(None)
        except ConnectionError:
            pass
        else:
            raise AssertionError("Failed refresh was accepted.")
        try:
            gate.recall_plan()
        except UnsupportedMemory:
            pass
        else:
            raise AssertionError("Expired evidence authorized the old plan.")
        now[0] = 111
        gate.refresh(AcceptedObservation(2, 111, "route-B"))
        assert store.get(saved.ref).state is State.INVALIDATED
        rebuilt = gate.rebuild_plan()
        assert gate.recall_plan().ref == rebuilt.ref
        assert store.recall("documentation").ref == independent.ref
        assert saved.content == "route-A"
    return {
        "expired_plan": "blocked",
        "failed_refresh": "no_extension",
        "explicit_rebuild": "route-B",
    }


if __name__ == "__main__":
    with TemporaryDirectory(prefix="revisyn-freshness-") as directory:
        print(json.dumps(demonstrate(Path(directory)), sort_keys=True))
