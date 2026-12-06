"""Offline source-version policy; no authenticated upstream or crash checkpoint."""

import json
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from revisyn import Memory, MemoryNotFound, MemoryRef, MemoryStore, RevisionConflict


@dataclass(frozen=True)
class SourceEvent:
    version: int
    owner: str

    def __post_init__(self) -> None:
        if type(self.version) is not int or self.version <= 0:
            raise ValueError("Synthetic source versions must be positive integers.")
        if not isinstance(self.owner, str) or not self.owner.strip():
            raise ValueError("A synthetic owner must be a nonempty string.")


@dataclass(frozen=True)
class StagedUpdate:
    event: SourceEvent
    expected_ref: MemoryRef | None


def read_event(memory: Memory) -> SourceEvent:
    content = memory.content
    if not isinstance(content, dict) or set(content) != {"source_version", "owner"}:
        raise ValueError("Unexpected application-owned evidence shape.")
    version, owner = content["source_version"], content["owner"]
    if type(version) is not int or not isinstance(owner, str):
        raise ValueError("Invalid synthetic source fields.")
    return SourceEvent(version, owner)


def stage(store: MemoryStore, event: SourceEvent) -> StagedUpdate | None:
    try:
        current = store.inspect_current("owner")
    except MemoryNotFound:
        return StagedUpdate(event, None)
    accepted = read_event(current)
    if event.version < accepted.version:
        return None
    if event.version == accepted.version:
        if event != accepted:
            raise ValueError("Same source version has conflicting content.")
        return None
    return StagedUpdate(event, current.ref)


def commit(store: MemoryStore, update: StagedUpdate) -> Memory:
    event = update.event
    return store.observe(
        "owner",
        {"source_version": event.version, "owner": event.owner},
        source=f"synthetic-catalog/{event.version}",
        replaces=update.expected_ref,
    ).memory


def demonstrate(directory: Path) -> dict[str, str]:
    path = directory / "memory.db"
    with MemoryStore(path, namespace="synthetic-ingestion") as first:
        initial = stage(first, SourceEvent(1, "team-A"))
        assert initial is not None
        owner = commit(first, initial)
        static = first.observe("routing-rule", "ask-owner", source="rule/1").memory
        plan = first.derive(
            "plan", "team-A", supports=((owner.ref, static.ref),), rule="route/1"
        ).memory
        incomplete = first.derive(
            "omitted-owner", "team-A", supports=((static.ref,),), rule="route/1"
        ).memory
        with MemoryStore(path, namespace=first.namespace, require_existing=True) as second:
            winner = stage(first, SourceEvent(2, "team-B"))
            stale = stage(second, SourceEvent(3, "team-C"))
            assert winner is not None and stale is not None
            assert winner.expected_ref == stale.expected_ref == owner.ref
            commit(first, winner)
            try:
                commit(second, stale)
            except RevisionConflict:
                pass
            else:
                raise AssertionError("A stale writer overwrote the winner.")
            assert read_event(second.recall("owner")) == SourceEvent(2, "team-B")
            reconsidered = stage(second, stale.event)
            assert reconsidered is not None and reconsidered.expected_ref != stale.expected_ref
            accepted = commit(second, reconsidered)
            assert first.get(owner.ref).content == owner.content
            assert first.get(plan.ref).state.value == "invalidated"
            rebuilt = first.derive(
                "plan",
                read_event(accepted).owner,
                supports=((accepted.ref, static.ref),),
                rule="route/1",
                replaces=plan.ref,
            ).memory
            before = first.memories(include_history=True)
            assert stage(second, SourceEvent(3, "team-C")) is None
            assert stage(second, SourceEvent(2, "team-B")) is None
            assert first.memories(include_history=True) == before
            assert first.recall("plan").ref == rebuilt.ref
            assert first.recall("omitted-owner").ref == incomplete.ref
            assert incomplete.content != read_event(first.recall("owner")).owner
    return {
        "stale_writer": "RevisionConflict",
        "source_policy_after_reread": "accepted_newer_version_3",
        "duplicate_and_older": "no_new_revision",
        "rebuilt_plan": "team-C",
        "omitted_dependency": "supported_but_stale",
    }


if __name__ == "__main__":
    with TemporaryDirectory(prefix="revisyn-ingestion-") as directory:
        print(json.dumps(demonstrate(Path(directory)), sort_keys=True))
