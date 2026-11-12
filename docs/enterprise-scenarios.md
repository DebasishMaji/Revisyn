# Enterprise workflows: keep a release decision tied to its evidence

A release-review agent reads a service catalog, a measured readiness result,
and a reviewed rule configuration. It derives an approval route and a rollout
recommendation. A reviewer can withdraw the recommendation, a second source can
arrive, or a concurrent catalog writer can replace the owner while a graph is
paused.

The useful integration is not "store more text." It is making each reuse decision
answerable: **which exact revisions still justify this result, and what happens
when one of them changes?**

The examples use persistent SQLite state and deterministic application rules.
They require no model, source-service credentials, or external endpoint. Each
Python block is independent; run it from the checkout with `uv run python`, or
paste it into `uv run python -`. All databases are temporary.

## 1. Separate source authority, derivation, and reuse

```mermaid
flowchart LR
    Catalog["Authenticated catalog ingestion"] --> Facts["Immutable evidence revisions"]
    Probe["Validated readiness observations"] --> Facts
    Rules["Reviewed rule/configuration versions"] --> Facts
    Facts --> Application["Application executes derivation"]
    Application --> Proof["Revisyn: declared AND/OR proofs"]
    Proof --> Gate["Guarded current/exact-reference recall"]
    Gate --> Review["Application decision/review boundary"]
    Facts --> History["Historical inspection and causal audit"]
```

| Layer | Concrete responsibility | Failure that must remain visible |
|---|---|---|
| Ingestion | Authenticate the source and choose logical keys/replacement policy | A provenance label cannot validate a forged or stale observation. |
| Derivation | Execute the rule and declare every required evidence/configuration revision | An omitted premise or unsound rule can produce a supported but wrong result. |
| Revisyn | Maintain immutable proofs, current heads, and support state atomically | A replacement cannot silently rewrite the evidence inside an old proof. |
| Retrieval gate | Check current support and any saved exact-reference expectations | A checkpoint's old tool response is not a fresh authorization. |
| Action/review | Revalidate business permissions and own the external-action boundary | A successful memory read does not lock the world until an action completes. |
| Incident review | Inspect exact historical revisions and causes | Historical content is not an allowed fallback when current recall is blocked. |

A replacement, its head update, selective invalidation, and lifecycle events
commit together in SQLite. An external catalog cursor, graph checkpoint, model
call, or deployment API is outside that transaction. Use one store connection
per owning thread on local storage; this is not a distributed cache-coherence
protocol.

Two executable application boundaries accompany this guide:

```sh
uv run python examples/rule_versions.py
uv run python examples/citation_gate.py
```

The first compares a declared configuration dependency with an independently
evaluated rule, retaining an omitted-configuration counterexample. The second
rejects invented, duplicate, superseded, and withdrawn citations before releasing
a draft. Neither authenticates source truth or proves that a model's answer
follows from its citations.

## 2. A complete graph can still contain an incorrect derivation

A rule label is not an executable proof checker. The application must validate
the calculation or reasoning before storing its output.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from revisyn import MemoryStore

with TemporaryDirectory() as directory:
    with MemoryStore(Path(directory) / "memory.db", namespace="release-review") as store:
        measurement = store.observe("latency-ms", 180, source="synthetic-probe/1").memory
        configuration = store.observe("latency-limit-ms", 150, source="reviewed-rule/1").memory
        incorrectly_derived = store.derive(
            "recommendation",
            "proceed",
            supports=((measurement.ref, configuration.ref),),
            rule="threshold-check/1",
        ).memory
        actual_decision = "hold" if measurement.content > configuration.content else "proceed"
        assert actual_decision == "hold"
        assert store.recall("recommendation").ref == incorrectly_derived.ref
        assert incorrectly_derived.content != actual_decision
```

All required inputs are declared here; the deliberately wrong output still
passes graph support. Test a real derivation against an independent application
oracle, not only `state == supported`. The executable
[rule-version example](../examples/rule_versions.py) shows the complementary
failure caused by omitting the configuration entirely.

