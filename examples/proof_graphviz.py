"""Render a supplied declared proof as offline DOT text, never as reuse authority."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections import deque
from pathlib import Path
from tempfile import TemporaryDirectory

from revisyn import Explanation, Memory, MemoryRef, MemoryStore, RevisynError, State

COLORS = {
    State.SUPPORTED: "forestgreen",
    State.INVALIDATED: "firebrick",
    State.RETRACTED: "darkorange",
    State.SUPERSEDED: "gray50",
}


def _quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _limits(max_nodes: int, max_edges: int) -> None:
    for name, value, minimum in (("max_nodes", max_nodes, 1), ("max_edges", max_edges, 0)):
        if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
            raise ValueError(f"{name} must be an integer of at least {minimum}.")


def _revision(memory: Memory, node: str, *, metadata: bool, target: bool) -> str:
    label = f"{node}: {memory.kind.value}\n{memory.state.value}"
    if metadata:
        label += (
            f"\nnamespace: {memory.ref.namespace}\nkey: {memory.key}\nsource/rule: {memory.source}"
        )
    return (
        f"  {node} [label={_quote(label)}, color={_quote(COLORS[memory.state])}, "
        f"peripheries={2 if target else 1}];"
    )


def to_dot(
    explanation: Explanation,
    *,
    max_nodes: int = 100,
    max_edges: int = 200,
    include_metadata: bool = False,
) -> str:
    """Bound the rendering, not the upstream explain read; never emit a partial AND clause."""
    _limits(max_nodes, max_edges)
    if not isinstance(include_metadata, bool):
        raise ValueError("include_metadata must be a boolean.")
    memories = {memory.ref: memory for memory in explanation.memories}
    if memories.get(explanation.target.ref) != explanation.target:
        raise ValueError("Explanation must include its matching target revision.")
    nodes = {explanation.target.ref: "m0"}
    queue = deque([explanation.target.ref])
    lines = [
        _revision(explanation.target, "m0", metadata=include_metadata, target=True),
    ]
    clauses = edges = 0
    partial = False
    while queue:
        ref = queue.popleft()
        memory = memories[ref]
        for index, group in enumerate(memory.supports, 1):
            if not group or len(set(group)) != len(group):
                raise ValueError("Explanation contains an empty or duplicate-premise clause.")
            try:
                parents = [memories[parent] for parent in group]
            except KeyError as error:
                raise ValueError("Explanation is missing a declared premise.") from error
            new_parents = [parent for parent in parents if parent.ref not in nodes]
            if (
                len(nodes) + clauses + len(new_parents) + 1 > max_nodes
                or edges + len(group) + 1 > max_edges
            ):
                partial = True
                continue
            for parent in new_parents:
                node = f"m{len(nodes)}"
                nodes[parent.ref] = node
                queue.append(parent.ref)
                lines.append(_revision(parent, node, metadata=include_metadata, target=False))
            clause = f"c{clauses}"
            satisfied = all(parent.state is State.SUPPORTED for parent in parents)
            status = "premises supported" if satisfied else "premises unsupported"
            label = f"AND\n{len(group)} premises\n{status}"
            color = "forestgreen" if satisfied else "firebrick"
            lines.append(
                f"  {clause} [shape=diamond, label={_quote(label)}, color={_quote(color)}];"
            )
            lines.extend(f"  {nodes[parent]} -> {clause};" for parent in group)
            alternative = f"alternative {index} of {len(memory.supports)} (OR)"
            lines.append(f"  {clause} -> {nodes[ref]} [label={_quote(alternative)}];")
            clauses += 1
            edges += len(group) + 1
    status = (
        "PARTIAL rendering: omitted clauses are not failed proofs."
        if partial
        else "Complete rendering of the supplied declared proof ancestry."
    )
    title = status + "\nAudit only. Declared support is not truth or reuse authorization."
    return "\n".join(
        [
            "digraph proof {",
            f"  graph [label={_quote(title)}, labelloc=t, rankdir=BT];",
            "  node [shape=box];",
            *lines,
            "}",
            "",
        ]
    )


def demo() -> Explanation:
    with TemporaryDirectory(prefix="revisyn-proof-") as directory:
        with MemoryStore(Path(directory) / "memory.sqlite3", namespace="demo") as store:
            owner = store.observe("owner", "team-A", source="catalog/1").memory
            public = store.observe("public", "/health", source="contract/1").memory
            route = store.derive(
                "route", "ask-team-A", supports=((owner.ref,),), rule="route/1"
            ).memory
            review = store.derive(
                "review", "team-A-review", supports=((owner.ref,),), rule="review/1"
            ).memory
            joint = store.derive(
                "joint", "reviewed-route", supports=((route.ref, review.ref),), rule="joint/1"
            ).memory
            plan = store.derive(
                "plan", "/health", supports=((joint.ref,), (public.ref,)), rule="plan/1"
            ).memory
            store.observe("owner", "team-B", source="catalog/2", replaces=owner.ref)
            return store.explain(plan.ref)


def _selector(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("Revision selectors must not be blank.")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", nargs="?", type=Path)
    parser.add_argument("--demo", action="store_true", help="Use an isolated synthetic proof.")
    parser.add_argument("--namespace", type=_selector)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument(
        "--key", type=_selector, help="Select a current head; explanation is a separate read."
    )
    selection.add_argument(
        "--reference-id", type=_selector, help="Audit this exact revision, including history."
    )
    parser.add_argument("--max-nodes", type=int, default=100)
    parser.add_argument("--max-edges", type=int, default=200)
    parser.add_argument("--include-metadata", action="store_true")
    args = parser.parse_args()
    try:
        _limits(args.max_nodes, args.max_edges)
    except ValueError as error:
        parser.error(str(error))
    if args.demo:
        if any((args.database, args.namespace, args.key, args.reference_id)):
            parser.error("--demo cannot be combined with a database or revision selection.")
    elif args.database is None or not args.namespace or not (args.key or args.reference_id):
        parser.error("Supply a database, --namespace, and either --key or --reference-id.")
    try:
        if args.demo:
            explanation = demo()
        else:
            with MemoryStore(
                args.database, namespace=args.namespace, read_only=True, require_existing=True
            ) as store:
                ref = (
                    MemoryRef(args.namespace, args.reference_id)
                    if args.reference_id is not None
                    else store.inspect_current(args.key).ref
                )
                explanation = store.explain(ref)
        output = to_dot(
            explanation,
            max_nodes=args.max_nodes,
            max_edges=args.max_edges,
            include_metadata=args.include_metadata,
        )
    except (RevisynError, OSError, sqlite3.Error, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if args.include_metadata:
        print(
            "warning: logical keys, namespace and source/rule metadata may be sensitive.",
            file=sys.stderr,
        )
    print(output, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
