"""Locked acceptance tests for IT-0710 — Service Cloud routing & entitlement metadata (P1.1–P5.3).

Every test runs on fixture projects under ``tests/fixtures/service_cloud`` (or
minimal ``tmp_path`` variants) built from the verified Metadata API shapes in
intent.md, through the public detect -> extract -> build pipeline.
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
SERVICE_CLOUD_FIXTURE = FIXTURES / "service_cloud"

NEW_SF_TYPES = frozenset(
    {
        "ServiceChannel",
        "ServicePresenceStatus",
        "Skill",
        "EntitlementProcess",
        "MilestoneType",
        "PlatformEventSubscriberConfig",
    }
)

SERVICE_CLOUD_DIRS = (
    "serviceChannels",
    "servicePresenceStatuses",
    "skills",
    "entitlementProcesses",
    "milestoneTypes",
    "platformEventSubscriberConfigs",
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


def _write_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


# ---------------------------------------------------------------------------
# P1 — detection and nodes
# ---------------------------------------------------------------------------


def test_p1_1_detect_all_six_types():
    """P1.1: the six directories/suffixes are detected with the right counts and one node each."""
    det, _, G = _extract_and_build(SERVICE_CLOUD_FIXTURE)

    # 6 service-cloud files + 1 ApexTrigger + 1 CustomObject + 1 CustomField = 9 files
    assert det["total_files"] == 9
    counts = Counter(data.get("sf_type") for _, data in G.nodes(data=True) if data.get("sf_type") in NEW_SF_TYPES)
    assert counts == {
        "ServiceChannel": 1,
        "ServicePresenceStatus": 1,
        "Skill": 1,
        "EntitlementProcess": 1,
        "MilestoneType": 1,
        "PlatformEventSubscriberConfig": 1,
    }


def test_p1_2_removed_dirs_matches_empty_project(tmp_path):
    """P1.2: removing the six directories leaves node/edge counts unchanged vs an empty project."""
    stripped_empty = tmp_path / "stripped_empty"
    shutil.copytree(SERVICE_CLOUD_FIXTURE, stripped_empty)
    default_dir = stripped_empty / "force-app" / "main" / "default"
    for dirname in (*SERVICE_CLOUD_DIRS, "objects", "triggers"):
        shutil.rmtree(default_dir / dirname)

    # Stray files with matching suffixes outside their metadata directories must not be detected.
    stray = default_dir / "misc"
    stray.mkdir(parents=True)
    (stray / "Stray.serviceChannel-meta.xml").write_text(
        "<ServiceChannel><label>Stray</label><relatedEntityType>Case</relatedEntityType></ServiceChannel>",
        encoding="utf-8",
    )
    (stray / "Stray.servicePresenceStatus-meta.xml").write_text(
        "<ServicePresenceStatus><label>Stray</label></ServicePresenceStatus>",
        encoding="utf-8",
    )
    (stray / "Stray.skill-meta.xml").write_text("<Skill><label>Stray</label></Skill>", encoding="utf-8")
    (stray / "Stray.entitlementProcess-meta.xml").write_text(
        "<EntitlementProcess><SObjectType>Case</SObjectType></EntitlementProcess>",
        encoding="utf-8",
    )
    (stray / "Stray.milestoneType-meta.xml").write_text(
        "<MilestoneType><recurrenceType>none</recurrenceType></MilestoneType>",
        encoding="utf-8",
    )
    (stray / "Stray.platformEventSubscriberConfig-meta.xml").write_text(
        "<PlatformEventSubscriberConfig><platformEventConsumer>T</platformEventConsumer></PlatformEventSubscriberConfig>",
        encoding="utf-8",
    )

    empty = tmp_path / "empty"
    empty.mkdir()

    det_stripped, _, G_stripped = _extract_and_build(stripped_empty)
    det_empty, _, G_empty = _extract_and_build(empty)

    assert det_stripped["total_files"] == det_empty["total_files"] == 0
    assert G_stripped.number_of_nodes() == G_empty.number_of_nodes() == 0
    assert G_stripped.number_of_edges() == G_empty.number_of_edges() == 0


def test_p1_3_labels_are_file_stems():
    """P1.3: every node label is the file stem ('standard case' — not <name>Standard Case</name>)."""
    _, _, G = _extract_and_build(SERVICE_CLOUD_FIXTURE)

    _node_by_type_and_label(G, "ServiceChannel", "Cases")
    _node_by_type_and_label(G, "ServicePresenceStatus", "TestStatus")
    _node_by_type_and_label(G, "Skill", "Bildetolk")
    _node_by_type_and_label(G, "EntitlementProcess", "standard case")
    _node_by_type_and_label(G, "MilestoneType", "First Response")
    _node_by_type_and_label(G, "PlatformEventSubscriberConfig", "SmartDeviceEventTrigger")

    labels = {data.get("label") for _, data in G.nodes(data=True)}
    assert "Standard Case" not in labels
    assert "SmartDeviceEventTriggerConfig" not in labels


# ---------------------------------------------------------------------------
# P2 — edges
# ---------------------------------------------------------------------------


def test_p2_1_s1_service_channel_to_custom_object(tmp_path):
    """P2.1 (S1): ServiceChannel <relatedEntityType>Case__c</relatedEntityType> -> CustomObject, references, EXTRACTED."""
    default_dir = tmp_path / "force-app" / "main" / "default"
    _write_file(
        default_dir / "serviceChannels" / "Cases.serviceChannel-meta.xml",
        """<?xml version="1.0" encoding="UTF-8"?>
