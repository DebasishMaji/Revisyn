"""Run with: uv run python examples/citation_gate.py"""

from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from revisyn import MemoryRef, MemoryStore, UnsupportedMemory


@dataclass(frozen=True)
class EvidencePacket:
    key: str
    reference: MemoryRef
    excerpt: str


def packet(store: MemoryStore, key: str) -> EvidencePacket:
    memory = store.recall(key)
    content = memory.content
    if not isinstance(content, str):
        raise ValueError("This application exposes only validated text excerpts.")
    return EvidencePacket(key, memory.ref, content)


def release_answer(
    store: MemoryStore,
    *,
    text: str,
    citations: tuple[MemoryRef, ...],
    exposed: tuple[EvidencePacket, ...],
) -> str:
    if not citations or len(set(citations)) != len(citations):
        raise ValueError("Require a nonempty, deduplicated citation list.")
    by_reference = {item.reference: item for item in exposed}
    if len(by_reference) != len(exposed) or any(ref not in by_reference for ref in citations):
        raise ValueError("Every citation must identify exactly one exposed evidence packet.")
    selected = tuple(by_reference[ref] for ref in citations)
    current = store.recall_many(tuple(item.key for item in selected))
    if any(memory.ref != item.reference for memory, item in zip(current, selected, strict=True)):
        raise ValueError("Cited evidence was replaced; regenerate instead of relabeling.")
    return text


def demonstrate(directory: Path) -> None:
    with MemoryStore(directory / "memory.sqlite3", namespace="support-review") as store:
        original = store.observe("runbook", "Escalate to team A.", source="runbook/1").memory
        exposed = (packet(store, "runbook"),)
        assert (
            release_answer(store, text="Ask team A.", citations=(original.ref,), exposed=exposed)
            == "Ask team A."
        )
        for citations in ((), (MemoryRef(store.namespace, "invented"),), (original.ref,) * 2):
            try:
                release_answer(
                    store, text="Unsupported draft", citations=citations, exposed=exposed
                )
            except ValueError:
                pass
            else:
                raise AssertionError("Malformed citation set reached the answer boundary.")
        store.observe("runbook", original.content, source="runbook/2", replaces=original.ref)
        try:
            release_answer(store, text="Ask team A.", citations=(original.ref,), exposed=exposed)
        except ValueError:
            pass
        else:
            raise AssertionError("Equal content silently rebound a saved citation.")
        fresh = packet(store, "runbook")
        store.retract(fresh.reference, reason="Runbook withdrawn.")
        try:
            release_answer(
                store, text="Ask team A.", citations=(fresh.reference,), exposed=(fresh,)
            )
        except UnsupportedMemory:
            pass
        else:
            raise AssertionError("Withdrawn evidence reached the answer boundary.")
        print("Unknown, duplicate, superseded, and withdrawn citations blocked.")
        print("This gate checks evidence membership/current support, not answer entailment.")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="revisyn-citations-") as directory:
        demonstrate(Path(directory))
