import multiprocessing
from multiprocessing.connection import Connection
from pathlib import Path

import pytest

from revisyn import MemoryNotFound, MemoryStore, UnsupportedMemory


def receive(connection: Connection):
    assert connection.poll(10), "Timed out waiting for the synchronized child."
    return connection.recv()


def writer_process(path: str, connection: Connection) -> None:
    try:
        with MemoryStore(path, namespace="batch", require_existing=True) as store:
            connection.send(("ready",))
            for version in ("B", "C"):
                assert receive(connection) == ("replace", version)
                owner = store.recall("owner")
                replacement = store.observe(
                    "owner", version, source=f"owner/{version}", replaces=owner.ref
                ).memory
                connection.send(("replaced", replacement.ref))
                assert receive(connection) == ("rebuild",)
                old_plan = store.inspect_current("plan")
                plan = store.derive(
                    "plan",
                    version,
                    supports=((replacement.ref,),),
                    rule="route/1",
                    replaces=old_plan.ref,
                ).memory
                connection.send(("rebuilt", replacement.ref, plan.ref))
    finally:
        connection.close()


def reader_process(path: str, connection: Connection) -> None:
    try:
        with MemoryStore(path, namespace="batch", read_only=True) as store:
            connection.send(("ready",))
            for version in ("B", "C"):
                expected = store.recall_many(("owner", "plan"))
                original = store._load
                pinned = False

                def interleaved(ref, load=original):
                    nonlocal pinned
                    memory = load(ref)
                    if not pinned:
                        pinned = True
                        connection.send(("pinned",))
                        assert receive(connection) == ("continue",)
                    return memory

                assert receive(connection) == ("read",)
                store._load = interleaved
                try:
                    batch = store.recall_many(("owner", "plan"))
                finally:
                    store._load = original
                assert batch == expected
                assert batch[1].supports == ((batch[0].ref,),)
                with pytest.raises(UnsupportedMemory):
                    store.recall_many(("owner", "plan"))
                with pytest.raises(MemoryNotFound):
                    store.recall_many(("owner", "absent"))
                assert store.recall("owner").content == version
                connection.send(("consistent", batch[0].ref, batch[1].ref))
                assert receive(connection) == ("fresh",)
                fresh = store.recall_many(("owner", "plan"))
                assert fresh[0].content == fresh[1].content == version
                assert fresh[1].supports == ((fresh[0].ref,),)
                assert batch == expected and batch != fresh
                connection.send(("fresh", fresh[0].ref, fresh[1].ref))
    finally:
        connection.close()


def test_spawned_reader_keeps_one_batch_view_then_sees_later_writer_commits(tmp_path: Path) -> None:
    path = tmp_path / "memory.db"
    with MemoryStore(path, namespace="batch") as store:
        owner = store.observe("owner", "A", source="owner/A").memory
        plan = store.derive("plan", "A", supports=((owner.ref,),), rule="route/1").memory
        expected_refs = (owner.ref, plan.ref)
    context = multiprocessing.get_context("spawn")
    reader, reader_child = context.Pipe()
    writer, writer_child = context.Pipe()
    children = [
        context.Process(target=reader_process, args=(str(path), reader_child)),
        context.Process(target=writer_process, args=(str(path), writer_child)),
    ]
    started = []
    try:
        for child in children:
            child.start()
            started.append(child)
        reader_child.close()
        writer_child.close()
        assert receive(reader) == receive(writer) == ("ready",)
        for version in ("B", "C"):
            reader.send(("read",))
            assert receive(reader) == ("pinned",)
            writer.send(("replace", version))
            replaced = receive(writer)
            assert replaced[0] == "replaced"
            reader.send(("continue",))
            assert receive(reader) == ("consistent", *expected_refs)
            writer.send(("rebuild",))
            rebuilt = receive(writer)
            assert rebuilt[:2] == ("rebuilt", replaced[1])
            reader.send(("fresh",))
            assert receive(reader) == ("fresh", *rebuilt[1:])
            expected_refs = rebuilt[1:]
        for child in started:
            child.join(timeout=10)
            assert child.exitcode == 0, f"Child {child.pid} failed or remained alive."
    finally:
        for child in started:
            if child.is_alive():
                child.terminate()
            child.join(timeout=5)
            if child.is_alive():
                child.kill()
                child.join(timeout=5)
            child.close()
        for connection in (reader, writer, reader_child, writer_child):
            connection.close()
    with MemoryStore(path, namespace="batch", read_only=True) as store:
        batch = store.recall_many(("owner", "plan"))
        assert tuple(memory.ref for memory in batch) == expected_refs
        assert batch[0].content == batch[1].content == "C"
