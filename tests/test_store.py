import random
import sqlite3
import stat
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest

from revisyn import (
    InvalidContent,
    InvalidSupport,
    KeyConflict,
    Kind,
    MemoryNotFound,
    MemoryRef,
    MemoryStore,
    NamespaceMismatch,
    RevisionConflict,
    SchemaError,
    SnapshotUsageError,
    State,
    StoreClosed,
    UnsupportedMemory,
    snapshot_database,
)


@pytest.fixture
def store(tmp_path: Path):
    with MemoryStore(tmp_path / "memory.sqlite3", namespace="deployment") as memory:
        yield memory


def fact(store: MemoryStore, key: str):
    return store.observe(key, {"value": key}, source=f"source/{key}").memory


def test_replacement_invalidates_the_transitive_plan_without_rewriting_its_proof(store):
    owner = fact(store, "owner")
    route = store.derive("route", "team-a", supports=((owner.ref,),), rule="routing/1").memory
    plan = store.derive("plan", "deploy-via-a", supports=((route.ref,),), rule="deploy/1").memory
    replacement = store.observe(
        "owner", "team-b", source="catalog/2", replaces=owner.ref, reason="Service transferred."
    )
    assert replacement.invalidated == (route.ref, plan.ref)
    assert store.recall("owner").ref == replacement.memory.ref
    assert store.get(owner.ref).state is State.SUPERSEDED
    assert store.get(owner.ref).superseded_by == replacement.memory.ref
    assert store.history(replacement.memory.ref)[0].caused_by == owner.ref
    assert store.get(route.ref).supports == ((owner.ref,),)
    assert store.get(route.ref).content == "team-a"
    with pytest.raises(UnsupportedMemory):
        store.recall("plan")


def test_alternative_proof_survives_and_stops_propagation(store):
    first, second = fact(store, "first"), fact(store, "second")
    shared = store.derive(
        "shared", "healthz", supports=((first.ref,), (second.ref,)), rule="endpoint/1"
    ).memory
    child = store.derive("child", "diagnose", supports=((shared.ref,),), rule="diagnose/1").memory
    change = store.retract(first.ref, reason="First source withdrawn.")
    assert change.invalidated == ()
    assert change.rechecked == change.preserved == (shared.ref,)
    assert child.ref not in change.rechecked
    assert store.recall("child").state is State.SUPPORTED
    explanation = store.explain(shared.ref)
    assert explanation.satisfied_supports == ((second.ref,),)
    final = store.retract(second.ref, reason="Last source withdrawn.")
    assert final.invalidated == (shared.ref, child.ref)


def test_conjunction_needs_every_premise(store):
    first, second = fact(store, "first"), fact(store, "second")
    child = store.derive(
        "child", "both-needed", supports=((first.ref, second.ref),), rule="both/1"
    ).memory
    assert store.retract(first.ref, reason="No longer true.").invalidated == (child.ref,)


def test_a_live_alternative_can_support_a_new_derivation_with_a_dead_alternative(store):
    old, live = fact(store, "old"), fact(store, "live")
    store.retract(old.ref, reason="Withdrawn evidence.")
    derived = store.derive("choice", 1, supports=((old.ref,), (live.ref,)), rule="choice/1").memory
    assert store.recall("choice") == derived
    assert store.explain(derived.ref).satisfied_supports == ((live.ref,),)


def test_diamond_is_rechecked_once_in_topological_order(store):
    root = fact(store, "root")
    left = store.derive("left", 1, supports=((root.ref,),), rule="left/1").memory
    right = store.derive("right", 2, supports=((root.ref,),), rule="right/1").memory
    bottom = store.derive("bottom", 3, supports=((left.ref, right.ref),), rule="join/1").memory
    change = store.retract(root.ref, reason="Retract shared premise.")
    assert change.invalidated == change.rechecked == (left.ref, right.ref, bottom.ref)


def test_recomputation_requires_a_new_derived_revision(store):
    root = fact(store, "root")
    old = store.derive("summary", "old", supports=((root.ref,),), rule="summarize/1").memory
    new_root = store.observe("root", "new", source="source/2", replaces=root.ref).memory
    assert store.get(old.ref).state is State.INVALIDATED
    new = store.derive(
        "summary", "new", supports=((new_root.ref,),), rule="summarize/2", replaces=old.ref
    ).memory
    assert store.recall("summary") == new
    assert store.get(old.ref).state is State.SUPERSEDED
    assert store.get(old.ref).superseded_by == new.ref


