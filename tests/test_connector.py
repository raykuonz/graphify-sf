"""Locked acceptance tests for IT-0703 — connection-carrying metadata (P1.1–P6.2).

Every test runs on fixture projects under ``tests/fixtures/connector_*`` built from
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

CONNECTOR_SF_TYPES = frozenset(
    {
        "LightningMessageChannel",
        "CustomPermission",
        "ExternalCredential",
        "EmailTemplate",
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


def _node_by_type_and_label(G, sf_type: str, label: str) -> tuple[str, dict]:
    matches = [
        (nid, data) for nid, data in G.nodes(data=True) if data.get("sf_type") == sf_type and data.get("label") == label
    ]
    assert len(matches) == 1, f"Expected 1 node ({sf_type}, {label!r}), found {len(matches)}: {matches}"
    return matches[0]


# ---------------------------------------------------------------------------
# P1 — detection
# ---------------------------------------------------------------------------


def test_p1_1_detect_all_four_connector_types():
    """P1.1: fixture with all four connector directories reports the four types with exact counts."""
    det, _, G = _extract_and_build(FIXTURES / "connector_all_types")

    assert det["total_files"] == 4
    counts = Counter(data.get("sf_type") for _, data in G.nodes(data=True) if data.get("sf_type") in CONNECTOR_SF_TYPES)
    assert counts == {
        "LightningMessageChannel": 1,
        "CustomPermission": 1,
        "ExternalCredential": 1,
        "EmailTemplate": 1,
    }


def test_p1_2_removed_connector_dirs_matches_empty_project(tmp_path):
    """P1.2: removing the four connector directories yields the same node/edge counts as an empty project."""
    stripped = tmp_path / "stripped"
    shutil.copytree(FIXTURES / "connector_all_types", stripped)
    default_dir = stripped / "force-app" / "main" / "default"
    for dirname in ("messageChannels", "customPermissions", "externalCredentials", "email"):
        shutil.rmtree(default_dir / dirname)

    # Stray matching suffixes outside their metadata directories must not be detected.
    stray = default_dir / "misc"
    stray.mkdir(parents=True)
    (stray / "Stray.messageChannel-meta.xml").write_text(
        "<LightningMessageChannel><masterLabel>Stray</masterLabel></LightningMessageChannel>",
        encoding="utf-8",
    )
    (stray / "Stray.customPermission-meta.xml").write_text(
        "<CustomPermission><label>Stray</label></CustomPermission>",
        encoding="utf-8",
    )
    (stray / "Stray.externalCredential-meta.xml").write_text(
        "<ExternalCredential><label>Stray</label></ExternalCredential>",
        encoding="utf-8",
    )
    (stray / "Stray.email-meta.xml").write_text(
        "<EmailTemplate><name>Stray</name></EmailTemplate>",
        encoding="utf-8",
    )

    empty = tmp_path / "empty"
    empty.mkdir()

    det_stripped, _, G_stripped = _extract_and_build(stripped)
    det_empty, _, G_empty = _extract_and_build(empty)

    assert det_stripped["total_files"] == det_empty["total_files"] == 0
    assert G_stripped.number_of_nodes() == G_empty.number_of_nodes() == 0
    assert G_stripped.number_of_edges() == G_empty.number_of_edges() == 0


def test_p1_3_nested_email_folder_resolves_to_one_node():
    """P1.3: email/ may be nested (email/Foo/Bar/Baz.email-meta.xml) and resolves to one EmailTemplate node."""
    det, _, G = _extract_and_build(FIXTURES / "connector_nested_email")

    assert det["total_files"] == 1
    email_nodes = _nodes_by_type(G, "EmailTemplate")
    assert len(email_nodes) == 1
    assert email_nodes[0][1]["label"] == "Baz"
    assert G.number_of_nodes() == 1


# ---------------------------------------------------------------------------
# P2 — nodes
# ---------------------------------------------------------------------------


def test_p2_1_node_labels_are_apinames():
    """P2.1: each of the four yields one node labelled with its apiName (file stem, not <name>)."""
    _, _, G = _extract_and_build(FIXTURES / "connector_all_types")

    _node_by_type_and_label(G, "LightningMessageChannel", "ProductsFiltered")
    _node_by_type_and_label(G, "CustomPermission", "CanModifyLoggerSettings")
    _node_by_type_and_label(G, "ExternalCredential", "Directline")
    _node_by_type_and_label(G, "EmailTemplate", "B2B2C_Order_Confirmation_Email")
    assert G.number_of_nodes() == 4


def test_p2_2_email_content_file_is_not_a_node(tmp_path):
    """P2.2: an EmailTemplate's .email content file (no -meta suffix) is never itself a node."""
    _, _, G = _extract_and_build(FIXTURES / "connector_all_types")
    assert len(_nodes_by_type(G, "EmailTemplate")) == 1
    assert G.number_of_nodes() == 4

    content_only = tmp_path / "email_content_only"
    folder = content_only / "force-app" / "main" / "default" / "email" / "unfiled$public"
    folder.mkdir(parents=True)
    (folder / "T.email").write_text("<html><body>Hello</body></html>", encoding="utf-8")

    det_only, _, G_only = _extract_and_build(content_only)
    assert det_only["total_files"] == 0
    assert G_only.number_of_nodes() == 0


