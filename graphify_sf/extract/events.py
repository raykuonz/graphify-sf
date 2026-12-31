"""Platform event channel and Agentforce GenAiPromptTemplate extractors (IT-0707).

Handles three Salesforce metadata types:
  platformEventChannels/*.platformEventChannel-meta.xml             -> PlatformEventChannel
  platformEventChannelMembers/*.platformEventChannelMember-meta.xml -> PlatformEventChannelMember
  genAiPromptTemplates/*.genAiPromptTemplate-meta.xml               -> GenAiPromptTemplate

Relationships resolved in Pass 2 (all EXTRACTED, strict target existence; absent
targets produce no edge, no stub node, and increment ``platform-events.references``):
  E1: PlatformEventChannelMember <eventChannel>   -> PlatformEventChannel [uses]
      (resolves exact apiName, falling back to ``<name>__chn``)
  E2: PlatformEventChannelMember <selectedEntity> -> CustomObject/PlatformEvent [references]
      (only when that object exists as a real node in the project)

``GenAiPromptTemplate`` produces nodes only — no edges of any kind.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from ._ids import (
    gen_ai_prompt_template_id,
    object_id,
    platform_event_channel_id,
    platform_event_channel_member_id,
)

_OBJECT_SF_TYPES = frozenset({"CustomObject", "PlatformEvent", "ExternalObject", "CustomSetting"})


def _detect_ns(root_el: ET.Element) -> str:
    if root_el.tag.startswith("{"):
        return root_el.tag.split("}", 1)[0][1:]
    return ""


def _parse_xml(path: Path) -> tuple[ET.Element, str]:
    tree = ET.parse(str(path))
    root_el = tree.getroot()
    return root_el, _detect_ns(root_el)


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
# Pass 1 extractors
# ---------------------------------------------------------------------------


def extract_platform_event_channel(path: Path) -> dict:
    """Extract a PlatformEventChannel node from ``.platformEventChannel-meta.xml``."""
    str_path = str(path)
    try:
        _parse_xml(path)
    except (ET.ParseError, FileNotFoundError, OSError):
        return {"nodes": [], "edges": [], "_failed": True}

    api_name = _stem_strip(path, ".platformEventChannel-meta.xml")
    node = {
        "id": platform_event_channel_id(api_name),
        "label": api_name,
        "sf_type": "PlatformEventChannel",
        "file_type": "config",
        "source_file": str_path,
        "source_location": None,
    }
    return {"nodes": [node], "edges": [], "_sites": 0, "_unresolved": 0}


def extract_platform_event_channel_member(path: Path) -> dict:
    """Extract a PlatformEventChannelMember node and stage E1/E2 references."""
    str_path = str(path)
    try:
        root_el, ns = _parse_xml(path)
    except (ET.ParseError, FileNotFoundError, OSError):
        return {"nodes": [], "edges": [], "_failed": True}

    api_name = _stem_strip(path, ".platformEventChannelMember-meta.xml")
    node: dict = {
        "id": platform_event_channel_member_id(api_name),
        "label": api_name,
        "sf_type": "PlatformEventChannelMember",
        "file_type": "config",
        "source_file": str_path,
        "source_location": None,
    }

    event_channel = _find_text(root_el, "eventChannel", ns)
    selected_entity = _find_text(root_el, "selectedEntity", ns)
    sites = 0
    if event_channel:
        node["_platform_event_channel"] = event_channel
        sites += 1
    if selected_entity:
        node["_platform_event_selected_entity"] = selected_entity
        sites += 1

    return {"nodes": [node], "edges": [], "_sites": sites, "_unresolved": 0}


def extract_gen_ai_prompt_template(path: Path) -> dict:
    """Extract a GenAiPromptTemplate node from ``.genAiPromptTemplate-meta.xml`` (nodes only)."""
    str_path = str(path)
    try:
        root_el, ns = _parse_xml(path)
    except (ET.ParseError, FileNotFoundError, OSError):
        return {"nodes": [], "edges": [], "_failed": True}

    api_name = _stem_strip(path, ".genAiPromptTemplate-meta.xml")
    dev_name = _find_text(root_el, "developerName", ns)
    node = {
        "id": gen_ai_prompt_template_id(api_name),
        "label": dev_name or api_name,
        "sf_type": "GenAiPromptTemplate",
        "file_type": "agentforce",
        "source_file": str_path,
        "source_location": None,
    }
    return {"nodes": [node], "edges": []}


# ---------------------------------------------------------------------------
# Pass 2: strict target resolution for E1-E3
# ---------------------------------------------------------------------------


def resolve_platform_events(nodes: list[dict], edges: list[dict]) -> dict[str, int]:
    """Resolve E1/E2 platform event channel member references against real project nodes.

    * Emits EXTRACTED edges only when the target exists as a real (non-stub) node.
    * E1 tries exact apiName first, then ``<name>__chn`` if no exact match exists.
    * E2 matches real object nodes (CustomObject, PlatformEvent, ExternalObject, CustomSetting).
    * Absent targets produce no edge and no stub node, incrementing the per-file
      unresolved count returned for ``platform-events.references``.
    * Removes all private ``_platform_event_*`` staging keys from nodes.
    """
    channels_by_id: set[str] = set()
    objects_by_id: set[str] = set()

    for node in nodes:
        if node.get("stub"):
            continue
        sf_type = node.get("sf_type")
        nid = node["id"]
        if sf_type == "PlatformEventChannel":
            channels_by_id.add(nid)
        elif sf_type in _OBJECT_SF_TYPES:
            objects_by_id.add(nid)

    existing_pairs: set[tuple[str, str]] = {(e.get("source", ""), e.get("target", "")) for e in edges}

    unresolved_by_file: dict[str, int] = {}
    new_edges: list[dict] = []

    def _inc_unresolved(src_file: str) -> None:
        unresolved_by_file[src_file] = unresolved_by_file.get(src_file, 0) + 1

    def _add_edge(src: str, tgt: str, relation: str, src_file: str) -> None:
        pair = (src, tgt)
        if pair not in existing_pairs:
            existing_pairs.add(pair)
            new_edges.append(_make_edge(src, tgt, relation, src_file))

    for node in nodes:
        event_channel = node.pop("_platform_event_channel", None)
        selected_entity = node.pop("_platform_event_selected_entity", None)

        nid = node["id"]
        src_file = node.get("source_file") or ""

        # E1: PlatformEventChannelMember -> PlatformEventChannel
        if event_channel:
            exact_id = platform_event_channel_id(event_channel)
            if exact_id in channels_by_id:
                _add_edge(nid, exact_id, "uses", src_file)
            elif not event_channel.endswith("__chn"):
                suffixed_id = platform_event_channel_id(f"{event_channel}__chn")
                if suffixed_id in channels_by_id:
                    _add_edge(nid, suffixed_id, "uses", src_file)
                else:
                    _inc_unresolved(src_file)
            else:
                _inc_unresolved(src_file)

        # E2: PlatformEventChannelMember -> CustomObject / PlatformEvent
        if selected_entity:
            tgt = object_id(selected_entity)
            if tgt in objects_by_id:
                _add_edge(nid, tgt, "references", src_file)
            else:
                _inc_unresolved(src_file)

    edges.extend(new_edges)
    return unresolved_by_file