def test_new_observation_does_not_reactivate_old_derivations(store):
    root = fact(store, "root")
    derived = store.derive("plan", "old", supports=((root.ref,),), rule="plan/1").memory
    store.retract(root.ref, reason="Source withdrawn.")
    store.observe("root", root.content, source="source/2", replaces=root.ref)
    assert store.get(derived.ref).state is State.INVALIDATED
    with pytest.raises(UnsupportedMemory):
        store.recall("plan")


def test_revision_cannot_be_justified_by_the_version_it_supersedes(store):
    root = fact(store, "root")
    summary = store.derive("summary", 1, supports=((root.ref,),), rule="summary/1").memory
    before = store.memories(include_history=True)
    with pytest.raises(UnsupportedMemory, match="survives"):
        store.derive(
            "summary", 2, supports=((summary.ref,),), rule="summary/2", replaces=summary.ref
        )
    assert store.memories(include_history=True) == before
    assert store.recall("summary") == summary


def test_invalid_derived_creation_rolls_back_head_payload_and_events(store):
    root = fact(store, "root")
    store.retract(root.ref, reason="Unavailable evidence.")
    before = store.memories(include_history=True)
    with pytest.raises(UnsupportedMemory):
        store.derive("bad", "stale", supports=((root.ref,),), rule="bad/1")
    assert store.memories(include_history=True) == before
    with pytest.raises(MemoryNotFound):
        store.recall("bad")


def test_cascade_failure_rolls_back_the_entire_replacement(store, monkeypatch):
    root = fact(store, "root")
    child = store.derive("child", 1, supports=((root.ref,),), rule="child/1").memory
    before = store.memories(include_history=True)
    events = store.history(root.ref)
    original = store._event

    def injected(ref, state, *args, **kwargs):
        original(ref, state, *args, **kwargs)
        if state is State.INVALIDATED:
            raise RuntimeError("Injected cascade failure")

    monkeypatch.setattr(store, "_event", injected)
    with pytest.raises(RuntimeError, match="Injected cascade"):
        store.observe("root", 2, source="source/2", replaces=root.ref)
    assert store.memories(include_history=True) == before
    assert store.history(root.ref) == events
    assert store.recall("child").ref == child.ref