# ---------------------------------------------------------------------------
# P3 — relationships (C1–C6)
# ---------------------------------------------------------------------------


def test_p3_1_lwc_import_message_channel(tmp_path):
    """P3.1 (C1): LWC @salesforce/messageChannel/<Name>__c (and exact apiName) -> LightningMessageChannel, uses, EXTRACTED."""
    _, ext, G = _extract_and_build(FIXTURES / "connector_c1_lwc_channel")

    lwc_nid, _ = _node_by_type_and_label(G, "LWCComponent", "productTileList")
    chan_nid, _ = _node_by_type_and_label(G, "LightningMessageChannel", "ProductsFiltered")

    edges = _edges_between(G, lwc_nid, chan_nid)
    assert len(edges) == 1
    assert edges[0]["relation"] == "uses"
    assert edges[0]["confidence"] == "EXTRACTED"
    assert ext["analysis"]["connector.references"]["unresolved"] == 0

    # Exact apiName match (without trailing __c) must also resolve.
    exact_proj = tmp_path / "exact_channel"
    shutil.copytree(FIXTURES / "connector_c1_lwc_channel", exact_proj)
    js_path = exact_proj / "force-app" / "main" / "default" / "lwc" / "productTileList" / "productTileList.js"
    js_path.write_text(
        js_path.read_text(encoding="utf-8").replace("ProductsFiltered__c", "ProductsFiltered"), encoding="utf-8"
    )

    _, ext_exact, G_exact = _extract_and_build(exact_proj)
    lwc_nid2, _ = _node_by_type_and_label(G_exact, "LWCComponent", "productTileList")
    chan_nid2, _ = _node_by_type_and_label(G_exact, "LightningMessageChannel", "ProductsFiltered")
    exact_edges = _edges_between(G_exact, lwc_nid2, chan_nid2)
    assert len(exact_edges) == 1
    assert exact_edges[0]["relation"] == "uses"
    assert exact_edges[0]["confidence"] == "EXTRACTED"
    assert ext_exact["analysis"]["connector.references"]["unresolved"] == 0


def test_p3_2_lwc_comment_or_string_channel_no_edge():
    """P3.2 (C1 negative): channel name only in comments or plain strings produces no edge."""
    _, ext, G = _extract_and_build(FIXTURES / "connector_c1_negative")

    lwc_nid, _ = _node_by_type_and_label(G, "LWCComponent", "productTileList")
    chan_nid, _ = _node_by_type_and_label(G, "LightningMessageChannel", "ProductsFiltered")

    assert _edges_between(G, lwc_nid, chan_nid) == []
    assert G.number_of_edges() == 0
    assert ext["analysis"]["connector.references"]["unresolved"] == 0


