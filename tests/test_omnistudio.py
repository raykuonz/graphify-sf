"""Locked acceptance tests for IT-0701 — OmniStudio extraction (P1.1–P6.3).

Every test runs on fixture projects under ``tests/fixtures/omni_*`` built from
the verified Metadata API shapes, through the public detect -> extract -> build
pipeline.
"""

from __future__ import annotations

import json
import shutil
from collections import Counter
from pathlib import Path

from graphify_sf.build import build_from_json, deduplicate_by_label
from graphify_sf.detect import detect
from graphify_sf.extract import extract

REPO_ROOT = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures"

OMNI_SF_TYPES = frozenset(
    {
        "OmniScript",
        "OmniIntegrationProcedure",
        "OmniUiCard",
        "OmniDataTransform",
    }
)


def _extract_and_build(project: Path):
    """Run the public detect -> extract -> dedup -> build path."""
    det = detect(project)
    ext = extract(det, parallel=False)
    nodes, edges = deduplicate_by_label(ext["nodes"], ext["edges"])
    G = build_from_json({"nodes": nodes, "edges": edges})
    return det, ext, G


def _run_full_pipeline(project: Path, out_dir: Path) -> dict:
    """Run the full CLI pipeline and return parsed graph.json."""
    from graphify_sf.__main__ import _run_pipeline

    _run_pipeline(project, out_dir, update=False, directed=False, no_viz=True, max_workers=1, force=True)
    return json.loads((out_dir / "graph.json").read_text(encoding="utf-8"))


def _edges_between(G, src_id: str, tgt_id: str) -> list[dict]:
    """Return all edge attribute dicts from src_id to tgt_id in MultiDiGraph G."""
    if not G.has_edge(src_id, tgt_id):
        return []
    return list(G[src_id][tgt_id].values())


def _nodes_by_type(G, sf_type: str) -> list[tuple[str, dict]]:
    return [(nid, data) for nid, data in G.nodes(data=True) if data.get("sf_type") == sf_type]


# ---------------------------------------------------------------------------
# P1 — detection
# ---------------------------------------------------------------------------


def test_p1_1_detect_all_four_omnistudio_types(tmp_path):
    """P1.1: fixture with all four OmniStudio dirs reports all four types with exact counts."""
    det, _, G = _extract_and_build(FIXTURES / "omni_all_types")

    assert len(det["files"]["omnistudio"]) == 4
    counts = Counter(data.get("sf_type") for _, data in G.nodes(data=True) if data.get("sf_type") in OMNI_SF_TYPES)
    assert counts == {
        "OmniScript": 1,
        "OmniIntegrationProcedure": 1,
        "OmniUiCard": 1,
        "OmniDataTransform": 1,
    }

    # Singular and plural directory spellings must all be accepted.
    alt_proj = tmp_path / "alt_spellings"
    shutil.copytree(FIXTURES / "omni_all_types", alt_proj)
    default_dir = alt_proj / "force-app" / "main" / "default"
    (default_dir / "omniScripts").rename(default_dir / "omniScript")
    (default_dir / "omniIntegrationProcedures").rename(default_dir / "omniIntegrationProcedure")
    (default_dir / "omniUiCard").rename(default_dir / "omniUiCards")
    (default_dir / "omniDataTransforms").rename(default_dir / "omniDataTransform")

    alt_det, _, alt_G = _extract_and_build(alt_proj)
    assert len(alt_det["files"]["omnistudio"]) == 4
    alt_counts = Counter(
        data.get("sf_type") for _, data in alt_G.nodes(data=True) if data.get("sf_type") in OMNI_SF_TYPES
    )
    assert alt_counts == counts


def test_p1_2_removed_omni_dirs_matches_empty_project(tmp_path):
    """P1.2: removing the four OmniStudio dirs yields the same node/edge counts as empty project."""
    stripped = tmp_path / "stripped"
    shutil.copytree(FIXTURES / "omni_all_types", stripped)
    default_dir = stripped / "force-app" / "main" / "default"
    for dirname in ("omniScripts", "omniIntegrationProcedures", "omniUiCard", "omniDataTransforms"):
        shutil.rmtree(default_dir / dirname)

    # Stray matching suffixes outside OmniStudio dirs must not be accidentally detected.
    stray = default_dir / "misc"
    stray.mkdir(parents=True)
    (stray / "NotOmni_1.os-meta.xml").write_text("<OmniScript><name>stray</name></OmniScript>", encoding="utf-8")
    (stray / "NotOmni_1.rpt-meta.xml").write_text(
        "<OmniDataTransform><name>stray_dr</name></OmniDataTransform>", encoding="utf-8"
    )

    empty = tmp_path / "empty"
    empty.mkdir()

    det_stripped, _, G_stripped = _extract_and_build(stripped)
    det_empty, _, G_empty = _extract_and_build(empty)

    assert det_stripped["files"]["omnistudio"] == []
    assert det_stripped["total_files"] == det_empty["total_files"] == 0
    assert G_stripped.number_of_nodes() == G_empty.number_of_nodes() == 0
    assert G_stripped.number_of_edges() == G_empty.number_of_edges() == 0


