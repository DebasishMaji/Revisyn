# Application-owned evidence freshness

```sh
uv run python examples/evidence_freshness.py
```

Graph support does not establish source freshness. This offline application
example uses an injected clock with nonnegative integer ticks, an explicit
positive budget, and validated synthetic observation versions/times/values.
Namespace, evidence/plan keys, and the policy are application-owned. A provenance
label or stored timestamp does not authenticate a real source.

An observation is fresh on **`[observed_at, observed_at + budget)`**. At the exact
expiry boundary the gate explicitly retracts its current supported evidence,
blocking dependent plans. A failed refresh supplies no new observation and does
not extend that interval. Replaying the exact same version/time/value is a
duplicate, not a new observation; changing a duplicate's time or content is
rejected. A future-dated or already-expired observation is also rejected.

Clock movement backward fails closed and withdraws current supported evidence.
The gate retains its highest observed clock value; resetting the clock cannot
reactivate an expired observation. Already-unsupported evidence is not retracted
twice. New validated observations require increasing versions and nondecreasing
source time, then use exact-reference replacement. These are example policies,
not ordering or authenticity guarantees supplied by Revisyn.

Replacing evidence does not rebind old proofs. `rebuild_plan()` is an explicit
application step; until it runs, the old plan remains blocked. The walkthrough
keeps an unrelated documentation branch supported and old content audit-readable.
Tests cover just-before/exact expiry, duplicate and failed refresh, backward
movement, already-unsupported evidence, invalid source times, and explicit rebuild.

Only calls through the gate enforce this application policy. The core has no
automatic expiry, lease, background worker, or trusted time semantics. This
in-memory example does not reconstruct policy state after process restart; a
production application needs a separately designed durable policy/source model.

A successful freshness check can become stale before later reasoning or action.
The test advances the clock after retrieving a plan: the old caller object
persists while a fresh check blocks. There is no action-spanning evidence lease,
authorization engine, proof of source truth, external-action rollback, or
model-context erasure. See [semantics](semantics.md#boundaries),
[operations](operations.md), and [proof troubleshooting](proof-cookbook.md).
