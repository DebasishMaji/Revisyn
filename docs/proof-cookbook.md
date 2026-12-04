# Troubleshooting declared proofs

This complements [semantics](semantics.md): a proof records application-declared
support, not a discovered logical entailment. Within one clause all premises
are required (AND); separate clauses are alternatives (OR). The store never
executes the named rule to verify its content.

## Conjunction, a surviving alternative, and explicit rebuilding

Run this complete block from the checkout with
`uv run --locked --extra langgraph python`. A fresh temporary store makes it
safe to rerun without colliding with existing keys.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from revisyn import InvalidSupport, MemoryStore, UnsupportedMemory

with TemporaryDirectory() as directory:
    with MemoryStore(Path(directory) / "memory.db", namespace="demo") as store:
        owner = store.observe("owner", "team-A", source="catalog/1").memory
        policy = store.observe("policy", "approval-required", source="policy/1").memory
        public = store.observe("public-health", "/health", source="contract/1").memory
        route = store.derive(
            "route", "ask-team-A", supports=((owner.ref, policy.ref),), rule="route/1"
        ).memory
        plan = store.derive(
            "plan", "deploy-via-A", supports=((route.ref,),), rule="deploy/1"
        ).memory
        health = store.derive(
            "health",
            "/health",
            supports=((owner.ref, policy.ref), (public.ref,)),
            rule="health/1",
        ).memory
        changed = store.observe("owner", "team-B", source="catalog/2", replaces=owner.ref)
        assert set(changed.invalidated) == {route.ref, plan.ref}
        assert store.recall("health").ref == health.ref
        assert store.explain(health.ref).satisfied_supports == ((public.ref,),)
        try:
            store.recall("plan")
        except UnsupportedMemory:
            pass
        else:
            raise AssertionError("The old plan must not authorize reuse.")

        assert store.get(route.ref).supports == (tuple(sorted((owner.ref, policy.ref))),)
        rebuilt = store.derive(
            "route",
            "ask-team-B",
            supports=((changed.memory.ref, policy.ref),),
            rule="route/1",
            replaces=route.ref,
        ).memory
        replacement = store.derive(
            "plan",
            "deploy-via-B",
            supports=((rebuilt.ref,),),
            rule="deploy/1",
            replaces=plan.ref,
        ).memory
        assert store.recall("plan").ref == replacement.ref

        before = store.memories(include_history=True)
        try:
            store.derive("bad", "unsupported", supports=(), rule="bad/1")
        except InvalidSupport:
            pass
        else:
            raise AssertionError("A derivation needs a nonempty support clause.")
        assert store.memories(include_history=True) == before
        print("Conjunction blocked; alternative survived; rebuilding was explicit.")
```

The old route still names the old owner, even though its logical key now has a
new head. Replacing evidence does not substitute a new reference into existing
proofs, not even when replacement content is identical. Rebuilding the route
does not rebuild its dependent plan automatically either.

Use `recall` as the operational reuse gate. `get` and `explain` above are audit
calls: historical payloads remain readable after invalidation. Do not recover
from a blocked recall by supplying that old content to a model.

## Interpret common errors

| Error | What to check |
|---|---|
| `InvalidSupport` | Empty/duplicate clauses or premises, or an invalid support shape. A missing referenced revision raises `MemoryNotFound` instead. |
| `NamespaceMismatch` | A typed reference belongs to a different namespace. Do not discard the namespace to force it through. |
| `UnsupportedMemory` | No complete declared proof survives, either at creation/replacement or guarded reuse. |
| `RevisionConflict` | A supplied replacement or expected reference is not the current compatible head. Re-read and make an application decision; do not blindly retry. |
| `KeyConflict` | Creating an already-used key requires its current reference in `replaces`. |

No example establishes that the underlying sources or rule are true. Omitted
evidence can leave a wrong plan graph-supported, and invalidating a revision
does not remove content already present in a model's context.

## Counterexample: an omitted premise leaves a wrong plan supported

Keep world-state correctness separate from declared-graph support. In this
fixture, asking the current owner is an explicit application requirement.
The second plan accidentally declares only the static policy, omitting owner
evidence. Updating the owner cannot invalidate an edge that was never stored.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from revisyn import MemoryStore, UnsupportedMemory

with TemporaryDirectory() as directory:
    world = {"owner": "team-A"}
    with MemoryStore(Path(directory) / "memory.db", namespace="demo") as store:
        owner = store.observe("owner", world["owner"], source="catalog/1").memory
        policy = store.observe("policy", "ask-current-owner", source="policy/1").memory
        complete = store.derive(
            "complete-plan",
            {"ask": "team-A"},
            supports=((owner.ref, policy.ref),),
            rule="route/1",
        ).memory
        incomplete = store.derive(
            "incomplete-plan",
            {"ask": "team-A"},
            supports=((policy.ref,),),
            rule="route/1",
        ).memory
        world["owner"] = "team-B"
        changed = store.observe("owner", world["owner"], source="catalog/2", replaces=owner.ref)
        assert complete.ref in changed.invalidated
        assert incomplete.ref not in changed.invalidated
        try:
            store.recall("complete-plan")
        except UnsupportedMemory:
            pass
        else:
            raise AssertionError("The correctly declared plan must lose support.")
        wrong_but_supported = store.recall("incomplete-plan")
        assert wrong_but_supported.ref == incomplete.ref
        assert wrong_but_supported.content["ask"] != world["owner"]
        print("Counterexample retained: incomplete provenance permits wrong reuse.")
```

The independent `world` requirement identifies the error; calling the engine's
own support checker as the correctness oracle would not. Recomputing every
proof in this same incomplete graph also cannot recover the missing premise.
This is why the laboratory retains an omitted-dependency fixture instead of
reporting graph-maintenance agreement as external-world accuracy.

Application-owned ingestion and derivation rules must record all relevant
evidence, define source freshness, and validate intended decisions against
external requirements. Even complete declared dependencies do not prove a
source authentic or a derivation rule sound.
