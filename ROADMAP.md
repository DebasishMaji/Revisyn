# Contributor roadmap

The goal is an auditable reuse gate for evidence-dependent memory, not automatic
truth discovery or an all-purpose memory platform. Current functionality and
evidence are described in the [README](README.md); the work below is proposed or
in progress, **not already delivered**.

Issue threads are the source of truth for status, assignees, design decisions,
and linked pull requests. These stages express priorities, not release dates,
mandatory dependencies, or promises that every proposal will merge.

## 1. Make guarded use and storage contracts easier to verify

| Opportunity | Starting point |
|---|---|
| [AND/OR troubleshooting cookbook](https://github.com/DebasishMaji/Revisyn/issues/1) | Small, runnable documentation recipes; good first issue. |
| [Literal-percent/Unicode path coverage](https://github.com/DebasishMaji/Revisyn/issues/2) | Preserve recall freshness and archive restrictions at unusual paths; good first issue. |
| [Batch-retrieval decision recipe](https://github.com/DebasishMaji/Revisyn/issues/5) | A consistent read is not an evidence lease or semantic agreement; good first issue. |
| [Pagination under changing heads](https://github.com/DebasishMaji/Revisyn/issues/6) | Deterministic interleaving and creation-sequence cursor behavior. |
| [Focused macOS storage CI](https://github.com/DebasishMaji/Revisyn/issues/8) | Continuous coverage beyond the existing Linux matrix. |

Evidence gate: examples must use guarded recall, not historical audit as a
fallback. Regressions must preserve immutable references, namespace scope,
per-call read consistency, and inspection-only snapshot restrictions.

## 2. Strengthen independent correctness and scaling evidence

| Opportunity | Evidence required |
|---|---|
| [Generated-graph benchmark](https://github.com/DebasishMaji/Revisyn/issues/3) | Reproducible measurements, independent support agreement, and separate seeding/oracle/SQLite workloads. |
| [Mixed replacement-history oracle](https://github.com/DebasishMaji/Revisyn/issues/4) | Independent recomputation, immutable revision lifecycle, and transaction rollback across mixed changes. |

Retain complete AND/OR proofs, shared descendants, an unaffected branch, and an
omitted-dependency counterexample. Support-check counts are not latency or
executed-agent accuracy. Benchmarks remain opt-in without fixed timing gates.

## 3. Demonstrate application-owned evidence handling

[Versioned evidence ingestion](https://github.com/DebasishMaji/Revisyn/issues/7)
is an offline example of duplicate source events, out-of-order policy, and
stale replacement conflicts. Source validation and checkpoint policy stay
application-owned; a provenance string is not authenticated evidence.

The shared [Aegentra composition proposal](https://github.com/DebasishMaji/Aegentra/issues/9)
tracks a separate example joining memory reuse and uncertain external effects.
Coordinate there rather than creating a second tracking issue.

Evidence gate: explicit input policies, deterministic duplicate/stale-write
cases, no silent proof rebinding, and no atomicity claim spanning source
checkpoints, memory reads, and provider writes. Discuss design before adding
an example dependency or public API.

## What is deliberately not promised

There is no planned date for production certification, a stable 1.0 API,
automatic dependency extraction, model unlearning, snapshot promotion,
Windows support, distributed storage, or a universal ingestion connector.
Proposals require evidence and explicit scope agreement, not a roadmap checkbox.

Research publication is a separate process governed by the
[research evidence gates](docs/research.md). Community PRs, issue count, or a
matching oracle do not establish novelty or adoption.

To start, read [CONTRIBUTING.md](CONTRIBUTING.md), the
[governance policy](GOVERNANCE.md), and the
[code of conduct](CODE_OF_CONDUCT.md). Report sensitive findings through
[SECURITY.md](SECURITY.md).
