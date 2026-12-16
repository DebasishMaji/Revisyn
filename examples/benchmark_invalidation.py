"""Opt-in local SQLite measurement; see docs/laboratory.md."""

import argparse
import json
import platform
import random
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from revisyn import MemoryRef, MemoryStore, State

Graph = list[tuple[tuple[int, ...], ...]]
SHAPES = ("chain", "diamonds", "alternatives")


def graph(shape: str, nodes: int) -> Graph:
    if nodes < 6 or shape not in SHAPES:
        raise ValueError("Choose a known shape and at least six nodes.")
    # 0 is retracted. 1 and its child 2 form an unaffected branch.
    spec: Graph = [(), (), ((1,),)]
    anchor = 0
    for i in range(3, nodes):
        if shape == "chain":
            spec.append(((anchor,),))
            anchor = i
        elif (i - 3) % 3 < 2:
            spec.append(((anchor,),))
        else:
            join = ((i - 2, i - 1),)
            spec.append(join if shape == "diamonds" else (*join, (2,)))
            anchor = i if shape == "diamonds" else 0
    return spec


def recompute(spec: Graph) -> list[State]:
    states: list[State] = []
    for i, clauses in enumerate(spec):
        if not clauses:
            states.append(State.RETRACTED if i == 0 else State.SUPPORTED)
        else:
            supported = any(all(states[p] == State.SUPPORTED for p in clause) for clause in clauses)
            states.append(State.SUPPORTED if supported else State.INVALIDATED)
    return states


def measure(spec: Graph, path: Path, payload: str) -> dict[str, int]:
    refs: list[MemoryRef] = []
    with MemoryStore(path, namespace="bench") as store:
        start = perf_counter_ns()
        for i, clauses in enumerate(spec):
            if clauses:
                supports = tuple(tuple(refs[p] for p in clause) for clause in clauses)
                change = store.derive(str(i), payload, supports=supports, rule="synthetic")
            else:
                change = store.observe(str(i), payload, source="synthetic")
            refs.append(change.memory.ref)
        seeded = perf_counter_ns()
        update = store.retract(refs[0], reason="benchmark")
        committed = perf_counter_ns()
        expected = recompute(spec)
        evaluated = perf_counter_ns()
        for i, (ref, state) in enumerate(zip(refs, expected, strict=True)):
            actual = store.get(ref).state
            if actual != state:
                raise RuntimeError(f"Node {i}: expected {state}, got {actual}")
    return {
        "seed_ns": seeded - start,
        "sqlite_retraction_ns": committed - seeded,
        "python_recompute_ns": evaluated - committed,
        "invalidated": len(update.invalidated),
        "rechecked": len(update.rechecked),
        "preserved": len(update.preserved),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nodes", type=int, default=100)
    parser.add_argument("--samples", type=int, default=1)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.nodes < 6 or args.samples < 1:
        parser.error("--nodes must be at least 6 and --samples at least 1")
    payload = random.Random(args.seed).randbytes(16).hex()
    runs = []
    with TemporaryDirectory() as directory:
        for shape in SHAPES:
            spec = graph(shape, args.nodes)
            runs.append(
                {
                    "shape": shape,
                    "nodes": len(spec),
                    "clauses": sum(map(len, spec)),
                    "premise_edges": sum(len(clause) for clauses in spec for clause in clauses),
                    "samples": [
                        measure(spec, Path(directory) / f"{shape}-{i}.db", payload)
                        for i in range(args.samples)
                    ],
                }
            )
    print(
        json.dumps(
            {
                "python": platform.python_version(),
                "sqlite": sqlite3.sqlite_version,
                "platform": platform.platform(),
                "seed": args.seed,
                "payload_utf8_bytes": len(payload.encode()),
                "sample_count_per_shape": args.samples,
                "retracted_key": "0",
                "runs": runs,
            }
        )
    )


if __name__ == "__main__":
    main()
