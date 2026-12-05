# Contributor roadmap

The goal is an auditable reuse gate for evidence-dependent memory, not automatic
truth discovery or an all-purpose memory platform. Current functionality and
evidence are described in the [README](README.md). Rows below distinguish
published starting resources from remaining proposals; an issue link alone
does not mean work is delivered.

Issue threads are the source of truth for status, assignees, design decisions,
and linked pull requests. These stages express priorities, not release dates,
mandatory dependencies, or promises that every proposal will merge.

## 1. Make guarded use and storage contracts easier to verify

| Opportunity | Starting point |
|---|---|
| [AND/OR troubleshooting cookbook](https://github.com/DebasishMaji/Revisyn/issues/1) | Published [proof cookbook](docs/proof-cookbook.md), including an omitted-premise negative control. |
| [Literal-percent/Unicode path coverage](https://github.com/DebasishMaji/Revisyn/issues/2) | Preserve recall freshness and archive restrictions at unusual paths; good first issue. |
| [Batch-retrieval decision recipe](https://github.com/DebasishMaji/Revisyn/issues/5) | Published [batch decision walkthrough](docs/recipes.md#build-a-decision-from-one-batch-then-reject-stale-reuse); it does not imply an evidence lease or semantic agreement. |
| [Pagination under changing heads](https://github.com/DebasishMaji/Revisyn/issues/6) | Deterministic two-connection head/history/event interleaving cases now live in `tests/test_operations.py`. |
| [Focused macOS storage CI](https://github.com/DebasishMaji/Revisyn/issues/8) | A Python 3.12 storage/crash job is configured; consult actual workflow results rather than assuming a platform pass. |

Evidence gate: examples must use guarded recall, not historical audit as a
fallback. Regressions must preserve immutable references, namespace scope,
per-call read consistency, and inspection-only snapshot restrictions.

Use the [application integration review](docs/operations.md#application-integration-review)
to record remaining source/decision assumptions. The core also rejects
nonregular database paths and nonboolean historical-audit flags.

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

## 4. Extend graph tooling and integration evidence

The [enterprise scenarios](docs/enterprise-scenarios.md) and rule/citation
examples are published starting resources, not implementations of the proposals
below. Check live assignees, design discussion, and linked PRs before coding.

The [bounded AND/OR DOT example](examples/proof_graphviz.py) is now published
for [#11](https://github.com/DebasishMaji/Revisyn/issues/11), pending issue
review. Rendering caps do not bound the upstream explanation read.

| Contribution area | Open proposals |
|---|---|
| Documentation entry points | [Retention inventory #9](https://github.com/DebasishMaji/Revisyn/issues/9), [CLI JSON reference #10](https://github.com/DebasishMaji/Revisyn/issues/10) |
| Graph inspection and auditing | [AND/OR DOT export #11](https://github.com/DebasishMaji/Revisyn/issues/11) (implementation published; review), [independent semantic auditor #20](https://github.com/DebasishMaji/Revisyn/issues/20) |
| Application policy and graph integration | [Evidence freshness #12](https://github.com/DebasishMaji/Revisyn/issues/12), [LangGraph bundle retrieval #13](https://github.com/DebasishMaji/Revisyn/issues/13), [access-review revocation #14](https://github.com/DebasishMaji/Revisyn/issues/14) |
| Storage failure and concurrency evidence | [SQLite write exhaustion #15](https://github.com/DebasishMaji/Revisyn/issues/15), [multiprocess batch recall #16](https://github.com/DebasishMaji/Revisyn/issues/16) |
| Compatibility evidence | [Downstream wheel typing #17](https://github.com/DebasishMaji/Revisyn/issues/17), [optional dependency floors #18](https://github.com/DebasishMaji/Revisyn/issues/18), [Python 3.14 assessment #19](https://github.com/DebasishMaji/Revisyn/issues/19) |

`needs design` means the boundary must be discussed before implementation;
it is not approval of a public API, dependency, connector, or release commitment.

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