<ServiceChannel xmlns="http://soap.sforce.com/2006/04/metadata">
    <capacityModel>TAB_BASED</capacityModel>
    <label>Cases</label>
    <relatedEntityType>Case__c</relatedEntityType>
</ServiceChannel>
""",
    )
    _write_file(
        default_dir / "objects" / "Case__c" / "Case__c.object-meta.xml",
        """<?xml version="1.0" encoding="UTF-8"?>
<CustomObject xmlns="http://soap.sforce.com/2006/04/metadata">
    <label>Case Custom</label>
</CustomObject>
""",
    )

    _, ext, G = _extract_and_build(tmp_path)
    sc_nid, _ = _node_by_type_and_label(G, "ServiceChannel", "Cases")
    obj_nid, _ = _node_by_type_and_label(G, "CustomObject", "Case__c")

    edges = _edges_between(G, sc_nid, obj_nid)
    assert len(edges) == 1
    assert edges[0]["relation"] == "references"
    assert edges[0]["confidence"] == "EXTRACTED"
    assert G.number_of_edges() == 1
    assert ext["analysis"]["service-cloud.references"]["unresolved"] == 0


def test_p2_2_s2_entitlement_process_to_custom_object(tmp_path):
    """P2.2 (S2): EntitlementProcess <SObjectType>Case__c</SObjectType> -> CustomObject, references, EXTRACTED."""
    default_dir = tmp_path / "force-app" / "main" / "default"
    _write_file(
        default_dir / "entitlementProcesses" / "custom case.entitlementProcess-meta.xml",
        """<?xml version="1.0" encoding="UTF-8"?>
<EntitlementProcess xmlns="http://soap.sforce.com/2006/04/metadata">
    <SObjectType>Case__c</SObjectType>
    <name>Custom Case</name>
</EntitlementProcess>
""",
    )
    _write_file(
        default_dir / "objects" / "Case__c" / "Case__c.object-meta.xml",
        """<?xml version="1.0" encoding="UTF-8"?>
<CustomObject xmlns="http://soap.sforce.com/2006/04/metadata">
    <label>Case Custom</label>
</CustomObject>
""",
    )

    _, ext, G = _extract_and_build(tmp_path)
    ep_nid, _ = _node_by_type_and_label(G, "EntitlementProcess", "custom case")
    obj_nid, _ = _node_by_type_and_label(G, "CustomObject", "Case__c")

    edges = _edges_between(G, ep_nid, obj_nid)
    assert len(edges) == 1
    assert edges[0]["relation"] == "references"
    assert edges[0]["confidence"] == "EXTRACTED"
    assert G.number_of_edges() == 1
    assert ext["analysis"]["service-cloud.references"]["unresolved"] == 0


def test_p2_3_s3_entitlement_process_to_milestone_stem_and_master_label(tmp_path):
    """P2.3 (S3): <milestoneName> resolves by MilestoneType file stem or masterLabel, one uses EXTRACTED edge."""
    # Stem match on the shared fixture
    _, _, G_fix = _extract_and_build(SERVICE_CLOUD_FIXTURE)
    ep_fix, _ = _node_by_type_and_label(G_fix, "EntitlementProcess", "standard case")
    ms_fix, _ = _node_by_type_and_label(G_fix, "MilestoneType", "First Response")

    edges_stem = _edges_between(G_fix, ep_fix, ms_fix)
    assert len(edges_stem) == 1
    assert edges_stem[0]["relation"] == "uses"
    assert edges_stem[0]["confidence"] == "EXTRACTED"

    # masterLabel match when file stem differs
    default_dir = tmp_path / "force-app" / "main" / "default"
    _write_file(
        default_dir / "milestoneTypes" / "FirstResponseCode.milestoneType-meta.xml",
        """<?xml version="1.0" encoding="UTF-8"?>
