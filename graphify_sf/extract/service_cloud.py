"""Service Cloud routing & entitlement metadata extractors and Pass-2 resolver (IT-0710).

Handles six Salesforce metadata types:
  serviceChannels/*.serviceChannel-meta.xml                             -> ServiceChannel
  servicePresenceStatuses/*.servicePresenceStatus-meta.xml              -> ServicePresenceStatus
  skills/*.skill-meta.xml                                               -> Skill
  entitlementProcesses/*.entitlementProcess-meta.xml                    -> EntitlementProcess
  milestoneTypes/*.milestoneType-meta.xml                               -> MilestoneType
  platformEventSubscriberConfigs/*.platformEventSubscriberConfig-meta.xml -> PlatformEventSubscriberConfig

Every node is labelled with its file stem.

Relationships resolved in Pass 2 (all EXTRACTED, strict target existence; absent
targets produce no edge, no stub node, and increment ``service-cloud.references``):
  S1: ServiceChannel <relatedEntityType>                                -> CustomObject  [references]
  S2: EntitlementProcess <SObjectType>                                  -> CustomObject  [references]
  S3: EntitlementProcess <milestones><milestoneName>                    -> MilestoneType [uses]
      (exact match on file stem or <masterLabel>)
  S4: EntitlementProcess <entryStartDateField> /
      <exitCriteriaFilterItems><field> (``Object.Field``)               -> CustomField   [references]
  S5: PlatformEventSubscriberConfig <platformEventConsumer>             -> ApexTrigger   [references]

``Skill`` and ``ServicePresenceStatus`` produce nodes only — no outbound edges.
``EntitlementProcess`` ``<timeTriggers><actions><name>`` is deliberately out of scope.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from ._ids import (
    entitlement_process_id,
    field_id,
    milestone_type_id,
    object_id,
    platform_event_subscriber_config_id,
    service_channel_id,
    service_presence_status_id,
    skill_id,
    trigger_id,
)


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


def _find_children(el: ET.Element, tag: str, ns: str = "") -> list[ET.Element]:
    if ns:
        result = el.findall(f"{{{ns}}}{tag}")
        if result:
            return result
    return el.findall(tag)


def _stem_strip(path: Path, suffix: str) -> str:
    name = path.name
    if name.endswith(suffix):
        return name[: -len(suffix)]
    return path.stem


def _is_object_field_ref(value: str) -> bool:
    parts = value.split(".")
    return len(parts) == 2 and bool(parts[0]) and bool(parts[1])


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


def extract_service_channel(path: Path) -> dict:
    """Extract a ServiceChannel node and stage its ``<relatedEntityType>`` ref (S1)."""
    str_path = str(path)
    try:
        root_el, ns = _parse_xml(path)
    except (ET.ParseError, FileNotFoundError, OSError):
        return {"nodes": [], "edges": [], "_failed": True}

    api_name = _stem_strip(path, ".serviceChannel-meta.xml")
    node: dict = {
        "id": service_channel_id(api_name),
        "label": api_name,
        "sf_type": "ServiceChannel",
        "file_type": "config",
        "source_file": str_path,
        "source_location": None,
    }

    related_entity = _find_text(root_el, "relatedEntityType", ns)
    sites = 0
    if related_entity:
        node["_sc_related_entity"] = related_entity
        sites = 1

    return {"nodes": [node], "edges": [], "_sites": sites, "_unresolved": 0}


def extract_service_presence_status(path: Path) -> dict:
    """Extract a ServicePresenceStatus node from ``.servicePresenceStatus-meta.xml`` (nodes only)."""
    str_path = str(path)
    try:
        _parse_xml(path)
    except (ET.ParseError, FileNotFoundError, OSError):
        return {"nodes": [], "edges": [], "_failed": True}

    api_name = _stem_strip(path, ".servicePresenceStatus-meta.xml")
    node = {
        "id": service_presence_status_id(api_name),
        "label": api_name,
        "sf_type": "ServicePresenceStatus",
        "file_type": "config",
        "source_file": str_path,
        "source_location": None,
    }
    return {"nodes": [node], "edges": [], "_sites": 0, "_unresolved": 0}


def extract_skill(path: Path) -> dict:
    """Extract a Skill node from ``.skill-meta.xml`` (nodes only)."""
    str_path = str(path)
    try:
        _parse_xml(path)
    except (ET.ParseError, FileNotFoundError, OSError):
        return {"nodes": [], "edges": [], "_failed": True}

    api_name = _stem_strip(path, ".skill-meta.xml")
    node = {
        "id": skill_id(api_name),
        "label": api_name,
        "sf_type": "Skill",
        "file_type": "config",
        "source_file": str_path,
        "source_location": None,
    }
    return {"nodes": [node], "edges": [], "_sites": 0, "_unresolved": 0}


def extract_entitlement_process(path: Path) -> dict:
    """Extract an EntitlementProcess node and stage its S2/S3/S4 references."""
    str_path = str(path)
    try:
        root_el, ns = _parse_xml(path)
    except (ET.ParseError, FileNotFoundError, OSError):
        return {"nodes": [], "edges": [], "_failed": True}

    api_name = _stem_strip(path, ".entitlementProcess-meta.xml")
    node: dict = {
        "id": entitlement_process_id(api_name),
        "label": api_name,
        "sf_type": "EntitlementProcess",
        "file_type": "config",
        "source_file": str_path,
        "source_location": None,
    }

    sites = 0

    # S2: <SObjectType>
    sobject_type = _find_text(root_el, "SObjectType", ns)
    if sobject_type:
        node["_sc_sobject_type"] = sobject_type
        sites += 1

    # S3: <milestones><milestoneName>
    milestones: list[str] = []
    seen_milestones: set[str] = set()
    for ms_el in _find_children(root_el, "milestones", ns):
        ms_name = _find_text(ms_el, "milestoneName", ns)
        if ms_name and ms_name not in seen_milestones:
            seen_milestones.add(ms_name)
            milestones.append(ms_name)
    if milestones:
        node["_sc_milestones"] = milestones
        sites += len(milestones)

    # S4: <entryStartDateField> and <exitCriteriaFilterItems><field> (Object.Field, deduped)
    field_refs: list[str] = []
    seen_fields: set[str] = set()

    entry_field = _find_text(root_el, "entryStartDateField", ns)
    if entry_field and _is_object_field_ref(entry_field) and entry_field not in seen_fields:
        seen_fields.add(entry_field)
        field_refs.append(entry_field)

    for filter_el in _find_children(root_el, "exitCriteriaFilterItems", ns):
        fld_val = _find_text(filter_el, "field", ns)
        if fld_val and _is_object_field_ref(fld_val) and fld_val not in seen_fields:
            seen_fields.add(fld_val)
            field_refs.append(fld_val)

    if field_refs:
        node["_sc_fields"] = field_refs
        sites += len(field_refs)

    return {"nodes": [node], "edges": [], "_sites": sites, "_unresolved": 0}


def extract_milestone_type(path: Path) -> dict:
    """Extract a MilestoneType node from ``.milestoneType-meta.xml``."""
    str_path = str(path)
    try:
        root_el, ns = _parse_xml(path)
    except (ET.ParseError, FileNotFoundError, OSError):
        return {"nodes": [], "edges": [], "_failed": True}

    api_name = _stem_strip(path, ".milestoneType-meta.xml")
    node: dict = {
        "id": milestone_type_id(api_name),
        "label": api_name,
        "sf_type": "MilestoneType",
        "file_type": "config",
        "source_file": str_path,
        "source_location": None,
    }

    master_label = _find_text(root_el, "masterLabel", ns)
    if master_label:
        node["_sc_master_label"] = master_label

    return {"nodes": [node], "edges": [], "_sites": 0, "_unresolved": 0}


def extract_platform_event_subscriber_config(path: Path) -> dict:
    """Extract a PlatformEventSubscriberConfig node and stage its ``<platformEventConsumer>`` ref (S5)."""
    str_path = str(path)
    try:
        root_el, ns = _parse_xml(path)
    except (ET.ParseError, FileNotFoundError, OSError):
        return {"nodes": [], "edges": [], "_failed": True}

    api_name = _stem_strip(path, ".platformEventSubscriberConfig-meta.xml")
    node: dict = {
        "id": platform_event_subscriber_config_id(api_name),
        "label": api_name,
        "sf_type": "PlatformEventSubscriberConfig",
        "file_type": "config",
        "source_file": str_path,
        "source_location": None,
    }

    consumer = _find_text(root_el, "platformEventConsumer", ns)
    sites = 0
    if consumer:
        node["_sc_event_consumer"] = consumer
        sites = 1

    return {"nodes": [node], "edges": [], "_sites": sites, "_unresolved": 0}


# ---------------------------------------------------------------------------
# Pass 2: strict target resolution for S1-S5
# ---------------------------------------------------------------------------


def resolve_service_cloud(nodes: list[dict], edges: list[dict]) -> dict[str, int]:
    """Resolve S1-S5 Service Cloud references against real project nodes.

    * Emits EXTRACTED edges only when the target exists as a real (non-stub) node.
    * S3 matches MilestoneType by exact file stem first, then exact ``masterLabel``.
    * Absent targets produce no edge and no stub node, incrementing the per-file
      unresolved count returned for ``service-cloud.references``.
    * Deduplicates edges on ``(source, target)``.
    * Removes all private ``_sc_*`` staging keys from nodes.
    """
    objects_by_id: set[str] = set()
    fields_by_id: set[str] = set()
    triggers_by_id: set[str] = set()
    milestones_by_stem: dict[str, str] = {}
    milestones_by_master_label: dict[str, str] = {}

    for node in nodes:
        master_label = node.pop("_sc_master_label", None)
        if node.get("stub"):
            continue
        sf_type = node.get("sf_type")
        nid = node["id"]
        if sf_type == "CustomObject":
            objects_by_id.add(nid)
        elif sf_type == "CustomField":
            fields_by_id.add(nid)
        elif sf_type == "ApexTrigger":
            triggers_by_id.add(nid)
        elif sf_type == "MilestoneType":
            label = node.get("label")
            if label:
                milestones_by_stem.setdefault(label, nid)
            if master_label:
                milestones_by_master_label.setdefault(master_label, nid)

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
        related_entity = node.pop("_sc_related_entity", None)
        sobject_type = node.pop("_sc_sobject_type", None)
        milestones = node.pop("_sc_milestones", None)
        field_refs = node.pop("_sc_fields", None)
        event_consumer = node.pop("_sc_event_consumer", None)

        nid = node["id"]
        src_file = node.get("source_file") or ""

        # S1: ServiceChannel -> CustomObject
        if related_entity:
            tgt = object_id(related_entity)
            if tgt in objects_by_id:
                _add_edge(nid, tgt, "references", src_file)
            else:
                _inc_unresolved(src_file)

        # S2: EntitlementProcess -> CustomObject
        if sobject_type:
            tgt = object_id(sobject_type)
            if tgt in objects_by_id:
                _add_edge(nid, tgt, "references", src_file)
            else:
                _inc_unresolved(src_file)

        # S3: EntitlementProcess -> MilestoneType (exact file stem or masterLabel)
        if milestones:
            for ms_name in milestones:
                tgt = milestones_by_stem.get(ms_name) or milestones_by_master_label.get(ms_name)
                if tgt:
                    _add_edge(nid, tgt, "uses", src_file)
                else:
                    _inc_unresolved(src_file)

        # S4: EntitlementProcess -> CustomField (Object.Field)
        if field_refs:
            for fld_ref in field_refs:
                obj_name, fld_name = fld_ref.split(".", 1)
                tgt = field_id(obj_name, fld_name)
                if tgt in fields_by_id:
                    _add_edge(nid, tgt, "references", src_file)
                else:
                    _inc_unresolved(src_file)

        # S5: PlatformEventSubscriberConfig -> ApexTrigger
        if event_consumer:
            tgt = trigger_id(event_consumer)
            if tgt in triggers_by_id:
                _add_edge(nid, tgt, "references", src_file)
            else:
                _inc_unresolved(src_file)

    edges.extend(new_edges)
    return unresolved_by_file