def test_p3_3_aura_message_channel():
    """P3.3 (C2): Aura <lightning:messageChannel type='Record_Selected__c'/> -> channel, uses, EXTRACTED."""
    _, ext, G = _extract_and_build(FIXTURES / "connector_c2_aura_channel")

    aura_nid, _ = _node_by_type_and_label(G, "AuraComponent", "AuraSubscriber")
    chan_nid, _ = _node_by_type_and_label(G, "LightningMessageChannel", "Record_Selected")

    edges = _edges_between(G, aura_nid, chan_nid)
    assert len(edges) == 1
    assert edges[0]["relation"] == "uses"
    assert edges[0]["confidence"] == "EXTRACTED"
    assert ext["analysis"]["connector.references"]["unresolved"] == 0


def test_p3_4_permset_and_profile_custom_permissions():
    """P3.4 (C3): PermissionSet and Profile <customPermissions> -> CustomPermission, references, EXTRACTED."""
    _, ext, G = _extract_and_build(FIXTURES / "connector_c3_perm_custom_perm")

    ps_nid, _ = _node_by_type_and_label(G, "PermissionSet", "LoggerAdmin")
    prof_nid, _ = _node_by_type_and_label(G, "Profile", "Admin")
    cp_nid, _ = _node_by_type_and_label(G, "CustomPermission", "CanModifyLoggerSettings")

    ps_edges = _edges_between(G, ps_nid, cp_nid)
    assert len(ps_edges) == 1
    assert ps_edges[0]["relation"] == "references"
    assert ps_edges[0]["confidence"] == "EXTRACTED"

    prof_edges = _edges_between(G, prof_nid, cp_nid)
    assert len(prof_edges) == 1
    assert prof_edges[0]["relation"] == "references"
    assert prof_edges[0]["confidence"] == "EXTRACTED"

    assert ext["analysis"]["connector.references"]["unresolved"] == 0


def test_p3_5_custom_permission_required_permission():
    """P3.5 (C4): CustomPermission <requiredPermission> -> CustomPermission, references, EXTRACTED."""
    _, ext, G = _extract_and_build(FIXTURES / "connector_c4_required_perm")

    src_nid, _ = _node_by_type_and_label(G, "CustomPermission", "CanModifyLoggerSettings")
    tgt_nid, _ = _node_by_type_and_label(G, "CustomPermission", "CanViewLogEntryMetadata")

    edges = _edges_between(G, src_nid, tgt_nid)
    assert len(edges) == 1
    assert edges[0]["relation"] == "references"
    assert edges[0]["confidence"] == "EXTRACTED"
    assert ext["analysis"]["connector.references"]["unresolved"] == 0


def test_p3_6_named_credential_external_credential(tmp_path):
    """P3.6 (C5): NamedCredential <externalCredential> -> ExternalCredential, uses, EXTRACTED."""
    _, ext, G = _extract_and_build(FIXTURES / "connector_c5_nc_ext_cred")

    nc_nid, _ = _node_by_type_and_label(G, "NamedCredential", "Directline")
    ec_nid, _ = _node_by_type_and_label(G, "ExternalCredential", "Directline")

    edges = _edges_between(G, nc_nid, ec_nid)
    assert len(edges) == 1
    assert edges[0]["relation"] == "uses"
    assert edges[0]["confidence"] == "EXTRACTED"
    assert ext["analysis"]["connector.references"]["unresolved"] == 0

    # PermissionSet.externalCredentialPrincipalAccesses is explicitly out of scope (no edge, no unresolved).
    with_ps = tmp_path / "with_principal_access"
    shutil.copytree(FIXTURES / "connector_c5_nc_ext_cred", with_ps)
    ps_dir = with_ps / "force-app" / "main" / "default" / "permissionsets"
    ps_dir.mkdir(parents=True)
    (ps_dir / "CredAccess.permissionset-meta.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<PermissionSet xmlns="http://soap.sforce.com/2006/04/metadata">\n'
        "    <externalCredentialPrincipalAccesses>\n"
        "        <enabled>true</enabled>\n"
        "        <externalCredentialPrincipal>ns__Directline-ApiKey</externalCredentialPrincipal>\n"
        "    </externalCredentialPrincipalAccesses>\n"
        "    <label>Cred Access</label>\n"
        "</PermissionSet>\n",
        encoding="utf-8",
    )
    _, ext_ps, G_ps = _extract_and_build(with_ps)
    ps_nid, _ = _node_by_type_and_label(G_ps, "PermissionSet", "CredAccess")
    assert list(G_ps.out_edges(ps_nid)) == []
    assert ext_ps["analysis"]["connector.references"]["unresolved"] == 0