@pytest.mark.parametrize("failure_key", ["left", "bottom"])
def test_sqlite_full_during_cascade_rolls_back_proofs_heads_and_history(
    tmp_path, monkeypatch, failure_key
):
    path = tmp_path / "memory.sqlite3"
    with MemoryStore(path, namespace="deployment") as store:
        root, independent = fact(store, "root"), fact(store, "independent")
        left = store.derive("left", 1, supports=((root.ref,),), rule="left/1").memory
        right = store.derive("right", 2, supports=((root.ref,),), rule="right/1").memory
        bottom = store.derive("bottom", 3, supports=((left.ref, right.ref),), rule="join/1").memory
        alternative = store.derive(
            "alternative", 4, supports=((root.ref,), (independent.ref,)), rule="choice/1"
        ).memory
        unaffected = store.derive(
            "unaffected", 5, supports=((independent.ref,),), rule="independent/1"
        ).memory
        before = store.memories(include_history=True)
        histories = {memory.ref: store.history(memory.ref) for memory in before}

        def tables(memory):
            return {
                table: tuple(
                    tuple(row)
                    for row in memory._connection.execute(f"SELECT * FROM {table} ORDER BY rowid")
                )
                for table in ("memories", "heads", "supports", "events", "sqlite_sequence")
            }

        persisted = tables(store)
        db = store._connection
        original_limit = db.execute("PRAGMA max_page_count").fetchone()[0]
        page_size = db.execute("PRAGMA page_size").fetchone()[0]
        original_event = store._event
        attempts = []

        def exhaust_at_invalidation(ref, state, reason, now, **kwargs):
            if state is State.INVALIDATED and store._load(ref).key == failure_key:
                assert db.in_transaction
                assert store._head("root") != root.ref
                assert store._load(root.ref).state is State.SUPERSEDED
                assert store._load(left.ref).state is State.INVALIDATED
                if failure_key == "bottom":
                    assert store._load(right.ref).state is State.INVALIDATED
                pages = db.execute("PRAGMA page_count").fetchone()[0]
                assert pages * page_size <= 256 * 1024
                assert db.execute(f"PRAGMA max_page_count = {pages}").fetchone()[0] == pages
                attempts.append(ref)
                # A single event larger than the capped database must allocate new pages.
                reason = "x" * (page_size * (pages + 1))
            original_event(ref, state, reason, now, **kwargs)

        with monkeypatch.context() as faults:
            faults.setattr(store, "_event", exhaust_at_invalidation)
            try:
                with pytest.raises(sqlite3.OperationalError) as failure:
                    store.observe("root", "replacement", source="source/2", replaces=root.ref)
            finally:
                db.execute(f"PRAGMA max_page_count = {original_limit}")
        assert failure.value.sqlite_errorcode == sqlite3.SQLITE_FULL
        assert attempts == [left.ref if failure_key == "left" else bottom.ref]
        assert not db.in_transaction
        assert tables(store) == persisted
        assert store.memories(include_history=True) == before
        assert {memory.ref: store.history(memory.ref) for memory in before} == histories

    with MemoryStore(path, namespace="deployment", require_existing=True) as restarted:
        assert tables(restarted) == persisted
        assert restarted.memories(include_history=True) == before
        assert tuple(restarted.recall(memory.key) for memory in before) == before
        assert {memory.ref: restarted.history(memory.ref) for memory in before} == histories
        change = restarted.observe("root", "replacement", source="source/2", replaces=root.ref)
        assert change.invalidated == (left.ref, right.ref, bottom.ref)
        assert change.preserved == (alternative.ref,)
        assert restarted.recall("root") == change.memory
        assert restarted.get(root.ref).state is State.SUPERSEDED
        for memory in (left, right, bottom):
            assert restarted.get(memory.ref).state is State.INVALIDATED
            assert restarted.get(memory.ref).supports == memory.supports
            assert restarted.get(memory.ref).content == memory.content
            with pytest.raises(UnsupportedMemory):
                restarted.recall(memory.key)
        for memory in (independent, alternative, unaffected):
            assert restarted.recall(memory.key) == memory
            assert restarted.history(memory.ref) == histories[memory.ref]


def test_revision_preconditions_prevent_lost_updates_and_kind_changes(store):
    root = fact(store, "root")
    other = fact(store, "other")
    with pytest.raises(KeyConflict):
        fact(store, "root")
    with pytest.raises(RevisionConflict):
        store.observe("root", 2, source="v2", replaces=other.ref)
    with pytest.raises(RevisionConflict):
        store.derive("root", 2, supports=((other.ref,),), rule="v2", replaces=root.ref)
    store.observe("root", 2, source="v2", replaces=root.ref)
    with pytest.raises(RevisionConflict):
        store.observe("root", 3, source="v3", replaces=root.ref)
    with pytest.raises(RevisionConflict):
        store.retract(root.ref, reason="Stale writer.")
    assert store.recall("root").content == 2


def test_scoped_references_and_queries_do_not_cross_namespaces(tmp_path):
    path = tmp_path / "memory.sqlite3"
    with MemoryStore(path, namespace="a") as first, MemoryStore(path, namespace="b") as second:
        root = fact(first, "same-key")
        fact(second, "same-key")
        with pytest.raises(NamespaceMismatch):
            second.get(root.ref)
        with pytest.raises(NamespaceMismatch):
            second.derive("bad", 1, supports=((root.ref,),), rule="v1")
        with pytest.raises(MemoryNotFound):
            second.get(MemoryRef("b", root.ref.id))
        assert len(first.memories()) == len(second.memories()) == 1
        with pytest.raises(AttributeError):
            first.namespace = "b"


def test_references_from_another_database_do_not_alias_local_sequence_numbers(tmp_path):
    with MemoryStore(tmp_path / "a.sqlite3", namespace="same") as first:
        foreign = fact(first, "same")
    with MemoryStore(tmp_path / "b.sqlite3", namespace="same") as second:
        local = fact(second, "same")
        assert local.sequence == foreign.sequence
        with pytest.raises(MemoryNotFound):
            second.get(foreign.ref)


