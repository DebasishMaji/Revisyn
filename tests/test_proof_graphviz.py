import json
import re
import runpy
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from revisyn import MemoryStore

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "proof_graphviz.py"


@pytest.fixture
def to_dot():
    return runpy.run_path(str(EXAMPLE))["to_dot"]


@pytest.fixture
def graph(tmp_path):
    with MemoryStore(tmp_path / "memory.sqlite3", namespace="private-namespace") as store:
        owner = store.observe("private-owner", "secret A", source="private-catalog/1").memory
        public = store.observe(
            "private-public", "secret health", source="private-contract/1"
        ).memory
        route = store.derive(
            "private-route", "secret route", supports=((owner.ref,),), rule="private-route/1"
        ).memory
        review = store.derive(
            "private-review", "secret review", supports=((owner.ref,),), rule="private-review/1"
        ).memory
        joint = store.derive(
            "private-joint",
            "secret joint",
            supports=((route.ref, review.ref),),
            rule="private-joint/1",
        ).memory
        plan = store.derive(
            "private-plan",
            "secret plan",
            supports=((joint.ref,), (public.ref,)),
            rule="private-plan/1",
        ).memory
        store.observe("private-owner", "secret B", source="private-catalog/2", replaces=owner.ref)
        yield store, plan, public


def labels(dot):
    return {
        match[1]: json.JSONDecoder().raw_decode(match[2])[0]
        for match in re.finditer(r"^  ([mc]\d+) \[(?:shape=diamond, )?label=(.*)$", dot, re.M)
    }


def check_whole_clauses(dot):
    nodes = labels(dot)
    edges = re.findall(r"^  ([mc]\d+) -> ([mc]\d+)", dot, re.M)
    assert all(source in nodes and target in nodes for source, target in edges)
    for node, label in nodes.items():
        if node.startswith("c"):
            required = int(label.splitlines()[1].split()[0])
            incoming = [source for source, target in edges if target == node]
            outgoing = [target for source, target in edges if source == node]
            assert len(incoming) == len(set(incoming)) == required
            assert len(outgoing) == 1
            assert all(source.startswith("m") for source in incoming)
            assert outgoing[0].startswith("m")
    return nodes, edges


def test_and_or_shared_ancestor_lifecycle_privacy_and_no_changes(graph, to_dot):
    store, plan, public = graph
    explanation = store.explain(plan.ref)
    before = [(memory.ref, store.history(memory.ref)) for memory in explanation.memories]
    changes = store._connection.total_changes
    dot = to_dot(explanation)
    nodes, edges = check_whole_clauses(dot)
    assert len(nodes) == 11
    assert len(edges) == 11
    assert "PARTIAL" not in dot
    assert nodes["m0"] == "m0: derived\nsupported"
    assert any(label.endswith("superseded") for label in nodes.values())
    assert any(label.endswith("invalidated") for label in nodes.values())
    shared = next(node for node, label in nodes.items() if label.endswith("fact\nsuperseded"))
    assert sum(source == shared for source, _ in edges) == 2
    for memory in explanation.memories:
        for private in (
            memory.ref.id,
            memory.ref.namespace,
            memory.key,
            memory.source,
            memory.content,
        ):
            assert private not in dot
    assert to_dot(explanation) == dot
    assert [(ref, store.history(ref)) for ref, _ in before] == before
    assert store._connection.total_changes == changes
    assert store.get(public.ref).state.value == "supported"


def test_retracted_conclusion_can_still_have_a_satisfied_clause(graph, to_dot):
    store, plan, _ = graph
    store.retract(plan.ref, reason="Reviewer withdrew approval.")
    explanation = store.explain(plan.ref)
    dot = to_dot(explanation)
    nodes, _ = check_whole_clauses(dot)
    assert nodes["m0"] == "m0: derived\nretracted"
    assert 'm0 [label="m0: derived\\nretracted", color="darkorange"' in dot
    assert len(explanation.satisfied_supports) == 1
    assert sum(label.endswith("premises supported") for label in nodes.values()) == 1


