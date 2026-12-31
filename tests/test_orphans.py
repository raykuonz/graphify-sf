"""Locked acceptance tests for IT-0705 — ``graphify-sf orphans`` report (P1.1–P5.2).

Tests run against the fixture project ``tests/fixtures/orphans_project/`` scanned
through the normal CLI pipeline, plus direct hand-built graphs for edge cases
(self-loops, stub sources, multi-level contains propagation, pre-0.4 undirected
graphs, and scope boundary types).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).parent.parent
FIXTURE_PROJECT = Path(__file__).parent / "fixtures" / "orphans_project"

DEFAULT_SCOPE_SF_TYPES = frozenset(
    {
        "ApexClass",
        "CustomField",
        "Flow",
        "ValidationRule",
        "LWCComponent",
        "AuraComponent",
        "PermissionSet",
    }
)


def _scan_fixture(tmp_path: Path) -> Path:
    """Scan ``orphans_project`` via the normal pipeline and return ``graph.json``."""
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
    """Module-scoped scanned graph.json for ``tests/fixtures/orphans_project``."""
    return _scan_fixture(tmp_path_factory.mktemp("orphans_fixture"))


# ---------------------------------------------------------------------------
# P1 — command exists and runs
# ---------------------------------------------------------------------------


def test_p1_1_orphans_command_runs_on_fixture(fixture_graph, monkeypatch, capsys):
    """P1.1: graphify-sf orphans --graph <graph.json> exits 0 and prints a report."""
    code, out, err = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(fixture_graph)])
    assert code == 0, f"expected exit 0, got {code}; stderr={err!r}"
    assert out.startswith("Orphans: ")


def test_p1_2_missing_and_unreadable_graph_exits_nonzero(tmp_path, monkeypatch, capsys):
    """P1.2: a missing or unreadable graph path exits non-zero with a clear message and writes nothing."""
    missing = tmp_path / "does_not_exist.json"
    before_entries = set(tmp_path.iterdir())
    code, out, err = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(missing)])
    assert code != 0
    assert missing.name in err
    assert out == ""
    assert set(tmp_path.iterdir()) == before_entries

    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{not valid json", encoding="utf-8")
    before_corrupt = set(tmp_path.iterdir())
    code2, out2, err2 = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(corrupt)])
    assert code2 != 0
    assert corrupt.name in err2 or "json" in err2.lower() or "graph" in err2.lower()
    assert out2 == ""
    assert set(tmp_path.iterdir()) == before_corrupt


def test_p1_3_does_not_modify_graph_json(tmp_path, monkeypatch, capsys):
    """P1.3: the command does not modify graph.json (compare bytes and mtime before/after)."""
    graph_path = _scan_fixture(tmp_path)
    out_dir = graph_path.parent
    bytes_before = graph_path.read_bytes()
    mtime_before = graph_path.stat().st_mtime_ns
    files_before = sorted(p.name for p in out_dir.iterdir())

    code1, _, err1 = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(graph_path)])
    assert code1 == 0, err1
    code2, _, err2 = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(graph_path), "--json"])
    assert code2 == 0, err2

    assert graph_path.read_bytes() == bytes_before
    assert graph_path.stat().st_mtime_ns == mtime_before
    assert sorted(p.name for p in out_dir.iterdir()) == files_before


# ---------------------------------------------------------------------------
# P2 — definition
# ---------------------------------------------------------------------------


def test_p2_1_orphan_list(fixture_graph, monkeypatch, capsys):
    """P2.1: --json orphans list matches Caller, UnusedHelper, Account.Flag__c, F (by sf_type then name)."""
    raw = json.loads(fixture_graph.read_text(encoding="utf-8"))
    # Sanity: fixture exercises stub nodes created by the normal scan path (Contact from UsedClass SOQL).
    assert any(n.get("stub") is True for n in raw["nodes"]), "fixture must contain a stub node"

    code, out, err = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(fixture_graph), "--json"])
    assert code == 0, err
    doc = json.loads(out)

    pairs = [(item["sf_type"], item["name"]) for item in doc["orphans"]]
    assert pairs == [
        ("ApexClass", "Caller"),
        ("ApexClass", "UnusedHelper"),
        ("CustomField", "Account.Flag__c"),
        ("Flow", "F"),
    ]
    names = {item["name"] for item in doc["orphans"]}
    assert "UsedClass" not in names
    assert "Account.Used_Flag__c" not in names
    assert "AccountTrigger" not in names
    assert "Contact" not in names


def test_p2_2_contains_never_counts_as_use(fixture_graph, monkeypatch, capsys):
    """P2.2: Account.Flag__c is an orphan even though it has an inbound contains edge from Account."""
    raw = json.loads(fixture_graph.read_text(encoding="utf-8"))
    links = raw.get("links", raw.get("edges", []))
    contains_to_flag = [
        e for e in links if e.get("target") == "field_account_flag__c" and e.get("relation") == "contains"
    ]
    assert contains_to_flag, "fixture must have an inbound contains edge to Account.Flag__c"

    code, out, err = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(fixture_graph), "--json"])
    assert code == 0, err
    doc = json.loads(out)
    assert ("CustomField", "Account.Flag__c") in [(o["sf_type"], o["name"]) for o in doc["orphans"]]


def test_p2_3_referenced_field_is_not_orphan(fixture_graph, monkeypatch, capsys):
    """P2.3: Account.Used_Flag__c is not an orphan because Caller has a references edge to it."""
    raw = json.loads(fixture_graph.read_text(encoding="utf-8"))
    links = raw.get("links", raw.get("edges", []))
    ref_to_used_flag = [
        e
        for e in links
        if e.get("source") == "apex_caller"
        and e.get("target") == "field_account_used_flag__c"
        and e.get("relation") == "references"
    ]
    assert ref_to_used_flag, "fixture must have Caller --references--> Account.Used_Flag__c"

    code, out, err = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(fixture_graph), "--json"])
    assert code == 0, err
    doc = json.loads(out)
    assert "Account.Used_Flag__c" not in {o["name"] for o in doc["orphans"]}


def test_p2_4_self_loop_and_stub_source_never_count_as_use(tmp_path, monkeypatch, capsys):
    """P2.4: a self-loop edge on a node never makes it non-orphan; neither does an edge from a stub node."""
    graph_path = _write_hand_graph(
        tmp_path / "edge_cases.json",
        nodes=[
            {
                "id": "apex_selfloop",
                "label": "SelfLooper",
                "sf_type": "ApexClass",
                "source_file": "force-app/main/default/classes/SelfLooper.cls",
            },
            {
                "id": "apex_stub_target",
                "label": "OnlyStubCalled",
                "sf_type": "ApexClass",
                "source_file": "force-app/main/default/classes/OnlyStubCalled.cls",
            },
            {
                "id": "apex_ghost",
                "label": "GhostStub",
                "sf_type": "ApexClass",
                "source_file": None,
                "stub": True,
            },
        ],
        links=[
            {"source": "apex_selfloop", "target": "apex_selfloop", "relation": "calls"},
            {"source": "apex_ghost", "target": "apex_stub_target", "relation": "calls"},
        ],
    )

    code, out, err = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(graph_path), "--json"])
    assert code == 0, err
    doc = json.loads(out)
    assert doc["summary"] == {"nodes_in_scope": 2, "orphans": 2}
    assert [(o["sf_type"], o["name"]) for o in doc["orphans"]] == [
        ("ApexClass", "OnlyStubCalled"),
        ("ApexClass", "SelfLooper"),
    ]


def test_p2_5_child_use_propagation(fixture_graph, tmp_path, monkeypatch, capsys):
    """P2.5: child-use propagates recursively through contains; uncalled class with unused child is orphan."""
    # Verify on the scanned fixture that no edge points directly at apex_usedclass.
    raw = json.loads(fixture_graph.read_text(encoding="utf-8"))
    links = raw.get("links", raw.get("edges", []))
    direct_to_usedclass = [e for e in links if e.get("target") == "apex_usedclass"]
    assert direct_to_usedclass == [], "trigger call should land on ApexMethod, not ApexClass"

    code, out, err = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(fixture_graph), "--json"])
    assert code == 0, err
    doc = json.loads(out)
    names = {o["name"] for o in doc["orphans"]}
    assert "UsedClass" not in names
    assert "UnusedHelper" in names

    # Verify recursive multi-hop contains propagation AND older undirected graph.json (_src/_tgt).
    deep_graph = _write_hand_graph(
        tmp_path / "deep_contains.json",
        directed=False,
        nodes=[
            {
                "id": "apex_top",
                "label": "TopClass",
                "sf_type": "ApexClass",
                "source_file": "force-app/classes/TopClass.cls",
            },
            {
                "id": "apex_inner",
                "label": "InnerClass",
                "sf_type": "ApexClass",
                "source_file": "force-app/classes/TopClass.cls",
            },
            {
                "id": "method_inner_go",
                "label": "InnerClass.go()",
                "sf_type": "ApexMethod",
                "source_file": "force-app/classes/TopClass.cls",
            },
            {
                "id": "trigger_entry",
                "label": "EntryTrigger",
                "sf_type": "ApexTrigger",
                "source_file": "force-app/triggers/EntryTrigger.trigger",
            },
            {
                "id": "apex_dead",
                "label": "DeadClass",
                "sf_type": "ApexClass",
                "source_file": "force-app/classes/DeadClass.cls",
            },
        ],
        links=[
            {
                "source": "apex_top",
                "target": "apex_inner",
                "_src": "apex_top",
                "_tgt": "apex_inner",
                "relation": "contains",
            },
            {
                "source": "apex_inner",
                "target": "method_inner_go",
                "_src": "apex_inner",
                "_tgt": "method_inner_go",
                "relation": "contains",
            },
            {
                "source": "trigger_entry",
                "target": "method_inner_go",
                "_src": "trigger_entry",
                "_tgt": "method_inner_go",
                "relation": "calls",
            },
        ],
    )
    code2, out2, err2 = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(deep_graph), "--json"])
    assert code2 == 0, err2
    doc2 = json.loads(out2)
    assert [(o["sf_type"], o["name"]) for o in doc2["orphans"]] == [("ApexClass", "DeadClass")]


def test_p2_6_methods_not_listed(fixture_graph, monkeypatch, capsys):
    """P2.6: methods are not listed as orphans in default mode or --all (class is the report unit)."""
    for extra in ([], ["--all"]):
        code, out, err = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(fixture_graph), "--json", *extra])
        assert code == 0, err
        doc = json.loads(out)
        types_reported = {o["sf_type"] for o in doc["orphans"]}
        assert "ApexMethod" not in types_reported
        assert "LWCMethod" not in types_reported
        assert "AuraControllerMethod" not in types_reported
        assert "AuraHelperMethod" not in types_reported
        assert all("(" not in o["name"] for o in doc["orphans"])


# ---------------------------------------------------------------------------
# P3 — output shape
# ---------------------------------------------------------------------------


def test_p3_1_text_output_shape(fixture_graph, monkeypatch, capsys):
    """P3.1: text output matches documented header, grouped blocks, indentation, and ordering."""
    code, out, err = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(fixture_graph)])
    assert code == 0, err
    expected = (
        "Orphans: 4 of 6 nodes in scope\n"
        "\n"
        "ApexClass (2)\n"
        "  Caller\n"
        "  UnusedHelper\n"
        "\n"
        "CustomField (1)\n"
        "  Account.Flag__c\n"
        "\n"
        "Flow (1)\n"
        "  F\n"
    )
    assert out == expected


def test_p3_2_json_output_shape(fixture_graph, tmp_path, monkeypatch, capsys):
    """P3.2: --json matches documented schema; by_type omits types with zero orphans."""
    code, out, err = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(fixture_graph), "--json"])
    assert code == 0, err
    doc = json.loads(out)

    assert set(doc.keys()) == {"summary", "by_type", "orphans"}
    assert doc["summary"] == {"nodes_in_scope": 6, "orphans": 4}
    assert doc["by_type"] == {"ApexClass": 2, "CustomField": 1, "Flow": 1}
    assert len(doc["orphans"]) == 4
    for entry in doc["orphans"]:
        assert set(entry.keys()) == {"name", "sf_type", "file"}
        assert isinstance(entry["name"], str) and entry["name"]
        assert isinstance(entry["sf_type"], str) and entry["sf_type"]
        assert isinstance(entry["file"], str) and entry["file"]

    # Confirm by_type omits in-scope types that have 0 orphans.
    clean_graph = _write_hand_graph(
        tmp_path / "zero_flow_orphans.json",
        nodes=[
            {"id": "apex_a", "label": "OrphanCls", "sf_type": "ApexClass", "source_file": "force-app/OrphanCls.cls"},
            {"id": "flow_used", "label": "UsedFlow", "sf_type": "Flow", "source_file": "force-app/UsedFlow.flow"},
        ],
        links=[{"source": "apex_a", "target": "flow_used", "relation": "invokes"}],
    )
    code2, out2, err2 = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(clean_graph), "--json"])
    assert code2 == 0, err2
    doc2 = json.loads(out2)
    assert doc2["summary"] == {"nodes_in_scope": 2, "orphans": 1}
    assert doc2["by_type"] == {"ApexClass": 1}
    assert "Flow" not in doc2["by_type"]


def test_p3_3_limit_caps_rows_keeps_summary(fixture_graph, monkeypatch, capsys):
    """P3.3: --limit 1 keeps summary counts full and lists at most one row per type in text mode."""
    code, out, err = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(fixture_graph), "--limit", "1"])
    assert code == 0, err
    expected = (
        "Orphans: 4 of 6 nodes in scope\n"
        "\n"
        "ApexClass (2)\n"
        "  Caller\n"
        "\n"
        "CustomField (1)\n"
        "  Account.Flag__c\n"
        "\n"
        "Flow (1)\n"
        "  F\n"
    )
    assert out == expected


def test_p3_4_deterministic_output(fixture_graph, monkeypatch, capsys):
    """P3.4: running twice produces byte-identical output for both text and --json."""
    c1, out1, _ = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(fixture_graph)])
    c2, out2, _ = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(fixture_graph)])
    assert c1 == 0 and c2 == 0
    assert out1.encode("utf-8") == out2.encode("utf-8")

    j1, jout1, _ = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(fixture_graph), "--json"])
    j2, jout2, _ = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(fixture_graph), "--json"])
    assert j1 == 0 and j2 == 0
    assert jout1.encode("utf-8") == jout2.encode("utf-8")


# ---------------------------------------------------------------------------
# P4 — scope flags
# ---------------------------------------------------------------------------


def test_p4_1_default_scope_excludes_entry_points_and_containers(fixture_graph, tmp_path, monkeypatch, capsys):
    """P4.1: default scope excludes triggers, objects/containers, and LWR/OmniStudio entry points."""
    code, out, err = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(fixture_graph), "--json"])
    assert code == 0, err
    doc = json.loads(out)
    reported_types = set(doc["by_type"].keys())
    assert reported_types <= DEFAULT_SCOPE_SF_TYPES
    assert "ApexTrigger" not in reported_types
    assert "CustomObject" not in reported_types

    # Hand-built graph with one unreferenced node of each default type + entry-point/container types.
    nodes = [
        {"id": "n_apex", "label": "Cls1", "sf_type": "ApexClass", "source_file": "a.cls"},
        {"id": "n_field", "label": "Obj.F__c", "sf_type": "CustomField", "source_file": "f.xml"},
        {"id": "n_flow", "label": "Flow1", "sf_type": "Flow", "source_file": "fl.xml"},
        {"id": "n_vr", "label": "Obj: VR1", "sf_type": "ValidationRule", "source_file": "vr.xml"},
        {"id": "n_lwc", "label": "myCard", "sf_type": "LWCComponent", "source_file": "myCard.js"},
        {"id": "n_aura", "label": "legacyCmp", "sf_type": "AuraComponent", "source_file": "legacyCmp.cmp"},
        {"id": "n_ps", "label": "AdminPS", "sf_type": "PermissionSet", "source_file": "AdminPS.xml"},
        # Entry-point / container types that must be excluded from default scope:
        {"id": "n_trig", "label": "T1", "sf_type": "ApexTrigger", "source_file": "T1.trigger"},
        {"id": "n_obj", "label": "UnusedObj__c", "sf_type": "CustomObject", "source_file": "UnusedObj__c.xml"},
        {"id": "n_lwr", "label": "home", "sf_type": "DigitalExperienceRoute", "source_file": "content.json"},
        {"id": "n_omni", "label": "CheckoutOS", "sf_type": "OmniScript", "source_file": "CheckoutOS.os-meta.xml"},
    ]
    scope_graph = _write_hand_graph(tmp_path / "scope_matrix.json", nodes=nodes, links=[])
    code2, out2, err2 = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(scope_graph), "--json"])
    assert code2 == 0, err2
    doc2 = json.loads(out2)
    assert set(doc2["by_type"].keys()) == DEFAULT_SCOPE_SF_TYPES
    assert doc2["summary"] == {"nodes_in_scope": len(DEFAULT_SCOPE_SF_TYPES), "orphans": len(DEFAULT_SCOPE_SF_TYPES)}


def test_p4_2_types_flag_overrides_scope(fixture_graph, monkeypatch, capsys):
    """P4.2: --types ApexClass reports only Apex classes."""
    code, out, err = _run_cli(
        monkeypatch, capsys, ["orphans", "--graph", str(fixture_graph), "--types", "ApexClass", "--json"]
    )
    assert code == 0, err
    doc = json.loads(out)
    assert doc["summary"] == {"nodes_in_scope": 3, "orphans": 2}
    assert doc["by_type"] == {"ApexClass": 2}
    assert [(o["sf_type"], o["name"]) for o in doc["orphans"]] == [
        ("ApexClass", "Caller"),
        ("ApexClass", "UnusedHelper"),
    ]


def test_p4_3_all_flag_includes_every_sf_type(fixture_graph, tmp_path, monkeypatch, capsys):
    """P4.3: --all includes every sf_type outside the default scope under the same orphan definition."""
    code, out, err = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(fixture_graph), "--all", "--json"])
    assert code == 0, err
    doc = json.loads(out)
    # Fixture has 6 default-scope nodes + Account (CustomObject, in use) + AccountTrigger (ApexTrigger, orphan).
    # Stub Contact and ApexMethod nodes are excluded.
    assert doc["summary"] == {"nodes_in_scope": 8, "orphans": 5}
    assert doc["by_type"] == {
        "ApexClass": 2,
        "ApexTrigger": 1,
        "CustomField": 1,
        "Flow": 1,
    }
    assert ("ApexTrigger", "AccountTrigger") in [(o["sf_type"], o["name"]) for o in doc["orphans"]]
    assert "Account" not in {o["name"] for o in doc["orphans"]}

    # Also verify unreferenced CustomObject is included under --all.
    g = _write_hand_graph(
        tmp_path / "all_scope.json",
        nodes=[
            {"id": "n_obj", "label": "UnusedObj__c", "sf_type": "CustomObject", "source_file": "UnusedObj__c.xml"},
            {"id": "n_trig", "label": "T1", "sf_type": "ApexTrigger", "source_file": "T1.trigger"},
        ],
        links=[],
    )
    code2, out2, err2 = _run_cli(monkeypatch, capsys, ["orphans", "--graph", str(g), "--all", "--json"])
    assert code2 == 0, err2
    doc2 = json.loads(out2)
    assert doc2["summary"] == {"nodes_in_scope": 2, "orphans": 2}
    assert [(o["sf_type"], o["name"]) for o in doc2["orphans"]] == [
        ("ApexTrigger", "T1"),
        ("CustomObject", "UnusedObj__c"),
    ]


# ---------------------------------------------------------------------------
# P5 — docs
# ---------------------------------------------------------------------------


def test_p5_1_readme_documents_orphans():
    """P5.1: README command reference documents orphans and its flags."""
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    cmd_start = readme.index("## Command Reference")
    next_h2 = readme.index("\n## ", cmd_start + len("## Command Reference"))
    cmd_section = readme[cmd_start:next_h2]

    assert "graphify-sf orphans" in cmd_section
    for flag in ("--graph", "--json", "--types", "--all", "--limit"):
        assert flag in cmd_section, f"{flag} missing from README Command Reference"


def test_p5_2_changelog_unreleased_documents_orphans():
    """P5.2: CHANGELOG [Unreleased] -> Added mentions the orphans command."""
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

    assert "orphans" in added.lower()