# ---------------------------------------------------------------------------
# P2 — nodes
# ---------------------------------------------------------------------------


def test_p2_1_logical_name_from_root_element():
    """P2.1: Quote_English_1.os-meta.xml with root <name>quote_calculate</name> yields one node labelled quote_calculate."""
    _, _, G = _extract_and_build(FIXTURES / "omni_p2_1_logical_name")

    os_nodes = _nodes_by_type(G, "OmniScript")
    assert len(os_nodes) == 1
    _, data = os_nodes[0]
    assert data["label"] == "quote_calculate"


def test_p2_2_versioned_files_merge_into_one_node():
    """P2.2: X_English_1.os-meta.xml and X_English_2.os-meta.xml for the same logical name yield ONE node."""
    _, ext, G = _extract_and_build(FIXTURES / "omni_p2_2_versioned")

    extracted_os = [n for n in ext["nodes"] if n.get("sf_type") == "OmniScript"]
    assert len(extracted_os) == 1
    assert extracted_os[0]["label"] == "X_Flow"

    graph_os = _nodes_by_type(G, "OmniScript")
    assert len(graph_os) == 1
    assert graph_os[0][1]["label"] == "X_Flow"


def test_p2_3_empty_omni_process_elements_still_yields_node():
    """P2.3: an OmniScript with empty <omniProcessElements> still yields its node."""
    _, _, G = _extract_and_build(FIXTURES / "omni_p2_3_empty_elements")

    os_nodes = _nodes_by_type(G, "OmniScript")
    assert len(os_nodes) == 1
    assert os_nodes[0][1]["label"] == "empty_script"
    assert G.number_of_edges() == 0


# ---------------------------------------------------------------------------
# P3 — relationships (R1–R6c)
# ---------------------------------------------------------------------------


def test_p3_1_omniscript_to_integration_procedure():
    """P3.1 (R1): OmniScript Integration Procedure Action -> OmniIntegrationProcedure (EXTRACTED)."""
    _, _, G = _extract_and_build(FIXTURES / "omni_r1_os_to_ip")

    ((os_id, _),) = _nodes_by_type(G, "OmniScript")
    ((ip_id, ip_data),) = _nodes_by_type(G, "OmniIntegrationProcedure")
    assert ip_data["label"] == "quote_calculate"

    edges = _edges_between(G, os_id, ip_id)
    assert len(edges) == 1
    assert edges[0]["relation"] == "invokes"
    assert edges[0]["confidence"] == "EXTRACTED"


def test_p3_2_omniscript_to_lwc():
    """P3.2 (R2): OmniScript Custom Lightning Web Component -> local LWC bundle (EXTRACTED)."""
    _, _, G = _extract_and_build(FIXTURES / "omni_r2_os_to_lwc")

    ((os_id, _),) = _nodes_by_type(G, "OmniScript")
    ((lwc_nid, lwc_data),) = _nodes_by_type(G, "LWCComponent")
    assert lwc_data["label"] == "quoteSummary"

    edges = _edges_between(G, os_id, lwc_nid)
    assert len(edges) == 1
    assert edges[0]["relation"] == "uses"
    assert edges[0]["confidence"] == "EXTRACTED"


def test_p3_3_omniscript_to_dataraptor():
    """P3.3 (R3): OmniScript DataRaptor Action bundle -> OmniDataTransform (EXTRACTED)."""
    _, _, G = _extract_and_build(FIXTURES / "omni_r3_os_to_dr")

    ((os_id, _),) = _nodes_by_type(G, "OmniScript")
    ((dr_id, dr_data),) = _nodes_by_type(G, "OmniDataTransform")
    assert dr_data["label"] == "ContactExtractTBE"

    edges = _edges_between(G, os_id, dr_id)
    assert len(edges) == 1
    assert edges[0]["relation"] == "invokes"
    assert edges[0]["confidence"] == "EXTRACTED"


def test_p3_4_remote_action_to_apex():
    """P3.4 (R4): Remote Action remoteClass -> existing ApexClass (EXTRACTED)."""
    _, _, G = _extract_and_build(FIXTURES / "omni_r4_remote_apex")

    ((os_id, _),) = _nodes_by_type(G, "OmniScript")
    ((ip_id, _),) = _nodes_by_type(G, "OmniIntegrationProcedure")
    ((apex_id, apex_data),) = _nodes_by_type(G, "ApexClass")
    assert apex_data["label"] == "MyController"

    os_edges = _edges_between(G, os_id, apex_id)
    assert len(os_edges) == 1
    assert os_edges[0]["relation"] == "calls"
    assert os_edges[0]["confidence"] == "EXTRACTED"

    ip_edges = _edges_between(G, ip_id, apex_id)
    assert len(ip_edges) == 1
    assert ip_edges[0]["relation"] == "calls"
    assert ip_edges[0]["confidence"] == "EXTRACTED"


