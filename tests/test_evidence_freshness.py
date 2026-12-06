import runpy
from pathlib import Path

import pytest

from revisyn import MemoryStore, State, UnsupportedMemory

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "evidence_freshness.py"
freshness = runpy.run_path(str(EXAMPLE))
AcceptedObservation, FreshnessGate = freshness["AcceptedObservation"], freshness["FreshnessGate"]
demonstrate = freshness["demonstrate"]


def test_expiry_boundary_and_duplicate_or_failed_refresh_do_not_extend_validity(
    tmp_path: Path,
) -> None:
    now = [100]
    with MemoryStore(tmp_path / "memory.db", namespace="synthetic-freshness") as store:
        gate = FreshnessGate(store, lambda: now[0], budget=10)
        event = AcceptedObservation(1, 100, "route-A")
        evidence = gate.refresh(event)
        plan = gate.rebuild_plan()
        now[0] = 109
        assert gate.refresh(event).ref == evidence.ref
        assert gate.recall_plan().ref == plan.ref
        now[0] = 110
        with pytest.raises(ConnectionError):
            gate.refresh(None)
        with pytest.raises(UnsupportedMemory):
            gate.refresh(event)
        with pytest.raises(UnsupportedMemory):
            gate.recall_plan()
        assert store.get(evidence.ref).state is State.RETRACTED
        now[0] = 111
        replacement = gate.refresh(AcceptedObservation(2, 111, "route-B"))
        with pytest.raises(UnsupportedMemory):
            gate.recall_plan()
        rebuilt = gate.rebuild_plan()
        assert rebuilt.supports == ((replacement.ref,),)
        assert gate.recall_plan().ref == rebuilt.ref
        assert store.get(plan.ref).supports == ((evidence.ref,),)


def test_backward_clock_fails_closed_and_recovery_requires_new_observation(tmp_path: Path) -> None:
    now = [100]
    with MemoryStore(tmp_path / "memory.db", namespace="synthetic-freshness") as store:
        gate = FreshnessGate(store, lambda: now[0], budget=10)
        event = AcceptedObservation(1, 100, "route-A")
        evidence = gate.refresh(event)
        gate.rebuild_plan()
        now[0] = 105
        saved = gate.recall_plan()
        now[0] = 104
        with pytest.raises(ValueError, match="backward"):
            gate.recall_plan()
        assert store.get(evidence.ref).state is State.RETRACTED
        now[0] = 105
        with pytest.raises(UnsupportedMemory):
            gate.refresh(event)
        gate.refresh(AcceptedObservation(2, 105, "route-B"))
        gate.rebuild_plan()
        assert gate.recall_plan().content == "route-B"
        now[0] = 115
        with pytest.raises(UnsupportedMemory):
            gate.recall_plan()
        assert saved.content == "route-A"


def test_expiry_does_not_retract_already_unsupported_evidence_twice(tmp_path: Path) -> None:
    now = [100]
    with MemoryStore(tmp_path / "memory.db", namespace="synthetic-freshness") as store:
        gate = FreshnessGate(store, lambda: now[0], budget=10)
        evidence = gate.refresh(AcceptedObservation(1, 100, "route-A"))
        gate.rebuild_plan()
        store.retract(evidence.ref, reason="Independent source withdrawal.")
        before = store.history(evidence.ref)
        now[0] = 110
        with pytest.raises(UnsupportedMemory):
            gate.recall_plan()
        assert store.history(evidence.ref) == before


def test_future_or_retimed_duplicate_observations_cannot_refresh_evidence(tmp_path: Path) -> None:
    with MemoryStore(tmp_path / "memory.db", namespace="synthetic-freshness") as store:
        gate = FreshnessGate(store, lambda: 100, budget=10)
        evidence = gate.refresh(AcceptedObservation(1, 100, "route-A"))
        with pytest.raises(ValueError, match="Duplicate version"):
            gate.refresh(AcceptedObservation(1, 101, "route-A"))
        with pytest.raises(ValueError, match="future-dated"):
            gate.refresh(AcceptedObservation(2, 101, "route-B"))
        assert store.recall("evidence").ref == evidence.ref


def test_offline_freshness_walkthrough_preserves_an_independent_branch(tmp_path: Path) -> None:
    assert demonstrate(tmp_path) == {
        "expired_plan": "blocked",
        "failed_refresh": "no_extension",
        "explicit_rebuild": "route-B",
    }
