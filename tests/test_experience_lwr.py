"""Locked acceptance tests for IT-0702 — Experience Cloud LWR extraction (P1.1–P5.3).

Every test runs on fixture projects under ``tests/fixtures/lwr_*`` built from
the real ``trailheadapps/ebikes-lwc`` shapes, through the public
detect -> extract -> build pipeline.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from graphify_sf.build import build_from_json, deduplicate_by_label
from graphify_sf.detect import detect
from graphify_sf.extract import extract

REPO_ROOT = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures"

LWR_CONTENT_SF_TYPES = frozenset(
    {
        "DigitalExperienceAppPage",
        "DigitalExperienceBrandingSet",
        "DigitalExperienceLanguageSettings",
        "DigitalExperienceMobilePublisherConfig",
        "DigitalExperienceRoute",
        "DigitalExperienceSite",
        "DigitalExperienceStyles",
        "DigitalExperienceTheme",
        "DigitalExperienceThemeLayout",
        "DigitalExperienceView",
        "DigitalExperienceContent",
    }
)

LWR_ALL_SF_TYPES = LWR_CONTENT_SF_TYPES | frozenset({"DigitalExperienceBundle", "DigitalExperienceConfig"})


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


def test_p1_1_detect_lwr_workspace_and_content_items():
    """P1.1: digitalExperiences/site/E_Bikes_LWR_Site1/... is detected as an LWR workspace and content items reported."""
    det, _, G = _extract_and_build(FIXTURES / "lwr_full_site")

    exp_files = det["files"]["experience"]
    assert any(f.endswith("E_Bikes_LWR_Site1.digitalExperience-meta.xml") for f in exp_files)
    content_jsons = [f for f in exp_files if Path(f).name == "content.json"]
    assert len(content_jsons) == 13

    content_nodes = [(nid, d) for nid, d in G.nodes(data=True) if d.get("sf_type") in LWR_CONTENT_SF_TYPES]
    assert len(content_nodes) == 13


def test_p1_2_detect_digital_experience_config():
    """P1.2: digitalExperienceConfigs/<Name>.digitalExperienceConfig-meta.xml is detected."""
    det, _, G = _extract_and_build(FIXTURES / "lwr_config_only")

    exp_files = det["files"]["experience"]
    assert len(exp_files) == 1
    assert exp_files[0].endswith("E_Bikes_LWR_Site1.digitalExperienceConfig-meta.xml")

    cfg_nodes = _nodes_by_type(G, "DigitalExperienceConfig")
    assert len(cfg_nodes) == 1
    assert cfg_nodes[0][1]["label"] == "E_Bikes_LWR_Site1"


def test_p1_3_non_lwr_project_unchanged(tmp_path):
    """P1.3: a fixture without LWR paths produces the same node/edge counts as the baseline project."""
    det_base, _, G_base = _extract_and_build(FIXTURES / "simple_project")

    # Stray content.json / .digitalExperience-meta.xml outside digitalExperiences/site/<ws>/ must not be detected.
    copy_proj = tmp_path / "simple_with_stray"
    shutil.copytree(FIXTURES / "simple_project", copy_proj)
    misc = copy_proj / "force-app" / "main" / "default" / "misc"
    misc.mkdir(parents=True)
    (misc / "content.json").write_text('{"type": "sfdc_cms__view", "contentBody": {}}', encoding="utf-8")
    (misc / "Stray.digitalExperience-meta.xml").write_text(
        '<DigitalExperienceBundle xmlns="http://soap.sforce.com/2006/04/metadata"><label>Stray</label></DigitalExperienceBundle>',
        encoding="utf-8",
    )

    det_copy, _, G_copy = _extract_and_build(copy_proj)

    assert det_base["files"]["experience"] == []
    assert det_copy["files"]["experience"] == []
    assert det_copy["total_files"] == det_base["total_files"]
    assert G_copy.number_of_nodes() == G_base.number_of_nodes()
    assert G_copy.number_of_edges() == G_base.number_of_edges()


# ---------------------------------------------------------------------------
# P2 — nodes
# ---------------------------------------------------------------------------


def test_p2_1_content_item_nodes_labelled_with_apiname():
    """P2.1: each content item folder yields one node labelled with its apiName (folder name); no component nodes."""
    _, _, G = _extract_and_build(FIXTURES / "lwr_full_site")

    expected_items = {
        ("DigitalExperienceAppPage", "mainAppPage"),
        ("DigitalExperienceBrandingSet", "Build_Your_Own_LWR"),
        ("DigitalExperienceLanguageSettings", "languages"),
        ("DigitalExperienceMobilePublisherConfig", "mobilePublisherConfig"),
        ("DigitalExperienceRoute", "Case_Detail__c"),
        ("DigitalExperienceRoute", "home"),
        ("DigitalExperienceSite", "E_Bikes_LWR_Site1"),
        ("DigitalExperienceStyles", "print_css"),
        ("DigitalExperienceTheme", "Build_Your_Own_LWR"),
        ("DigitalExperienceThemeLayout", "scopedHeaderAndFooter"),
        ("DigitalExperienceThemeLayout", "snaThemeLayout"),
        ("DigitalExperienceView", "Case_Detail"),
        ("DigitalExperienceView", "home"),
    }
    actual_items = {
        (d["sf_type"], d["label"]) for _, d in G.nodes(data=True) if d.get("sf_type") in LWR_CONTENT_SF_TYPES
    }
    assert actual_items == expected_items

    # Verify total node count: 13 content items + 1 bundle + 1 config + 2 LWCs = 17 (no per-instance component nodes).
    assert G.number_of_nodes() == 17


def test_p2_2_workspace_yields_one_node():
    """P2.2: E_Bikes_LWR_Site1.digitalExperience-meta.xml yields exactly one workspace node."""
    _, _, G = _extract_and_build(FIXTURES / "lwr_full_site")

    ws_nodes = _nodes_by_type(G, "DigitalExperienceBundle")
    assert len(ws_nodes) == 1
    assert ws_nodes[0][1]["label"] == "E_Bikes_LWR_Site1"


# ---------------------------------------------------------------------------
# P3 — relationships (L1–L5)
# ---------------------------------------------------------------------------


def test_p3_1_route_to_view():
    """P3.1 (L1): route.routeType == view.viewType (same workspace) -> one edge route -> view, EXTRACTED."""
    _, ext, G = _extract_and_build(FIXTURES / "lwr_l1_route_to_view")

    route_id, _ = _node_by_type_and_label(G, "DigitalExperienceRoute", "Case_Detail__c")
    view_id, _ = _node_by_type_and_label(G, "DigitalExperienceView", "Case_Detail")
    other_view_id, _ = _node_by_type_and_label(G, "DigitalExperienceView", "Other_Case_Detail")

    edges = _edges_between(G, route_id, view_id)
    assert len(edges) == 1
    assert edges[0]["relation"] == "routes_to"
    assert edges[0]["confidence"] == "EXTRACTED"

    # Must NOT link across workspaces even though Other_Site has a view with the same viewType.
    assert _edges_between(G, route_id, other_view_id) == []
    assert ext["analysis"]["experience-lwr.references"]["unresolved"] == 0


def test_p3_2_view_to_theme_layout():
    """P3.2 (L2): view.themeLayoutType resolves through theme.layouts[] AND accepts direct themeLayout apiName match."""
    _, ext, G = _extract_and_build(FIXTURES / "lwr_l2_view_to_layout")

    # Composed case: Inner -> scopedHeaderAndFooter via theme Build_Your_Own_LWR
    view_composed_id, _ = _node_by_type_and_label(G, "DigitalExperienceView", "Case_Detail")
    layout_composed_id, _ = _node_by_type_and_label(G, "DigitalExperienceThemeLayout", "scopedHeaderAndFooter")
    composed_edges = _edges_between(G, view_composed_id, layout_composed_id)
    assert len(composed_edges) == 1
    assert composed_edges[0]["relation"] == "uses"
    assert composed_edges[0]["confidence"] == "EXTRACTED"

    # Direct case: themeLayoutType == directCustomLayout (existing themeLayout apiName)
    view_direct_id, _ = _node_by_type_and_label(G, "DigitalExperienceView", "Direct_Page")
    layout_direct_id, _ = _node_by_type_and_label(G, "DigitalExperienceThemeLayout", "directCustomLayout")
    direct_edges = _edges_between(G, view_direct_id, layout_direct_id)
    assert len(direct_edges) == 1
    assert direct_edges[0]["relation"] == "uses"
    assert direct_edges[0]["confidence"] == "EXTRACTED"

    assert ext["analysis"]["experience-lwr.references"]["unresolved"] == 0


def test_p3_3_theme_to_theme_layout_and_app_page_to_theme():
    """P3.3 (L3 & L4): theme -> each layoutId in layouts[], and appPage.currentThemeId -> theme, both EXTRACTED."""
    _, ext, G = _extract_and_build(FIXTURES / "lwr_l3_l4_theme_and_app_page")

    app_page_id, _ = _node_by_type_and_label(G, "DigitalExperienceAppPage", "mainAppPage")
    theme_id, _ = _node_by_type_and_label(G, "DigitalExperienceTheme", "Build_Your_Own_LWR")
    sna_id, _ = _node_by_type_and_label(G, "DigitalExperienceThemeLayout", "snaThemeLayout")
    scoped_id, _ = _node_by_type_and_label(G, "DigitalExperienceThemeLayout", "scopedHeaderAndFooter")

    # L4: appPage -> theme
    app_edges = _edges_between(G, app_page_id, theme_id)
    assert len(app_edges) == 1
    assert app_edges[0]["relation"] == "uses"
    assert app_edges[0]["confidence"] == "EXTRACTED"

    # L3: theme -> themeLayouts
    for tgt_id in (sna_id, scoped_id):
        theme_edges = _edges_between(G, theme_id, tgt_id)
        assert len(theme_edges) == 1
        assert theme_edges[0]["relation"] == "uses"
        assert theme_edges[0]["confidence"] == "EXTRACTED"

    assert ext["analysis"]["experience-lwr.references"]["unresolved"] == 0


def test_p3_4_component_definition_to_local_lwc():
    """P3.4 (L5): view and themeLayout component nodes with definition 'c:<name>' link to local LWC bundles, EXTRACTED."""
    _, ext, G = _extract_and_build(FIXTURES / "lwr_l5_component_to_lwc")

    view_id, _ = _node_by_type_and_label(G, "DigitalExperienceView", "home")
    hero_id, _ = _node_by_type_and_label(G, "LWCComponent", "hero")
    view_edges = _edges_between(G, view_id, hero_id)
    assert len(view_edges) == 1
    assert view_edges[0]["relation"] == "uses"
    assert view_edges[0]["confidence"] == "EXTRACTED"

    layout_id, _ = _node_by_type_and_label(G, "DigitalExperienceThemeLayout", "scopedHeaderAndFooter")
    nav_id, _ = _node_by_type_and_label(G, "LWCComponent", "navigationMenu")
    layout_edges = _edges_between(G, layout_id, nav_id)
    assert len(layout_edges) == 1
    assert layout_edges[0]["relation"] == "uses"
    assert layout_edges[0]["confidence"] == "EXTRACTED"

    assert ext["analysis"]["experience-lwr.references"]["unresolved"] == 0


def test_p3_5_nested_component_tree_any_depth():
    """P3.5: deeply nested components (component -> region -> component -> ...) produce the view -> LWC edge."""
    _, ext, G = _extract_and_build(FIXTURES / "lwr_l5_nested_components")

    view_id, _ = _node_by_type_and_label(G, "DigitalExperienceView", "home")
    widget_id, _ = _node_by_type_and_label(G, "LWCComponent", "deepWidget")

    edges = _edges_between(G, view_id, widget_id)
    assert len(edges) == 1
    assert edges[0]["relation"] == "uses"
    assert edges[0]["confidence"] == "EXTRACTED"
    assert ext["analysis"]["experience-lwr.references"]["unresolved"] == 0


# ---------------------------------------------------------------------------
# P4 — no junk (L6 & L7)
# ---------------------------------------------------------------------------


def test_p4_1_namespaced_definition_no_local_lwc_edge():
    """P4.1 (L6): community_layout:* or otherns:* never links to a local LWC bundle (even if same-named bundle exists)."""
    _, ext, G = _extract_and_build(FIXTURES / "lwr_p4_1_namespaced_defs")

    view_id, _ = _node_by_type_and_label(G, "DigitalExperienceView", "home")
    assert list(G.out_edges(view_id)) == []
    assert ext["analysis"]["experience-lwr.references"]["unresolved"] == 0


def test_p4_2_missing_local_lwc_no_edge_increments_ledger(tmp_path):
    """P4.2 (L7): a c: component whose LWC bundle is absent -> no edge, no stub, coverage ledger unresolved == 1."""
    _, ext, G = _extract_and_build(FIXTURES / "lwr_p4_2_missing_lwc")

    assert G.number_of_edges() == 0
    assert _nodes_by_type(G, "LWCComponent") == []
    ledger = ext["analysis"]["experience-lwr.references"]
    assert ledger["status"] == "complete"
    assert ledger["unresolved"] == 1

    # Verify ledger is written into graph.json on a full pipeline run.
    graph_data = _run_full_pipeline(FIXTURES / "lwr_p4_2_missing_lwc", tmp_path / "out")
    assert graph_data["links"] == []
    assert graph_data["graphify_sf"]["analysis"]["experience-lwr.references"]["unresolved"] == 1


def test_p4_2b_unresolved_item_refs_increment_ledger():
    """P4.2 / L7: unresolved route->view, view->layout, theme->layout, and appPage->theme produce 0 edges and ledger +4."""
    _, ext, G = _extract_and_build(FIXTURES / "lwr_p4_2b_unresolved_item_refs")

    assert G.number_of_edges() == 0
    ledger = ext["analysis"]["experience-lwr.references"]
    assert ledger["status"] == "complete"
    assert ledger["unresolved"] == 4


def test_p4_3_region_node_creates_no_lwc_edge():
    """P4.3: type 'region' nodes create no LWC edge."""
    _, ext, G = _extract_and_build(FIXTURES / "lwr_p4_3_region_only")

    view_id, _ = _node_by_type_and_label(G, "DigitalExperienceView", "home")
    assert list(G.out_edges(view_id)) == []
    assert ext["analysis"]["experience-lwr.references"]["unresolved"] == 0


def test_p4_4_non_page_content_items_no_lwc_edges():
    """P4.4: styles, brandingSet, and languageSettings items produce nodes but no edges to LWC components."""
    _, ext, G = _extract_and_build(FIXTURES / "lwr_p4_4_non_page_items")

    styles_id, _ = _node_by_type_and_label(G, "DigitalExperienceStyles", "print_css")
    brand_id, _ = _node_by_type_and_label(G, "DigitalExperienceBrandingSet", "Build_Your_Own_LWR")
    lang_id, _ = _node_by_type_and_label(G, "DigitalExperienceLanguageSettings", "languages")

    for nid in (styles_id, brand_id, lang_id):
        assert list(G.out_edges(nid)) == []
    assert ext["analysis"]["experience-lwr.references"]["unresolved"] == 0


def test_p4_5_attributes_strings_never_create_edges():
    """P4.5: colon-separated strings inside attributes never create an edge — only component.definition does."""
    _, ext, G = _extract_and_build(FIXTURES / "lwr_p4_5_attributes_noise")

    view_id, _ = _node_by_type_and_label(G, "DigitalExperienceView", "home")
    assert list(G.out_edges(view_id)) == []
    assert ext["analysis"]["experience-lwr.references"]["unresolved"] == 0


# ---------------------------------------------------------------------------
# P5 — docs & non-regression
# ---------------------------------------------------------------------------


def test_p5_1_readme_documents_lwr_types_and_edges():
    """P5.1: README Supported Metadata Types names DigitalExperienceBundle, DigitalExperienceConfig, content items, and edges."""
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")

    types_start = readme.index("## Supported Metadata Types")
    edges_start = readme.index("### Edge Relations", types_start)
    ledger_start = readme.index("### ", edges_start + len("### Edge Relations"))

    supported_section = readme[types_start:edges_start]
    for name in (
        "DigitalExperienceBundle",
        "DigitalExperienceConfig",
        "DigitalExperienceView",
        "DigitalExperienceRoute",
        "DigitalExperienceTheme",
        "DigitalExperienceThemeLayout",
        "DigitalExperienceAppPage",
    ):
        assert name in supported_section, f"{name} missing from README Supported Metadata Types"

    edge_section = readme[edges_start:ledger_start]
    assert "`routes_to`" in edge_section
    assert "`uses`" in edge_section
    assert "experience-lwr.references" in readme


def test_p5_2_changelog_unreleased_lists_lwr():
    """P5.2: CHANGELOG [Unreleased] has an Added entry for Experience Cloud LWR."""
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

    assert "Experience Cloud LWR" in added
    assert "DigitalExperienceBundle" in added
    assert "DigitalExperienceConfig" in added


def test_p5_3_existing_experience_site_network_untouched(tmp_path):
    """P5.3: pre-existing CustomSite / Network (EXPERIENCE) handling and non-LWR ledger stay untouched and green."""
    proj = tmp_path / "classic_exp"
    sites = proj / "force-app" / "main" / "default" / "sites"
    networks = proj / "force-app" / "main" / "default" / "networks"
    sites.mkdir(parents=True)
    networks.mkdir(parents=True)
    (sites / "PartnerPortal.site-meta.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?><CustomSite xmlns="http://soap.sforce.com/2006/04/metadata"></CustomSite>\n',
        encoding="utf-8",
    )
    (networks / "PartnerPortal.network-meta.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?><Network xmlns="http://soap.sforce.com/2006/04/metadata"></Network>\n',
        encoding="utf-8",
    )

    det, ext, G = _extract_and_build(proj)
    assert len(det["files"]["experience"]) == 2
    site_nodes = _nodes_by_type(G, "CustomSite")
    net_nodes = _nodes_by_type(G, "Network")
    assert len(site_nodes) == 1 and site_nodes[0][1]["label"] == "PartnerPortal"
    assert len(net_nodes) == 1 and net_nodes[0][1]["label"] == "PartnerPortal"
    assert ext["analysis"]["experience-lwr.references"] == {
        "status": "complete",
        "eligible": 0,
        "analyzed": 0,
        "failed": 0,
        "sites": 0,
        "unresolved": 0,
    }
