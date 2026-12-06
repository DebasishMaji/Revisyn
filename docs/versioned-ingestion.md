# An explicit source-revision ingestion policy

```sh
uv run python examples/versioned_ingestion.py
```

This temporary, standard-library example fixes the namespace, logical owner key,
and accepted content shape in application code. Synthetic source versions are
positive integers; owner values are nonempty strings. The `source` label records
provenance but neither authenticates the event nor orders a real upstream stream.

The example's intentionally limited source policy is:

| Event relative to the current accepted source version | Decision |
|---|---|
| Same version and exact same payload | Duplicate: no new evidence revision. |
| Same version but conflicting payload | Reject explicitly. |
| Older version | Ignore as out of order. |
| Newer version | Stage against the exact current `MemoryRef`, then attempt replacement. |

The version and payload are recorded together in the evidence content. These
rules are application decisions, not library-provided source deduplication or
authentication. Ignoring an old event does not assert that its payload was true.

## A staged conflict is not permission to overwrite

Starting at version 1/team-A, two connections stage versions 2/team-B and
3/team-C against the same head. Version 2 wins. The stale version-3 commit raises
`RevisionConflict`, leaving the winner intact. The application then **re-reads
and re-applies its source policy**: version 3 is still newer, so it deliberately
stages a new exact-reference replacement. It does not silently rewrite the
old staged object's `replaces` reference.

If the competing writer instead submitted the same version/payload as the
winner, re-reading classifies it as a duplicate and no second write occurs.
Focused tests cover both paths, same-version disagreement, and out-of-order
events without timing assumptions.

Accepted updates invalidate a plan whose declared proof includes the old owner.
The example explicitly derives a replacement plan from version 3's reference;
replaying version 3 does not invalidate that valid new plan. Historical evidence
and the prior plan remain audit-readable.

An omitted-owner negative control stays supported despite routing to stale
team-A. Ingestion does not infer missing proof edges or establish source truth.
The application must declare complete dependencies and check decisions against
its external requirements.

This is not a generic connector or crash-safe external ingestion checkpoint.
Atomicity between an upstream acknowledgment/checkpoint and a SQLite commit,
arbitrary source ordering, source authenticity, and cross-process crash replay
are out of scope. Never use historical audit payloads as a fallback after blocked
recall. See [replacement semantics](semantics.md#creation-and-replacement),
[operations](operations.md), and the [proof cookbook](proof-cookbook.md).