@pytest.mark.parametrize("include_history", ["false", "true", 0, 1, None])
def test_historical_memory_listing_requires_a_boolean_opt_in(store, include_history):
    original = fact(store, "owner")
    replacement = store.observe("owner", "new", source="catalog/2", replaces=original.ref).memory
    before = store.history(original.ref)
    with pytest.raises(TypeError, match="include_history must be a boolean"):
        store.memories(include_history=include_history)
    assert store.memories() == (replacement,)
    assert {memory.ref for memory in store.memories(include_history=True)} == {
        original.ref,
        replacement.ref,
    }
    assert store.history(original.ref) == before


def test_snapshots_and_json_payloads_are_detached_from_callers(store):
    content = {"items": [1, 0.125, {"active": True}]}
    root = store.observe("json", content, source="json/1").memory
    content["items"].append("caller mutation")
    read = root.content
    read["items"].append("snapshot mutation")
    assert store.recall("json").content == {"items": [1, 0.125, {"active": True}]}


def test_recall_can_require_the_exact_current_revision_even_for_identical_content(store):
    original = fact(store, "plan")
    assert store.recall("plan", expected_ref=original.ref) == original
    replacement = store.observe(
        "plan", original.content, source="source/2", replaces=original.ref
    ).memory
    assert store.recall("plan") == replacement
    events = store.history(replacement.ref)
    with pytest.raises(RevisionConflict, match="expected revision"):
        store.recall("plan", expected_ref=original.ref)
    assert store.recall("plan", expected_ref=replacement.ref) == replacement
    assert store.history(replacement.ref) == events
    store.retract(replacement.ref, reason="Plan withdrawn.")
    with pytest.raises(RevisionConflict):
        store.recall("plan", expected_ref=original.ref)
    with pytest.raises(UnsupportedMemory):
        store.recall("plan", expected_ref=replacement.ref)


def test_exact_recall_still_requires_support_and_matching_key(store):
    owner = fact(store, "owner")
    plan = store.derive("plan", "private plan", supports=((owner.ref,),), rule="plan/1").memory
    with pytest.raises(RevisionConflict):
        store.recall("owner", expected_ref=plan.ref)
    with pytest.raises(MemoryNotFound):
        store.recall("missing", expected_ref=plan.ref)
    store.retract(owner.ref, reason="Owner withdrawn.")
    with pytest.raises(UnsupportedMemory):
        store.recall("plan", expected_ref=plan.ref)
    with pytest.raises(UnsupportedMemory):
        store.recall("owner", expected_ref=owner.ref)


def test_exact_recall_rejects_foreign_or_untyped_references(store):
    original = fact(store, "plan")
    with pytest.raises(NamespaceMismatch):
        store.recall("plan", expected_ref=MemoryRef("foreign", original.ref.id))
    with pytest.raises(TypeError, match="MemoryRef"):
        store.recall("plan", expected_ref=original.ref.id)


def test_read_only_exact_recall_sees_replacements_before_its_next_call(tmp_path):
    path = tmp_path / "memory.sqlite3"
    with MemoryStore(path, namespace="orders") as writer:
        original = fact(writer, "plan")
        with MemoryStore(path, namespace="orders", read_only=True) as reader:
            assert reader.recall("plan", expected_ref=original.ref) == original
            replacement = writer.observe(
                "plan", "replacement", source="source/2", replaces=original.ref
            ).memory
            with pytest.raises(RevisionConflict):
                reader.recall("plan", expected_ref=original.ref)
            assert reader.recall("plan", expected_ref=replacement.ref) == replacement


def test_recall_many_preserves_input_order_duplicates_and_empty_batches(store):
    first, second = fact(store, "first"), fact(store, "second")
    assert store.recall_many(("second", "first", "second")) == (second, first, second)
    assert store.recall_many([]) == ()


def test_recall_many_uses_one_snapshot_during_a_concurrent_evidence_change(store, monkeypatch):
    owner = fact(store, "owner")
    plan = store.derive("plan", "team A", supports=((owner.ref,),), rule="plan/1").memory
    original = store._load
    changed = False

    def interleaved(ref):
        nonlocal changed
        result = original(ref)
        if not changed:
            changed = True
            with MemoryStore(store.path, namespace=store.namespace) as writer:
                writer.observe("owner", "team B", source="owner/2", replaces=owner.ref)
        return result

    monkeypatch.setattr(store, "_load", interleaved)
    recalled = store.recall_many(("owner", "plan"))
    assert recalled == (owner, plan)
    assert recalled[1].supports == ((recalled[0].ref,),)
    assert all(memory.state is State.SUPPORTED for memory in recalled)
    assert store.recall("owner").content == "team B"
    with pytest.raises(UnsupportedMemory):
        store.recall_many(("owner", "plan"))


