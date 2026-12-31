"""Locked acceptance tests for IT-0709 — Translations metadata (P1.1–P5.3).

Every test runs on the fixture under ``tests/fixtures/translations/`` built from
the verified Metadata API shape in intent.md, through the public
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
TRANSLATIONS_FIXTURE = FIXTURES / "translations"

EXISTING_TARGET_TYPES = frozenset({"CustomLabel", "CustomTab", "CustomApplication", "QuickAction"})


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


def test_p1_1_detect_translations_nodes():
    """P1.1: the fixture reports a Translations node labelled de and one labelled en_GB."""
    det, _, G = _extract_and_build(TRANSLATIONS_FIXTURE)

    assert det["total_files"] == 6
    trans_nodes = _nodes_by_type(G, "Translations")
    assert len(trans_nodes) == 2
    assert {data["label"] for _, data in trans_nodes} == {"de", "en_GB"}
    _node_by_type_and_label(G, "Translations", "de")
    _node_by_type_and_label(G, "Translations", "en_GB")


def test_p1_2_without_translations_dir_unchanged(tmp_path):
    """P1.2: a project without translations/ has unchanged node/edge counts compared with the fixture stripped of it."""
    stripped = tmp_path / "stripped"
    shutil.copytree(TRANSLATIONS_FIXTURE, stripped)
    default_dir = stripped / "force-app" / "main" / "default"
    shutil.rmtree(default_dir / "translations")

    # Out-of-scope globalValueSetTranslations and stray files outside translations/ must not be detected.
    with_strays = tmp_path / "with_strays"
    shutil.copytree(stripped, with_strays)
    strays_default = with_strays / "force-app" / "main" / "default"
    misc_dir = strays_default / "misc"
    misc_dir.mkdir(parents=True)
    (misc_dir / "fr.translation-meta.xml").write_text(
        '<Translations xmlns="http://soap.sforce.com/2006/04/metadata">'
        "<customLabels><name>Addr_Id_Error</name><label>Erreur</label></customLabels>"
        "</Translations>",
        encoding="utf-8",
    )
    gvst_dir = strays_default / "globalValueSetTranslations"
    gvst_dir.mkdir(parents=True)
    (gvst_dir / "Status-de.globalValueSetTranslation-meta.xml").write_text(
        '<GlobalValueSetTranslation xmlns="http://soap.sforce.com/2006/04/metadata"/>',
        encoding="utf-8",
    )

    det_stripped, ext_stripped, G_stripped = _extract_and_build(stripped)
    det_strays, _, G_strays = _extract_and_build(with_strays)

    assert det_stripped["total_files"] == det_strays["total_files"] == 4
    assert G_stripped.number_of_nodes() == G_strays.number_of_nodes() == 5
    assert G_stripped.number_of_edges() == G_strays.number_of_edges() == 1
    assert _nodes_by_type(G_stripped, "Translations") == []
    assert _nodes_by_type(G_strays, "Translations") == []
    assert ext_stripped["analysis"]["translations.references"]["eligible"] == 0
    assert ext_stripped["analysis"]["translations.references"]["unresolved"] == 0


def test_p1_3_no_node_for_label_text():
    """P1.3: no node is created for the translated <label> text."""
    _, _, G = _extract_and_build(TRANSLATIONS_FIXTURE)

    translated_texts = {
        "Meine App",
        "Ungueltige Adress-ID",
        "Ungueltige Adress-ID (Duplikat)",
        "Willkommen",
        "Ding",
        "Neue Adresse",
        "Kontenbericht",
        "Invalid Postcode Address ID",
        "Thing (UK)",
    }
    node_labels = {data.get("label") for _, data in G.nodes(data=True)}
    assert translated_texts.isdisjoint(node_labels)
    assert G.number_of_nodes() == 7


# ---------------------------------------------------------------------------
# P2 — edges
# ---------------------------------------------------------------------------


def test_p2_1_t1_custom_label_edge():
    """P2.1 (T1): <customLabels><name>L</name> with CustomLabel present -> Translations(de) -> CustomLabel, references, EXTRACTED."""
    _, ext, G = _extract_and_build(TRANSLATIONS_FIXTURE)

    de_nid, _ = _node_by_type_and_label(G, "Translations", "de")
    lbl1_nid, _ = _node_by_type_and_label(G, "CustomLabel", "Addr_Id_Error")
    lbl2_nid, _ = _node_by_type_and_label(G, "CustomLabel", "Greeting_Text")

    edges_1 = _edges_between(G, de_nid, lbl1_nid)
    assert len(edges_1) == 1
    assert edges_1[0]["relation"] == "references"
    assert edges_1[0]["confidence"] == "EXTRACTED"

    edges_2 = _edges_between(G, de_nid, lbl2_nid)
    assert len(edges_2) == 1
    assert edges_2[0]["relation"] == "references"
    assert edges_2[0]["confidence"] == "EXTRACTED"

    assert ext["analysis"]["translations.references"]["unresolved"] == 0


def test_p2_2_t2_custom_tab_edge():
    """P2.2 (T2): <customTabs><name>Thing__c</name> with CustomTab present -> one edge, references, EXTRACTED."""
    _, ext, G = _extract_and_build(TRANSLATIONS_FIXTURE)

    de_nid, _ = _node_by_type_and_label(G, "Translations", "de")
    en_nid, _ = _node_by_type_and_label(G, "Translations", "en_GB")
    tab_nid, _ = _node_by_type_and_label(G, "CustomTab", "Thing__c")

    for src_nid in (de_nid, en_nid):
        edges = _edges_between(G, src_nid, tab_nid)
        assert len(edges) == 1
        assert edges[0]["relation"] == "references"
        assert edges[0]["confidence"] == "EXTRACTED"

    assert ext["analysis"]["translations.references"]["unresolved"] == 0


def test_p2_3_t3_custom_application_edge():
    """P2.3 (T3): <customApplications><name>MyApp</name> with CustomApplication present -> one edge, references, EXTRACTED."""
    _, ext, G = _extract_and_build(TRANSLATIONS_FIXTURE)

    de_nid, _ = _node_by_type_and_label(G, "Translations", "de")
    app_nid, _ = _node_by_type_and_label(G, "CustomApplication", "MyApp")

    edges = _edges_between(G, de_nid, app_nid)
    assert len(edges) == 1
    assert edges[0]["relation"] == "references"
    assert edges[0]["confidence"] == "EXTRACTED"
    assert ext["analysis"]["translations.references"]["unresolved"] == 0


def test_p2_4_t4_quick_action_edge():
    """P2.4 (T4): <quickActions><name>Account.New_Address</name> with QuickAction present -> one edge, references, EXTRACTED."""
    _, ext, G = _extract_and_build(TRANSLATIONS_FIXTURE)

    de_nid, _ = _node_by_type_and_label(G, "Translations", "de")
    qa_nid, _ = _node_by_type_and_label(G, "QuickAction", "Account.New_Address")

    edges = _edges_between(G, de_nid, qa_nid)
    assert len(edges) == 1
    assert edges[0]["relation"] == "references"
    assert edges[0]["confidence"] == "EXTRACTED"
    assert ext["analysis"]["translations.references"]["unresolved"] == 0


def test_p2_5_duplicate_entries_deduped(tmp_path):
    """P2.5: the same entry listed twice in one file produces one edge (dedupe)."""
    # Fixture de.translation-meta.xml repeats <customLabels><name>Addr_Id_Error</name> twice.
    _, _, G = _extract_and_build(TRANSLATIONS_FIXTURE)
    de_nid, _ = _node_by_type_and_label(G, "Translations", "de")
    lbl_nid, _ = _node_by_type_and_label(G, "CustomLabel", "Addr_Id_Error")
    assert len(_edges_between(G, de_nid, lbl_nid)) == 1

    # Also verify deduplication across all four element kinds in a single file.
    proj = tmp_path / "dup_all"
    shutil.copytree(TRANSLATIONS_FIXTURE, proj)
    de_file = proj / "force-app" / "main" / "default" / "translations" / "de.translation-meta.xml"
    de_file.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Translations xmlns="http://soap.sforce.com/2006/04/metadata">\n'
        "    <customLabels><name>Addr_Id_Error</name><label>A1</label></customLabels>\n"
        "    <customLabels><name>Addr_Id_Error</name><label>A2</label></customLabels>\n"
        "    <customTabs><name>Thing__c</name><label>T1</label></customTabs>\n"
        "    <customTabs><name>Thing__c</name><label>T2</label></customTabs>\n"
        "    <customApplications><name>MyApp</name><label>M1</label></customApplications>\n"
        "    <customApplications><name>MyApp</name><label>M2</label></customApplications>\n"
        "    <quickActions><name>Account.New_Address</name><label>Q1</label></quickActions>\n"
        "    <quickActions><name>Account.New_Address</name><label>Q2</label></quickActions>\n"
        "</Translations>\n",
        encoding="utf-8",
    )

    _, _, G_dup = _extract_and_build(proj)
    de_nid2, _ = _node_by_type_and_label(G_dup, "Translations", "de")
    for sf_type, label in (
        ("CustomLabel", "Addr_Id_Error"),
        ("CustomTab", "Thing__c"),
        ("CustomApplication", "MyApp"),
        ("QuickAction", "Account.New_Address"),
    ):
        tgt_nid, _ = _node_by_type_and_label(G_dup, sf_type, label)
        edges = _edges_between(G_dup, de_nid2, tgt_nid)
        assert len(edges) == 1, f"Expected 1 deduped edge to ({sf_type}, {label}), got {len(edges)}"


# ---------------------------------------------------------------------------
# P3 — unresolved -> ledger
# ---------------------------------------------------------------------------


def test_p3_1_unresolved_targets_increment_ledger_without_stubs(tmp_path):
    """P3.1: absent label/tab/app/quickAction -> no edge, no stub node, unresolved += 1 per distinct unresolved name."""
    proj = tmp_path / "unresolved"
    shutil.copytree(TRANSLATIONS_FIXTURE, proj)
    de_file = proj / "force-app" / "main" / "default" / "translations" / "de.translation-meta.xml"
    de_file.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Translations xmlns="http://soap.sforce.com/2006/04/metadata">\n'
        "    <customLabels><name>Missing_Label</name><label>Fehlt</label></customLabels>\n"
        "    <customLabels><name>Missing_Label</name><label>Fehlt doppelt</label></customLabels>\n"
        "    <customTabs><name>Missing_Tab__c</name><label>Fehlender Tab</label></customTabs>\n"
        "    <customApplications><name>Missing_App</name><label>Fehlende App</label></customApplications>\n"
        "    <quickActions><name>Account.Missing_Action</name><label>Fehlende Aktion</label></quickActions>\n"
        "    <reportTypes><name>Ignored_Report_Type</name><label>Ignoriert</label></reportTypes>\n"
        "</Translations>\n",
        encoding="utf-8",
    )

    _, ext, G = _extract_and_build(proj)
    de_nid, _ = _node_by_type_and_label(G, "Translations", "de")

    # No edges from de (all 4 named targets are absent, and reportTypes is out of scope).
    assert list(G.out_edges(de_nid)) == []
    # No stub nodes created for any missing target.
    assert G.number_of_nodes() == 7
    missing_names = {"Missing_Label", "Missing_Tab__c", "Missing_App", "Account.Missing_Action", "Ignored_Report_Type"}
    assert missing_names.isdisjoint({data.get("label") for _, data in G.nodes(data=True)})

    ledger = ext["analysis"]["translations.references"]
    assert ledger["status"] == "complete"
    assert ledger["unresolved"] == 4

    # Verify ledger persists into graph.json on a full pipeline run.
    graph_data = _run_full_pipeline(proj, tmp_path / "out")
    assert graph_data["graphify_sf"]["analysis"]["translations.references"]["unresolved"] == 4


def test_p3_2_analyzer_registered_and_invariants_hold(tmp_path):
    """P3.2: translations.references is registered in _ledger.py and in capabilities; invariants hold."""
    assert "translations.references" in _ledger.ANALYZERS

    graph_data = _run_full_pipeline(TRANSLATIONS_FIXTURE, tmp_path / "out")
    block = graph_data["graphify_sf"]

    for name, entry in block["analysis"].items():
        if "eligible" in entry:
            assert entry["analyzed"] + entry["failed"] == entry["eligible"], (name, entry)

    assert "translations.references" in block["capabilities"]
    entry = block["analysis"]["translations.references"]
    assert entry["status"] == "complete"
    assert entry["eligible"] == 2
    assert entry["analyzed"] == 2
    assert entry["failed"] == 0
    assert entry["unresolved"] == 0


# ---------------------------------------------------------------------------
# P4 — no regressions
# ---------------------------------------------------------------------------


def test_p4_1_existing_target_node_counts_unchanged(tmp_path):
    """P4.1: CustomLabel/CustomTab/CustomApplication/QuickAction node counts and IDs are unchanged (no duplicates)."""
    stripped = tmp_path / "stripped"
    shutil.copytree(TRANSLATIONS_FIXTURE, stripped)
    shutil.rmtree(stripped / "force-app" / "main" / "default" / "translations")

    _, _, G_base = _extract_and_build(stripped)
    _, _, G_full = _extract_and_build(TRANSLATIONS_FIXTURE)

    base_counts = Counter(
        data.get("sf_type") for _, data in G_base.nodes(data=True) if data.get("sf_type") in EXISTING_TARGET_TYPES
    )
    full_counts = Counter(
        data.get("sf_type") for _, data in G_full.nodes(data=True) if data.get("sf_type") in EXISTING_TARGET_TYPES
    )
    assert (
        base_counts
        == full_counts
        == {
            "CustomLabel": 2,
            "CustomTab": 1,
            "CustomApplication": 1,
            "QuickAction": 1,
        }
    )

    # Exact same node IDs for the four existing target types (reused, not invented).
    base_target_ids = {nid for nid, data in G_base.nodes(data=True) if data.get("sf_type") in EXISTING_TARGET_TYPES}
    full_target_ids = {nid for nid, data in G_full.nodes(data=True) if data.get("sf_type") in EXISTING_TARGET_TYPES}
    assert full_target_ids == base_target_ids

    # Every outbound edge from a Translations node points to one of those existing node IDs.
    trans_nodes = _nodes_by_type(G_full, "Translations")
    assert len(trans_nodes) == 2
    for trans_nid, _ in trans_nodes:
        out_targets = {tgt for _, tgt in G_full.out_edges(trans_nid)}
        assert out_targets, f"Expected outbound edges from {trans_nid}"
        assert out_targets.issubset(base_target_ids)


# ---------------------------------------------------------------------------
# P5 — docs
# ---------------------------------------------------------------------------


def test_p5_1_readme_supported_metadata_types():
    """P5.1: README Supported Metadata Types mentions Translations and translations/*.translation-meta.xml."""
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")

    types_start = readme.index("## Supported Metadata Types")
    edges_start = readme.index("### Edge Relations", types_start)
    supported_section = readme[types_start:edges_start]

    assert "Translations" in supported_section
    assert "translations/*.translation-meta.xml" in supported_section
    assert "translations.references" in readme


def test_p5_2_readme_edge_relations():
    """P5.2: README edge table mentions translation -> label / tab / app / quick action references."""
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")

    edges_start = readme.index("### Edge Relations")
    next_section = readme.index("### ", edges_start + len("### Edge Relations"))
    edge_section = readme[edges_start:next_section]

    ref_lines = [line for line in edge_section.splitlines() if "| `references` |" in line]
    assert len(ref_lines) == 1
    ref_row = ref_lines[0]
    ref_lower = ref_row.lower()

    assert "translation" in ref_lower
    assert "label" in ref_lower
    assert "tab" in ref_lower
    assert "app" in ref_lower
    assert "quick action" in ref_lower or "quickaction" in ref_lower


def test_p5_3_changelog_unreleased_added():
    """P5.3: CHANGELOG [Unreleased] -> Added mentions translations."""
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

    assert "translations" in added.lower()
    assert "Translations" in added
