# Retraction blocks reuse; it does not erase content

Revisyn preserves immutable evidence and declared-proof history. Retraction
changes lifecycle state and can invalidate dependent plans. Operational
`recall`/`recall_many` then reject unsupported heads, but this does not delete
historical content or reach copies outside the store.

| Surface after retraction | Existing behavior | Application responsibility |
|---|---|---|
| Immutable revisions and `get(ref)` | Old payload and provenance remain audit-readable. | Restrict database and audit API access; define storage retention externally. |
| `inspect_current` and `explain` | Unsupported content and its proof graph remain inspectable. | Keep audit routes separate from operational retrieval; never use audit payloads as a fallback. |
| `history` and event pages | Reasons, state transitions, and references remain; history is not a purge operation. | Protect reasons and identifiers, not just payload fields. |
| Full-database snapshots | Every namespace, raw payload, proof, and history is copied; later live retraction does not alter an archive. | Protect archives and independent receipts; govern transport and retention. |
| JSON/text exports, logs, caches, backups | Already-written copies are not rewritten by Revisyn. | Inventory destinations and control their access/retention independently. |
| LangGraph or other framework checkpoints | A framework may retain prior tool output, messages, or state under its own persistence policy. Revisyn does not manage that checkpoint store. | Configure checkpoint access and retention; recheck live evidence before reuse. |
| Content already supplied to a model | Invalidating evidence does not retract a prompt, conversation, response, or provider-held copy. | Govern model/provider data handling; do not treat old context as supported evidence. |

Namespace selection is trusted routing, **not access control**. Default payload
omission is not anonymization: keys, source labels, proof references, and event
reasons can still disclose sensitive information. Graph/record page limits also
do not bound payload size or remove data.

## A synthetic before/after inventory

Run the complete block from the checkout with `uv run python`. It uses only
temporary synthetic files. `caller_buffer` stands for a previously returned
application copy, not a real model or framework integration.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from revisyn import MemoryStore, SnapshotUsageError, UnsupportedMemory, snapshot_database

with TemporaryDirectory() as directory:
    root = Path(directory)
    live, archive, exported = root / "live.db", root / "archive.db", root / "export.txt"
    with MemoryStore(live, namespace="demo") as store:
        fact = store.observe("owner", "synthetic-team-A", source="catalog/1").memory
        plan = store.derive(
            "plan", "ask-synthetic-team-A", supports=((fact.ref,),), rule="route/1"
        ).memory
        caller_buffer = [store.recall("plan").content]
        exported.write_text(plan.content_json)
        snapshot_database(live, archive)
        store.retract(fact.ref, reason="Synthetic ownership evidence withdrawn.")
        try:
            store.recall("plan")
        except UnsupportedMemory:
            pass
        else:
            raise AssertionError("Operational reuse must stop.")
        assert store.get(plan.ref).content == "ask-synthetic-team-A"
        assert store.explain(plan.ref).target.content == plan.content
        assert store.history(plan.ref)[-1].state.value == "invalidated"
        assert caller_buffer == ["ask-synthetic-team-A"]
        assert exported.read_text() == plan.content_json
    with MemoryStore(archive, namespace="demo", read_only=True) as audit:
        assert audit.get(plan.ref).content == "ask-synthetic-team-A"
        try:
            audit.recall("plan")
        except SnapshotUsageError:
            pass
        else:
            raise AssertionError("Archived support must not authorize current reuse.")
    print("Recall blocked; audit, archive, export, and caller buffer retained.")
```

The SDK controls live proof state and guarded retrieval. It cannot erase that
caller buffer, export, checkpoint, archive, or model-visible context. A saved
`supported` state in an archive is historical, not current authority.

## Application-owned access and retention checklist

- Inventory live databases/sidecars, archives, receipts, logs, exports, caches,
  checkpoint stores, and model-provider copies, with named owners and budgets.
- Restrict operational and audit access separately; protect metadata and plaintext
  payloads during storage and transport.
- Set retention for each destination through its own supported mechanisms and
  test those mechanisms independently of proof invalidation.
- After support loss, stop reuse and explicitly rebuild from validated current
  evidence; do not fall back to historical content or old conversation text.
- Preserve incident evidence and follow storage ownership rules. Do not delete
  live SQLite sidecars, edit archive markers, or promote an archive to a writer.

See [snapshot confidentiality and quarantine](operations.md#full-database-inspection-snapshots),
[recovery and retention](operations.md#recovery-retention-and-production-acceptance),
and the [proof cookbook](proof-cookbook.md). There is no purge API, guaranteed
erasure, model unlearning, or legal/compliance certification in this research alpha.
