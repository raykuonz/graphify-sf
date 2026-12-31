"""OmniStudio metadata extractors (OmniScript, OmniIntegrationProcedure, OmniUiCard, OmniDataTransform).

Handles the four modern Salesforce Metadata API OmniStudio types:
  omniScripts/ (.os-meta.xml)                   -> OmniScript
  omniIntegrationProcedures/ (.oip-meta.xml)    -> OmniIntegrationProcedure
  omniUiCard/ (.ouc-meta.xml)                   -> OmniUiCard (FlexCard)
  omniDataTransforms/ (.rpt-meta.xml)           -> OmniDataTransform (DataRaptor)

Versioned files share a logical identity taken from the root ``<name>`` element;
``resolve_omnistudio`` merges versioned copies into one deterministic node per
logical component and enforces strict target existence for R1-R5 and custom
fields in R6 (absent targets emit no edge and increment the coverage ledger).
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from ._ids import (
    apex_class_id,
    field_id,
    lwc_id,
    object_id,
    omni_card_id,
    omni_data_transform_id,
    omni_ip_id,
    omni_script_id,
)

_OMNI_SF_TYPES = frozenset(
    {
        "OmniScript",
        "OmniIntegrationProcedure",
        "OmniUiCard",
        "OmniDataTransform",
    }
)

_TARGET_SF_TYPES: dict[str, frozenset[str]] = {
    "OmniIntegrationProcedure": frozenset({"OmniIntegrationProcedure"}),
    "LWCComponent": frozenset({"LWCComponent"}),
    "OmniDataTransform": frozenset({"OmniDataTransform"}),
    "ApexClass": frozenset({"ApexClass", "ApexInterface"}),
    "CustomField": frozenset({"CustomField"}),
}

_SOBJECT_NAME_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
_NON_SOBJECT_NAMES = frozenset({"json", "formula"})


# ---------------------------------------------------------------------------
# XML / JSON helpers
# ---------------------------------------------------------------------------


def _detect_ns(root_el: ET.Element) -> str:
    if root_el.tag.startswith("{"):
        return root_el.tag.split("}")[0][1:]
    return ""


def _parse_xml(path: Path) -> tuple[ET.Element, str]:
    tree = ET.parse(str(path))
    root_el = tree.getroot()
    return root_el, _detect_ns(root_el)


def _find_text(el: ET.Element, tag: str, ns: str = "") -> str | None:
    """Return stripped text of a direct child element, or None."""
    child = el.find(f"{{{ns}}}{tag}") if ns else el.find(tag)
    if child is None and ns:
        child = el.find(tag)
    if child is None or not child.text:
        return None
    text = child.text.strip()
    return text or None


def _find_all(root: ET.Element, tag: str, ns: str = "") -> list[ET.Element]:
    if ns:
        result = root.findall(f".//{{{ns}}}{tag}")
        if result:
            return result
    return root.findall(f".//{tag}")


def _stem_strip(path: Path, suffix: str) -> str:
    name = path.name
    if name.endswith(suffix):
        return name[: -len(suffix)]
    return path.stem


def _non_empty_str(val: object) -> str | None:
    if isinstance(val, str):
        s = val.strip()
        if s:
            return s
    return None


def _is_sobject_name(name: str | None) -> bool:
    return bool(name and _SOBJECT_NAME_RE.fullmatch(name) and name.lower() not in _NON_SOBJECT_NAMES)


def _make_edge(
    src: str,
    tgt: str,
    relation: str,
    source_file: str,
    *,
    require_target_type: str | None = None,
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
    if require_target_type is not None:
        edge["_omni_require_target"] = True
        edge["_omni_target_type"] = require_target_type
    return edge


def _lwc_target_id(lwc_name: str) -> str | None:
    """Resolve a local LWC bundle name to its node id, or None for managed-package names."""
    if ":" in lwc_name:
        ns_part, comp = lwc_name.split(":", 1)
        return lwc_id(comp) if ns_part == "c" and comp.strip() else None
    if "/" in lwc_name:
        ns_part, comp = lwc_name.split("/", 1)
        return lwc_id(comp) if ns_part == "c" and comp.strip() else None
    return lwc_id(lwc_name)


# ---------------------------------------------------------------------------
# Shared <omniProcessElements> parser for OmniScript & OmniIntegrationProcedure
# ---------------------------------------------------------------------------


def _extract_process_elements(
    root_el: ET.Element,
    ns: str,
    src_id: str,
    str_path: str,
    *,
    allow_lwc: bool,
) -> tuple[list[dict], int, int]:
    """Extract R1-R4 edges from <omniProcessElements> children.

    Returns ``(edges, sites, unresolved)``.
    """
    edges: list[dict] = []
    seen: set[tuple[str, str]] = set()
    sites = 0
    unresolved = 0

    def _add_ref(tgt: str, relation: str, target_type: str) -> None:
        nonlocal sites
        key = (tgt, relation)
        if key not in seen:
            seen.add(key)
            sites += 1
            edges.append(_make_edge(src_id, tgt, relation, str_path, require_target_type=target_type))

    for el in _find_all(root_el, "omniProcessElements", ns):
        el_type = _find_text(el, "type", ns) or ""
        raw_cfg = _find_text(el, "propertySetConfig", ns)
        if not raw_cfg:
            continue
        try:
            cfg = json.loads(raw_cfg)
        except json.JSONDecodeError:
            sites += 1
            unresolved += 1
            continue
        if not isinstance(cfg, dict):
            continue

        # R1: Integration Procedure Action -> OmniIntegrationProcedure
        if el_type == "Integration Procedure Action":
            ip_key = _non_empty_str(cfg.get("integrationProcedureKey"))
            if ip_key:
                _add_ref(omni_ip_id(ip_key), "invokes", "OmniIntegrationProcedure")

        # R2: Custom Lightning Web Component -> local LWC bundle (OmniScript only)
        if allow_lwc and el_type == "Custom Lightning Web Component":
            lwc_name = _non_empty_str(cfg.get("lwcName"))
            if lwc_name:
                tgt = _lwc_target_id(lwc_name)
                if tgt is not None:
                    _add_ref(tgt, "uses", "LWCComponent")
                else:
                    sites += 1
                    unresolved += 1

        # R3: DataRaptor actions -> OmniDataTransform (bundle, preTransformBundle, postTransformBundle)
        dr_candidates: list[object] = []
        if "DataRaptor" in el_type:
            dr_candidates.append(cfg.get("bundle"))
        dr_candidates.append(cfg.get("preTransformBundle"))
        dr_candidates.append(cfg.get("postTransformBundle"))
        remote_opts = cfg.get("remoteOptions")
        if isinstance(remote_opts, dict):
            dr_candidates.append(remote_opts.get("preTransformBundle"))
            dr_candidates.append(remote_opts.get("postTransformBundle"))
        for candidate in dr_candidates:
            dr_name = _non_empty_str(candidate)
            if dr_name:
                _add_ref(omni_data_transform_id(dr_name), "invokes", "OmniDataTransform")

        # R4: Remote Action -> ApexClass
        remote_class = _non_empty_str(cfg.get("remoteClass"))
        if remote_class:
            _add_ref(apex_class_id(remote_class), "calls", "ApexClass")

    return edges, sites, unresolved


# ---------------------------------------------------------------------------
# Public extractors (one per OmniStudio metadata type)
# ---------------------------------------------------------------------------


def extract_omni_script(path: Path) -> dict:
    """Extract an OmniScript (.os-meta.xml) node and its R1-R4 references."""
    str_path = str(path)
    try:
        root_el, ns = _parse_xml(path)
    except (ET.ParseError, FileNotFoundError, OSError):
        return {"nodes": [], "edges": [], "_failed": True}

    logical_name = _find_text(root_el, "name", ns) or _stem_strip(path, ".os-meta.xml")
    nid = omni_script_id(logical_name)

    nodes = [
        {
            "id": nid,
            "label": logical_name,
            "sf_type": "OmniScript",
            "file_type": "omnistudio",
            "source_file": str_path,
            "source_location": None,
        }
    ]
    edges, sites, unresolved = _extract_process_elements(root_el, ns, nid, str_path, allow_lwc=True)
    return {"nodes": nodes, "edges": edges, "_sites": sites, "_unresolved": unresolved}


def extract_omni_integration_procedure(path: Path) -> dict:
    """Extract an OmniIntegrationProcedure (.oip-meta.xml) node and its R1/R3/R4 references."""
    str_path = str(path)
    try:
        root_el, ns = _parse_xml(path)
    except (ET.ParseError, FileNotFoundError, OSError):
        return {"nodes": [], "edges": [], "_failed": True}

    logical_name = _find_text(root_el, "name", ns) or _stem_strip(path, ".oip-meta.xml")
    nid = omni_ip_id(logical_name)

    nodes = [
        {
            "id": nid,
            "label": logical_name,
            "sf_type": "OmniIntegrationProcedure",
            "file_type": "omnistudio",
            "source_file": str_path,
            "source_location": None,
        }
    ]
    edges, sites, unresolved = _extract_process_elements(root_el, ns, nid, str_path, allow_lwc=False)
    return {"nodes": nodes, "edges": edges, "_sites": sites, "_unresolved": unresolved}


def extract_omni_ui_card(path: Path) -> dict:
    """Extract an OmniUiCard / FlexCard (.ouc-meta.xml) node and its R5 IP data source."""
    str_path = str(path)
    try:
        root_el, ns = _parse_xml(path)
    except (ET.ParseError, FileNotFoundError, OSError):
        return {"nodes": [], "edges": [], "_failed": True}

    logical_name = _find_text(root_el, "name", ns) or _stem_strip(path, ".ouc-meta.xml")
    nid = omni_card_id(logical_name)

    nodes = [
        {
            "id": nid,
            "label": logical_name,
            "sf_type": "OmniUiCard",
            "file_type": "omnistudio",
            "source_file": str_path,
            "source_location": None,
        }
    ]
    edges: list[dict] = []
    sites = 0
    unresolved = 0

    # R5: dataSourceConfig -> dataSource.type == "IntegrationProcedures" -> value.ipMethod.
    # sampleDataSourceResponse and sampleDataSource are explicitly ignored (never dependencies).
    raw_ds = _find_text(root_el, "dataSourceConfig", ns)
    if raw_ds:
        try:
            cfg = json.loads(raw_ds)
        except json.JSONDecodeError:
            sites += 1
            unresolved += 1
        else:
            if isinstance(cfg, dict):
                ds = cfg.get("dataSource") if isinstance(cfg.get("dataSource"), dict) else cfg
                ds_type = _non_empty_str(ds.get("type"))
                if ds_type == "IntegrationProcedures":
                    value = ds.get("value") if isinstance(ds.get("value"), dict) else {}
                    ip_method = _non_empty_str(value.get("ipMethod"))
                    if ip_method:
                        sites += 1
                        edges.append(
                            _make_edge(
                                nid,
                                omni_ip_id(ip_method),
                                "invokes",
                                str_path,
                                require_target_type="OmniIntegrationProcedure",
                            )
                        )
                elif ds_type:
                    # Documented scope is R5 only; other FlexCard dataSource types go to the ledger.
                    sites += 1
                    unresolved += 1

    return {"nodes": nodes, "edges": edges, "_sites": sites, "_unresolved": unresolved}


def extract_omni_data_transform(path: Path) -> dict:
    """Extract an OmniDataTransform / DataRaptor (.rpt-meta.xml) node and its R6 SObject/field refs."""
    str_path = str(path)
    try:
        root_el, ns = _parse_xml(path)
    except (ET.ParseError, FileNotFoundError, OSError):
        return {"nodes": [], "edges": [], "_failed": True}

    logical_name = _find_text(root_el, "name", ns) or _stem_strip(path, ".rpt-meta.xml")
    nid = omni_data_transform_id(logical_name)

    nodes = [
        {
            "id": nid,
            "label": logical_name,
            "sf_type": "OmniDataTransform",
            "file_type": "omnistudio",
            "source_file": str_path,
            "source_location": None,
        }
    ]
    edges: list[dict] = []
    seen_targets: set[str] = set()
    sites = 0

    def _add_object(obj_name: str) -> None:
        nonlocal sites
        tgt = object_id(obj_name)
        if tgt not in seen_targets:
            seen_targets.add(tgt)
            sites += 1
            edges.append(_make_edge(nid, tgt, "references", str_path))

    def _add_custom_field(obj_name: str, field_name: str) -> None:
        nonlocal sites
        tgt = field_id(obj_name, field_name)
        if tgt not in seen_targets:
            seen_targets.add(tgt)
            sites += 1
            edges.append(_make_edge(nid, tgt, "references", str_path, require_target_type="CustomField"))

    def _handle_pair(obj_name: str | None, field_name: str | None) -> None:
        if not _is_sobject_name(obj_name):
            return
        assert obj_name is not None
        _add_object(obj_name)

        if not field_name:
            return
        # Handle relationship paths such as "Account.Type" or "Account.Status__c".
        parts = [p.strip() for p in field_name.split(".") if p.strip()]
        if not parts:
            return
        if len(parts) == 1:
            leaf = parts[0]
            field_obj: str | None = obj_name
        else:
            leaf = parts[-1]
            parent_rel = parts[-2]
            if _is_sobject_name(parent_rel) and not parent_rel.endswith("__r"):
                _add_object(parent_rel)
                field_obj = parent_rel
            else:
                field_obj = None

        # Only custom (__c) fields become CustomField edges; standard fields add no field node/edge.
        if field_obj and leaf.endswith("__c") and _SOBJECT_NAME_RE.fullmatch(leaf):
            _add_custom_field(field_obj, leaf)

    for item in _find_all(root_el, "omniDataTransformItem", ns):
        disabled = (_find_text(item, "disabled", ns) or "").lower()
        if disabled == "true":
            continue
        _handle_pair(_find_text(item, "inputObjectName", ns), _find_text(item, "inputFieldName", ns))
        _handle_pair(_find_text(item, "outputObjectName", ns), _find_text(item, "outputFieldName", ns))

    return {"nodes": nodes, "edges": edges, "_sites": sites, "_unresolved": 0}


# ---------------------------------------------------------------------------
# Pass 2: version merging + strict target resolution
# ---------------------------------------------------------------------------


def resolve_omnistudio(nodes: list[dict], edges: list[dict]) -> dict[str, int]:
    """Merge versioned OmniStudio nodes and resolve target-existence-gated edges.

    * Multiple versioned files with the same logical ``<name>`` merge deterministically
      into a single node (sorted by ``source_file``).
    * Edges marked ``_omni_require_target`` are kept only when a real (non-stub) node
      of the expected ``sf_type`` exists in ``nodes``; otherwise the edge is dropped
      and counted per source file in the returned dict for the coverage ledger.
    * Duplicate OmniStudio edges (e.g. from multiple versions of the same component)
      are deduplicated.
    """
    # 1. Deterministically merge duplicate OmniStudio nodes sharing the same id.
    omni_groups: dict[str, list[dict]] = {}
    for node in nodes:
        if node.get("sf_type") in _OMNI_SF_TYPES and not node.get("stub"):
            omni_groups.setdefault(node["id"], []).append(node)

    drop_ids: set[int] = set()
    for copies in omni_groups.values():
        if len(copies) <= 1:
            continue
        ordered = sorted(copies, key=lambda n: n.get("source_file") or "")
        keeper = ordered[-1]
        source_files = [n["source_file"] for n in ordered if n.get("source_file")]
        if len(source_files) > 1:
            keeper["source_files"] = source_files
        drop_ids.update(id(n) for n in copies if n is not keeper)

    if drop_ids:
        nodes[:] = [n for n in nodes if id(n) not in drop_ids]

    # 2. Index real (non-stub) nodes for strict target existence checks.
    real_nodes_by_id: dict[str, dict] = {n["id"]: n for n in nodes if not n.get("stub")}
    omni_node_ids: set[str] = {n["id"] for n in nodes if n.get("sf_type") in _OMNI_SF_TYPES}

    unresolved_by_file: dict[str, int] = {}
    kept_edges: list[dict] = []
    seen_omni_edges: set[tuple[str, str, str, str]] = set()

    for edge in edges:
        if edge.pop("_omni_require_target", False):
            expected_type = edge.pop("_omni_target_type", None)
            allowed = _TARGET_SF_TYPES.get(expected_type or "", frozenset())
            tgt_node = real_nodes_by_id.get(edge.get("target", ""))
            if tgt_node is None or tgt_node.get("sf_type") not in allowed:
                src_file = edge.get("source_file") or ""
                unresolved_by_file[src_file] = unresolved_by_file.get(src_file, 0) + 1
                continue

        src = edge.get("source", "")
        if src in omni_node_ids:
            dedup_key = (src, edge.get("target", ""), edge.get("relation", ""), edge.get("confidence", ""))
            if dedup_key in seen_omni_edges:
                continue
            seen_omni_edges.add(dedup_key)

        kept_edges.append(edge)

    edges[:] = kept_edges
    return unresolved_by_file
