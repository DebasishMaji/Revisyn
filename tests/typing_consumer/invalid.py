from revisyn import MemoryStore


def invalid(store: MemoryStore) -> None:
    store.recall("plan", expected_ref="revision-id")
