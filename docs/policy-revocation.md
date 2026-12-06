# Selective invalidation in an access-review plan

```sh
uv run python examples/policy_revocation.py
```

This offline example uses synthetic boolean role bindings and policy versions,
not real identities or an enforcement system. An independent `PolicyTable`
evaluates application decisions without reading Revisyn lifecycle flags:

```text
primary = role_bound AND policy_allows
alternative = primary OR (emergency_bound AND emergency_allows)
```

The corresponding declared proofs each contain **both** premises. Replacing
the primary policy with a revocation blocks the primary plan but preserves the
alternative plan through its complete emergency proof. Revoking the emergency
role then removes the remaining alternative. An unrelated documentation branch
remains supported throughout.

Restoring a policy creates new immutable evidence, not a rebind of old proofs.
The old primary plan remains invalidated until the application explicitly
derives a replacement plan using the restored policy's exact reference. Old
content and support references remain available for audit.

The negative control deliberately omits the policy premise. After revocation,
that plan remains graph-supported even though the independent policy table
denies the primary action. Revisyn cannot infer the missing dependency:
**supported does not mean authorized, true, complete, or fresh**.

The observed report separates primary blocking, alternative preservation and
loss, the misleading omitted-dependency result, and explicit rebuilding. Focused
tests check those transitions against the independent table. No access token,
model, network, new dependency, or production authorization claim is involved.

Applications own validation, rule completeness, identity, and the eventual
action boundary. A support check is not a lease across later dispatch. Memory
invalidation does not undo prior external actions or remove text from model
context. Read the [proof cookbook](proof-cookbook.md),
[execution semantics](semantics.md), and [operations guide](operations.md).
