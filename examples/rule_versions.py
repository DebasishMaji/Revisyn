"""Run with: uv run python examples/rule_versions.py"""

from pathlib import Path
from tempfile import TemporaryDirectory

from revisyn import Memory, MemoryStore, UnsupportedMemory


def integer_field(memory: Memory, field: str) -> int:
    content = memory.content
    if not isinstance(content, dict) or type(content.get(field)) is not int:
        raise ValueError(f"{field} must be an application-validated integer.")
    value = content[field]
    assert isinstance(value, int)
    return value


def evaluate(sample: Memory, configuration: Memory) -> str:
    return (
        "hold"
        if integer_field(sample, "latency_ms") > integer_field(configuration, "limit_ms")
        else "proceed"
    )


def demonstrate(directory: Path) -> None:
    with MemoryStore(directory / "memory.sqlite3", namespace="release-review") as store:
        sample = store.observe("latency", {"latency_ms": 180}, source="synthetic-probe/1").memory
        configuration = store.observe(
            "rule-configuration", {"limit_ms": 200}, source="reviewed-artifact/1"
        ).memory
        decision = store.derive(
            "decision",
            evaluate(sample, configuration),
            supports=((sample.ref, configuration.ref),),
            rule="threshold-check/1",
        ).memory
        incomplete = store.derive(
            "omitted-configuration",
            decision.content,
            supports=((sample.ref,),),
            rule="threshold-check/1",
        ).memory
        unrelated = store.observe("documentation", "unchanged", source="manual/1").memory
        updated = store.observe(
            "rule-configuration",
            {"limit_ms": 150},
            source="reviewed-artifact/2",
            replaces=configuration.ref,
        )
        assert updated.invalidated == (decision.ref,)
        assert unrelated.ref not in updated.rechecked
        try:
            store.recall("decision")
        except UnsupportedMemory:
            pass
        else:
            raise AssertionError("A decision bound to the old configuration remained reusable.")
        actual = evaluate(store.recall("latency"), updated.memory)
        assert actual == "hold"
        assert store.recall("omitted-configuration").ref == incomplete.ref
        assert incomplete.content == "proceed" and incomplete.content != actual
        rebuilt = store.derive(
            "decision",
            actual,
            supports=((sample.ref, updated.memory.ref),),
            rule="threshold-check/1",
            replaces=decision.ref,
        ).memory
        assert store.recall("decision").ref == rebuilt.ref
        print("Declared configuration: old decision blocked; explicit rebuild: hold.")
        print("Omitted configuration: stale proceed remains supported (negative control).")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="revisyn-rules-") as directory:
        demonstrate(Path(directory))
