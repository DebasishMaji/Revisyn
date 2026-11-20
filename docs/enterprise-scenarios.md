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

## 3. Identical content is not continuity of evidence

A replacement may carry identical text but a different source revision,
review status, or observation event. Old proofs remain tied to the old reference.
If source-event deduplication is appropriate, decide it before replacement;
content equality alone is not the engine's deduplication policy.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from revisyn import MemoryStore, RevisionConflict, UnsupportedMemory

with TemporaryDirectory() as directory:
    with MemoryStore(Path(directory) / "memory.db", namespace="release-review") as store:
        owner = store.observe("owner", "team-a", source="catalog/1").memory
        route = store.derive(
            "route", "team-a-approval", supports=((owner.ref,),), rule="route/1"
        ).memory
        replacement = store.observe(
            "owner", owner.content, source="catalog/2", replaces=owner.ref
        ).memory
        assert replacement.content == owner.content
        assert replacement.ref != owner.ref
        try:
            store.recall("owner", expected_ref=owner.ref)
        except RevisionConflict:
            pass
        else:
            raise AssertionError("Equal content silently rebound an exact reference.")
        try:
            store.recall("route")
        except UnsupportedMemory:
            pass
        else:
            raise AssertionError("The old route silently adopted replacement evidence.")
        assert store.get(route.ref).supports == ((owner.ref,),)
```

This distinction matters when the source's content is unchanged but the evidence
event must be reviewed again. It does not imply that every repeated source
message should create a revision; ingestion policy remains application-owned.

## 4. Carry exact references through a durable checkpoint

Persist the reference the decision actually used, not only a logical key.
Bind the store namespace in trusted application configuration; a checkpoint
must not select an arbitrary tenant on resume.

```python
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from revisyn import MemoryRef, MemoryStore, RevisionConflict

with TemporaryDirectory() as directory:
    path = Path(directory) / "memory.db"
    with MemoryStore(path, namespace="release-review") as store:
        evidence = store.observe("owner", "team-a", source="catalog/1").memory
        checkpoint = json.dumps(
            {"key": evidence.key, "namespace": evidence.ref.namespace, "id": evidence.ref.id}
        )
    with MemoryStore(path, namespace="release-review", require_existing=True) as resumed:
        decoded = json.loads(checkpoint)
        if (
            not isinstance(decoded, dict)
            or set(decoded) != {"key", "namespace", "id"}
            or any(not isinstance(value, str) or not value.strip() for value in decoded.values())
            or decoded["namespace"] != resumed.namespace
        ):
            raise ValueError("Invalid application checkpoint.")
        expected = MemoryRef(resumed.namespace, decoded["id"])
        assert resumed.recall(decoded["key"], expected_ref=expected).ref == evidence.ref
        resumed.observe("owner", "team-b", source="catalog/2", replaces=evidence.ref)
        try:
            resumed.recall(decoded["key"], expected_ref=expected)
        except RevisionConflict:
            pass
        else:
            raise AssertionError("A resumed decision accepted different evidence.")
```

The checkpoint itself needs application authentication, access control, and
versioning. A syntactically valid reference is not proof of permission.
For several saved inputs, retrieve one `recall_many` batch and compare the
returned references before exposing content; this API has no `expected_ref`
parameter and does not create an evidence lease.

## 5. Losing an alternative need not create a conclusion event

An audit system watching only conclusion lifecycle events can miss a loss of
redundancy. The conclusion may remain supported while its set of surviving
proofs shrinks.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from revisyn import MemoryStore

with TemporaryDirectory() as directory:
    with MemoryStore(Path(directory) / "memory.db", namespace="release-review") as store:
        primary = store.observe("primary-route", "team-a", source="primary/1").memory
        backup = store.observe("backup-route", "team-b", source="backup/1").memory
        route = store.derive(
            "approval-route",
            "request-approval",
            supports=((primary.ref,), (backup.ref,)),
            rule="choose-complete-route/1",
        ).memory
        before = store.history(route.ref)
        change = store.retract(primary.ref, reason="Primary source withdrawn.")
        assert change.invalidated == ()
        assert change.preserved == (route.ref,)
        assert store.history(route.ref) == before
        assert store.explain(route.ref).satisfied_supports == ((backup.ref,),)
        assert store.history(primary.ref)[-1].reason == "Primary source withdrawn."
```

