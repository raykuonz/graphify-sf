"""Locked acceptance tests for IT-0707 — platform event channels & Agentforce prompt templates (P1.1–P5.3).

Every test runs on fixture projects under ``tests/fixtures/events_*`` built from
the verified Metadata API shapes in intent.md, through the public
detect -> extract -> build pipeline.
"""

from __future__ import annotations

import json
import shutil
from collections import Counter
from pathlib import Path

from graphify_sf import _ledger
from graphify_sf.build import build_from_json, deduplicate_by_label
from graphify_sf.detect import detect
from graphify_sf.extract import extract

REPO_ROOT = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures"

NEW_SF_TYPES = frozenset(
    {
        "PlatformEventChannel",
        "PlatformEventChannelMember",
        "GenAiPromptTemplate",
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
# P1 — detection and nodes
# ---------------------------------------------------------------------------


def test_p1_1_detect_all_three_types():
    """P1.1: fixture with the three directories reports the three types with right counts, one node each."""
    det, _, G = _extract_and_build(FIXTURES / "events_all_types")

    assert det["total_files"] == 3
    counts = Counter(data.get("sf_type") for _, data in G.nodes(data=True) if data.get("sf_type") in NEW_SF_TYPES)
    assert counts == {
        "PlatformEventChannel": 1,
        "PlatformEventChannelMember": 1,
        "GenAiPromptTemplate": 1,
    }
    assert G.number_of_nodes() == 3


def test_p1_2_removed_dirs_matches_empty_project(tmp_path):
    """P1.2: removing the three directories gives the same node/edge counts as an empty project."""
    stripped = tmp_path / "stripped"
    shutil.copytree(FIXTURES / "events_all_types", stripped)
    default_dir = stripped / "force-app" / "main" / "default"
    for dirname in ("platformEventChannels", "platformEventChannelMembers", "genAiPromptTemplates"):
        shutil.rmtree(default_dir / dirname)

    # Stray matching suffixes outside their metadata directories must not be detected.
    stray = default_dir / "misc"
    stray.mkdir(parents=True)
    (stray / "Stray__chn.platformEventChannel-meta.xml").write_text(
        "<PlatformEventChannel><label>Stray</label></PlatformEventChannel>",
        encoding="utf-8",
    )
    (stray / "Stray_Member.platformEventChannelMember-meta.xml").write_text(
        "<PlatformEventChannelMember><eventChannel>ChangeEvents</eventChannel></PlatformEventChannelMember>",
        encoding="utf-8",
    )
    (stray / "Stray_Prompt.genAiPromptTemplate-meta.xml").write_text(
        "<GenAiPromptTemplate><developerName>Stray_Prompt</developerName></GenAiPromptTemplate>",
        encoding="utf-8",
    )

    empty = tmp_path / "empty"
    empty.mkdir()

    det_stripped, _, G_stripped = _extract_and_build(stripped)
    det_empty, _, G_empty = _extract_and_build(empty)

    assert det_stripped["total_files"] == det_empty["total_files"] == 0
    assert G_stripped.number_of_nodes() == G_empty.number_of_nodes() == 0
    assert G_stripped.number_of_edges() == G_empty.number_of_edges() == 0


def test_p1_3_labels():
    """P1.3: channel & member use file stem; prompt template uses developerName else file stem."""
    _, _, G = _extract_and_build(FIXTURES / "events_p1_3_labels")

    _node_by_type_and_label(G, "PlatformEventChannel", "SubscriberCdcProbe__chn")
    _node_by_type_and_label(G, "PlatformEventChannelMember", "ChangeEvents_AccountChangeEvent")
    _node_by_type_and_label(G, "GenAiPromptTemplate", "Custom_Dev_Name")
    _node_by_type_and_label(G, "GenAiPromptTemplate", "Fallback_Stem_Prompt")
    assert G.number_of_nodes() == 4


# ---------------------------------------------------------------------------
# P2 — edges
# ---------------------------------------------------------------------------


def test_p2_1_e1_exact_channel_match():
    """P2.1 (E1 exact): <eventChannel>Orders_Event__chn</eventChannel> -> channel, uses, EXTRACTED."""
    _, ext, G = _extract_and_build(FIXTURES / "events_p2_1_e1_exact")

    member_nid, _ = _node_by_type_and_label(G, "PlatformEventChannelMember", "Orders_Event_chn_Member")
    chan_nid, _ = _node_by_type_and_label(G, "PlatformEventChannel", "Orders_Event__chn")

    edges = _edges_between(G, member_nid, chan_nid)
    assert len(edges) == 1
    assert edges[0]["relation"] == "uses"
    assert edges[0]["confidence"] == "EXTRACTED"
    assert G.number_of_edges() == 1
    assert ext["analysis"]["platform-events.references"]["unresolved"] == 0


def test_p2_2_e1_bare_name_resolves_to_chn():
    """P2.2 (E1 bare-name): <eventChannel>Orders_Event</eventChannel> resolves via __chn -> one edge, no duplicate."""
    _, ext, G = _extract_and_build(FIXTURES / "events_p2_2_e1_bare_name")

    member_nid, _ = _node_by_type_and_label(G, "PlatformEventChannelMember", "Orders_Event_Member")
    chan_nid, _ = _node_by_type_and_label(G, "PlatformEventChannel", "Orders_Event__chn")

    edges = _edges_between(G, member_nid, chan_nid)
    assert len(edges) == 1
    assert edges[0]["relation"] == "uses"
    assert edges[0]["confidence"] == "EXTRACTED"
    assert G.number_of_edges() == 1
    assert ext["analysis"]["platform-events.references"]["unresolved"] == 0


def test_p2_3_e2_selected_entity_edge():
    """P2.3 (E2): <selectedEntity>Order__e</selectedEntity> -> existing PlatformEvent/CustomObject, references, EXTRACTED."""
    _, ext, G = _extract_and_build(FIXTURES / "events_p2_3_e2_selected_entity")

    member_nid, _ = _node_by_type_and_label(G, "PlatformEventChannelMember", "Orders_Event_Order_e")
    obj_matches = [
        (nid, data)
        for nid, data in G.nodes(data=True)
        if data.get("sf_type") in {"CustomObject", "PlatformEvent"} and data.get("label") == "Order__e"
    ]
    assert len(obj_matches) == 1, f"Expected 1 Order__e object node, found {obj_matches}"
    obj_nid, _ = obj_matches[0]

    edges = _edges_between(G, member_nid, obj_nid)
    assert len(edges) == 1
    assert edges[0]["relation"] == "references"
    assert edges[0]["confidence"] == "EXTRACTED"
    assert ext["analysis"]["platform-events.references"]["unresolved"] == 0


def test_p2_4_prompt_template_no_edges():
    """P2.4: a GenAiPromptTemplate produces no edges at all (no primaryModel node, no guessed edge)."""
    _, _, G = _extract_and_build(FIXTURES / "events_p2_4_prompt_no_edges")

    pt_nid, _ = _node_by_type_and_label(G, "GenAiPromptTemplate", "Account_Summary")
    _node_by_type_and_label(G, "CustomObject", "Account")

    assert list(G.out_edges(pt_nid)) == []
    assert list(G.in_edges(pt_nid)) == []
    assert G.number_of_edges() == 0
    assert G.number_of_nodes() == 2
    for nid, data in G.nodes(data=True):
        assert "gpt4" not in nid.lower()
        assert "gpt4" not in str(data.get("label", "")).lower()


# ---------------------------------------------------------------------------
# P3 — unresolved -> ledger
# ---------------------------------------------------------------------------


def test_p3_1_unresolved_increments_ledger(tmp_path):
    """P3.1: absent standard channel & entity produce no edges, no stubs, and unresolved += 2."""
    _, ext, G = _extract_and_build(FIXTURES / "events_p3_1_unresolved")

    _node_by_type_and_label(G, "PlatformEventChannelMember", "ChangeEvents_AccountChangeEvent")
    assert G.number_of_nodes() == 1
    assert G.number_of_edges() == 0
    for sf_type in ("PlatformEventChannel", "CustomObject", "PlatformEvent"):
        assert _nodes_by_type(G, sf_type) == [], f"Unexpected stub/node for absent {sf_type}"

    ledger = ext["analysis"]["platform-events.references"]
    assert ledger["status"] == "complete"
    assert ledger["sites"] == 2
    assert ledger["unresolved"] == 2

    # Verify ledger is persisted into graph.json on a full pipeline run.
    graph_data = _run_full_pipeline(FIXTURES / "events_p3_1_unresolved", tmp_path / "out")
    assert graph_data["links"] == []
    assert graph_data["graphify_sf"]["analysis"]["platform-events.references"]["unresolved"] == 2


def test_p3_2_ledger_registered_and_invariants_hold(tmp_path):
    """P3.2: platform-events.references is registered in _ledger.py and capabilities; invariants hold."""
    assert "platform-events.references" in _ledger.ANALYZERS

    graph_data = _run_full_pipeline(FIXTURES / "events_all_types", tmp_path / "out")
    block = graph_data["graphify_sf"]

    for name, entry in block["analysis"].items():
        if "eligible" in entry:
            assert entry["analyzed"] + entry["failed"] == entry["eligible"], (name, entry)

    assert "platform-events.references" in block["capabilities"]
    assert block["analysis"]["platform-events.references"]["status"] == "complete"


# ---------------------------------------------------------------------------
# P4 — no regressions
# ---------------------------------------------------------------------------


def test_p4_1_existing_agentforce_unchanged():
    """P4.1: fixture with only existing AGENTFORCE types produces unchanged node/edge counts."""
    _, ext, G = _extract_and_build(FIXTURES / "events_p4_1_agentforce_baseline")

    assert G.number_of_nodes() == 8
    assert G.number_of_edges() == 6
    for sf_type in NEW_SF_TYPES:
        assert _nodes_by_type(G, sf_type) == []

    ledger = ext["analysis"]["platform-events.references"]
    assert ledger["status"] == "complete"
    assert ledger["eligible"] == 0
    assert ledger["unresolved"] == 0


def test_p4_2_connector_fixture_edges_unchanged():
    """P4.2: existing connector fixture (IT-0703) + the three new dirs keeps IT-0703 connector edges unchanged."""
    _, _, G_base = _extract_and_build(FIXTURES / "connector_p6_2_lwc_both_edges")
    _, ext_combo, G_combo = _extract_and_build(FIXTURES / "events_p4_2_connector_plus_events")

    base_edges = {(u, v, data["relation"], data["confidence"]) for u, v, data in G_base.edges(data=True)}
    combo_edges = {(u, v, data["relation"], data["confidence"]) for u, v, data in G_combo.edges(data=True)}

    # Every baseline IT-0703 connector edge is present unchanged.
    assert base_edges.issubset(combo_edges)
    # No extra edges were attached to baseline connector nodes.
    base_node_ids = set(G_base.nodes())
    combo_connector_edges = {
        (u, v, data["relation"], data["confidence"])
        for u, v, data in G_combo.edges(data=True)
        if u in base_node_ids or v in base_node_ids
    }
    assert combo_connector_edges == base_edges

    # New types and edges are also present in the combo fixture.
    _node_by_type_and_label(G_combo, "PlatformEventChannel", "Orders_Event__chn")
    _node_by_type_and_label(G_combo, "PlatformEventChannelMember", "Orders_Event_Order_e")
    _node_by_type_and_label(G_combo, "GenAiPromptTemplate", "Account_Summary_Prompt")
    assert ext_combo["analysis"]["connector.references"]["unresolved"] == 0
    assert ext_combo["analysis"]["platform-events.references"]["unresolved"] == 0


# ---------------------------------------------------------------------------
# P5 — docs
# ---------------------------------------------------------------------------


def test_p5_1_readme_supported_metadata_types():
    """P5.1: README Supported Metadata Types lists the three types with directories and suffixes."""
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")

    types_start = readme.index("## Supported Metadata Types")
    edges_start = readme.index("### Edge Relations", types_start)
    supported_section = readme[types_start:edges_start]

    for token in (
        "PlatformEventChannel",
        "PlatformEventChannelMember",
        "GenAiPromptTemplate",
        "platformEventChannels/",
        "platformEventChannelMembers/",
        "genAiPromptTemplates/",
        ".platformEventChannel-meta.xml",
        ".platformEventChannelMember-meta.xml",
        ".genAiPromptTemplate-meta.xml",
    ):
        assert token in supported_section, f"{token!r} missing from README Supported Metadata Types"

    assert "platform-events.references" in readme


def test_p5_2_readme_edge_relations():
    """P5.2: README edge table mentions member -> channel (uses) and member -> object (references)."""
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")

    edges_start = readme.index("### Edge Relations")
    next_section = readme.index("### ", edges_start + len("### Edge Relations"))
    edge_section = readme[edges_start:next_section]

    uses_lines = [line for line in edge_section.splitlines() if "| `uses` |" in line]
    assert len(uses_lines) == 1
    uses_row = uses_lines[0]
    assert "PlatformEventChannelMember" in uses_row and "PlatformEventChannel" in uses_row

    ref_lines = [line for line in edge_section.splitlines() if "| `references` |" in line]
    assert len(ref_lines) == 1
    ref_row = ref_lines[0]
    assert "PlatformEventChannelMember" in ref_row
    assert "CustomObject" in ref_row or "PlatformEvent" in ref_row or "object" in ref_row.lower()


def test_p5_3_changelog_unreleased_added():
    """P5.3: CHANGELOG [Unreleased] -> Added mentions the three types."""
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

    for sf_type in ("PlatformEventChannel", "PlatformEventChannelMember", "GenAiPromptTemplate"):
        assert sf_type in added, f"{sf_type} missing from CHANGELOG [Unreleased] -> Added"