def test_p3_5_flexcard_to_integration_procedure():
    """P3.5 (R5): OmniUiCard dataSourceConfig ipMethod -> OmniIntegrationProcedure (EXTRACTED)."""
    _, _, G = _extract_and_build(FIXTURES / "omni_r5_card_to_ip")

    ((card_id, _),) = _nodes_by_type(G, "OmniUiCard")
    ((ip_id, ip_data),) = _nodes_by_type(G, "OmniIntegrationProcedure")
    assert ip_data["label"] == "team_GetAccountClassification"

    edges = _edges_between(G, card_id, ip_id)
    assert len(edges) == 1
    assert edges[0]["relation"] == "invokes"
    assert edges[0]["confidence"] == "EXTRACTED"


def test_p3_6_dataraptor_to_sobject():
    """P3.6 (R6a): OmniDataTransform <inputObjectName>Contact</inputObjectName> -> SObject Contact (EXTRACTED)."""
    _, _, G = _extract_and_build(FIXTURES / "omni_r6a_dr_sobject")

    ((dr_id, _),) = _nodes_by_type(G, "OmniDataTransform")
    contact_nodes = [(nid, d) for nid, d in _nodes_by_type(G, "CustomObject") if d["label"] == "Contact"]
    assert len(contact_nodes) == 1
    contact_id = contact_nodes[0][0]

    edges = _edges_between(G, dr_id, contact_id)
    assert len(edges) == 1
    assert edges[0]["relation"] == "references"
    assert edges[0]["confidence"] == "EXTRACTED"
    assert _nodes_by_type(G, "CustomField") == []


def test_p3_7_dataraptor_to_custom_field():
    """P3.7 (R6b): OmniDataTransform Account + Status__c -> SObject Account and CustomField Account.Status__c (EXTRACTED)."""
    _, _, G = _extract_and_build(FIXTURES / "omni_r6b_dr_custom_field")

    ((dr_id, _),) = _nodes_by_type(G, "OmniDataTransform")
    ((acc_id, _),) = [(nid, d) for nid, d in _nodes_by_type(G, "CustomObject") if d["label"] == "Account"]
    ((fld_id, _),) = [(nid, d) for nid, d in _nodes_by_type(G, "CustomField") if d["label"] == "Account.Status__c"]

    obj_edges = _edges_between(G, dr_id, acc_id)
    assert len(obj_edges) == 1
    assert obj_edges[0]["relation"] == "references"
    assert obj_edges[0]["confidence"] == "EXTRACTED"

    fld_edges = _edges_between(G, dr_id, fld_id)
    assert len(fld_edges) == 1
    assert fld_edges[0]["relation"] == "references"
    assert fld_edges[0]["confidence"] == "EXTRACTED"


def test_p3_8_dataraptor_relationship_path_standard_field():
    """P3.8 (R6c): <inputFieldName>Account.Type</inputFieldName> -> object edge only, no field node for Type."""
    _, _, G = _extract_and_build(FIXTURES / "omni_r6c_dr_rel_std_field")

    ((dr_id, _),) = _nodes_by_type(G, "OmniDataTransform")
    obj_labels = {d["label"] for _, d in _nodes_by_type(G, "CustomObject")}
    assert "Account" in obj_labels

    # Every outgoing edge from the DataRaptor goes to an SObject, never a field.
    out_edges = list(G.out_edges(dr_id, data=True))
    assert len(out_edges) >= 1
    for _, tgt, edata in out_edges:
        assert G.nodes[tgt]["sf_type"] == "CustomObject"
        assert edata["relation"] == "references"
        assert edata["confidence"] == "EXTRACTED"

    assert _nodes_by_type(G, "CustomField") == []


# ---------------------------------------------------------------------------
# P4 — unresolved becomes ledger, never an edge
# ---------------------------------------------------------------------------


def test_p4_1_unresolved_ip_key_increments_ledger(tmp_path):
    """P4.1: integrationProcedureKey with no .oip in project -> zero edges, ledger unresolved == 1."""
    _, ext, G = _extract_and_build(FIXTURES / "omni_p4_1_missing_ip")

    assert G.number_of_edges() == 0
    assert _nodes_by_type(G, "OmniIntegrationProcedure") == []
    ledger = ext["analysis"]["omnistudio.references"]
    assert ledger["status"] == "complete"
    assert ledger["unresolved"] == 1

    # Also verify ledger is written to graph.json in the full pipeline.
    graph_data = _run_full_pipeline(FIXTURES / "omni_p4_1_missing_ip", tmp_path / "out")
    assert graph_data["links"] == []
    assert graph_data["graphify_sf"]["analysis"]["omnistudio.references"]["unresolved"] == 1


