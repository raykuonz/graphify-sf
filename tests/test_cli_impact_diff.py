"""Locked acceptance tests for IT-0706 — ``graphify-sf impact`` and ``graphify-sf diff`` (P1.1–P4.2).

Tests run against the fixture project ``tests/fixtures/impact_diff_project/`` scanned
through the normal CLI pipeline (an Apex class calling another class, an LWC importing
the second class, and a Flow calling the first), plus hand-built graph.json documents
for traversal and diff edge cases.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).parent.parent
FIXTURE_PROJECT = Path(__file__).parent / "fixtures" / "impact_diff_project"


def _scan_fixture(tmp_path: Path) -> Path:
    """Scan ``impact_diff_project`` via the normal pipeline and return ``graph.json``."""
    from graphify_sf.__main__ import _run_pipeline

    out_dir = tmp_path / "out"
    _run_pipeline(
        FIXTURE_PROJECT,
        out_dir,
        update=False,
        directed=False,
        no_viz=True,
        max_workers=1,
        force=True,
    )
    return out_dir / "graph.json"


def _write_hand_graph(path: Path, nodes: list[dict], links: list[dict], *, directed: bool = True) -> Path:
    """Write a minimal node-link graph.json file for unit-level edge cases."""
    payload = {
        "directed": directed,
        "multigraph": directed,
        "graph": {},
        "nodes": nodes,
        "links": links,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def _run_cli(monkeypatch, capsys, argv: list[str]) -> tuple[int, str, str]:
    """Invoke ``graphify_sf.__main__.main`` with *argv* and return (exit_code, stdout, stderr)."""
    from graphify_sf.__main__ import main

    monkeypatch.setattr("sys.argv", ["graphify-sf", *argv])
    exit_code = 0
    try:
        main()
    except SystemExit as exc:
        code = exc.code
        exit_code = 0 if code is None else (int(code) if isinstance(code, int) else 1)
    captured = capsys.readouterr()
    return exit_code, captured.out, captured.err


@pytest.fixture(scope="module")
def fixture_graph(tmp_path_factory) -> Path:
    """Module-scoped scanned graph.json for ``tests/fixtures/impact_diff_project``."""
    return _scan_fixture(tmp_path_factory.mktemp("impact_diff_fixture"))


# ---------------------------------------------------------------------------
# P1 — commands exist
# ---------------------------------------------------------------------------


def test_p1_1_impact_command_exists_and_prints_header(fixture_graph, monkeypatch, capsys):
    """P1.1: graphify-sf impact '<node>' --graph <graph.json> exits 0 and prints the header line."""
    code, out, err = _run_cli(
        monkeypatch,
        capsys,
        ["impact", "TargetService.compute()", "--graph", str(fixture_graph)],
    )
    assert code == 0, f"expected exit 0, got {code}; stderr={err!r}"
    first_line = out.splitlines()[0] if out else ""
    assert first_line == "Impact of TargetService.compute() (reverse, depth 3): 5 nodes"


def test_p1_2_diff_command_exists_and_prints_counts(fixture_graph, tmp_path, monkeypatch, capsys):
    """P1.2: graphify-sf diff <a.json> <b.json> exits 0 and prints the counts."""
    raw = json.loads(fixture_graph.read_text(encoding="utf-8"))
    head_raw = json.loads(json.dumps(raw))
    head_raw["nodes"].append(
        {
            "id": "apex_extraservice",
            "label": "ExtraService",
            "sf_type": "ApexClass",
            "file_type": "apex",
            "source_file": "force-app/main/default/classes/ExtraService.cls",
        }
    )
    head_raw["links"].append(
        {
            "source": "apex_extraservice",
            "target": "apex_callerservice",
            "relation": "calls",
            "confidence": "EXTRACTED",
        }
    )
    head_path = tmp_path / "head.json"
    head_path.write_text(json.dumps(head_raw, indent=2), encoding="utf-8")

    code, out, err = _run_cli(monkeypatch, capsys, ["diff", str(fixture_graph), str(head_path)])
    assert code == 0, f"expected exit 0, got {code}; stderr={err!r}"
    first_line = out.splitlines()[0] if out else ""
    assert first_line == "Diff: +1/-0 nodes, +1/-0 edges"


def test_p1_3_missing_graph_exits_nonzero_and_writes_nothing(fixture_graph, tmp_path, monkeypatch, capsys):
    """P1.3: a missing graph path exits non-zero for both, with a message and no output file written."""
    missing = tmp_path / "missing_graph.json"
    before = set(tmp_path.iterdir())

    code_imp, out_imp, err_imp = _run_cli(
        monkeypatch,
        capsys,
        ["impact", "TargetService.compute()", "--graph", str(missing)],
    )
    assert code_imp != 0
    assert missing.name in err_imp
    assert out_imp == ""
    assert set(tmp_path.iterdir()) == before

    code_diff_base, out_db, err_db = _run_cli(monkeypatch, capsys, ["diff", str(missing), str(fixture_graph)])
    assert code_diff_base != 0
    assert missing.name in err_db
    assert out_db == ""
    assert set(tmp_path.iterdir()) == before

    code_diff_head, out_dh, err_dh = _run_cli(monkeypatch, capsys, ["diff", str(fixture_graph), str(missing)])
    assert code_diff_head != 0
    assert missing.name in err_dh
    assert out_dh == ""
    assert set(tmp_path.iterdir()) == before

    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{not valid json", encoding="utf-8")
    before_corrupt = set(tmp_path.iterdir())

    code_imp_bad, out_ib, err_ib = _run_cli(
        monkeypatch,
        capsys,
        ["impact", "TargetService.compute()", "--graph", str(corrupt)],
    )
    assert code_imp_bad != 0
    assert err_ib.strip() != ""
    assert out_ib == ""
    assert set(tmp_path.iterdir()) == before_corrupt

    code_diff_bad, out_dbad, err_dbad = _run_cli(monkeypatch, capsys, ["diff", str(corrupt), str(fixture_graph)])
    assert code_diff_bad != 0
    assert err_dbad.strip() != ""
    assert out_dbad == ""
    assert set(tmp_path.iterdir()) == before_corrupt


def test_p1_4_impact_unknown_node_exits_2_and_prints_name(fixture_graph, monkeypatch, capsys):
    """P1.4: impact on an unknown node name exits 2 and prints the name."""
    code, out, err = _run_cli(
        monkeypatch,
        capsys,
        ["impact", "DoesNotExistClass", "--graph", str(fixture_graph)],
    )
    assert code == 2
    assert "DoesNotExistClass" in err
    assert out == ""


# ---------------------------------------------------------------------------
# P2 — impact traversal
# ---------------------------------------------------------------------------


def test_p2_1_reverse_default_lists_direct_caller_at_distance_1(fixture_graph, tmp_path, monkeypatch, capsys):
    """P2.1: reverse (default) from a called class/method lists the direct caller at distance 1."""
    code, out, err = _run_cli(
        monkeypatch,
        capsys,
        ["impact", "CallerService", "--graph", str(fixture_graph), "--json"],
    )
    assert code == 0, err
    doc = json.loads(out)
    assert doc["direction"] == "reverse"
    assert doc["depth"] == 3
    assert doc["source"] == "CallerService"
    assert doc["nodes"] == [{"name": "RunCallerFlow", "sf_type": "Flow", "distance": 1}]

    # Also verify reverse from TargetService.compute() reaches both direct callers at distance 1.
    code2, out2, err2 = _run_cli(
        monkeypatch,
        capsys,
        ["impact", "TargetService.compute()", "--graph", str(fixture_graph), "--json"],
    )
    assert code2 == 0, err2
    doc2 = json.loads(out2)
    dist1 = {n["name"] for n in doc2["nodes"] if n["distance"] == 1}
    assert "CallerService.run()" in dist1
    assert "serviceViewer" in dist1

    # Hand-built direct class-to-class graph.
    g = _write_hand_graph(
        tmp_path / "direct.json",
        nodes=[
            {"id": "apex_a", "label": "ClassA", "sf_type": "ApexClass"},
            {"id": "apex_b", "label": "ClassB", "sf_type": "ApexClass"},
        ],
        links=[
            {"source": "apex_a", "target": "apex_b", "relation": "calls", "confidence": "EXTRACTED"},
        ],
    )
    code3, out3, err3 = _run_cli(monkeypatch, capsys, ["impact", "ClassB", "--graph", str(g), "--json"])
    assert code3 == 0, err3
    doc3 = json.loads(out3)
    assert doc3["nodes"] == [{"name": "ClassA", "sf_type": "ApexClass", "distance": 1}]


def test_p2_2_depth_controls_transitive_reach(fixture_graph, tmp_path, monkeypatch, capsys):
    """P2.2: --depth 1 stops at distance 1; --depth 5 includes the transitive caller at distance 2+."""
    # On scanned fixture from TargetService.compute():
    # dist 1: CallerService.run(), TargetService, serviceViewer
    # dist 2: CallerService
    # dist 3: RunCallerFlow
    c1, out1, err1 = _run_cli(
        monkeypatch,
        capsys,
        ["impact", "TargetService.compute()", "--depth", "1", "--graph", str(fixture_graph), "--json"],
    )
    assert c1 == 0, err1
    d1 = json.loads(out1)
    assert d1["depth"] == 1
    assert {n["name"] for n in d1["nodes"]} == {"CallerService.run()", "TargetService", "serviceViewer"}
    assert all(n["distance"] == 1 for n in d1["nodes"])

    c5, out5, err5 = _run_cli(
        monkeypatch,
        capsys,
        ["impact", "TargetService.compute()", "--depth", "5", "--graph", str(fixture_graph), "--json"],
    )
    assert c5 == 0, err5
    d5 = json.loads(out5)
    assert d5["depth"] == 5
    by_name = {n["name"]: n["distance"] for n in d5["nodes"]}
    assert by_name["CallerService.run()"] == 1
    assert by_name["CallerService"] == 2
    assert by_name["RunCallerFlow"] == 3

    # Hand-built 3-node chain: Flow1 -> ClassA -> ClassB
    chain = _write_hand_graph(
        tmp_path / "chain.json",
        nodes=[
            {"id": "flow_1", "label": "Flow1", "sf_type": "Flow"},
            {"id": "apex_a", "label": "ClassA", "sf_type": "ApexClass"},
            {"id": "apex_b", "label": "ClassB", "sf_type": "ApexClass"},
        ],
        links=[
            {"source": "flow_1", "target": "apex_a", "relation": "calls", "confidence": "EXTRACTED"},
            {"source": "apex_a", "target": "apex_b", "relation": "calls", "confidence": "EXTRACTED"},
        ],
    )
    ch1, ch_out1, ch_err1 = _run_cli(
        monkeypatch, capsys, ["impact", "ClassB", "--depth", "1", "--graph", str(chain), "--json"]
    )
    assert ch1 == 0, ch_err1
    assert json.loads(ch_out1)["nodes"] == [{"name": "ClassA", "sf_type": "ApexClass", "distance": 1}]

    ch5, ch_out5, ch_err5 = _run_cli(
        monkeypatch, capsys, ["impact", "ClassB", "--depth", "5", "--graph", str(chain), "--json"]
    )
    assert ch5 == 0, ch_err5
    assert json.loads(ch_out5)["nodes"] == [
        {"name": "ClassA", "sf_type": "ApexClass", "distance": 1},
        {"name": "Flow1", "sf_type": "Flow", "distance": 2},
    ]


def test_p2_3_direction_forward_and_both(fixture_graph, monkeypatch, capsys):
    """P2.3: --direction forward lists what the node points at instead; both includes both sides."""
    cf, out_f, err_f = _run_cli(
        monkeypatch,
        capsys,
        ["impact", "CallerService", "--direction", "forward", "--depth", "2", "--graph", str(fixture_graph), "--json"],
    )
    assert cf == 0, err_f
    df = json.loads(out_f)
    assert df["direction"] == "forward"
    assert df["nodes"] == [
        {"name": "CallerService.run()", "sf_type": "ApexMethod", "distance": 1},
        {"name": "TargetService.compute()", "sf_type": "ApexMethod", "distance": 2},
    ]

    cb, out_b, err_b = _run_cli(
        monkeypatch,
        capsys,
        ["impact", "CallerService", "--direction", "both", "--depth", "1", "--graph", str(fixture_graph), "--json"],
    )
    assert cb == 0, err_b
    db = json.loads(out_b)
    assert db["direction"] == "both"
    assert db["nodes"] == [
        {"name": "CallerService.run()", "sf_type": "ApexMethod", "distance": 1},
        {"name": "RunCallerFlow", "sf_type": "Flow", "distance": 1},
    ]


def test_p2_4_relation_filter_restricts_edges_and_matches_mcp(fixture_graph, tmp_path, monkeypatch, capsys):
    """P2.4: --relation calls restricts the walked edges to that relation and matches MCP bfs_impact."""
    from graphify_sf import serve
    from graphify_sf.__main__ import _load_graph_from_json

    code, out, err = _run_cli(
        monkeypatch,
        capsys,
        [
            "impact",
            "TargetService.compute()",
            "--relation",
            "calls",
            "--depth",
            "5",
            "--graph",
            str(fixture_graph),
            "--json",
        ],
    )
    assert code == 0, err
    doc = json.loads(out)
    assert doc["nodes"] == [
        {"name": "CallerService.run()", "sf_type": "ApexMethod", "distance": 1},
        {"name": "serviceViewer", "sf_type": "LWCComponent", "distance": 1},
    ]

    # Parity check against MCP bfs_impact on the same graph and parameters.
    G, _ = _load_graph_from_json(fixture_graph)
    monkeypatch.setattr(serve, "_G", G)
    mcp_res = serve._tool_bfs_impact(
        {
            "node": "TargetService.compute()",
            "direction": "reverse",
            "max_depth": 5,
            "relation_filter": "calls",
        }
    )
    assert mcp_res["found"] is True
    mcp_pairs = sorted((n["depth"], n["label"]) for n in mcp_res["nodes"])
    cli_pairs = [(n["distance"], n["name"]) for n in doc["nodes"]]
    assert cli_pairs == mcp_pairs

    # Hand-built graph with mixed relations and an INFERRED calls edge.
    mixed = _write_hand_graph(
        tmp_path / "mixed_rel.json",
        nodes=[
            {"id": "a", "label": "ClassA", "sf_type": "ApexClass"},
            {"id": "b", "label": "ClassB", "sf_type": "ApexClass"},
            {"id": "c", "label": "ClassC", "sf_type": "ApexClass"},
            {"id": "d", "label": "ClassD", "sf_type": "ApexClass"},
            {"id": "e", "label": "InferredCaller", "sf_type": "ApexClass"},
        ],
        links=[
            {"source": "d", "target": "a", "relation": "calls", "confidence": "EXTRACTED"},
            {"source": "a", "target": "b", "relation": "calls", "confidence": "EXTRACTED"},
            {"source": "c", "target": "b", "relation": "references", "confidence": "EXTRACTED"},
            {"source": "e", "target": "b", "relation": "calls", "confidence": "INFERRED"},
        ],
    )
    cm, out_m, err_m = _run_cli(
        monkeypatch,
        capsys,
        ["impact", "ClassB", "--relation", "calls", "--depth", "5", "--graph", str(mixed), "--json"],
    )
    assert cm == 0, err_m
    assert json.loads(out_m)["nodes"] == [
        {"name": "ClassA", "sf_type": "ApexClass", "distance": 1},
        {"name": "ClassD", "sf_type": "ApexClass", "distance": 2},
    ]


def test_p2_5_source_node_never_in_own_result(tmp_path, monkeypatch, capsys):
    """P2.5: the source node itself is never in its own result (even with cycles and self-loops)."""
    cyclic = _write_hand_graph(
        tmp_path / "cyclic.json",
        nodes=[
            {"id": "a", "label": "NodeA", "sf_type": "ApexClass"},
            {"id": "b", "label": "NodeB", "sf_type": "ApexClass"},
        ],
        links=[
            {"source": "a", "target": "a", "relation": "calls", "confidence": "EXTRACTED"},
            {"source": "a", "target": "b", "relation": "calls", "confidence": "EXTRACTED"},
            {"source": "b", "target": "a", "relation": "calls", "confidence": "EXTRACTED"},
        ],
    )
    for direction in ("reverse", "forward", "both"):
        code, out, err = _run_cli(
            monkeypatch,
            capsys,
            ["impact", "NodeA", "--direction", direction, "--depth", "5", "--graph", str(cyclic), "--json"],
        )
        assert code == 0, err
        doc = json.loads(out)
        names = [n["name"] for n in doc["nodes"]]
        assert "NodeA" not in names
        assert names == ["NodeB"]


def test_p2_6_json_shape_and_deterministic_sort(fixture_graph, monkeypatch, capsys):
    """P2.6: --json matches the documented shape, sorted by distance then name."""
    code, out, err = _run_cli(
        monkeypatch,
        capsys,
        ["impact", "TargetService.compute()", "--graph", str(fixture_graph), "--json"],
    )
    assert code == 0, err
    doc = json.loads(out)
    assert set(doc.keys()) == {"source", "direction", "depth", "nodes"}
    assert doc["source"] == "TargetService.compute()"
    assert doc["direction"] == "reverse"
    assert doc["depth"] == 3
    for entry in doc["nodes"]:
        assert set(entry.keys()) == {"name", "sf_type", "distance"}
    assert doc["nodes"] == [
        {"name": "CallerService.run()", "sf_type": "ApexMethod", "distance": 1},
        {"name": "TargetService", "sf_type": "ApexClass", "distance": 1},
        {"name": "serviceViewer", "sf_type": "LWCComponent", "distance": 1},
        {"name": "CallerService", "sf_type": "ApexClass", "distance": 2},
        {"name": "RunCallerFlow", "sf_type": "Flow", "distance": 3},
    ]

    # Text output groups by sf_type and sorts within each block by distance then label.
    ct, out_t, err_t = _run_cli(
        monkeypatch,
        capsys,
        ["impact", "TargetService.compute()", "--graph", str(fixture_graph)],
    )
    assert ct == 0, err_t
    expected_text = (
        "Impact of TargetService.compute() (reverse, depth 3): 5 nodes\n"
        "\n"
        "ApexClass (2)\n"
        "  TargetService (distance 1)\n"
        "  CallerService (distance 2)\n"
        "\n"
        "ApexMethod (1)\n"
        "  CallerService.run() (distance 1)\n"
        "\n"
        "Flow (1)\n"
        "  RunCallerFlow (distance 3)\n"
        "\n"
        "LWCComponent (1)\n"
        "  serviceViewer (distance 1)\n"
    )
    assert out_t == expected_text


# ---------------------------------------------------------------------------
# P3 — diff
# ---------------------------------------------------------------------------


def test_p3_1_diff_single_node_and_edge_change(tmp_path, monkeypatch, capsys):
    """P3.1: two hand-built graphs differing in one node and one edge report each in the right list."""
    base = _write_hand_graph(
        tmp_path / "base.json",
        nodes=[
            {"id": "apex_a", "label": "ClassA", "sf_type": "ApexClass"},
            {"id": "apex_b", "label": "ClassB", "sf_type": "ApexClass"},
        ],
        links=[
            {"source": "apex_a", "target": "apex_b", "relation": "calls"},
        ],
    )
    head = _write_hand_graph(
        tmp_path / "head.json",
        nodes=[
            {"id": "apex_a", "label": "ClassA", "sf_type": "ApexClass"},
            {"id": "apex_b", "label": "ClassB", "sf_type": "ApexClass"},
            {"id": "apex_c", "label": "ClassC", "sf_type": "ApexClass"},
        ],
        links=[
            {"source": "apex_a", "target": "apex_b", "relation": "calls"},
            {"source": "apex_b", "target": "apex_c", "relation": "calls"},
        ],
    )

    c_add, out_add, err_add = _run_cli(monkeypatch, capsys, ["diff", str(base), str(head), "--json"])
    assert c_add == 0, err_add
    doc_add = json.loads(out_add)
    assert doc_add == {
        "nodes_added": [{"name": "ClassC", "sf_type": "ApexClass"}],
        "nodes_removed": [],
        "edges_added": [{"source": "ClassB", "target": "ClassC", "relation": "calls"}],
        "edges_removed": [],
    }

    c_rem, out_rem, err_rem = _run_cli(monkeypatch, capsys, ["diff", str(head), str(base), "--json"])
    assert c_rem == 0, err_rem
    doc_rem = json.loads(out_rem)
    assert doc_rem == {
        "nodes_added": [],
        "nodes_removed": [{"name": "ClassC", "sf_type": "ApexClass"}],
        "edges_added": [],
        "edges_removed": [{"source": "ClassB", "target": "ClassC", "relation": "calls"}],
    }


def test_p3_2_diff_identical_graph_reports_no_changes(fixture_graph, monkeypatch, capsys):
    """P3.2: a graph compared with itself reports nothing added or removed and exits 0."""
    code, out, err = _run_cli(monkeypatch, capsys, ["diff", str(fixture_graph), str(fixture_graph)])
    assert code == 0, err
    assert "no changes" in out.lower()
    assert out.splitlines()[0] == "Diff: +0/-0 nodes, +0/-0 edges (no changes)"

    cj, out_j, err_j = _run_cli(monkeypatch, capsys, ["diff", str(fixture_graph), str(fixture_graph), "--json"])
    assert cj == 0, err_j
    assert json.loads(out_j) == {
        "nodes_added": [],
        "nodes_removed": [],
        "edges_added": [],
        "edges_removed": [],
    }


def test_p3_3_diff_json_deterministic_sorting(tmp_path, monkeypatch, capsys):
    """P3.3: --json lists nodes_added/nodes_removed/edges_added/edges_removed, deterministically sorted."""
    base_a = _write_hand_graph(
        tmp_path / "base_a.json",
        nodes=[
            {"id": "k", "label": "Keep", "sf_type": "ApexClass"},
            {"id": "r2", "label": "OldFlow", "sf_type": "Flow"},
            {"id": "r1", "label": "OldApex", "sf_type": "ApexClass"},
        ],
        links=[
            {"source": "r2", "target": "k", "relation": "references"},
            {"source": "r1", "target": "k", "relation": "calls"},
        ],
    )
    head_a = _write_hand_graph(
        tmp_path / "head_a.json",
        nodes=[
            {"id": "k", "label": "Keep", "sf_type": "ApexClass"},
            {"id": "a2", "label": "NewFlow", "sf_type": "Flow"},
            {"id": "a1", "label": "NewApex", "sf_type": "ApexClass"},
        ],
        links=[
            {"source": "a2", "target": "k", "relation": "references"},
            {"source": "a1", "target": "k", "relation": "calls"},
        ],
    )
    # Same graphs with reversed JSON input ordering to prove determinism is input-order independent.
    base_b = _write_hand_graph(
        tmp_path / "base_b.json",
        nodes=list(reversed(json.loads(base_a.read_text(encoding="utf-8"))["nodes"])),
        links=list(reversed(json.loads(base_a.read_text(encoding="utf-8"))["links"])),
    )
    head_b = _write_hand_graph(
        tmp_path / "head_b.json",
        nodes=list(reversed(json.loads(head_a.read_text(encoding="utf-8"))["nodes"])),
        links=list(reversed(json.loads(head_a.read_text(encoding="utf-8"))["links"])),
    )

    c1, out1, err1 = _run_cli(monkeypatch, capsys, ["diff", str(base_a), str(head_a), "--json"])
    c2, out2, err2 = _run_cli(monkeypatch, capsys, ["diff", str(base_b), str(head_b), "--json"])
    assert c1 == 0 and c2 == 0, f"{err1} / {err2}"
    assert out1.encode("utf-8") == out2.encode("utf-8")

    doc = json.loads(out1)
    assert set(doc.keys()) == {"nodes_added", "nodes_removed", "edges_added", "edges_removed"}
    assert doc["nodes_added"] == [
        {"name": "NewApex", "sf_type": "ApexClass"},
        {"name": "NewFlow", "sf_type": "Flow"},
    ]
    assert doc["nodes_removed"] == [
        {"name": "OldApex", "sf_type": "ApexClass"},
        {"name": "OldFlow", "sf_type": "Flow"},
    ]
    assert doc["edges_added"] == [
        {"source": "NewApex", "target": "Keep", "relation": "calls"},
        {"source": "NewFlow", "target": "Keep", "relation": "references"},
    ]
    assert doc["edges_removed"] == [
        {"source": "OldApex", "target": "Keep", "relation": "calls"},
        {"source": "OldFlow", "target": "Keep", "relation": "references"},
    ]


def test_p3_4_diff_text_output_counts_grouping_and_determinism(tmp_path, monkeypatch, capsys):
    """P3.4: text output puts counts on the first line and groups the lists; running twice gives identical bytes."""
    base = _write_hand_graph(
        tmp_path / "t_base.json",
        nodes=[
            {"id": "k", "label": "Keep", "sf_type": "ApexClass"},
            {"id": "old", "label": "OldClass", "sf_type": "ApexClass"},
        ],
        links=[
            {"source": "old", "target": "k", "relation": "calls"},
        ],
    )
    head = _write_hand_graph(
        tmp_path / "t_head.json",
        nodes=[
            {"id": "k", "label": "Keep", "sf_type": "ApexClass"},
            {"id": "new_a", "label": "NewClass", "sf_type": "ApexClass"},
            {"id": "new_f", "label": "NewFlow", "sf_type": "Flow"},
        ],
        links=[
            {"source": "new_a", "target": "k", "relation": "calls"},
            {"source": "new_f", "target": "new_a", "relation": "invokes"},
        ],
    )

    c1, out1, err1 = _run_cli(monkeypatch, capsys, ["diff", str(base), str(head)])
    c2, out2, err2 = _run_cli(monkeypatch, capsys, ["diff", str(base), str(head)])
    assert c1 == 0 and c2 == 0, f"{err1} / {err2}"
    assert out1.encode("utf-8") == out2.encode("utf-8")

    expected = (
        "Diff: +2/-1 nodes, +2/-1 edges\n"
        "\n"
        "Nodes added (2)\n"
        "  ApexClass (1)\n"
        "    + NewClass\n"
        "  Flow (1)\n"
        "    + NewFlow\n"
        "\n"
        "Nodes removed (1)\n"
        "  ApexClass (1)\n"
        "    - OldClass\n"
        "\n"
        "Edges added (2)\n"
        "  calls (1)\n"
        "    + NewClass -> Keep\n"
        "  invokes (1)\n"
        "    + NewFlow -> NewClass\n"
        "\n"
        "Edges removed (1)\n"
        "  calls (1)\n"
        "    - OldClass -> Keep\n"
    )
    assert out1 == expected


def test_p3_5_diff_fail_on_change_exit_codes(tmp_path, monkeypatch, capsys):
    """P3.5: --fail-on-change exits 1 when something changed and 0 when nothing did (both directions)."""
    base = _write_hand_graph(
        tmp_path / "f_base.json",
        nodes=[{"id": "a", "label": "ClassA", "sf_type": "ApexClass"}],
        links=[],
    )
    head = _write_hand_graph(
        tmp_path / "f_head.json",
        nodes=[
            {"id": "a", "label": "ClassA", "sf_type": "ApexClass"},
            {"id": "b", "label": "ClassB", "sf_type": "ApexClass"},
        ],
        links=[],
    )

    # Without --fail-on-change: always 0 even when changed.
    c_no_flag, _, err_nf = _run_cli(monkeypatch, capsys, ["diff", str(base), str(head)])
    assert c_no_flag == 0, err_nf

    # With --fail-on-change and changes (addition direction): exit 1.
    c_add, out_add, _ = _run_cli(monkeypatch, capsys, ["diff", str(base), str(head), "--fail-on-change"])
    assert c_add == 1
    assert "+1/-0 nodes" in out_add

    # With --fail-on-change and changes (removal direction, JSON mode): exit 1.
    c_rem, out_rem, _ = _run_cli(monkeypatch, capsys, ["diff", str(head), str(base), "--fail-on-change", "--json"])
    assert c_rem == 1
    assert json.loads(out_rem)["nodes_removed"] == [{"name": "ClassB", "sf_type": "ApexClass"}]

    # With --fail-on-change and no changes: exit 0.
    c_same, out_same, err_same = _run_cli(monkeypatch, capsys, ["diff", str(base), str(base), "--fail-on-change"])
    assert c_same == 0, err_same
    assert "no changes" in out_same.lower()


# ---------------------------------------------------------------------------
# P4 — docs
# ---------------------------------------------------------------------------


def test_p4_1_readme_documents_impact_and_diff():
    """P4.1: README command reference documents impact and diff with their flags."""
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    cmd_start = readme.index("## Command Reference")
    next_h2 = readme.index("\n## ", cmd_start + len("## Command Reference"))
    cmd_section = readme[cmd_start:next_h2]

    assert "graphify-sf impact" in cmd_section
    for flag in ("--direction", "--depth", "--relation", "--json", "--graph"):
        assert flag in cmd_section, f"{flag} missing from README Command Reference"

    assert "graphify-sf diff" in cmd_section
    for flag in ("--json", "--fail-on-change"):
        assert flag in cmd_section, f"{flag} missing from README Command Reference"


def test_p4_2_changelog_unreleased_documents_impact_and_diff():
    """P4.2: CHANGELOG [Unreleased] -> Added mentions both impact and diff commands."""
    changelog = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    unreleased_start = changelog.index(
        "## ["
    )  # the latest section: [Unreleased] before a release, the release section after
    next_release = changelog.index("\n## [", unreleased_start + 1)
    unreleased = changelog[unreleased_start:next_release]

    assert "### Added" in unreleased
    added_start = unreleased.index("### Added")
    next_sub = unreleased.find("\n### ", added_start + 1)
    added = unreleased[added_start:] if next_sub == -1 else unreleased[added_start:next_sub]

    assert "impact" in added.lower()
    assert "diff" in added.lower()