<MilestoneType xmlns="http://soap.sforce.com/2006/04/metadata">
    <masterLabel>First Response to Customer</masterLabel>
    <recurrenceType>none</recurrenceType>
</MilestoneType>
""",
    )
    _write_file(
        default_dir / "entitlementProcesses" / "sla process.entitlementProcess-meta.xml",
        """<?xml version="1.0" encoding="UTF-8"?>
<EntitlementProcess xmlns="http://soap.sforce.com/2006/04/metadata">
    <milestones>
        <milestoneName>First Response to Customer</milestoneName>
        <minutesToComplete>240</minutesToComplete>
    </milestones>
</EntitlementProcess>
""",
    )

    _, ext, G = _extract_and_build(tmp_path)
    ep_nid, _ = _node_by_type_and_label(G, "EntitlementProcess", "sla process")
    ms_nid, _ = _node_by_type_and_label(G, "MilestoneType", "FirstResponseCode")

    edges_ml = _edges_between(G, ep_nid, ms_nid)
    assert len(edges_ml) == 1
    assert edges_ml[0]["relation"] == "uses"
    assert edges_ml[0]["confidence"] == "EXTRACTED"
    assert G.number_of_edges() == 1
    assert ext["analysis"]["service-cloud.references"]["unresolved"] == 0


def test_p2_4_s4_entitlement_process_to_custom_field_deduped(tmp_path):
    """P2.4 (S4): <exitCriteriaFilterItems><field>Case__c.Priority__c</field> -> CustomField, deduped to one edge."""
    default_dir = tmp_path / "force-app" / "main" / "default"
    _write_file(
        default_dir / "objects" / "Case__c" / "Case__c.object-meta.xml",
        """<?xml version="1.0" encoding="UTF-8"?>
<CustomObject xmlns="http://soap.sforce.com/2006/04/metadata">
    <label>Case Custom</label>
</CustomObject>
""",
    )
    _write_file(
        default_dir / "objects" / "Case__c" / "fields" / "Priority__c.field-meta.xml",
        """<?xml version="1.0" encoding="UTF-8"?>
<CustomField xmlns="http://soap.sforce.com/2006/04/metadata">
    <fullName>Priority__c</fullName>
    <label>Priority</label>
    <type>Text</type>
</CustomField>
""",
    )
    _write_file(
        default_dir / "entitlementProcesses" / "dup field.entitlementProcess-meta.xml",
        """<?xml version="1.0" encoding="UTF-8"?>
<EntitlementProcess xmlns="http://soap.sforce.com/2006/04/metadata">
    <exitCriteriaFilterItems>
        <field>Case__c.Priority__c</field>
        <operation>equals</operation>
        <value>High</value>
    </exitCriteriaFilterItems>
    <exitCriteriaFilterItems>
        <field>Case__c.Priority__c</field>
        <operation>notEqual</operation>
        <value>Low</value>
    </exitCriteriaFilterItems>
