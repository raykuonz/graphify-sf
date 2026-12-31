"""Experience Cloud LWR (Digital Experience) metadata extractor.

Handles modern Enhanced LWR sites in SFDX source format:
  digitalExperiences/site/<Workspace>/<Workspace>.digitalExperience-meta.xml -> DigitalExperienceBundle
  digitalExperiences/site/<Workspace>/sfdc_cms__*/<apiName>/content.json     -> content item node (with _meta.json)
  digitalExperienceConfigs/<Name>.digitalExperienceConfig-meta.xml           -> DigitalExperienceConfig

Relationships extracted (all EXTRACTED provenance; Pass 2 resolves within the same
workspace and enforces strict target existence — absent targets produce no edge and
increment the ``experience-lwr.references`` coverage ledger):
  L1: route.routeType -> view.viewType (same workspace)                  [routes_to]
  L2: view.themeLayoutType -> themeLayout (via theme.layouts[] or direct) [uses]
  L3: theme.layouts[].layoutId -> themeLayout                            [uses]
  L4: appPage.currentThemeId -> theme                                    [uses]
  L5: component tree ("type": "component", "definition": "c:<name>")
      -> local lwc/<name> bundle (only if bundle exists)                 [uses]
  L6: component "definition": "<otherns>:<name>" -> no local LWC edge
  L7: unresolved L1-L5 references -> no edge, coverage-ledger +1
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

from ._ids import (
    aura_id,
    digital_experience_bundle_id,
    digital_experience_config_id,
    digital_experience_item_id,
    experience_bundle_id,
    lwc_id,
)
from .config import extract_generic_config

_CONTENT_TYPE_TO_SF_TYPE: dict[str, str] = {
    "sfdc_cms__appPage": "DigitalExperienceAppPage",
    "sfdc_cms__brandingSet": "DigitalExperienceBrandingSet",
    "sfdc_cms__languageSettings": "DigitalExperienceLanguageSettings",
    "sfdc_cms__mobilePublisherConfig": "DigitalExperienceMobilePublisherConfig",
    "sfdc_cms__route": "DigitalExperienceRoute",
    "sfdc_cms__site": "DigitalExperienceSite",
    "sfdc_cms__styles": "DigitalExperienceStyles",
    "sfdc_cms__theme": "DigitalExperienceTheme",
    "sfdc_cms__themeLayout": "DigitalExperienceThemeLayout",
    "sfdc_cms__view": "DigitalExperienceView",
}

_LWR_PRIVATE_KEYS = (
    "_lwr_route_type",
    "_lwr_active_view_id",
    "_lwr_view_type",
    "_lwr_theme_layout_type",
    "_lwr_theme_layouts",
    "_lwr_current_theme_id",
    "_lwr_lwc_refs",
)


def _non_empty_str(val: object) -> str | None:
    if isinstance(val, str):
        s = val.strip()
        if s:
            return s
    return None


def _stem_strip(path: Path, suffix: str) -> str:
    name = path.name
    if name.endswith(suffix):
        return name[: -len(suffix)]
    return path.stem


def _detect_ns(root_el: ET.Element) -> str:
    if root_el.tag.startswith("{"):
        return root_el.tag.split("}", 1)[0][1:]
    return ""


def _local_tag(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


def _find_text(el: ET.Element, tag: str, ns: str = "") -> str | None:
    child = el.find(f"{{{ns}}}{tag}") if ns else el.find(tag)
    if child is None and ns:
        child = el.find(tag)
    if child is None or not child.text:
        return None
    text = child.text.strip()
    return text or None


def _parse_lwr_item_path(path: Path) -> tuple[str, str, str] | None:
    """Return ``(workspace, content_type_dir, api_name_dir)`` for an LWR content.json path, else None.

    Matches ``.../digitalExperiences/site/<workspace>/sfdc_cms__*/<apiName>/content.json``.
    """
    if path.name != "content.json":
        return None
    item_dir = path.parent
    type_dir = item_dir.parent
    ws_dir = type_dir.parent
    site_dir = ws_dir.parent
    de_dir = site_dir.parent
    if de_dir.name != "digitalExperiences" or site_dir.name != "site":
        return None
    if not type_dir.name.startswith("sfdc_cms__"):
        return None
    if not ws_dir.name or not item_dir.name:
        return None
    return ws_dir.name, type_dir.name, item_dir.name


def _parse_aura_item_path(path: Path) -> tuple[str, str, str] | None:
    """Return ``(site, kind_dir, item_name)`` for an Aura Experience route/view JSON, else None.

    Matches ``.../experiences/<Site>/routes/<name>.json`` and ``.../experiences/<Site>/views/<name>.json``.
    """
    if path.suffix != ".json":
        return None
    kind_dir = path.parent
    site_dir = kind_dir.parent
    exp_dir = site_dir.parent
    if exp_dir.name != "experiences" or kind_dir.name not in {"routes", "views"}:
        return None
    if not site_dir.name or not path.stem:
        return None
    return site_dir.name, kind_dir.name, path.stem


def is_lwr_content_json(path: Path) -> bool:
    """Return True if *path* is an LWR Digital Experience ``content.json`` item."""
    return _parse_lwr_item_path(path) is not None


def is_aura_experience_json(path: Path) -> bool:
    """Return True if *path* is an Aura ExperienceBundle route or view JSON."""
    return _parse_aura_item_path(path) is not None


def _make_edge(
    src: str,
    tgt: str,
    relation: str,
    source_file: str,
    *,
    via_theme: str | None = None,
) -> dict:
    edge: dict = {
        "source": src,
        "target": tgt,
        "relation": relation,
        "confidence": "EXTRACTED",
        "source_file": source_file,
        "source_location": None,
        "weight": 1.0,
        "_src": src,
        "_tgt": tgt,
    }
    if via_theme is not None:
        edge["via_theme"] = via_theme
    return edge


def _collect_local_lwc_defs(root_component: dict) -> list[str]:
    """Walk ``contentBody.component`` to any depth and return deduplicated local ``c:<name>`` names.

    Only ``"type": "component"`` nodes with a ``"definition"`` key are inspected;
    ``"type": "region"`` nodes, managed/standard namespaces (``otherns:name``), and
    ``"attributes"`` are never treated as local LWC references.
    """
    refs: list[str] = []
    seen_ids: set[str] = set()
    stack: list[object] = [root_component]
    while stack:
        cur = stack.pop()
        if not isinstance(cur, dict):
            continue
        if cur.get("type") == "component":
            defn = _non_empty_str(cur.get("definition"))
            if defn and ":" in defn:
                ns_part, comp_name = defn.split(":", 1)
                comp_name = comp_name.strip()
                if ns_part == "c" and comp_name:
                    lid = lwc_id(comp_name)
                    if lid not in seen_ids:
                        seen_ids.add(lid)
                        refs.append(comp_name)
        children = cur.get("children")
        if isinstance(children, list):
            # Reverse so left-to-right document order is preserved on pop().
            stack.extend(reversed(children))
    return refs


# ---------------------------------------------------------------------------
# Public Pass-1 extractors
# ---------------------------------------------------------------------------


def extract_digital_experience_bundle(path: Path) -> dict:
    """Extract a DigitalExperienceBundle workspace node from ``.digitalExperience-meta.xml``."""
    str_path = str(path)
    try:
        tree = ET.parse(str_path)
        tree.getroot()
    except (ET.ParseError, FileNotFoundError, OSError):
        return {"nodes": [], "edges": [], "_failed": True}

    workspace = _stem_strip(path, ".digitalExperience-meta.xml")
    node = {
        "id": digital_experience_bundle_id(workspace),
        "label": workspace,
        "sf_type": "DigitalExperienceBundle",
        "file_type": "experience",
        "workspace": workspace,
        "source_file": str_path,
        "source_location": None,
    }
    return {"nodes": [node], "edges": []}


def extract_digital_experience_config(path: Path) -> dict:
    """Extract a DigitalExperienceConfig node from ``.digitalExperienceConfig-meta.xml``."""
    str_path = str(path)
    try:
        tree = ET.parse(str_path)
        root_el = tree.getroot()
    except (ET.ParseError, FileNotFoundError, OSError):
        return {"nodes": [], "edges": [], "_failed": True}

    ns = _detect_ns(root_el)
    name = _stem_strip(path, ".digitalExperienceConfig-meta.xml")
    node: dict = {
        "id": digital_experience_config_id(name),
        "label": name,
        "sf_type": "DigitalExperienceConfig",
        "file_type": "experience",
        "source_file": str_path,
        "source_location": None,
    }
    space = _find_text(root_el, "space", ns)
    if space:
        node["space"] = space
    return {"nodes": [node], "edges": []}


def extract_lwr_content_item(path: Path) -> dict:
    """Extract one LWR content item node and stage its L1-L5 references for Pass 2."""
    parsed = _parse_lwr_item_path(path)
    if parsed is None:
        return {"nodes": [], "edges": [], "_sites": 0, "_unresolved": 0}

    workspace, type_dir_name, item_dir_name = parsed
    str_path = str(path)

    # Read _meta.json first when present (it carries apiName, type, path).
    meta_path = path.parent / "_meta.json"
    meta: dict = {}
    if meta_path.is_file():
        try:
            loaded_meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {"nodes": [], "edges": [], "_failed": True}
        if not isinstance(loaded_meta, dict):
            return {"nodes": [], "edges": [], "_failed": True}
        meta = loaded_meta

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"nodes": [], "edges": [], "_failed": True}
    if not isinstance(data, dict):
        return {"nodes": [], "edges": [], "_failed": True}

    api_name = _non_empty_str(meta.get("apiName")) or item_dir_name
    content_type = _non_empty_str(meta.get("type")) or type_dir_name
    sf_type = _CONTENT_TYPE_TO_SF_TYPE.get(content_type, "DigitalExperienceContent")

    node: dict = {
        "id": digital_experience_item_id(workspace, content_type, api_name),
        "label": api_name,
        "sf_type": sf_type,
        "file_type": "experience",
        "workspace": workspace,
        "content_type": content_type,
        "source_file": str_path,
        "source_location": None,
    }

    content_body = data.get("contentBody")
    if not isinstance(content_body, dict):
        content_body = {}

    sites = 0

    # L1: route -> view
    if content_type == "sfdc_cms__route":
        route_type = _non_empty_str(content_body.get("routeType")) or _non_empty_str(data.get("routeType"))
        if route_type:
            sites += 1
            node["_lwr_route_type"] = route_type
            active_view_id = _non_empty_str(content_body.get("activeViewId"))
            if active_view_id:
                node["_lwr_active_view_id"] = active_view_id

    # L1 target + L2: view -> themeLayout
    elif content_type == "sfdc_cms__view":
        view_type = _non_empty_str(content_body.get("viewType")) or _non_empty_str(data.get("viewType"))
        if view_type:
            node["_lwr_view_type"] = view_type
        theme_layout_type = _non_empty_str(content_body.get("themeLayoutType")) or _non_empty_str(
            data.get("themeLayoutType")
        )
        if theme_layout_type:
            sites += 1
            node["_lwr_theme_layout_type"] = theme_layout_type

    # L3: theme -> themeLayout (also feeds L2 composed lookup)
    elif content_type == "sfdc_cms__theme":
        raw_layouts = content_body.get("layouts")
        if isinstance(raw_layouts, list):
            layouts: list[dict[str, str]] = []
            seen_layout_ids: set[str] = set()
            for entry in raw_layouts:
                if not isinstance(entry, dict):
                    continue
                layout_id = _non_empty_str(entry.get("layoutId"))
                layout_type = _non_empty_str(entry.get("layoutType"))
                if layout_id:
                    layouts.append({"layoutId": layout_id, "layoutType": layout_type or ""})
                    if layout_id not in seen_layout_ids:
                        seen_layout_ids.add(layout_id)
                        sites += 1
            if layouts:
                node["_lwr_theme_layouts"] = layouts

    # L4: appPage -> theme
    elif content_type == "sfdc_cms__appPage":
        current_theme_id = _non_empty_str(content_body.get("currentThemeId"))
        if current_theme_id:
            sites += 1
            node["_lwr_current_theme_id"] = current_theme_id

    # L5 / L6: component tree -> local LWC bundles (views, themeLayouts, or any item carrying contentBody.component)
    root_comp = content_body.get("component")
    if isinstance(root_comp, dict):
        lwc_refs = _collect_local_lwc_defs(root_comp)
        if lwc_refs:
            sites += len(lwc_refs)
            node["_lwr_lwc_refs"] = lwc_refs

    return {"nodes": [node], "edges": [], "_sites": sites, "_unresolved": 0}


# ---------------------------------------------------------------------------
# Pass 2: intra-workspace + local-LWC resolution
# ---------------------------------------------------------------------------


def resolve_experience_lwr(nodes: list[dict], edges: list[dict]) -> dict[str, int]:
    """Resolve L1-L5 Experience Cloud LWR edges and return per-file unresolved counts (L7).

    * Resolves L1 (route->view), L2 (view->themeLayout composed via theme or direct),
      L3 (theme->themeLayout), L4 (appPage->theme), and L5 (component c:<name> -> LWC).
    * Never creates stub nodes or edges for missing targets; each missing reference
      increments the unresolved count for its ``content.json`` in the coverage ledger.
    * Strips all private ``_lwr_*`` staging keys from nodes.
    """
    lwc_ids: set[str] = {n["id"] for n in nodes if n.get("sf_type") == "LWCComponent" and not n.get("stub")}

    # Per-workspace indexes
    views_by_type: dict[str, dict[str, list[dict]]] = {}
    layouts_by_name: dict[str, dict[str, dict]] = {}
    themes_by_name: dict[str, dict[str, dict]] = {}
    # workspace -> theme_api_name -> layout_type -> list[layout_id]
    theme_layout_map: dict[str, dict[str, dict[str, list[str]]]] = {}
    app_page_theme_refs: dict[str, list[str]] = {}

    for node in nodes:
        if node.get("stub"):
            continue
        ws = node.get("workspace")
        if not ws:
            continue
        sf_type = node.get("sf_type")
        label = node.get("label", "")
        if sf_type == "DigitalExperienceView":
            vtype = node.get("_lwr_view_type")
            if vtype:
                views_by_type.setdefault(ws, {}).setdefault(vtype, []).append(node)
        elif sf_type == "DigitalExperienceThemeLayout" and label:
            layouts_by_name.setdefault(ws, {})[label] = node
        elif sf_type == "DigitalExperienceTheme" and label:
            themes_by_name.setdefault(ws, {})[label] = node
            for entry in node.get("_lwr_theme_layouts") or []:
                ltype = entry.get("layoutType")
                lid = entry.get("layoutId")
                if ltype and lid:
                    theme_layout_map.setdefault(ws, {}).setdefault(label, {}).setdefault(ltype, []).append(lid)
        elif sf_type == "DigitalExperienceAppPage":
            tid = node.get("_lwr_current_theme_id")
            if tid:
                app_page_theme_refs.setdefault(ws, []).append(tid)

    # Active theme per workspace when an appPage points to an existing theme in that workspace.
    active_theme_by_ws: dict[str, str | None] = {}
    for ws, tids in app_page_theme_refs.items():
        ws_themes = themes_by_name.get(ws, {})
        existing = [t for t in tids if t in ws_themes]
        if existing:
            active_theme_by_ws[ws] = existing[0]

    unresolved_by_file: dict[str, int] = {}
    new_edges: list[dict] = []
    seen_edges: set[tuple[str, str, str]] = set()

    def _add_edge(src: str, tgt: str, relation: str, src_file: str, *, via_theme: str | None = None) -> None:
        key = (src, tgt, relation)
        if key not in seen_edges:
            seen_edges.add(key)
            new_edges.append(_make_edge(src, tgt, relation, src_file, via_theme=via_theme))

    def _inc_unresolved(src_file: str) -> None:
        unresolved_by_file[src_file] = unresolved_by_file.get(src_file, 0) + 1

    for node in nodes:
        route_type = node.pop("_lwr_route_type", None)
        active_view_id = node.pop("_lwr_active_view_id", None)
        node.pop("_lwr_view_type", None)
        theme_layout_type = node.pop("_lwr_theme_layout_type", None)
        theme_layouts = node.pop("_lwr_theme_layouts", None)
        current_theme_id = node.pop("_lwr_current_theme_id", None)
        lwc_refs = node.pop("_lwr_lwc_refs", None)

        ws = node.get("workspace")
        if not ws:
            continue
        nid = node["id"]
        src_file = node.get("source_file") or ""

        # L1: route -> view (same workspace)
        if route_type:
            candidates = views_by_type.get(ws, {}).get(route_type, [])
            if candidates:
                if len(candidates) > 1 and active_view_id:
                    narrowed = [v for v in candidates if v.get("label") == active_view_id]
                    if narrowed:
                        candidates = narrowed
                for view_node in candidates:
                    _add_edge(nid, view_node["id"], "routes_to", src_file)
            else:
                _inc_unresolved(src_file)

        # L2: view -> themeLayout (composed via workspace theme.layouts[] OR direct apiName match)
        if theme_layout_type:
            ws_layouts = layouts_by_name.get(ws, {})
            resolved_targets: list[tuple[dict, str | None]] = []

            ws_theme_maps = theme_layout_map.get(ws, {})
            active_theme = active_theme_by_ws.get(ws)
            candidate_themes = (
                [(active_theme, ws_theme_maps.get(active_theme, {}))]
                if active_theme is not None
                else list(ws_theme_maps.items())
            )
            composed_matches: dict[str, tuple[dict, str]] = {}
            for t_name, lmap in candidate_themes:
                for lid in lmap.get(theme_layout_type, []):
                    tgt_node = ws_layouts.get(lid)
                    if tgt_node is not None and tgt_node["id"] not in composed_matches:
                        composed_matches[tgt_node["id"]] = (tgt_node, t_name)
            if composed_matches:
                resolved_targets.extend(composed_matches.values())
            elif theme_layout_type in ws_layouts:
                resolved_targets.append((ws_layouts[theme_layout_type], None))

            if resolved_targets:
                for tgt_node, via_theme in resolved_targets:
                    _add_edge(nid, tgt_node["id"], "uses", src_file, via_theme=via_theme)
            else:
                _inc_unresolved(src_file)

        # L3: theme -> themeLayout
        if theme_layouts:
            ws_layouts = layouts_by_name.get(ws, {})
            seen_lids: set[str] = set()
            for entry in theme_layouts:
                lid = entry.get("layoutId")
                if not lid or lid in seen_lids:
                    continue
                seen_lids.add(lid)
                tgt_node = ws_layouts.get(lid)
                if tgt_node is not None:
                    _add_edge(nid, tgt_node["id"], "uses", src_file)
                else:
                    _inc_unresolved(src_file)

        # L4: appPage -> theme
        if current_theme_id:
            tgt_theme = themes_by_name.get(ws, {}).get(current_theme_id)
            if tgt_theme is not None:
                _add_edge(nid, tgt_theme["id"], "uses", src_file)
            else:
                _inc_unresolved(src_file)

        # L5 / L7: component tree c:<name> -> local LWC bundle
        if lwc_refs:
            for comp_name in lwc_refs:
                candidate_id = lwc_id(comp_name)
                if candidate_id not in lwc_ids and "-" in comp_name:
                    alt_id = lwc_id(comp_name.replace("-", ""))
                    if alt_id in lwc_ids:
                        candidate_id = alt_id
                if candidate_id in lwc_ids:
                    _add_edge(nid, candidate_id, "uses", src_file)
                else:
                    _inc_unresolved(src_file)

    edges.extend(new_edges)
    return unresolved_by_file


# ---------------------------------------------------------------------------
# Aura Experience sites (ExperienceBundle, IT-0708)
# ---------------------------------------------------------------------------

_AURA_KIND_TO_SF_TYPE: dict[str, tuple[str, str]] = {
    "routes": ("DigitalExperienceRoute", "route"),
    "views": ("DigitalExperienceView", "view"),
}


def _collect_aura_local_components(view_data: dict) -> list[str]:
    """Walk an Aura Experience view JSON and return deduplicated local ``c:<name>`` component names.

    Inspects ``componentName`` values at any nesting depth (top-level layout, ``regions[]``,
    ``components[]``, and nested container regions). Skips ``componentAttributes`` and
    ``renditionMap`` so attribute text never creates edges. Non-``c:`` namespaces (e.g.
    ``forceCommunity:``, ``siteforce:``) are ignored.
    """
    refs: list[str] = []
    seen_ids: set[str] = set()
    stack: list[object] = [view_data]
    while stack:
        cur = stack.pop()
        if isinstance(cur, list):
            stack.extend(reversed(cur))
            continue
        if not isinstance(cur, dict):
            continue
        comp = _non_empty_str(cur.get("componentName"))
        if comp and ":" in comp:
            ns_part, comp_name = comp.split(":", 1)
            comp_name = comp_name.strip()
            if ns_part == "c" and comp_name:
                aid = aura_id(comp_name)
                if aid not in seen_ids:
                    seen_ids.add(aid)
                    refs.append(comp_name)
        children = [
            v
            for k, v in cur.items()
            if k not in {"componentAttributes", "renditionMap"} and isinstance(v, (dict, list))
        ]
        if children:
            stack.extend(reversed(children))
    return refs


def extract_site_meta(path: Path) -> dict:
    """Extract an ExperienceBundle node from ``experiences/<Site>.site-meta.xml``, else CustomSite."""
    if path.parent.name == "experiences":
        str_path = str(path)
        try:
            tree = ET.parse(str_path)
            root_el = tree.getroot()
        except (ET.ParseError, FileNotFoundError, OSError):
            return {"nodes": [], "edges": [], "_failed": True}
        if _local_tag(root_el.tag) == "ExperienceBundle":
            site = _stem_strip(path, ".site-meta.xml")
            node = {
                "id": experience_bundle_id(site),
                "label": site,
                "sf_type": "ExperienceBundle",
                "file_type": "experience",
                "workspace": site,
                "source_file": str_path,
                "source_location": None,
            }
            return {"nodes": [node], "edges": []}
    return extract_generic_config(path)


def extract_aura_experience_item(path: Path) -> dict:
    """Extract one Aura Experience route or view JSON node and stage A1/A2 references for Pass 2."""
    parsed = _parse_aura_item_path(path)
    if parsed is None:
        return {"nodes": [], "edges": [], "_sites": 0, "_unresolved": 0}

    site, kind_dir, item_name = parsed
    str_path = str(path)

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"nodes": [], "edges": [], "_failed": True}
    if not isinstance(data, dict):
        return {"nodes": [], "edges": [], "_failed": True}

    sf_type, short_kind = _AURA_KIND_TO_SF_TYPE[kind_dir]
    node: dict = {
        "id": digital_experience_item_id(site, short_kind, item_name),
        "label": f"{site}/{kind_dir}/{item_name}",
        "sf_type": sf_type,
        "file_type": "experience",
        "workspace": site,
        "content_type": short_kind,
        "source_file": str_path,
        "source_location": None,
    }

    sites = 0
    if kind_dir == "routes":
        route_type = _non_empty_str(data.get("routeType"))
        if route_type:
            node["_aura_route_type"] = route_type
    else:
        view_type = _non_empty_str(data.get("viewType"))
        if view_type:
            node["_aura_view_type"] = view_type
        comp_refs = _collect_aura_local_components(data)
        if comp_refs:
            sites = len(comp_refs)
            node["_aura_comp_refs"] = comp_refs

    return {"nodes": [node], "edges": [], "_sites": sites, "_unresolved": 0}


def extract_experience_json(path: Path) -> dict:
    """Dispatch Experience Cloud ``.json`` files to either LWR or Aura Experience extraction."""
    if _parse_lwr_item_path(path) is not None:
        return extract_lwr_content_item(path)
    if _parse_aura_item_path(path) is not None:
        return extract_aura_experience_item(path)
    return {"nodes": [], "edges": [], "_sites": 0, "_unresolved": 0}


def resolve_experience_aura(nodes: list[dict], edges: list[dict]) -> dict[str, int]:
    """Resolve A1/A2 Aura Experience edges and return per-file unresolved counts (A3).

    * A1: route ``routeType`` == view ``viewType`` within the same site -> ``routes_to`` (EXTRACTED).
      A route with no matching view produces no edge and no unresolved count.
    * A2: view ``componentName`` starting ``c:`` -> local Aura bundle ``AuraComponent`` -> ``uses`` (EXTRACTED).
    * A3: unresolved ``c:`` component names produce no edge, no stub, and increment the view's unresolved count.
    * Strips all private ``_aura_*`` staging keys from nodes.
    """
    aura_ids: set[str] = {n["id"] for n in nodes if n.get("sf_type") == "AuraComponent" and not n.get("stub")}

    views_by_type: dict[str, dict[str, list[dict]]] = {}
    for node in nodes:
        if node.get("stub"):
            continue
        site = node.get("workspace")
        vtype = node.get("_aura_view_type")
        if site and vtype and node.get("sf_type") == "DigitalExperienceView":
            views_by_type.setdefault(site, {}).setdefault(vtype, []).append(node)

    unresolved_by_file: dict[str, int] = {}
    new_edges: list[dict] = []
    seen_edges: set[tuple[str, str, str]] = set()

    def _add_edge(src: str, tgt: str, relation: str, src_file: str) -> None:
        key = (src, tgt, relation)
        if key not in seen_edges:
            seen_edges.add(key)
            new_edges.append(_make_edge(src, tgt, relation, src_file))

    def _inc_unresolved(src_file: str) -> None:
        unresolved_by_file[src_file] = unresolved_by_file.get(src_file, 0) + 1

    for node in nodes:
        route_type = node.pop("_aura_route_type", None)
        node.pop("_aura_view_type", None)
        comp_refs = node.pop("_aura_comp_refs", None)

        site = node.get("workspace")
        if not site:
            continue
        nid = node["id"]
        src_file = node.get("source_file") or ""

        # A1: route -> view (same site only); unmatched routeType is not an unresolved reference.
        if route_type:
            for view_node in views_by_type.get(site, {}).get(route_type, []):
                _add_edge(nid, view_node["id"], "routes_to", src_file)

        # A2 / A3: view c:<name> -> local AuraComponent (or unresolved ledger count).
        if comp_refs:
            for comp_name in comp_refs:
                candidate_id = aura_id(comp_name)
                if candidate_id in aura_ids:
                    _add_edge(nid, candidate_id, "uses", src_file)
                else:
                    _inc_unresolved(src_file)

    edges.extend(new_edges)
    return unresolved_by_file