@pytest.mark.parametrize("withdraw", ["fact", "premise"])
def test_recall_many_fails_without_a_partial_result_for_unsupported_keys(store, withdraw):
    owner, independent = fact(store, "owner"), fact(store, "independent")
    plan = store.derive("plan", "team A", supports=((owner.ref,),), rule="plan/1").memory
    store.retract(owner.ref if withdraw == "premise" else plan.ref, reason="Withdrawn.")
    before = store.memories(include_history=True)
    with pytest.raises(UnsupportedMemory):
        store.recall_many(("independent", "plan"))
    assert store.memories(include_history=True) == before
    assert store.recall("independent") == independent


def test_recall_many_missing_key_is_explicit_and_does_not_create_state(store):
    known = fact(store, "known")
    before = store.history(known.ref)
    with pytest.raises(MemoryNotFound):
        store.recall_many(("known", "absent"))
    assert store.history(known.ref) == before
    assert store.recall_many(("known",)) == (known,)


@pytest.mark.parametrize("keys", ["plan", b"plan", None, {"plan"}])
def test_recall_many_requires_a_key_sequence(store, keys):
    with pytest.raises(TypeError, match="sequence"):
        store.recall_many(keys)


@pytest.mark.parametrize("keys", [("known", ""), ("known", 1)])
def test_recall_many_validates_every_key_before_reading(store, keys):
    with pytest.raises(ValueError, match="key"):
        store.recall_many(keys)


def test_read_only_recall_many_is_fresh_and_namespace_scoped(tmp_path):
    path = tmp_path / "memory.sqlite3"
    with MemoryStore(path, namespace="other") as other:
        fact(other, "foreign")
    with MemoryStore(path, namespace="orders") as writer:
        owner = fact(writer, "owner")
        plan = writer.derive("plan", "team A", supports=((owner.ref,),), rule="plan/1").memory
        with MemoryStore(path, namespace="orders", read_only=True) as reader:
            assert reader.recall_many(("plan", "owner")) == (plan, owner)
            with pytest.raises(MemoryNotFound):
                reader.recall_many(("foreign",))
            writer.retract(owner.ref, reason="Owner withdrawn.")
            with pytest.raises(UnsupportedMemory):
                reader.recall_many(("plan",))


def test_recall_many_rejects_closed_stores_and_inspection_snapshots(tmp_path):
    path, archive = tmp_path / "memory.sqlite3", tmp_path / "archive.sqlite3"
    with MemoryStore(path, namespace="orders") as store:
        original = fact(store, "known")
        snapshot_database(path, archive)
    with pytest.raises(StoreClosed):
        store.recall_many(())
    with MemoryStore(archive, namespace="orders", read_only=True) as audit:
        assert audit.get(original.ref) == original
        with pytest.raises(SnapshotUsageError):
            audit.recall_many(("known",))
        with pytest.raises(SnapshotUsageError):
            audit.recall_many(())


@pytest.mark.parametrize(
    "content", [float("nan"), float("inf"), {"bad": object()}, {1: "coerced"}, (1, 2), b"binary"]
)
def test_invalid_content_is_rejected_without_creating_memory(store, content):
    with pytest.raises(InvalidContent):
        store.observe("bad", content, source="input")
    assert store.memories() == ()


def test_cycles_in_content_fail_explicitly_but_shared_json_containers_are_valid(store):
    cycle = []
    cycle.append(cycle)
    with pytest.raises(InvalidContent):
        store.observe("cycle", cycle, source="input")
    shared = [1, 2]
    assert store.observe("shared", [shared, shared], source="input").memory.content == [
        [1, 2],
        [1, 2],
    ]