</EntitlementProcess>
""",
    )

    _, ext, G = _extract_and_build(tmp_path)
    ep_nid, _ = _node_by_type_and_label(G, "EntitlementProcess", "dup field")
    fld_nid, _ = _node_by_type_and_label(G, "CustomField", "Case__c.Priority__c")

    edges = _edges_between(G, ep_nid, fld_nid)
    assert len(edges) == 1
    assert edges[0]["relation"] == "references"
    assert edges[0]["confidence"] == "EXTRACTED"
    assert ext["analysis"]["service-cloud.references"]["unresolved"] == 0


def test_p2_5_s5_subscriber_config_to_apex_trigger():
    """P2.5 (S5): PlatformEventSubscriberConfig <platformEventConsumer> -> ApexTrigger, references, EXTRACTED."""
    _, _, G = _extract_and_build(SERVICE_CLOUD_FIXTURE)

    cfg_nid, _ = _node_by_type_and_label(G, "PlatformEventSubscriberConfig", "SmartDeviceEventTrigger")
    trig_nid, _ = _node_by_type_and_label(G, "ApexTrigger", "SmartDeviceEventTrigger")

    edges = _edges_between(G, cfg_nid, trig_nid)
    assert len(edges) == 1
    assert edges[0]["relation"] == "references"
    assert edges[0]["confidence"] == "EXTRACTED"


def test_p2_6_skill_and_presence_status_have_no_outbound_edges():
    """P2.6: Skill and ServicePresenceStatus nodes have no outbound edges."""
    _, _, G = _extract_and_build(SERVICE_CLOUD_FIXTURE)

    skill_nid, _ = _node_by_type_and_label(G, "Skill", "Bildetolk")
    status_nid, _ = _node_by_type_and_label(G, "ServicePresenceStatus", "TestStatus")

    assert list(G.out_edges(skill_nid)) == []
    assert list(G.out_edges(status_nid)) == []


# ---------------------------------------------------------------------------
# P3 — unresolved -> ledger
# ---------------------------------------------------------------------------


def test_p3_1_unresolved_targets_increment_ledger_by_four(tmp_path):
    """P3.1: 4 absent/standard targets produce no edges, no stubs, and unresolved == 4."""
    _, ext, G = _extract_and_build(SERVICE_CLOUD_FIXTURE)

    sc_nid, _ = _node_by_type_and_label(G, "ServiceChannel", "Cases")
    ep_nid, _ = _node_by_type_and_label(G, "EntitlementProcess", "standard case")
    fld_nid, _ = _node_by_type_and_label(G, "CustomField", "Case__c.Priority__c")
    ms_nid, _ = _node_by_type_and_label(G, "MilestoneType", "First Response")

    # ServiceChannel -> Case is unresolved -> no outbound edges
    assert list(G.out_edges(sc_nid)) == []
    # EntitlementProcess only emits edges for its 2 resolved targets (field + stem milestone)
    ep_out_targets = {tgt for _, tgt in G.out_edges(ep_nid)}
    assert ep_out_targets == {fld_nid, ms_nid}

    # No stubs or nodes created for any absent/out-of-scope target
    all_labels = {data.get("label") for _, data in G.nodes(data=True)}
    for absent in ("Case", "Case.CreatedDate", "First Response to Customer", "Case.ChangePriorityToHigh"):
        assert absent not in all_labels, f"Unexpected node/stub for absent target {absent!r}"

    ledger = ext["analysis"]["service-cloud.references"]
    assert ledger["status"] == "complete"
    assert ledger["unresolved"] == 4

    # Verify ledger is persisted into graph.json on a full pipeline run.
    graph_data = _run_full_pipeline(SERVICE_CLOUD_FIXTURE, tmp_path / "out")
    assert graph_data["graphify_sf"]["analysis"]["service-cloud.references"]["unresolved"] == 4

    # Absent ApexTrigger consumer also produces no edge, no stub, and unresolved == 1.
    missing_trig_proj = tmp_path / "missing_trig"
    _write_file(
        missing_trig_proj
        / "force-app"
        / "main"
        / "default"
        / "platformEventSubscriberConfigs"
        / "MissingSub.platformEventSubscriberConfig-meta.xml",
        """<?xml version="1.0" encoding="UTF-8"?>
<PlatformEventSubscriberConfig xmlns="http://soap.sforce.com/2006/04/metadata">
    <platformEventConsumer>NoSuchTrigger</platformEventConsumer>