def test_p4_2_unresolved_remote_class_zero_edges():
    """P4.2: remoteClass naming an Apex class not in the project -> zero edges, no stub, ledger unresolved == 1."""
    _, ext, G = _extract_and_build(FIXTURES / "omni_p4_2_missing_apex")

    assert G.number_of_edges() == 0
    assert _nodes_by_type(G, "ApexClass") == []
    assert ext["analysis"]["omnistudio.references"]["unresolved"] == 1


def test_p4_3_unresolved_lwc_zero_edges():
    """P4.3: lwcName with no local bundle -> zero edges, no LWC node, ledger unresolved == 1."""
    _, ext, G = _extract_and_build(FIXTURES / "omni_p4_3_missing_lwc")

    assert G.number_of_edges() == 0
    assert _nodes_by_type(G, "LWCComponent") == []
    assert ext["analysis"]["omnistudio.references"]["unresolved"] == 1


def test_p4_4_empty_bundles_not_unresolved():
    """P4.4: empty bundle/preTransformBundle/postTransformBundle -> zero edges, ledger unresolved == 0."""
    _, ext, G = _extract_and_build(FIXTURES / "omni_p4_4_empty_bundles")

    assert G.number_of_edges() == 0
    assert ext["analysis"]["omnistudio.references"]["unresolved"] == 0


# ---------------------------------------------------------------------------
# P5 — no noise
# ---------------------------------------------------------------------------


def test_p5_1_sample_data_source_response_produces_no_edges():
    """P5.1: sampleDataSourceResponse containing component-like names produces zero edges."""
    _, ext, G = _extract_and_build(FIXTURES / "omni_p5_1_sample_response")

    ((card_id, _),) = _nodes_by_type(G, "OmniUiCard")
    assert list(G.out_edges(card_id)) == []
    assert ext["analysis"]["omnistudio.references"]["unresolved"] == 0


def test_p5_2_non_omni_fixture_edge_set_unchanged():
    """P5.2: a project without OmniStudio dirs produces zero OmniStudio nodes/files and unchanged edges."""
    det, _, G = _extract_and_build(FIXTURES / "simple_project")

    assert det["files"]["omnistudio"] == []
    omni_nodes = [nid for nid, d in G.nodes(data=True) if d.get("sf_type") in OMNI_SF_TYPES]
    assert omni_nodes == []
    assert G.number_of_nodes() > 0
    assert G.number_of_edges() > 0


# ---------------------------------------------------------------------------
# P6 — docs & non-regression
# ---------------------------------------------------------------------------


def test_p6_1_readme_documents_omnistudio_types_and_edges():
    """P6.1: README documents the four OmniStudio types, edge types, and coverage ledger."""
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")

    types_start = readme.index("## Supported Metadata Types")
    edges_start = readme.index("### Edge Relations", types_start)
    ledger_start = readme.index("### ", edges_start + len("### Edge Relations"))

    supported_section = readme[types_start:edges_start]
    for sf_type in ("OmniScript", "OmniIntegrationProcedure", "OmniUiCard", "OmniDataTransform"):
        assert sf_type in supported_section, f"{sf_type} missing from README Supported Metadata Types"

    edge_section = readme[edges_start:ledger_start]
    for rel in ("`invokes`", "`uses`", "`calls`", "`references`"):
        assert rel in edge_section, f"{rel} missing from README Edge Relations table"
    assert "OmniScript" in edge_section or "OmniStudio" in edge_section

    assert "omnistudio.references" in readme


def test_p6_2_changelog_unreleased_lists_four_types():
    """P6.2: CHANGELOG [Unreleased] has an Added section naming all four OmniStudio metadata types."""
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

    for sf_type in ("OmniScript", "OmniIntegrationProcedure", "OmniUiCard", "OmniDataTransform"):
        assert sf_type in added, f"{sf_type} missing from CHANGELOG [Unreleased] -> Added"


def test_p6_3_existing_suite_non_regression():
    """P6.3: existing fixture stays green with omnistudio.references ledger reporting 0 eligible, complete."""
    _, ext, G = _extract_and_build(FIXTURES / "simple_project")

    assert ext["analysis"]["omnistudio.references"] == {
        "status": "complete",
        "eligible": 0,
        "analyzed": 0,
        "failed": 0,
        "sites": 0,
        "unresolved": 0,
    }
    assert G.number_of_nodes() > 0
    assert G.number_of_edges() > 0