def test_support_sets_reject_empty_duplicate_missing_and_untyped_premises(store):
    root = fact(store, "root")
    for proofs in ((), ((),), ((root.ref, root.ref),), ((root.ref,), (root.ref,))):
        with pytest.raises(InvalidSupport):
            store.derive("bad", 1, supports=proofs, rule="input")
    with pytest.raises(TypeError):
        store.derive("bad", 1, supports=(("bare-id",),), rule="input")
    with pytest.raises(MemoryNotFound):
        store.derive("bad", 1, supports=((MemoryRef(store.namespace, "unknown"),),), rule="input")
    assert store.memories() == (root,)


def test_retraction_and_explanation_survive_reopening(tmp_path):
    path = tmp_path / "memory.sqlite3"
    with MemoryStore(path, namespace="demo") as store:
        root = fact(store, "root")
        child = store.derive("child", 1, supports=((root.ref,),), rule="child/1").memory
        store.retract(root.ref, reason="Catalog correction.")
    with MemoryStore(path, namespace="demo") as restarted:
        explanation = restarted.explain(child.ref)
        assert explanation.target.state is State.INVALIDATED
        assert explanation.satisfied_supports == ()
        assert [event.state for event in explanation.events] == [
            State.SUPPORTED,
            State.SUPPORTED,
            State.RETRACTED,
            State.INVALIDATED,
        ]
        assert explanation.events[-1].caused_by == root.ref
        assert restarted.history(root.ref)[-1].reason == "Catalog correction."
        with pytest.raises(UnsupportedMemory):
            restarted.recall("child")


def test_closed_stores_and_missing_entries_fail_explicitly(store):
    with pytest.raises(MemoryNotFound):
        store.history(MemoryRef(store.namespace, "missing"))
    with pytest.raises(MemoryNotFound):
        store.recall("missing")
    store.close()
    store.close()
    with pytest.raises(StoreClosed):
        store.memories()


def test_new_files_are_private_and_unrelated_databases_are_not_adopted(tmp_path):
    path = tmp_path / "memory.sqlite3"
    with MemoryStore(path, namespace="demo"):
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    unrelated = tmp_path / "unrelated.sqlite3"
    with sqlite3.connect(unrelated) as database:
        database.execute("CREATE TABLE unrelated(value)")
    before = unrelated.read_bytes()
    with pytest.raises(SchemaError):
        MemoryStore(unrelated, namespace="demo")
    assert unrelated.read_bytes() == before


def test_future_schema_is_rejected(tmp_path):
    path = tmp_path / "memory.sqlite3"
    with MemoryStore(path, namespace="demo"):
        pass
    with sqlite3.connect(path) as database:
        database.execute("PRAGMA user_version = 2")
    with pytest.raises(SchemaError):
        MemoryStore(path, namespace="demo")


def test_unavailable_wal_mode_is_not_silently_accepted(tmp_path, monkeypatch):
    original = sqlite3.connect

    class WithoutWAL(sqlite3.Connection):
        def execute(self, sql, parameters=()):
            if sql == "PRAGMA journal_mode = WAL":
                sql = "PRAGMA journal_mode"
            return super().execute(sql, parameters)

    def connect(*args, **kwargs):
        return original(*args, factory=WithoutWAL, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", connect)
    with pytest.raises(SchemaError, match="write-ahead"):
        MemoryStore(tmp_path / "memory.sqlite3", namespace="demo")


def test_deep_proof_chains_do_not_depend_on_python_recursion(store):
    root = fact(store, "root")
    previous = root
    for index in range(1200):
        previous = store.derive(
            f"chain-{index}", index, supports=((previous.ref,),), rule="chain/1"
        ).memory
    assert len(store.explain(previous.ref).memories) == 1201
    change = store.retract(root.ref, reason="Withdraw long-chain premise.")
    assert len(change.invalidated) == 1200
    assert store.get(previous.ref).state is State.INVALIDATED


def test_two_writers_cannot_replace_the_same_revision(tmp_path):
    path = tmp_path / "memory.sqlite3"
    with MemoryStore(path, namespace="demo") as store:
        original = fact(store, "root")
    barrier = Barrier(2)

    def writer(value):
        with MemoryStore(path, namespace="demo") as store:
            barrier.wait(timeout=5)
            try:
                store.observe("root", value, source="writer", replaces=original.ref)
            except RevisionConflict:
                return "conflict"
            return "committed"

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(writer, value) for value in (1, 2)]
        assert sorted(future.result(timeout=10) for future in futures) == ["committed", "conflict"]
    with MemoryStore(path, namespace="demo") as store:
        assert len(store.memories(include_history=True)) == 2