def test_p3_7_email_template_related_entity_type():
    """P3.7 (C6): EmailTemplate <relatedEntityType> -> existing CustomObject, references, EXTRACTED."""
    _, ext, G = _extract_and_build(FIXTURES / "connector_c6_email_object")

    et_nid, _ = _node_by_type_and_label(G, "EmailTemplate", "B2B2C_Order_Confirmation_Email")
    obj_nid, _ = _node_by_type_and_label(G, "CustomObject", "OrderSummary")

    edges = _edges_between(G, et_nid, obj_nid)
    assert len(edges) == 1
    assert edges[0]["relation"] == "references"
    assert edges[0]["confidence"] == "EXTRACTED"
    assert ext["analysis"]["connector.references"]["unresolved"] == 0


def test_p3_8_email_template_missing_related_entity_no_edge_no_stub():
    """P3.8 (C6 negative): <relatedEntityType> naming an absent object produces no edge and no stub node."""
    _, ext, G = _extract_and_build(FIXTURES / "connector_c6_negative")

    _node_by_type_and_label(G, "EmailTemplate", "OrphanEmail")
    assert G.number_of_edges() == 0
    assert _nodes_by_type(G, "CustomObject") == []
    assert ext["analysis"]["connector.references"]["unresolved"] == 1


# ---------------------------------------------------------------------------
# P4 — unresolved -> coverage ledger
# ---------------------------------------------------------------------------


def test_p4_1_unresolved_connector_references_increment_ledger(tmp_path):
    """P4.1: absent PermissionSet/NamedCredential/EmailTemplate/LWC targets add 4 to connector.references unresolved."""
    _, ext, G = _extract_and_build(FIXTURES / "connector_p4_1_unresolved")

    assert G.number_of_edges() == 0
    for target_type in ("CustomPermission", "ExternalCredential", "CustomObject", "LightningMessageChannel"):
        assert _nodes_by_type(G, target_type) == [], f"Unexpected stub/node for absent {target_type}"
    assert G.number_of_nodes() == 4

    ledger = ext["analysis"]["connector.references"]
    assert ledger["status"] == "complete"
    assert ledger["unresolved"] == 4

    # Verify ledger is persisted into graph.json on a full pipeline run.
    graph_data = _run_full_pipeline(FIXTURES / "connector_p4_1_unresolved", tmp_path / "out")
    assert graph_data["links"] == []
    assert graph_data["graphify_sf"]["analysis"]["connector.references"]["unresolved"] == 4


def test_p4_2_ledger_invariants_and_capabilities(tmp_path):
    """P4.2: every analyzer entry satisfies analyzed + failed == eligible and capabilities includes connector.references."""
    graph_data = _run_full_pipeline(FIXTURES / "connector_all_types", tmp_path / "out")
    block = graph_data["graphify_sf"]

    for name, entry in block["analysis"].items():
        if "eligible" in entry:
            assert entry["analyzed"] + entry["failed"] == entry["eligible"], (name, entry)

    assert "connector.references" in block["capabilities"]
    assert block["analysis"]["connector.references"]["status"] == "complete"


# ---------------------------------------------------------------------------
# P5 — docs
# ---------------------------------------------------------------------------