No conclusion state changed, so no artificial conclusion transition is appended.
For resilience review, inspect surviving proofs and the relevant premise
histories. `Change.preserved` contains rechecked survivors, not every unaffected
memory or every node in the namespace.

## 6. Block the user-facing result instead of falling back to history

Historical inspection remains valuable during an incident. It is not a
best-effort retrieval path for a user-facing action when supported recall fails.

```python
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from revisyn import MemoryNotFound, MemoryStore, UnsupportedMemory


def response(store, key):
    try:
        memory = store.recall(key)
    except (MemoryNotFound, UnsupportedMemory):
        return {"status": "needs-review"}
    return {"status": "supported", "content": memory.content}


with TemporaryDirectory() as directory:
    with MemoryStore(Path(directory) / "memory.db", namespace="release-review") as store:
        owner = store.observe("owner", "team-a", source="catalog/1").memory
        plan = store.derive(
            "plan", "synthetic-sensitive-instruction", supports=((owner.ref,),), rule="plan/1"
        ).memory
        assert response(store, "plan")["status"] == "supported"
        store.retract(owner.ref, reason="Catalog observation withdrawn.")
        blocked = response(store, "plan")
        assert blocked == {"status": "needs-review"}
        assert "synthetic-sensitive-instruction" not in json.dumps(blocked)
        assert store.get(plan.ref).content == "synthetic-sensitive-instruction"
```

Catch only the expected missing/unsupported cases at this boundary. Storage,
ownership, and snapshot-usage errors must not be disguised as an ordinary
"not found." Choose fallback behavior through a separately justified proof or
human review, not by returning an old payload from `get` or `inspect_current`.

## 7. A cached tuple does not update when the evidence changes

An agent checkpoint, UI, or caller-owned object can retain the old supported
state even after invalidation commits. Fetching related memories together
prevents a torn read, not stale reuse for the rest of the workflow.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from revisyn import MemoryStore, State, UnsupportedMemory

with TemporaryDirectory() as directory:
    with MemoryStore(Path(directory) / "memory.db", namespace="release-review") as store:
        owner = store.observe("owner", "team-a", source="catalog/1").memory
        plan = store.derive("plan", "ask-team-a", supports=((owner.ref,),), rule="plan/1").memory
        cached_owner, cached_plan = store.recall_many(("owner", "plan"))
        store.retract(owner.ref, reason="Ownership under investigation.")
        assert cached_owner.state is State.SUPPORTED
        assert cached_plan.state is State.SUPPORTED
        assert store.get(plan.ref).state is State.INVALIDATED
        try:
            store.recall("plan", expected_ref=cached_plan.ref)
        except UnsupportedMemory:
            pass
        else:
            raise AssertionError("A cached tuple bypassed the current reuse gate.")
```

Recheck at the point where the application permits consequential reuse. A writer
can still commit after that read. Revisyn does not cancel an action, erase a
model's prompt, or lock evidence until a provider confirms execution.
The [cross-library composition proposal](https://github.com/DebasishMaji/Aegentra/issues/9)
tracks that separate application problem; no cross-store atomic guarantee is
included.

## 8. Resolve a concurrent source update without silent last-writer-wins

A deployment poller and a catalog consumer may both read revision 1. The first
accepted replacement must not let the other writer overwrite it using its
stale precondition.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from revisyn import MemoryStore, RevisionConflict

with TemporaryDirectory() as directory:
    path = Path(directory) / "memory.db"
    with (
        MemoryStore(path, namespace="release-review") as poller,
        MemoryStore(path, namespace="release-review", require_existing=True) as consumer,
    ):
        original = poller.observe("owner", "team-a", source="catalog/1").memory
        expected = original.ref
        accepted = consumer.observe(
            "owner", "team-b", source="consumer/2", replaces=expected
        ).memory
        before = poller.memories(include_history=True)
        history = poller.history(original.ref)
        try:
            poller.observe("owner", "team-c", source="poller/2", replaces=expected)
        except RevisionConflict:
            pass
        else:
            raise AssertionError("A stale writer silently overwrote accepted evidence.")
        assert poller.recall("owner").ref == accepted.ref
        assert poller.memories(include_history=True) == before
        assert poller.history(original.ref) == history
```

