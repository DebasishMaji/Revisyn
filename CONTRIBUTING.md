# Contributing

## Find a task and open a pull request

First-time contributors are welcome. Browse
[good first issues](https://github.com/DebasishMaji/Revisyn/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22)
for small documentation and test tasks, or
[help wanted](https://github.com/DebasishMaji/Revisyn/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22help%20wanted%22)
for deeper work. Read the acceptance criteria and comment with your intended
approach so others can coordinate. A comment is not an exclusive reservation
or a promise of immediate maintainer review.

Fork the repository, clone your fork, and create a branch with
`git switch -c your-change`. Make a small, focused change, run the applicable
checks below, push the branch to your fork, and open a pull request against
`DebasishMaji/Revisyn:main`. Link the issue and explain the expected memory
decision or documentation improvement. Draft pull requests are welcome.

Discuss public API, schema, proof-semantics, dependency, and benchmark changes
in an issue before expanding the implementation. Bug reports should use
synthetic data and the issue template; never upload private stores,
credentials, or personal data.

## Review expectations and project policies

Use the [roadmap](ROADMAP.md) to find a bounded task and check linked pull
requests before duplicating work. `needs design` issues require an agreed
scenario and boundaries before implementation; area labels help find matching
documentation, tests, CI, or example work.

In the PR, connect each acceptance criterion to the relevant change and
evidence. State commands actually run, outcomes, and skipped checks with reasons.
For documentation, exercise runnable snippets. For behavior changes, include a
focused regression that fails without the fix; test-only coverage should state
the existing contract it exercises. Do not claim an independent test run from
reading code or someone else's CI.

CI from a first-time fork may wait for maintainer approval. A pending approval
is not a failed test; mention the run in the PR rather than bypassing the gate.
Review and revisions are collaborative and best effort, not a response-time
promise. Passing checks does not automatically approve or merge a contribution.

Follow [governance](GOVERNANCE.md) and the
[code of conduct](CODE_OF_CONDUCT.md). Vulnerabilities and sensitive findings
must use [private security reporting](SECURITY.md); ordinary bug templates are
public.

## Development and contract checks

Start with a stale-memory trace and the expected external-world decision.
The declared graph is not itself the correctness oracle.

```sh
uv sync --locked --extra langgraph
uv run --extra langgraph pytest
uv run --extra langgraph ruff check .
uv run --extra langgraph ruff format --check .
uv run --extra langgraph mypy
uv run --extra langgraph python examples/memory_retraction.py
uv run --extra langgraph python examples/langgraph_memory.py
uv build
```

Proof changes should cover conjunction, alternatives, shared descendants, and
an unaffected branch. Preserve immutable evidence versions and transaction-wide
rollback. Do not silently rebind an old proof to a replacement fact.

Retrieval must not return an invalidated current revision as supported.
Audit APIs deliberately expose historical content and must stay distinguishable
from guarded retrieval. Namespace selection is application-owned, not model-owned.

Optional integrations must not enter the core import path. Exercise guarded
tools inside a compiled graph. Unsupported results must contain no historical
payload, exposed keys must be application-controlled, and unexpected store errors
must propagate rather than turning into missing memories. Keep synchronous
SQLite work in the connection's owning thread.

Never open and close an existing database file outside SQLite: POSIX close can
release other connections' locks in the same process. Provision only a closed
private file, and preserve the child-process lock-retention regression.

Keep the independent oracle and missing-dependency failure in the laboratory.
A strong recomputation baseline matching Revisyn is the expected result.
Do not relabel plan reuse as executed-agent accuracy or support-check counts as
latency improvements. Contract changes require a new laboratory version.

Contributions are licensed under Apache 2.0. Keep credentials and personal data
out of fixtures, provenance labels, and screenshots.

CI runs the complete checks and wheel exercises on Linux with Python
3.11/3.12/3.13. The Python 3.11 job also uses the lockfile's mypy version to
check valid and deliberately invalid downstream consumers against the installed
core wheel, outside the checkout and without LangGraph. It verifies `py.typed`,
exact-reference recall, typed batch retrieval, and rejection of a bare-string
expected reference; this is not coverage of every type checker or Python
version. The checker version is logged.
A separate `macos-latest` job runs operations, crash-recovery, and spawned
batch-consistency tests on Python 3.12, without the optional integration extra,
under a 10-minute job timeout. That is targeted hosted-runner coverage, not a
claim about every macOS/Python or filesystem combination. Platform failures
need evidence, not broad skips or `continue-on-error`.

### Assess Python 3.14 separately

Use **Actions > CI > Run workflow** to request one Ubuntu Python 3.14 job.
It runs the existing full source suite, compiled graph and wheel exercises;
the macOS storage job and 3.11-specific downstream typing check do not run
on dispatch. Push and PR coverage is unchanged. This costs one runner job
per manual assessment, not an additional job per contribution.

To distinguish SQLite failures from optional integration failures, start in
a fresh checkout and run:

```sh
uv run --locked --python 3.14 pytest -q --ignore=tests/test_langgraph.py
uv run --locked --python 3.14 --extra langgraph pytest -q tests/test_langgraph.py
uv run --locked --python 3.14 --extra langgraph python examples/langgraph_memory.py
```

At `2766e39`, the first two commands passed 167 and 20 tests respectively
on standard CPython 3.14.3, arm64 macOS 27.0.1, SQLite 3.50.4. The lock
resolved LangGraph 1.2.18, langchain-core 1.7.0 and Pydantic 2.14.1.
The checkpoint example blocked reuse after the ownership change while
allowing the independent health check. The core wheel imported without
LangGraph; the same wheel with the locked extra ran the compiled example.
This assessment does not establish continuous 3.14 coverage or compatibility
with free-threaded builds, Windows, or arbitrary filesystems.
