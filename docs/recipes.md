# Runnable operator recipes

These are disposable, offline examples for the research alpha. From a checkout,
run `uv sync --locked --extra langgraph`, then execute a complete Python block
with `uv run --locked --extra langgraph python`. Every block owns its temporary
files and requires no source service or model. They are not repair scripts.

## Consume status without confusing failure classes

`status` exit 0 means structural checks passed; exit 3 emits a failed structural
report. Exit 1 is an operational error and exit 2 is invalid command arguments.
Parse JSON only for 0/3, and keep stderr separate. A healthy graph is not proof
that evidence is fresh, complete, or true in the external world.

```python
import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from revisyn import MemoryStore


def diagnose(path, *options):
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "revisyn",
            "status",
            str(path),
            "--namespace",
            "demo",
            *options,
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    if result.returncode in (0, 3):
        report = json.loads(result.stdout)
        assert report["healthy"] is (result.returncode == 0)
        assert not result.stderr
        return result.returncode, report
    if result.returncode in (1, 2):
        assert not result.stdout and result.stderr
        return result.returncode, None
    raise RuntimeError(f"Unexpected status exit: {result.returncode}")


with TemporaryDirectory() as directory:
    root = Path(directory)
    path = root / "memory.db"
    with MemoryStore(path, namespace="demo"):
        pass
    assert diagnose(path)[0] == 0
    missing = root / "missing.db"
    assert diagnose(missing) == (1, None)
    assert not missing.exists()
    assert diagnose(path, "--timeout", "0") == (2, None)

    # Deliberately corrupt only this disposable fixture, never a live store.
    with sqlite3.connect(path) as fixture:
        fixture.execute(
            "INSERT INTO events "
            "(namespace, memory_id, state, reason, recorded_at) "
            "VALUES ('demo', 'absent', 'retracted', 'synthetic', 'fixture')"
        )
    code, report = diagnose(path)
    assert code == 3 and "Foreign key check failed." in report["issues"]
    print("Observed distinct status exits: 0, 1, 2, 3.")
```

The foreign-key violation is an intentional fixture, not a way to diagnose or
repair real memory. Do not initialize a replacement store after an open error,
or turn an audit report into permission to reuse a plan. The namespace selects
report counts, not access control; structural checks cover the database. See
[operations](operations.md) for freshness and storage boundaries.

## Build a decision from one batch, then reject stale reuse

`recall_many` returns current heads in one read view. It has no
`expected_ref` argument: compare the returned typed references with the
revisions the application intends to use. This example keeps the reader open
while another connection updates evidence; the next call sees the change.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from revisyn import (
    MemoryNotFound,
    MemoryStore,
    RevisionConflict,
    UnsupportedMemory,
)

with TemporaryDirectory() as directory:
    path = Path(directory) / "memory.db"
    with MemoryStore(path, namespace="demo") as writer:
        owner = writer.observe("owner", "team-A", source="catalog/1").memory
        plan = writer.derive("plan", "ask-team-A", supports=((owner.ref,),), rule="route/1").memory
        expected = (owner.ref, plan.ref)
        with MemoryStore(path, namespace="demo", read_only=True) as reader:
            batch = reader.recall_many(("owner", "plan"))
            assert tuple(memory.ref for memory in batch) == expected
            assert batch[1].supports == ((batch[0].ref,),)
            changed = writer.observe("owner", "team-B", source="catalog/2", replaces=owner.ref)
            try:
                reader.recall_many(("owner", "plan"))
            except UnsupportedMemory:
                pass
            else:
                raise AssertionError("A partial or stale decision must not be used.")
            try:
                reader.recall("owner", expected_ref=owner.ref)
            except RevisionConflict:
                pass
            else:
                raise AssertionError("A supported replacement is not the saved revision.")
            try:
                reader.recall_many(("owner", "absent"))
            except MemoryNotFound:
                pass
            else:
                raise AssertionError("Missing evidence must not produce a partial decision.")
            assert reader.recall("owner").ref == changed.memory.ref
            assert batch[0].ref == owner.ref
        print("Fresh calls reject the stale decision; prior caller objects remain.")
```

A consistent batch does not infer a dependency between unrelated supported
heads, authenticate sources, or lock evidence across later reasoning/dispatch.
The previously returned tuple still exists in the caller: it is not erased by
invalidation. Never fall back to it, `get`, or `explain` after a blocked recall.
Applications own keys, namespace, batch/payload budgets, and the final action
boundary. Inspection snapshots cannot serve as live batch-retrieval authority.

## Verify a transferred archive without treating it as current evidence

Keep the capture receipt separately from the transferred archive. A size/SHA-256
comparison detects accidental transfer damage relative to that receipt; it is
not a signature or proof of authentic upstream evidence. Raw reads below are
only of closed, standalone archives, never a live store sharing SQLite locks
in this process.

```python
import hashlib
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from revisyn import MemoryStore, SnapshotUsageError, snapshot_database


def matches_receipt(path, receipt):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return path.stat().st_size == receipt["size_bytes"] and digest.hexdigest() == receipt["sha256"]


with TemporaryDirectory() as directory:
    root = Path(directory)
    source, archive = root / "memory.db", root / "incident.db"
    for namespace in ("demo-a", "demo-b"):
        with MemoryStore(source, namespace=namespace) as store:
            store.observe("owner", {"team": namespace}, source="synthetic-catalog/1")
    captured = snapshot_database(source, archive)
    retained_receipt = captured.as_dict()
    assert matches_receipt(archive, retained_receipt)
    for namespace in ("demo-a", "demo-b"):
        with MemoryStore(archive, namespace=namespace, read_only=True) as audit:
            assert audit.snapshot_info == captured.info
            assert audit.inspect_current("owner").content == {"team": namespace}
            try:
                audit.recall("owner")
            except SnapshotUsageError:
                pass
            else:
                raise AssertionError("Historical support must not authorize reuse.")
    transferred = root / "transferred.db"
    shutil.copyfile(archive, transferred)
    assert matches_receipt(transferred, retained_receipt)
    with transferred.open("ab") as stream:
        stream.write(b"synthetic transfer damage")
    assert not matches_receipt(transferred, retained_receipt)
    print("All namespaces were captured; archival support could not authorize reuse.")
```

Selecting `demo-a` during inspection does not redact `demo-b` from the archive:
all namespaces, raw content, provenance, proofs, and history are included.
Protect file access and retention externally. Neither a valid digest nor a
saved `supported` label makes the evidence current; writable promotion and
operational recall remain forbidden. A changed archive is not repaired by
changing the retained receipt to match it.