def test_explanation_uses_one_snapshot_during_a_concurrent_retraction(store, monkeypatch):
    root = fact(store, "root")
    child = store.derive("child", 1, supports=((root.ref,),), rule="child/1").memory
    original = store._load
    triggered = False

    def withdraw():
        with MemoryStore(store.path, namespace=store.namespace) as writer:
            writer.retract(root.ref, reason="Concurrent update.")

    def interleaved(ref):
        nonlocal triggered
        result = original(ref)
        if ref == child.ref and not triggered:
            triggered = True
            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(withdraw).result(timeout=10)
        return result

    monkeypatch.setattr(store, "_load", interleaved)
    explanation = store.explain(child.ref)
    assert all(memory.state is State.SUPPORTED for memory in explanation.memories)
    assert store.get(child.ref).state is State.INVALIDATED


@pytest.mark.parametrize("seed", [0, 7, 42])
def test_selective_updates_match_an_independent_full_proof_recomputation(store, seed):
    rng = random.Random(seed)
    roots = [fact(store, f"root-{index}") for index in range(8)]
    all_nodes = list(roots)
    for index in range(90):
        alternatives = set()
        for _ in range(rng.randint(1, 3)):
            alternatives.add(
                tuple(sorted(node.ref for node in rng.sample(all_nodes, rng.randint(1, 3))))
            )
        node = store.derive(
            f"derived-{index}", index, supports=sorted(alternatives), rule="generated/1"
        ).memory
        all_nodes.append(node)
    available_roots = {root.ref for root in roots}
    for root in rng.sample(roots, 5):
        available_roots.remove(root.ref)
        store.retract(root.ref, reason="Generated evidence withdrawal.")
        expected = {}
        for memory in store.memories(include_history=True):
            if memory.kind is Kind.FACT:
                supported = memory.ref in available_roots
            else:
                supported = any(
                    all(expected[parent] for parent in group) for group in memory.supports
                )
            expected[memory.ref] = supported
            assert (memory.state is State.SUPPORTED) == supported, memory.key
    with sqlite3.connect(store.path) as database:
        assert database.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize("seed", [0, 7, 42])
