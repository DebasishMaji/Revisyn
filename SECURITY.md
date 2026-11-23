# Security policy

## Reporting a vulnerability

GitHub private vulnerability reporting is enabled for this repository. Use
[Report a vulnerability](https://github.com/DebasishMaji/Revisyn/security/advisories/new)
to share a sensitive finding with repository maintainers.

Do not disclose exploit details, credentials, private memory stores, source
content, or personal data in public issues or pull requests. Use a minimal
synthetic reproduction, and include:

- Affected version or commit, Python/SQLite versions, and operating system.
- Expected boundary, observed failure, and the required attacker capabilities.
- Reproduction steps, selected namespace, and potential impact.
- Any proposed mitigation and its limitations.

If the private form is unavailable, do not fall back to a public exploit report.
Check the repository security tab and use GitHub Support for reporting-channel
problems. This policy designates no separate security inbox or paid bounty.

## Maintenance and coordination

Security triage and fixes are best effort on current `main`. Older alpha
versions have no guaranteed maintenance window; report their findings anyway.
There is no guaranteed response or remediation time, support agreement, or
production-certification claim.

Keep sensitive details in the private report while maintainers assess scope
and discuss remediation and disclosure. Publication timing should account for
affected users and available mitigations rather than a promised fixed deadline.
A bugfix commit does not itself prove that deployed applications are protected.

## Boundaries to keep in mind

Revisyn relies on trusted namespace configuration, declared proofs, source
validation, and a local filesystem honoring SQLite durability. Graph support
does not establish truth, provenance labels do not authenticate sources, and
namespace filtering is not access control. The library does not make untrusted
database files safe to open. State these preconditions in a report.

Stores and inspection snapshots contain plaintext content, provenance, and
history across namespaces. Retraction is not erasure. Audit APIs may expose
unsupported content; operational reuse belongs behind `recall`, not `get` or
`explain`. A checksum is not a signature and snapshots cannot authorize reuse.

Use isolated temporary fixtures, not another person's data. Do not delete WAL
files or edit quarantine markers in a live store. Consult
[operations](docs/operations.md) and [semantics](docs/semantics.md) for supported
boundaries and the limits of point-in-time retrieval.
