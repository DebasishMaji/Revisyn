import runpy
from pathlib import Path

import pytest

from revisyn import MemoryStore, RevisionConflict, UnsupportedMemory

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "versioned_ingestion.py"
ingestion = runpy.run_path(str(EXAMPLE))
SourceEvent = ingestion["SourceEvent"]
stage, commit, demonstrate = ingestion["stage"], ingestion["commit"], ingestion["demonstrate"]


def test_duplicate_or_out_of_order_events_do_not_replace_a_supported_plan(tmp_path: Path) -> None:
    with MemoryStore(tmp_path / "memory.db", namespace="synthetic-ingestion") as store:
        update = stage(store, SourceEvent(2, "team-B"))
        assert update is not None
        owner = commit(store, update)
        plan = store.derive("plan", "team-B", supports=((owner.ref,),), rule="route/1").memory
        before = store.memories(include_history=True)
        assert stage(store, SourceEvent(2, "team-B")) is None
        assert stage(store, SourceEvent(1, "team-A")) is None
        with pytest.raises(ValueError, match="conflicting content"):
            stage(store, SourceEvent(2, "different-owner"))
        assert store.memories(include_history=True) == before
        assert store.recall("plan").ref == plan.ref


def test_two_staged_writers_must_reconsider_a_stale_replacement(tmp_path: Path) -> None:
    path = tmp_path / "memory.db"
    with MemoryStore(path, namespace="synthetic-ingestion") as first:
        initial = stage(first, SourceEvent(1, "team-A"))
        assert initial is not None
        owner = commit(first, initial)
        first.derive("plan", "team-A", supports=((owner.ref,),), rule="route/1")
        with MemoryStore(path, namespace=first.namespace) as second:
            winning = stage(first, SourceEvent(2, "team-B"))
            stale = stage(second, SourceEvent(2, "team-B"))
            assert winning is not None and stale is not None
            replacement = commit(first, winning)
            with pytest.raises(RevisionConflict):
                commit(second, stale)
            assert second.recall("owner").ref == replacement.ref
            assert stage(second, stale.event) is None
            with pytest.raises(UnsupportedMemory):
                first.recall("plan")
            assert first.get(owner.ref).content == owner.content


def test_stream_walkthrough_explicitly_rebuilds_and_retains_omitted_dependency(
    tmp_path: Path,
) -> None:
    assert demonstrate(tmp_path) == {
        "stale_writer": "RevisionConflict",
        "source_policy_after_reread": "accepted_newer_version_3",
        "duplicate_and_older": "no_new_revision",
        "rebuilt_plan": "team-C",
        "omitted_dependency": "supported_but_stale",
    }
