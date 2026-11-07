import os
import subprocess
import sys
from pathlib import Path

import pytest

from revisyn import MemoryStore, State, StoreUsageError, UnsupportedMemory


@pytest.mark.parametrize("crash_point", ["during_cascade", "after_commit"])
def test_process_exit_never_exposes_a_partial_replacement(tmp_path, crash_point):
    path = tmp_path / "memory.sqlite3"
    with MemoryStore(path, namespace="crash") as store:
        root = store.observe("root", "old", source="source/1").memory
        child = store.derive("child", "old", supports=((root.ref,),), rule="child/1").memory
        final = store.derive("final", "old", supports=((child.ref,),), rule="final/1").memory
    script = """
import os
import sys
from revisyn import MemoryStore, State

store = MemoryStore(sys.argv[1], namespace="crash")
store._connection.execute("PRAGMA cache_size = 1")
original = store._event

def interrupted(ref, state, *args, **kwargs):
    original(ref, state, *args, **kwargs)
    if state is State.INVALIDATED and sys.argv[2] == "during_cascade":
        os._exit(23)

store._event = interrupted
old = store.recall("root")
store.observe("root", "new", source="source/2", replaces=old.ref)
os._exit(24)
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(path), crash_point],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    expected_exit = 23 if crash_point == "during_cascade" else 24
    assert result.returncode == expected_exit, result.stderr
    with MemoryStore(path, namespace="crash") as recovered:
        if crash_point == "during_cascade":
            assert recovered.recall("root") == root
            assert recovered.recall("child") == child
            assert recovered.recall("final") == final
            assert len(recovered.memories(include_history=True)) == 3
            assert len(recovered.history(root.ref)) == 1
        else:
            assert recovered.recall("root").content == "new"
            assert recovered.get(root.ref).state is State.SUPERSEDED
            assert recovered.get(child.ref).state is State.INVALIDATED
            assert recovered.get(final.ref).state is State.INVALIDATED
            assert len(recovered.memories(include_history=True)) == 4
            with pytest.raises(UnsupportedMemory):
                recovered.recall("final")


def test_hard_link_rejection_preserves_the_committed_wal_invalidation(tmp_path):
    source, alias = tmp_path / "memory.sqlite3", tmp_path / "alias.sqlite3"
    with MemoryStore(source, namespace="crash") as store:
        owner = store.observe("owner", "A", source="catalog/1").memory
        plan = store.derive(
            "plan", "private plan A", supports=((owner.ref,),), rule="plan/1"
        ).memory
    script = """
import os
import sys
from revisyn import MemoryStore

store = MemoryStore(sys.argv[1], namespace="crash", require_existing=True)
owner = store.recall("owner")
store.observe("owner", "B", source="catalog/2", replaces=owner.ref)
os._exit(24)
"""
    process = subprocess.run(
        [sys.executable, "-c", script, str(source)],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert process.returncode == 24, process.stderr
    wal = Path(f"{source}-wal")
    before = wal.read_bytes()
    assert before
    os.link(source, alias)
    with pytest.raises(StoreUsageError, match="hard-link"):
        MemoryStore(alias, namespace="crash", read_only=True)
    with pytest.raises(StoreUsageError, match="hard-link"):
        MemoryStore(source, namespace="crash", require_existing=True)
    assert wal.read_bytes() == before
    alias.unlink()

    with MemoryStore(source, namespace="crash", read_only=True) as recovered:
        assert recovered.recall("owner").content == "B"
        assert recovered.get(plan.ref).state is State.INVALIDATED
        with pytest.raises(UnsupportedMemory):
            recovered.recall("plan")