@pytest.mark.parametrize("max_nodes,max_edges", [(1, 0), (3, 100), (100, 2), (4, 3)])
def test_budgets_omit_only_whole_clauses(graph, to_dot, max_nodes, max_edges):
    dot = to_dot(graph[0].explain(graph[1].ref), max_nodes=max_nodes, max_edges=max_edges)
    nodes, edges = check_whole_clauses(dot)
    assert len(nodes) <= max_nodes
    assert len(edges) <= max_edges
    assert "PARTIAL rendering: omitted clauses are not failed proofs." in dot
    assert nodes["m0"].endswith("supported")


def test_hostile_unicode_and_literal_backslash_labels_stay_quoted(tmp_path, to_dot):
    hostile = 'key" ]; injected [label="bad"]; //\n雪\\N\\n'
    source = 'source "quoted" \\path\nnext'
    with MemoryStore(tmp_path / "labels.sqlite3", namespace="private") as store:
        fact = store.observe(hostile, "secret payload", source=source).memory
        explanation = store.explain(fact.ref)
    hidden = to_dot(explanation)
    dot = to_dot(explanation, include_metadata=True)
    assert len(labels(dot)) == 1
    assert labels(dot)["m0"] == (
        f"m0: fact\nsupported\nnamespace: private\nkey: {hostile}\nsource/rule: {source}"
    )
    assert "secret payload" not in dot
    assert "namespace:" not in hidden
    assert "source/rule:" not in hidden
    assert "injected" not in hidden
    assert dot.count("\n  m0 [") == 1


def test_incomplete_input_cannot_be_labeled_a_complete_proof(graph, to_dot):
    explanation = graph[0].explain(graph[1].ref)
    with pytest.raises(ValueError, match="missing a declared premise"):
        to_dot(replace(explanation, memories=(explanation.target,)), max_nodes=1)


@pytest.mark.parametrize("selection", ["key", "historical-reference", "metadata"])
def test_cli_audits_unsupported_or_historical_revisions_read_only(graph, selection):
    store, plan, _ = graph
    store.retract(plan.ref, reason="No longer authorized.")
    before = store.memories(include_history=True)
    history = store.history(plan.ref)
    if selection in ("key", "metadata"):
        arguments, expected_state = ["--key", plan.key], "retracted"
        if selection == "metadata":
            arguments.append("--include-metadata")
    else:
        old = next(
            memory
            for memory in store.explain(plan.ref).memories
            if memory.state.value == "superseded"
        )
        arguments, expected_state = ["--reference-id", old.ref.id], "superseded"
    result = subprocess.run(
        [
            sys.executable,
            str(EXAMPLE),
            str(store.path),
            "--namespace",
            plan.ref.namespace,
            *arguments,
        ],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert labels(result.stdout)["m0"].splitlines()[1] == expected_state
    if selection == "metadata":
        assert plan.key in result.stdout
        assert "may be sensitive" in result.stderr
        assert "secret plan" not in result.stdout
    else:
        assert plan.key not in result.stdout
        assert result.stderr == ""
    assert store.memories(include_history=True) == before
    assert store.history(plan.ref) == history


def test_cli_missing_database_is_not_created(tmp_path):
    path = tmp_path / "missing.sqlite3"
    result = subprocess.run(
        [sys.executable, str(EXAMPLE), str(path), "--namespace", "demo", "--key", "plan"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 1
    assert result.stdout == ""
    assert not path.exists()


@pytest.mark.parametrize(
    "arguments",
    [
        ["--demo", "--max-nodes", "0"],
        ["--demo", "--max-edges", "-1"],
        ["--demo", "--namespace", " "],
        ["--demo", "--key", "unexpected"],
    ],
)
def test_cli_rejects_invalid_budgets_and_selection_before_creating_a_demo(arguments):
    result = subprocess.run(
        [sys.executable, str(EXAMPLE), *arguments],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 2
    assert result.stdout == ""
