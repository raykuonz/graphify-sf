"""Locked acceptance tests for IT-0708 — Aura Experience sites (ExperienceBundle) (P1.1–P5.3).

Every test runs on the fixture under ``tests/fixtures/experience_aura`` (and isolated copies
for multi-site, duplicate-component, and missing-component variations) through the public
detect -> extract -> build pipeline.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from graphify_sf import _ledger
from graphify_sf.build import build_from_json, deduplicate_by_label
from graphify_sf.detect import detect
from graphify_sf.extract import extract

REPO_ROOT = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures"
AURA_EXP_FIXTURE = FIXTURES / "experience_aura"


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


def test_p1_1_experience_bundle_node_labelled_by_file_stem():
    """P1.1: the fixture reports one ExperienceBundle node labelled Build_your_own1 (file stem, not <label>)."""
    det, _, G = _extract_and_build(AURA_EXP_FIXTURE)

    assert any(f.endswith("Build_your_own1.site-meta.xml") for f in det["files"]["experience"])
    bundles = _nodes_by_type(G, "ExperienceBundle")
    assert len(bundles) == 1
    assert bundles[0][1]["label"] == "Build_your_own1"


def test_p1_2_route_and_view_nodes_labelled_with_site_and_path():
    """P1.2: each routes/<name>.json and views/<name>.json yields one node labelled with site and relative path."""
    _, _, G = _extract_and_build(AURA_EXP_FIXTURE)

    route_labels = {d["label"] for _, d in _nodes_by_type(G, "DigitalExperienceRoute")}
    view_labels = {d["label"] for _, d in _nodes_by_type(G, "DigitalExperienceView")}

    assert route_labels == {"Build_your_own1/routes/home", "Build_your_own1/routes/orphanRoute"}
    assert view_labels == {"Build_your_own1/views/home", "Build_your_own1/views/accountDetail"}


def test_p1_3_project_without_experiences_unchanged(tmp_path):
    """P1.3: a project with no experiences/ directory is unchanged in node/edge counts."""
    det_base, ext_base, G_base = _extract_and_build(FIXTURES / "simple_project")

    copy_proj = tmp_path / "simple_with_stray_json"
    shutil.copytree(FIXTURES / "simple_project", copy_proj)
    for folder in ("routes", "views"):
        stray_dir = copy_proj / "force-app" / "main" / "default" / "misc" / folder
        stray_dir.mkdir(parents=True)
        (stray_dir / "home.json").write_text('{"routeType": "home", "viewType": "home"}', encoding="utf-8")

    det_copy, ext_copy, G_copy = _extract_and_build(copy_proj)

    assert det_base["files"]["experience"] == []
    assert det_copy["files"]["experience"] == []
    assert G_base.number_of_nodes() == 14
    assert G_base.number_of_edges() == 17
    assert G_copy.number_of_nodes() == G_base.number_of_nodes()
    assert G_copy.number_of_edges() == G_base.number_of_edges()
    assert ext_base["analysis"]["experience.aura.references"] == {
        "status": "complete",
        "eligible": 0,
        "analyzed": 0,
        "failed": 0,
        "sites": 0,
        "unresolved": 0,
    }
    assert ext_copy["analysis"]["experience.aura.references"] == ext_base["analysis"]["experience.aura.references"]


def test_p1_4_themes_branding_config_yield_no_nodes():
    """P1.4: files under themes/, brandingSets/, config/ yield no nodes."""
    det, _, G = _extract_and_build(AURA_EXP_FIXTURE)

    for ignored in ("/themes/", "/brandingSets/", "/config/"):
        assert not any(ignored in f.replace("\\", "/") for f in det["files"]["experience"])
        assert not any(
            ignored in (d.get("source_file") or "").replace("\\", "/") or ignored.strip("/") in d.get("label", "")
            for _, d in G.nodes(data=True)
        )

    # 1 ExperienceBundle + 2 routes + 2 views + 1 AuraComponent = 6 nodes total.
    assert G.number_of_nodes() == 6


# ---------------------------------------------------------------------------
# P2 — edges
# ---------------------------------------------------------------------------


def test_p2_1_a1_route_to_view_same_site():
    """P2.1 (A1): route routeType='home' and view viewType='home' in same site -> one routes_to edge, EXTRACTED."""
    _, ext, G = _extract_and_build(AURA_EXP_FIXTURE)

    route_id, _ = _node_by_type_and_label(G, "DigitalExperienceRoute", "Build_your_own1/routes/home")
    home_view_id, _ = _node_by_type_and_label(G, "DigitalExperienceView", "Build_your_own1/views/home")
    detail_view_id, _ = _node_by_type_and_label(G, "DigitalExperienceView", "Build_your_own1/views/accountDetail")

    edges = _edges_between(G, route_id, home_view_id)
    assert len(edges) == 1
    assert edges[0]["relation"] == "routes_to"
    assert edges[0]["confidence"] == "EXTRACTED"
    assert _edges_between(G, route_id, detail_view_id) == []
    assert ext["analysis"]["experience.aura.references"]["unresolved"] == 0


def test_p2_2_a1_site_scoped(tmp_path):
    """P2.2: A1 is site-scoped — the same routeType in a different site does not link across sites."""
    proj = tmp_path / "two_aura_sites"
    shutil.copytree(AURA_EXP_FIXTURE, proj)

    exp_root = proj / "force-app" / "main" / "default" / "experiences"
    (exp_root / "Other_Site1.site-meta.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<ExperienceBundle xmlns="http://soap.sforce.com/2006/04/metadata">\n'
        "    <label>Other Site</label>\n"
        "    <type>ChatterNetworkPicasso</type>\n"
        "    <urlPathPrefix>other/s</urlPathPrefix>\n"
        "</ExperienceBundle>\n",
        encoding="utf-8",
    )
    other_routes = exp_root / "Other_Site1" / "routes"
    other_views = exp_root / "Other_Site1" / "views"
    other_routes.mkdir(parents=True)
    other_views.mkdir(parents=True)

    (other_routes / "home.json").write_text(
        json.dumps({"routeType": "home", "type": "route", "label": "Home", "urlPrefix": ""}),
        encoding="utf-8",
    )
    (other_routes / "detail.json").write_text(
        json.dumps({"routeType": "detail-001", "type": "route", "label": "Account Detail", "urlPrefix": "account"}),
        encoding="utf-8",
    )
    (other_views / "home.json").write_text(
        json.dumps({"viewType": "home", "type": "view", "label": "Home", "regions": []}),
        encoding="utf-8",
    )

    _, _, G = _extract_and_build(proj)

    site1_home_r, _ = _node_by_type_and_label(G, "DigitalExperienceRoute", "Build_your_own1/routes/home")
    site1_home_v, _ = _node_by_type_and_label(G, "DigitalExperienceView", "Build_your_own1/views/home")
    site1_detail_v, _ = _node_by_type_and_label(G, "DigitalExperienceView", "Build_your_own1/views/accountDetail")
    site2_home_r, _ = _node_by_type_and_label(G, "DigitalExperienceRoute", "Other_Site1/routes/home")
    site2_home_v, _ = _node_by_type_and_label(G, "DigitalExperienceView", "Other_Site1/views/home")
    site2_detail_r, _ = _node_by_type_and_label(G, "DigitalExperienceRoute", "Other_Site1/routes/detail")

    assert len(_edges_between(G, site1_home_r, site1_home_v)) == 1
    assert _edges_between(G, site1_home_r, site2_home_v) == []
    assert len(_edges_between(G, site2_home_r, site2_home_v)) == 1
    assert _edges_between(G, site2_home_r, site1_home_v) == []
    assert _edges_between(G, site2_detail_r, site1_detail_v) == []


def test_p2_3_a1_no_match_no_edge_no_ledger_count():
    """P2.3: a route type with no view of that type produces no edge and no new ledger count."""
    _, ext, G = _extract_and_build(AURA_EXP_FIXTURE)

    orphan_route_id, _ = _node_by_type_and_label(G, "DigitalExperienceRoute", "Build_your_own1/routes/orphanRoute")
    assert list(G.out_edges(orphan_route_id)) == []
    assert ext["analysis"]["experience.aura.references"]["unresolved"] == 0


def test_p2_4_a2_view_to_local_aura_component():
    """P2.4 (A2): view with componentName 'c:heroBanner' and Aura bundle present -> one uses edge, EXTRACTED."""
    _, ext, G = _extract_and_build(AURA_EXP_FIXTURE)

    view_id, _ = _node_by_type_and_label(G, "DigitalExperienceView", "Build_your_own1/views/home")
    aura_id, _ = _node_by_type_and_label(G, "AuraComponent", "heroBanner")

    edges = _edges_between(G, view_id, aura_id)
    assert len(edges) == 1
    assert edges[0]["relation"] == "uses"
    assert edges[0]["confidence"] == "EXTRACTED"
    assert ext["analysis"]["experience.aura.references"]["unresolved"] == 0


def test_p2_5_a2_ignores_standard_namespaces():
    """P2.5 (A2): forceCommunity:richTextInline and siteforce:sldsOneColLayout produce no edges and no ledger counts."""
    _, ext, G = _extract_and_build(AURA_EXP_FIXTURE)

    home_view_id, _ = _node_by_type_and_label(G, "DigitalExperienceView", "Build_your_own1/views/home")
    detail_view_id, _ = _node_by_type_and_label(G, "DigitalExperienceView", "Build_your_own1/views/accountDetail")

    # Home view has only the single edge to local c:heroBanner (standard namespaces ignored).
    assert len(list(G.out_edges(home_view_id))) == 1
    # Account detail view has only standard namespaced components -> zero edges.
    assert list(G.out_edges(detail_view_id)) == []
    assert ext["analysis"]["experience.aura.references"]["unresolved"] == 0


def test_p2_6_duplicate_aura_component_produces_single_edge(tmp_path):
    """P2.6: a view naming the same c: component twice produces one edge, not two."""
    proj = tmp_path / "dup_component"
    shutil.copytree(AURA_EXP_FIXTURE, proj)

    home_view = proj / "force-app" / "main" / "default" / "experiences" / "Build_your_own1" / "views" / "home.json"
    data = json.loads(home_view.read_text(encoding="utf-8"))
    data["regions"][0]["components"].append(
        {
            "componentAttributes": {"headline": "Second Banner"},
            "componentName": "c:heroBanner",
            "id": "77777777-8888-8888-8888-777777777777",
            "type": "component",
        }
    )
    home_view.write_text(json.dumps(data, indent=2), encoding="utf-8")

    _, ext, G = _extract_and_build(proj)
    view_id, _ = _node_by_type_and_label(G, "DigitalExperienceView", "Build_your_own1/views/home")
    aura_id, _ = _node_by_type_and_label(G, "AuraComponent", "heroBanner")

    edges = _edges_between(G, view_id, aura_id)
    assert len(edges) == 1
    assert edges[0]["relation"] == "uses"
    assert edges[0]["confidence"] == "EXTRACTED"
    assert ext["analysis"]["experience.aura.references"]["unresolved"] == 0


# ---------------------------------------------------------------------------
# P3 — unresolved -> ledger
# ---------------------------------------------------------------------------


def test_p3_1_missing_aura_component_no_edge_no_stub_increments_ledger(tmp_path):
    """P3.1 (A3): a view naming c:missingComponent -> no edge, no stub, experience.aura.references unresolved += 1."""
    proj = tmp_path / "missing_aura_comp"
    shutil.copytree(AURA_EXP_FIXTURE, proj)

    detail_view = (
        proj / "force-app" / "main" / "default" / "experiences" / "Build_your_own1" / "views" / "accountDetail.json"
    )
    data = json.loads(detail_view.read_text(encoding="utf-8"))
    data["regions"][0]["components"].append(
        {
            "componentAttributes": {},
            "componentName": "c:missingComponent",
            "id": "ffffffff-ffff-ffff-ffff-ffffffffffff",
            "type": "component",
        }
    )
    detail_view.write_text(json.dumps(data, indent=2), encoding="utf-8")

    _, ext, G = _extract_and_build(proj)
    detail_view_id, _ = _node_by_type_and_label(G, "DigitalExperienceView", "Build_your_own1/views/accountDetail")

    assert list(G.out_edges(detail_view_id)) == []
    assert all(d.get("label") != "missingComponent" for _, d in G.nodes(data=True))
    assert "aura_missingcomponent" not in G

    ledger = ext["analysis"]["experience.aura.references"]
    assert ledger["status"] == "complete"
    assert ledger["unresolved"] == 1

    # Verify ledger is persisted into graph.json on a full pipeline run.
    graph_data = _run_full_pipeline(proj, tmp_path / "out")
    assert graph_data["graphify_sf"]["analysis"]["experience.aura.references"]["unresolved"] == 1


def test_p3_2_analyzer_registered_in_ledger_and_capabilities(tmp_path):
    """P3.2: experience.aura.references is registered in _ledger.py and capabilities; ledger invariants hold."""
    assert "experience.aura.references" in _ledger.ANALYZERS
    assert _ledger.ANALYZERS["experience.aura.references"]["enabled"] is True

    graph_data = _run_full_pipeline(AURA_EXP_FIXTURE, tmp_path / "out")
    block = graph_data["graphify_sf"]
    assert "experience.aura.references" in block["capabilities"]
    for name, entry in block["analysis"].items():
        if "eligible" in entry:
            assert entry["analyzed"] + entry["failed"] == entry["eligible"], (name, entry)


# ---------------------------------------------------------------------------
# P4 — no regressions
# ---------------------------------------------------------------------------


def test_p4_1_lwr_fixture_regression_unchanged():
    """P4.1: the IT-0702 LWR fixture still produces the same node/edge counts."""
    _, ext, G = _extract_and_build(FIXTURES / "lwr_full_site")

    assert G.number_of_nodes() == 17
    assert G.number_of_edges() == 9
    assert ext["analysis"]["experience-lwr.references"]["eligible"] == 13
    assert ext["analysis"]["experience-lwr.references"]["unresolved"] == 0
    assert ext["analysis"]["experience.aura.references"] == {
        "status": "complete",
        "eligible": 0,
        "analyzed": 0,
        "failed": 0,
        "sites": 0,
        "unresolved": 0,
    }


# ---------------------------------------------------------------------------
# P5 — docs
# ---------------------------------------------------------------------------


def test_p5_1_readme_supported_metadata_types_mentions_experience_bundle():
    """P5.1: README Supported Metadata Types mentions ExperienceBundle (Aura sites) and experiences/ layout."""
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")

    types_start = readme.index("## Supported Metadata Types")
    edges_start = readme.index("### Edge Relations", types_start)
    supported_section = readme[types_start:edges_start]

    assert "`ExperienceBundle`" in supported_section
    assert "experiences/" in supported_section
    assert "Aura" in supported_section


def test_p5_2_readme_edge_table_mentions_aura_route_view_and_component():
    """P5.2: README edge table mentions route -> view and view -> Aura component; coverage section lists analyzer."""
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")

    edges_start = readme.index("### Edge Relations")
    ledger_start = readme.index("### ", edges_start + len("### Edge Relations"))
    edge_section = readme[edges_start:ledger_start]

    routes_to_line = next(line for line in edge_section.splitlines() if "`routes_to`" in line)
    uses_line = next(line for line in edge_section.splitlines() if "`uses`" in line)

    assert "ExperienceBundle" in routes_to_line or "Aura" in routes_to_line
    assert "Aura" in uses_line and ("Experience" in uses_line or "c:<name>" in uses_line)
    assert "experience.aura.references" in readme


def test_p5_3_changelog_unreleased_added_mentions_aura_experience_sites():
    """P5.3: CHANGELOG [Unreleased] -> Added mentions Aura Experience sites."""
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

    assert "Aura Experience" in added
    assert "ExperienceBundle" in added
    assert "experience.aura.references" in added
