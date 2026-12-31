"""Translations metadata extractor and Pass-2 resolver (IT-0709).

Handles:
  translations/<lang>.translation-meta.xml -> Translations (label = file stem)

Relationships resolved in Pass 2 (all EXTRACTED, relation ``references``, strict
target existence; absent targets produce no edge, no stub node, and increment
``translations.references`` once per unresolved name):
  T1: <customLabels><name>X</name>              -> CustomLabel       (existing label_id)
  T2: <customTabs><name>X</name>                -> CustomTab         (existing customtab id)
  T3: <customApplications><name>X</name>        -> CustomApplication (existing customapplication id)
  T4: <quickActions><name>Object.Action</name>  -> QuickAction       (existing quickaction id)

Out of scope (ignored, no nodes, no edges, no ledger counts):
  <customObjects>/<fields>, <reportTypes>, globalValueSetTranslations, and <label> text.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from ._ids import label_id, make_sf_id, translations_id


def _detect_ns(root_el: ET.Element) -> str:
    if root_el.tag.startswith("{"):
        return root_el.tag.split("}", 1)[0][1:]
    return ""


def _parse_xml(path: Path) -> tuple[ET.Element, str]:
    tree = ET.parse(str(path))
    root_el = tree.getroot()
    return root_el, _detect_ns(root_el)


def _find_children(root: ET.Element, tag: str, ns: str = "") -> list[ET.Element]:
    if ns:
        result = root.findall(f"{{{ns}}}{tag}")
        if result:
            return result
    return root.findall(tag)


def _find_text(el: ET.Element, tag: str, ns: str = "") -> str | None:
    child = el.find(f"{{{ns}}}{tag}") if ns else el.find(tag)
    if child is None and ns:
        child = el.find(tag)
    if child is None or not child.text:
        return None
    text = child.text.strip()
    return text or None


def _stem_strip(path: Path, suffix: str) -> str:
    name = path.name
    if name.endswith(suffix):
        return name[: -len(suffix)]
    return path.stem


def _collect_names(root_el: ET.Element, container_tag: str, ns: str) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for entry in _find_children(root_el, container_tag, ns):
        name = _find_text(entry, "name", ns)
        if name and name not in seen:
            seen.add(name)
            names.append(name)
    return names


def _make_edge(src: str, tgt: str, relation: str, source_file: str) -> dict:
    return {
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


# ---------------------------------------------------------------------------
# Pass 1 extractor
# ---------------------------------------------------------------------------


def extract_translations(path: Path) -> dict:
    """Extract a Translations node and stage T1–T4 references from ``.translation-meta.xml``."""
    str_path = str(path)
    try:
        root_el, ns = _parse_xml(path)
    except (ET.ParseError, FileNotFoundError, OSError):
        return {"nodes": [], "edges": [], "_failed": True}

    lang = _stem_strip(path, ".translation-meta.xml")
    node: dict = {
        "id": translations_id(lang),
        "label": lang,
        "sf_type": "Translations",
        "file_type": "config",
        "source_file": str_path,
        "source_location": None,
    }

    labels = _collect_names(root_el, "customLabels", ns)
    tabs = _collect_names(root_el, "customTabs", ns)
    apps = _collect_names(root_el, "customApplications", ns)
    quick_actions = _collect_names(root_el, "quickActions", ns)

    if labels:
        node["_translations_labels"] = labels
    if tabs:
        node["_translations_tabs"] = tabs
    if apps:
        node["_translations_apps"] = apps
    if quick_actions:
        node["_translations_quick_actions"] = quick_actions

    sites = len(labels) + len(tabs) + len(apps) + len(quick_actions)
    return {"nodes": [node], "edges": [], "_sites": sites, "_unresolved": 0}


# ---------------------------------------------------------------------------
# Pass 2: strict target resolution for T1–T5
# ---------------------------------------------------------------------------


def resolve_translations(nodes: list[dict], edges: list[dict]) -> dict[str, int]:
    """Resolve T1–T4 translation references against existing project nodes.

    * Emits EXTRACTED ``references`` edges only when the target exists as a real
      (non-stub) node created by the labels/tab/app/quick-action extractors.
    * Deduplicates per ``(source, target, relation)`` so repeated entries collapse
      to a single edge.
    * Absent targets produce no edge and no stub node, incrementing the per-file
      unresolved count once per unresolved name for ``translations.references``.
    * Removes all private ``_translations_*`` staging keys from nodes.
    """
    labels_by_id: set[str] = set()
    tabs_by_id: set[str] = set()
    apps_by_id: set[str] = set()
    quick_actions_by_id: set[str] = set()

    for node in nodes:
        if node.get("stub"):
            continue
        sf_type = node.get("sf_type")
        nid = node["id"]
        if sf_type == "CustomLabel":
            labels_by_id.add(nid)
        elif sf_type == "CustomTab" and node.get("file_type") != "profile":
            tabs_by_id.add(nid)
        elif sf_type == "CustomApplication":
            apps_by_id.add(nid)
        elif sf_type == "QuickAction":
            quick_actions_by_id.add(nid)

    existing_triples: set[tuple[str, str, str]] = {
        (e.get("source", ""), e.get("target", ""), e.get("relation", "")) for e in edges
    }

    unresolved_by_file: dict[str, int] = {}
    new_edges: list[dict] = []

    def _inc_unresolved(src_file: str) -> None:
        unresolved_by_file[src_file] = unresolved_by_file.get(src_file, 0) + 1

    def _add_edge(src: str, tgt: str, src_file: str) -> None:
        triple = (src, tgt, "references")
        if triple not in existing_triples:
            existing_triples.add(triple)
            new_edges.append(_make_edge(src, tgt, "references", src_file))

    for node in nodes:
        label_refs = node.pop("_translations_labels", None)
        tab_refs = node.pop("_translations_tabs", None)
        app_refs = node.pop("_translations_apps", None)
        qa_refs = node.pop("_translations_quick_actions", None)

        nid = node["id"]
        src_file = node.get("source_file") or ""

        # T1: Translations -> CustomLabel
        if label_refs:
            for name in label_refs:
                tgt = label_id(name)
                if tgt in labels_by_id:
                    _add_edge(nid, tgt, src_file)
                else:
                    _inc_unresolved(src_file)

        # T2: Translations -> CustomTab
        if tab_refs:
            for name in tab_refs:
                tgt = make_sf_id("customtab", name)
                if tgt in tabs_by_id:
                    _add_edge(nid, tgt, src_file)
                else:
                    _inc_unresolved(src_file)

        # T3: Translations -> CustomApplication
        if app_refs:
            for name in app_refs:
                tgt = make_sf_id("customapplication", name)
                if tgt in apps_by_id:
                    _add_edge(nid, tgt, src_file)
                else:
                    _inc_unresolved(src_file)

        # T4: Translations -> QuickAction
        if qa_refs:
            for name in qa_refs:
                tgt = make_sf_id("quickaction", name)
                if tgt in quick_actions_by_id:
                    _add_edge(nid, tgt, src_file)
                else:
                    _inc_unresolved(src_file)

    edges.extend(new_edges)
    return unresolved_by_file