</PlatformEventSubscriberConfig>
""",
    )
    _, ext_mt, G_mt = _extract_and_build(missing_trig_proj)
    assert G_mt.number_of_nodes() == 1
    assert G_mt.number_of_edges() == 0
    assert _nodes_by_type(G_mt, "ApexTrigger") == []
    assert ext_mt["analysis"]["service-cloud.references"]["unresolved"] == 1


def test_p3_2_ledger_registered_and_invariants_hold(tmp_path):
    """P3.2: service-cloud.references is registered in _ledger.py and capabilities; invariants hold."""
    assert "service-cloud.references" in _ledger.ANALYZERS

    graph_data = _run_full_pipeline(SERVICE_CLOUD_FIXTURE, tmp_path / "out")
    block = graph_data["graphify_sf"]

    for name, entry in block["analysis"].items():
        if "eligible" in entry:
            assert entry["analyzed"] + entry["failed"] == entry["eligible"], (name, entry)

    assert "service-cloud.references" in block["capabilities"]
    sc_entry = block["analysis"]["service-cloud.references"]
    assert sc_entry["status"] == "complete"
    assert sc_entry["eligible"] == 6
    assert sc_entry["analyzed"] == 6
    assert sc_entry["failed"] == 0


# ---------------------------------------------------------------------------
# P4 — no regressions
# ---------------------------------------------------------------------------


def test_p4_1_platform_events_fixtures_unchanged():
    """P4.1: IT-0707 platform-events fixtures still produce unchanged counts."""
    det_all, ext_all, G_all = _extract_and_build(FIXTURES / "events_all_types")
    assert det_all["total_files"] == 3
    assert G_all.number_of_nodes() == 3
    assert G_all.number_of_edges() == 0
    assert ext_all["analysis"]["service-cloud.references"] == {
        "status": "complete",
        "eligible": 0,
        "analyzed": 0,
        "failed": 0,
        "sites": 0,
        "unresolved": 0,
    }

    det_e2, ext_e2, G_e2 = _extract_and_build(FIXTURES / "events_p2_3_e2_selected_entity")
    assert det_e2["total_files"] == 3
    assert G_e2.number_of_nodes() == 3
    assert G_e2.number_of_edges() == 2
    assert ext_e2["analysis"]["platform-events.references"]["unresolved"] == 0
    assert ext_e2["analysis"]["service-cloud.references"]["eligible"] == 0
    assert ext_e2["analysis"]["service-cloud.references"]["unresolved"] == 0


# ---------------------------------------------------------------------------
# P5 — docs
# ---------------------------------------------------------------------------


def test_p5_1_readme_supported_metadata_types():
    """P5.1: README Supported Metadata Types lists the six types with directory and suffix."""
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")

    types_start = readme.index("## Supported Metadata Types")
    edges_start = readme.index("### Edge Relations", types_start)
    supported_section = readme[types_start:edges_start]

    for token in (
        "ServiceChannel",
        "ServicePresenceStatus",
        "Skill",
        "EntitlementProcess",
        "MilestoneType",
        "PlatformEventSubscriberConfig",
        "serviceChannels/",
        "servicePresenceStatuses/",
        "skills/",
        "entitlementProcesses/",
        "milestoneTypes/",
        "platformEventSubscriberConfigs/",
        ".serviceChannel-meta.xml",
        ".servicePresenceStatus-meta.xml",
        ".skill-meta.xml",
        ".entitlementProcess-meta.xml",
        ".milestoneType-meta.xml",
        ".platformEventSubscriberConfig-meta.xml",
    ):
        assert token in supported_section, f"{token!r} missing from README Supported Metadata Types"

    assert "service-cloud.references" in readme


def test_p5_2_readme_edge_relations():
    """P5.2: README edge table mentions ServiceChannel, EntitlementProcess, and SubscriberConfig edges."""
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")

    edges_start = readme.index("### Edge Relations")
    next_section = readme.index("### ", edges_start + len("### Edge Relations"))
    edge_section = readme[edges_start:next_section]

    ref_lines = [line for line in edge_section.splitlines() if "| `references` |" in line]
    assert len(ref_lines) == 1
    ref_row = ref_lines[0]
    for token in ("ServiceChannel", "EntitlementProcess", "PlatformEventSubscriberConfig"):
        assert token in ref_row, f"{token!r} missing from README references edge row"
    assert "ApexTrigger" in ref_row or "Apex trigger" in ref_row
    assert "CustomField" in ref_row or "field" in ref_row.lower()

    uses_lines = [line for line in edge_section.splitlines() if "| `uses` |" in line]
    assert len(uses_lines) == 1
    uses_row = uses_lines[0]
    assert "EntitlementProcess" in uses_row and "MilestoneType" in uses_row


def test_p5_3_changelog_unreleased_added():
    """P5.3: CHANGELOG [Unreleased] -> Added mentions the six types."""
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

    for sf_type in (
        "ServiceChannel",
        "ServicePresenceStatus",
        "Skill",
        "EntitlementProcess",
        "MilestoneType",
        "PlatformEventSubscriberConfig",
    ):
        assert sf_type in added, f"{sf_type} missing from CHANGELOG [Unreleased] -> Added"
