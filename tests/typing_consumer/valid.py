from pathlib import Path
from typing import assert_type

from revisyn import JSONValue, Memory, MemoryRef, MemoryStore


def consume(path: Path, reference: MemoryRef) -> tuple[Memory, ...]:
    with MemoryStore(
        path, namespace=reference.namespace, read_only=True, require_existing=True
    ) as store:
        memory = store.recall("plan", expected_ref=reference)
        assert_type(memory, Memory)
        assert_type(memory.ref, MemoryRef)
        assert_type(memory.content, JSONValue)
        bundle = store.recall_many(("plan", "route"))
        assert_type(bundle, tuple[Memory, ...])
        return bundle