Do not catch the conflict, load the new head, and blindly resubmit the same
observation with a fresh `replaces`. Reassess source ordering and application
policy first. That is different from retrying a transient SQLite lock error.
Source cursor commits and memory replacement are not one transaction; the
[ingestion proposal](https://github.com/DebasishMaji/Revisyn/issues/7) tracks
duplicate and out-of-order stream handling separately.

## 9. Roll back a replacement that undermines its own support

An existing route supports a plan. Replacing the route using that plan as its
only premise looks supported before the mutation, but superseding the old
route invalidates the plan. The new route has no surviving proof at commit.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from revisyn import MemoryStore, UnsupportedMemory

with TemporaryDirectory() as directory:
    with MemoryStore(Path(directory) / "memory.db", namespace="release-review") as store:
        owner = store.observe("owner", "team-a", source="catalog/1").memory
        route = store.derive("route", "ask-a", supports=((owner.ref,),), rule="route/1").memory
        plan = store.derive("plan", "deploy-via-a", supports=((route.ref,),), rule="plan/1").memory
        before = store.memories(include_history=True)
        histories = {memory.ref: store.history(memory.ref) for memory in before}
        try:
            store.derive(
                "route",
                "route-inferred-from-plan",
                supports=((plan.ref,),),
                rule="reverse-inference/1",
                replaces=route.ref,
            )
        except UnsupportedMemory:
            pass
        else:
            raise AssertionError("A self-undermining replacement committed.")
        assert store.memories(include_history=True) == before
        assert all(store.history(ref) == events for ref, events in histories.items())
        assert store.recall("route").ref == route.ref
        assert store.recall("plan").ref == plan.ref
```

No partial supersession, head update, invalidation, or event history is exposed.
This is a transaction-level support precondition, not recursive inference:
new revisions still reference only previously existing revisions, and the
stored proof graph remains acyclic.

## 10. Respect explicit withdrawal even when a proof still survives

A reviewer may withdraw a recommendation because its use is not approved.
Its old premises can remain supported. That does not undo the withdrawal.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from revisyn import MemoryStore, State, UnsupportedMemory

with TemporaryDirectory() as directory:
    with MemoryStore(Path(directory) / "memory.db", namespace="release-review") as store:
        owner = store.observe("owner", "team-a", source="catalog/1").memory
        route = store.derive("route", "ask-a", supports=((owner.ref,),), rule="route/1").memory
        plan = store.derive("plan", "deploy-via-a", supports=((route.ref,),), rule="plan/1").memory
        store.retract(route.ref, reason="Reviewer withdrew this route.")
        explanation = store.explain(route.ref)
        assert explanation.target.state is State.RETRACTED
        assert explanation.satisfied_supports == ((owner.ref,),)
        try:
            store.recall("route")
        except UnsupportedMemory:
            pass
        else:
            raise AssertionError("Surviving premises overrode an explicit withdrawal.")
        rebuilt = store.derive(
            "route",
            "reviewed-route-a",
            supports=((owner.ref,),),
            rule="route/2",
            replaces=route.ref,
        ).memory
        assert store.recall("route").ref == rebuilt.ref
        assert store.get(plan.ref).state is State.INVALIDATED
        assert store.get(plan.ref).supports == ((route.ref,),)
```

The explicit new route does not resurrect a plan tied to the withdrawn revision.
Rebuild that plan separately if the application approves it.

For incident analysis, preserve historical revisions and use the
[operations guide](operations.md). A full-database snapshot includes all
namespaces and plaintext content; its supported labels cannot authorize current
recall. The [data-lifecycle documentation task](https://github.com/DebasishMaji/Revisyn/issues/9)
tracks the broader retention inventory across exports and model context.