def test_mixed_revision_histories_match_an_independent_immutable_proof_model(store, seed):
    rng = random.Random(seed)
    revisions, references, heads, superseded, withdrawn, trace = {}, {}, {}, {}, set(), []

    def supported_revisions():
        available = {
            revision
            for revision, node in revisions.items()
            if node["kind"] is Kind.FACT
            and revision not in superseded
            and revision not in withdrawn
        }
        while True:
            expanded = available | {
                revision
                for revision, node in revisions.items()
                if revision not in superseded
                and revision not in withdrawn
                and any(all(parent in available for parent in clause) for clause in node["proofs"])
            }
            if expanded == available:
                return available
            available = expanded

    def verify():
        expected = supported_revisions()
        context = f"seed={seed}, operations={trace}"
        assert {memory.ref for memory in store.memories(include_history=True)} == set(
            references.values()
        ), context
        assert {memory.key: memory.ref for memory in store.memories()} == {
            key: references[revision] for key, revision in heads.items()
        }, context
        for revision, node in revisions.items():
            memory = store.get(references[revision])
            state = (
                State.SUPERSEDED
                if revision in superseded
                else State.RETRACTED
                if revision in withdrawn
                else State.SUPPORTED
                if revision in expected
                else State.INVALIDATED
            )
            assert memory.state is state, (context, revision, node["key"], state)
            assert (memory.key, memory.kind, memory.content, memory.source) == (
                node["key"],
                node["kind"],
                node["content"],
                node["source"],
            ), context
            assert memory.supports == tuple(
                tuple(sorted(references[parent] for parent in clause)) for clause in node["proofs"]
            ), context
            assert memory.superseded_by == references.get(superseded.get(revision)), context
        for key, revision in heads.items():
            if revision in expected:
                assert store.recall(key).ref == references[revision], context
            else:
                with pytest.raises(UnsupportedMemory):
                    store.recall(key)

    def write(key, content, proofs=()):
        previous = heads.get(key)
        expected_ref = references.get(previous)
        source = f"synthetic/{len(revisions)}"
        if proofs:
            memory = store.derive(
                key,
                content,
                supports=tuple(tuple(references[parent] for parent in clause) for clause in proofs),
                rule=source,
                replaces=expected_ref,
            ).memory
        else:
            memory = store.observe(key, content, source=source, replaces=expected_ref).memory
        revision = len(revisions)
        revisions[revision] = {
            "key": key,
            "kind": Kind.DERIVED if proofs else Kind.FACT,
            "content": content,
            "source": source,
            "proofs": proofs,
        }
        references[revision] = memory.ref
        heads[key] = revision
        if previous is not None:
            superseded[previous] = revision
        trace.append(("write", key, revision, proofs))
        verify()
        return revision

    def snapshot():
        return (
            store.memories(),
            store.memories(include_history=True),
            tuple((reference, store.history(reference)) for reference in references.values()),
            {
                table: tuple(
                    tuple(row)
                    for row in store._connection.execute(f"SELECT * FROM {table} ORDER BY rowid")
                )
                for table in ("memories", "heads", "supports", "events", "sqlite_sequence")
            },
        )

    roots = [write(f"root-{index}", f"version-0/{index}") for index in range(4)]
    independent = write("manual", "unchanged")
    conjunction = write("conjunction", "both", ((roots[0], roots[1]),))
    alternative = write("alternative", "either", ((roots[0],), (roots[2],)))
    shared = write("shared", "joined", ((conjunction, alternative),))
    write("descendant", "reuse", ((shared,),))
    omitted = write("omitted-owner", "version-0/0", ((independent,),))
    write("omitted-child", "unchanged", ((omitted,),))
    for index in range(8):
        parents = rng.sample(list(revisions), 3)
        proofs = ((parents[0], parents[1]), (parents[2],))
        write(f"generated-{index}", f"generated/{index}", proofs)
    independent_history = store.history(references[independent])

    for round_number in range(4):
        root_index = 0 if round_number == 0 else rng.randrange(len(roots))
        key = f"root-{root_index}"
        old_root = heads[key]
        store.retract(references[old_root], reason="Synthetic source withdrawal.")
        withdrawn.add(old_root)
        trace.append(("withdraw", old_root))
        verify()
        roots[root_index] = write(key, f"reobserved/{round_number}")

        replaced_index = (root_index + 1) % len(roots)
        roots[replaced_index] = write(f"root-{replaced_index}", f"replaced/{round_number}")
        assert old_root in withdrawn and old_root in superseded
        assert store.get(references[conjunction]).supports == (
            tuple(sorted((references[0], references[1]))),
        )

        chosen = rng.sample(roots + [independent], 3)
        generated_key = f"generated-{rng.randrange(8)}"
        write(generated_key, f"rebuilt/{round_number}", ((chosen[0], chosen[1]), (chosen[2],)))
        write("conjunction", f"new-both/{round_number}", ((roots[0], roots[1]),))
        write("alternative", f"new-either/{round_number}", ((roots[0],), (roots[2],)))
        write("shared", f"new-join/{round_number}", ((heads["conjunction"], heads["alternative"]),))
        write("descendant", f"new-reuse/{round_number}", ((heads["shared"],),))

        for bad_key in ("failed-create", "conjunction"):
            before = snapshot()
            with pytest.raises(UnsupportedMemory, match="survives"):
                store.derive(
                    bad_key,
                    "must-not-persist",
                    supports=((references[old_root],),),
                    rule="unsupported/1",
                    replaces=references[heads[bad_key]] if bad_key in heads else None,
                )
            assert snapshot() == before, f"seed={seed}, operations={trace}, failed={bad_key}"
            verify()
        with pytest.raises(MemoryNotFound):
            store.inspect_current("failed-create")

        before = snapshot()
        with pytest.raises(UnsupportedMemory, match="survives"):
            store.derive(
                "omitted-owner",
                "self-justified-replacement",
                supports=((references[omitted],),),
                rule="unsupported-self/1",
                replaces=references[omitted],
            )
        assert snapshot() == before, f"seed={seed}, operations={trace}, failed=self-replacement"
        verify()
        assert store.history(references[independent]) == independent_history
        assert store.recall("omitted-owner").content != store.recall("root-0").content
        assert store.recall("omitted-child").state is State.SUPPORTED
