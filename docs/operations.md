# Embedded-worker operations

This is a local-storage operational baseline for a research-alpha SDK, not a
distributed memory service, compliance certification, or automatic recovery
system.

## Provisioning, ownership, and fail-closed startup

Provision a new store deliberately before admitting worker traffic:

```python
from revisyn import MemoryStore

with MemoryStore("/srv/agent/memory.sqlite3", namespace="orders"):
    pass
```

Workers should use `MemoryStore(path, namespace="orders", require_existing=True)`.
Missing or uninitialized state then fails rather than becoming a new empty
memory store. Default construction remains available for explicit first-time
provisioning and disposable examples. Do not put provisioning in an automatic
fallback after a worker-open error.

`require_existing` is not authentication of a database or mounted volume. A
different valid live file can still contain the wrong or incomplete history.
Deployment owners must keep the correct live volume authoritative.

Existing database files are opened only through SQLite. Opening and closing a
raw descriptor, even to check permissions, can release another connection's
process-wide POSIX locks; see [SQLite's locking caveat, section 2.2](https://www.sqlite.org/howtocorrupt.html).
Do not independently open/read/close a live database in the same process.
Use the store's read APIs and `snapshot_database` instead.

Deliberate first-time provisioning creates a private `0600` empty file in the
same directory, closes its descriptor, and publishes it with an exclusive hard
link. The temporary name is removed before SQLite connects. A concurrent
provisioner's file is never overwritten and still undergoes normal schema
validation. This requires local hard-link support when provisioning; opening an
existing store does not publish a file. Existing permissions are preserved, and
writable startup rejects files without effective-user read/write access.
File publication is not schema initialization, recovery, or authentication.

Create each connection in its owning process/thread, after fork. Reads, writes,
and close reject ownership misuse explicitly. Separate connections may share
the same trusted local SQLite file; writes remain serialized through
`BEGIN IMMEDIATE`, WAL, and `synchronous=FULL`. This is not distributed
coordination. Do not use network shares, synchronize live files with file-sync
tools, swap files under open connections, or mutate tables outside the SDK.
Do not alias live SQLite files with hard links; their WAL paths can differ.
`MemoryStore` rejects multiply-linked database files with `StoreUsageError` before
SQLite opens them, in writable, `require_existing`, and read-only modes. Capture
rejects such sources with `SnapshotUsageError` before reading them. Both the
original name and its alias are refused: link count cannot identify the filename
owning the authoritative WAL. Inspection archives also require an unaliased
database file. Normal symlinks are resolved to their target and remain supported.
Database paths must resolve to regular files: directories, FIFOs, sockets, and
devices are rejected before SQLite opens them. This avoids treating a pipe as
storage and potentially blocking during open; it does not authenticate a file.

The check covers current link count, not a database's history, missing or
misnamed WAL files, or aliases created after opening. Do not blindly remove
links or sidecars to make the check pass. Stop affected workers, preserve the
files, and establish the authoritative database/WAL pair before reopening.
No automatic repair or filename selection is performed. Capture also reserves
case-folded source/sidecar destinations on case-sensitive and case-insensitive filesystems.

## Read-only access and bounded operator pages

Existing stores must retain nonpartial unique indexes for `(namespace, id)`
revisions, `(namespace, key)` heads, and support memberships. Every component
uses `BINARY` collation, keeping differently cased identifiers distinct. Schema
markers and column names alone do not establish these invariants. Writable and
read-only startup and snapshot capture reject missing or incompatible identity
indexes with `SchemaError`, without attempting repair. This checks declared
index metadata, not database authenticity, provenance completeness, or access
control. Namespace selection remains trusted application configuration.

```python
with MemoryStore("memory.sqlite3", namespace="orders", read_only=True) as reader:
    plan = reader.recall("deploy-plan")
    page = reader.list_memories(limit=100)
    audit = reader.inspect_current("deploy-plan")
```

Read-only mode opens an existing file without initialization, migration, or WAL
conversion. Mutations raise `ReadOnlyStore`; SQLite also enforces query-only
access. Each read call takes a **fresh, consistent transaction**, so a long-lived
read-only retrieval tool sees evidence committed before its next call. It does
not hold a lifetime-stale read view. No read locks evidence across a later action.

`inspect_current`, `get`, and explanations are audit APIs, including unsupported
content. Use `recall` for operational reuse of a live store; never replace it
with audit retrieval.

```sh
revisyn list memory.sqlite3 --namespace orders --limit 100
revisyn inspect memory.sqlite3 --namespace orders --key deploy-plan
revisyn history memory.sqlite3 --namespace orders --id REVISION_ID --limit 100
revisyn status memory.sqlite3 --namespace orders --timeout 5
```

`list` returns heads by default; `--include-history` includes older revisions.
Use `next_sequence` as the next `--after-sequence`; history selects a fixed
revision ID. Page limits are integers from 1 through 1000 and cursors are
nonnegative SQLite integers. Each page is consistent, but separate pages can see
later commits; there is no multi-page frozen export session.
A replacement creates a later sequence, so a head-only traversal can show the
same logical key twice with different revisions if it changes between pages.
Retraction changes lifecycle state without creating a new memory sequence.
History pages enumerate revisions, not a frozen view of their lifecycle states;
later event pages can include newly committed events for the same selected
revision. Do not deduplicate revisions by logical key or assume a full page
always has a continuation.

Lists and inspection omit content unless `--include-payload` is supplied.
Keys, provenance, support references, and history reasons are still sensitive.
Page bounds limit **record count**, not payload/graph size or total query cost.
The old `memories`, `history`, and `explain` convenience APIs remain unbounded.
Both `memories(include_history=...)` and `list_memories(include_history=...)`
require an actual boolean; strings such as `"false"` are rejected rather than
turning a configuration value into an accidental historical-content export.
Enforce application payload/graph budgets and storage quotas independently.

`status` checks SQLite structure/foreign keys across the database and reports
state/event counts for the selected namespace. Namespace selection is trusted
configuration, not authorization. A namespace with no records is allowed; there
is no namespace registration or existence guarantee. `healthy=true` does not
prove evidence fresh, a rule sound, or provenance complete.

Commands emit JSON on stdout. Operational errors exit 1 with stderr; argument
errors exit 2; failed structural checks emit `healthy=false` JSON and exit 3.
Operator commands never bootstrap a missing file.
See [versioned CLI JSON examples](cli-json.md) for full reports and a reproducible
synthetic store.

## Full-database inspection snapshots

```sh
revisyn snapshot memory.sqlite3 --out archives/memory-incident.sqlite3 --timeout 30
revisyn status archives/memory-incident.sqlite3 --namespace orders
revisyn inspect archives/memory-incident.sqlite3 --namespace orders --key deploy-plan
```

```python
from revisyn import snapshot_database

receipt = snapshot_database("memory.sqlite3", "incident.sqlite3")
print(receipt.as_dict())
with MemoryStore("incident.sqlite3", namespace="orders", read_only=True) as audit:
    print(audit.status())
```

The destination directory must already exist and be trusted. The snapshot
contains **all namespaces, raw content, provenance, proofs, heads, and history**,
not just an operator's selected namespace. It is not an erasure, redaction, or
tenant-isolated export. Artifacts are mode `0600`; protect archive directories,
transport, and receipts with deployment-level controls.

SQLite backup captures a pinned, committed view including WAL data while live
writes continue. The resulting complete database is integrity/foreign-key
checked, tagged inspection-only, converted to standalone rollback journaling,
hashed, file-synced, and atomically published without overwriting existing files
or symlinks. Publication requires local hard-link and directory-sync support.
Long read views can retain WAL pages; monitor space during capture.

A distinct application ID/version quarantines the artifact from old and current
writable stores. The new read-only mode can audit it, but **`recall` on a
snapshot raises `SnapshotUsageError`**, even for a revision labeled supported.
That label describes the saved proof graph, not current evidence. This also
prevents a LangGraph retrieval tool from serving an archive as live authority.
Re-capturing a snapshot as fresh live evidence is rejected.

Receipts identify the artifact, creation time, source schema, captured global
event watermark, byte count, and SHA-256. The checksum is not a signature;
creation time is not proof that evidence was current then. Retain receipts
independently for transfer-integrity comparisons.

`snapshot_database` and the snapshot command share one deadline from capture
entry through source validation, backup, integrity checks, hashing, and
publication. Validation does not restart the copying budget. SQLite lock waits
use the smaller of the remaining budget (rounded up to milliseconds) and the
connection's existing busy timeout. An earlier storage error still propagates;
this does not introduce retries.

Timeouts remain cooperative checks during SQLite execution, backup chunks, and
hashing, not hard interruption of source opening or blocked filesystem calls.
Failures remove private temporary files. A failure after publication, such as
directory-sync failure, can leave a complete artifact without a success receipt.
Preserve and investigate it instead of retrying with overwrite or blindly
deleting a possibly consumed artifact.

## Incident triage: a blocked plan is not missing evidence

Keep the exception type or recall outcome, SDK/Python/SQLite versions, trusted
namespace, logical key, and expected reference. Protect source labels, keys,
and reasons as well as payloads. Public bug reports should use synthetic
evidence, not a copied production store.

| Symptom | Safe next step | Do not do this |
|---|---|---|
| `UnsupportedMemory` during recall | Stop reuse of that plan. Determine which declared proof lost support; re-derive explicitly only from validated replacement evidence. | Fall back to `get`, `explain`, cached tool output, or old conversation content as if supported. |
| `MemoryNotFound` | Verify the application-owned key and namespace and whether authoritative ingestion completed. | Select another namespace automatically or treat absence as authorization to act. |
| `RevisionConflict` | Re-read the current head and decide whether the proposed source update or saved plan still applies. | Retry a stale payload against the newest head without making a new source/authorization decision. |
| `KeyConflict` | Distinguish duplicate ingestion from an intentional replacement, which needs the exact current reference. | Manufacture a new key to evade the conflict or replace an unrelated revision. |
| `NamespaceMismatch` | Correct the trusted store/reference pairing. | Drop namespace information or assume namespace selection is an access-control boundary. |
| `ReadOnlyStore` or `SnapshotUsageError` | Separate audit access from the intended live store. A historical archive can be inspected but cannot authorize reuse. | Edit archive markers or reopen an inspection snapshot as a writable store. |
| Missing state under `require_existing=True` | Stop affected operational retrieval and verify the path/mount with the application owner. | Start an empty replacement store and treat its lack of invalidations as safety. |
| `SchemaError` or a refused hard-link/nonregular path | Preserve the files and establish the authoritative regular database/WAL pair and compatible schema. | Delete sidecars/aliases blindly or manually change schema markers. |
| `StoreUsageError` for process/thread ownership | Construct a separate connection in the receiving process/thread; route existing calls to their owner. | Disable thread checks, share an inherited post-fork connection, or swallow the error as a missing memory. |
| Snapshot failure after a destination appeared | Protect the artifact; publication may precede a failed sync or final deadline check. | Delete/overwrite it automatically or claim success without a successful receipt. |

An unaffected branch may remain supported: a blocked plan does not justify
blanket invalidation or erasure of every memory. Conversely, an audit page
showing `supported` in an old archive is not current authority. A passing
structural report cannot detect an omitted source dependency.

Use the [proof cookbook](proof-cookbook.md) to reproduce support loss and
explicit rebuilding, and the [status recipe](recipes.md) to distinguish CLI
error classes. Neither is an in-place repair procedure. Retraction preserves
audit history and does not retract content already supplied to a model.

## Recovery, retention, and production acceptance

An old store can resurrect a plan whose evidence was subsequently retracted.
There is **no automatic restore or supported snapshot-promotion API**. Do not
rewrite snapshot markers to bypass quarantine, replace live state with an old
file, or copy a WAL database's main file alone.

For process failure with an intact live database, reopen the same file with
`require_existing=True` and recheck through `recall`. For missing/corrupt state,
stop operational retrieval/actions and rebuild only from authoritative sources
under application-owned validation. The library does not reconstruct omitted
evidence, revoke already-issued model context, or undo external actions.

Exercise the actual graph sizes, source-update delays, concurrency, cancellation,
disk exhaustion, volume loss, and operator procedures before production use.
Alert on storage/ownership/schema errors, unexpected empty state, disk/WAL growth,
and snapshot failures. Protect plaintext databases and sidecars with access
control and encryption at rest. Define archive retention and audit export
externally; retraction preserves history and is not data erasure. These
safeguards do not establish regulatory compliance or production adoption.

These boundaries also apply to exports, framework checkpoints, and model-visible
context. See the [content-lifecycle inventory](content-lifecycle.md) for the
surfaces retained after retraction and application-owned access/retention checks.

## Application integration review

Review the ingestion/retrieval application and its actual evidence sources,
not only the graph engine. For each row, retain a synthetic scenario, expected
world-state decision, returned references, and the observed reuse outcome.
Engine agreement alone cannot establish that the source graph is complete.

| Boundary | Acceptance evidence to collect |
|---|---|
| Source authority | Define who authenticates each source, how freshness is established, and how duplicate/out-of-order updates are handled. A provenance label does none of these. |
| Declared dependencies | Include every premise the decision needs. Retain an omitted-dependency negative control and a world-state oracle independent of engine traversal. |
| Alternatives | Losing one AND premise blocks its clause; a separate complete OR proof may survive without unnecessarily invalidating its descendants. |
| Replacement identity | Even identical content gets a new reference. Old proofs do not silently substitute it, and derived plans are rebuilt explicitly. |
| Concurrent ingestion | A stale `replaces` reference fails without overwriting another writer. Re-read and apply source policy rather than blindly retrying the old payload. |
| Operational retrieval | Guard reuse with `recall` or `recall_many`; missing/unsupported results never fall back to historical content or cached model context. |
| Saved decisions | Check exact references when the application requires specific revisions. A supported newer head is not necessarily the saved plan's evidence. |
| Read-to-action gap | Exercise an evidence update after retrieval but before action. The application must define its consequence policy; a read transaction supplies no action-spanning lease. |
| Namespace and ownership | Namespace/key selection is trusted configuration, not authorization. Create each connection in its owning process/thread and enforce external access controls. |
| Storage and archives | Missing live state fails closed; old snapshots cannot authorize recall. Retention/erasure obligations include full-database archives and prior model context outside the SDK. |

Use the [proof cookbook](proof-cookbook.md) and
[batch decision recipe](recipes.md#build-a-decision-from-one-batch-then-reject-stale-reuse)
as controlled starting traces. Their success does not authenticate a source,
validate a named rule, or establish that a live application's dependency graph
is complete.

Document unresolved evidence delays, payload/graph limits, and action-boundary
assumptions explicitly. This alpha does not provide automatic dependency
extraction, source-checkpoint atomicity, distributed storage, model erasure, or
snapshot promotion. An accepted deployment is not proof of algorithmic novelty.