def test_p5_1_readme_supported_metadata_types():
    """P5.1: README Supported Metadata Types lists the four types with their directories and suffixes."""
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")

    types_start = readme.index("## Supported Metadata Types")
    edges_start = readme.index("### Edge Relations", types_start)
    supported_section = readme[types_start:edges_start]

    for token in (
        "LightningMessageChannel",
        "CustomPermission",
        "ExternalCredential",
        "EmailTemplate",
        "messageChannels/",
        "customPermissions/",
        "externalCredentials/",
        "email/",
        ".messageChannel-meta.xml",
        ".customPermission-meta.xml",
        ".externalCredential-meta.xml",
        ".email-meta.xml",
    ):
        assert token in supported_section, f"{token!r} missing from README Supported Metadata Types"

    assert "connector.references" in readme


def test_p5_2_readme_edge_relations():
    """P5.2: README edge-type table documents the uses and references cases for connector metadata."""
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")

    edges_start = readme.index("### Edge Relations")
    next_section = readme.index("### ", edges_start + len("### Edge Relations"))
    edge_section = readme[edges_start:next_section]

    uses_lines = [line for line in edge_section.splitlines() if "| `uses` |" in line]
    assert len(uses_lines) == 1
    uses_row = uses_lines[0]
    assert "LightningMessageChannel" in uses_row or "message channel" in uses_row.lower()
    assert "Aura" in uses_row
    assert "NamedCredential" in uses_row and "ExternalCredential" in uses_row

    ref_lines = [line for line in edge_section.splitlines() if "| `references` |" in line]
    assert len(ref_lines) == 1
    ref_row = ref_lines[0]
    assert "CustomPermission" in ref_row
    assert "EmailTemplate" in ref_row


def test_p5_3_changelog_unreleased_added():
    """P5.3: CHANGELOG [Unreleased] -> Added names all four connector metadata types."""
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

    for sf_type in ("LightningMessageChannel", "CustomPermission", "ExternalCredential", "EmailTemplate"):
        assert sf_type in added, f"{sf_type} missing from CHANGELOG [Unreleased] -> Added"


# ---------------------------------------------------------------------------
# P6 — no regressions
# ---------------------------------------------------------------------------


def test_p6_1_existing_extraction_without_new_dirs_unchanged():
    """P6.1: fixture with NamedCredential, PermissionSet, LWC and no new dirs keeps exact node/edge counts."""
    _, ext, G = _extract_and_build(FIXTURES / "connector_p6_1_baseline")

    assert G.number_of_nodes() == 4
    assert G.number_of_edges() == 2
    for sf_type in CONNECTOR_SF_TYPES:
        assert _nodes_by_type(G, sf_type) == []

    ledger = ext["analysis"]["connector.references"]
    assert ledger["status"] == "complete"
    assert ledger["sites"] == 0
    assert ledger["unresolved"] == 0


def test_p6_2_lwc_child_and_message_channel_both_edges():
    """P6.2: an LWC with a child LWC uses edge and a message channel import gets both edges."""
    _, ext, G = _extract_and_build(FIXTURES / "connector_p6_2_lwc_both_edges")

    parent_nid, _ = _node_by_type_and_label(G, "LWCComponent", "productTileList")
    child_nid, _ = _node_by_type_and_label(G, "LWCComponent", "productTile")
    chan_nid, _ = _node_by_type_and_label(G, "LightningMessageChannel", "ProductsFiltered")

    child_edges = _edges_between(G, parent_nid, child_nid)
    assert len(child_edges) == 1
    assert child_edges[0]["relation"] == "uses"
    assert child_edges[0]["confidence"] == "EXTRACTED"

    chan_edges = _edges_between(G, parent_nid, chan_nid)
    assert len(chan_edges) == 1
    assert chan_edges[0]["relation"] == "uses"
    assert chan_edges[0]["confidence"] == "EXTRACTED"

    assert ext["analysis"]["connector.references"]["unresolved"] == 0
