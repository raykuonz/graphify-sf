"""Connection-carrying metadata extractors and Pass-2 resolver (IT-0703).

Handles four Salesforce metadata types:
  messageChannels/*.messageChannel-meta.xml         -> LightningMessageChannel
  customPermissions/*.customPermission-meta.xml     -> CustomPermission
  externalCredentials/*.externalCredential-meta.xml -> ExternalCredential
  email/**/<Name>.email-meta.xml                    -> EmailTemplate

Relationships resolved in Pass 2 (all EXTRACTED, strict target existence; absent
targets produce no edge, no stub node, and increment ``connector.references``):
  C1: LWC @salesforce/messageChannel/<Name>__c (or exact apiName) -> LightningMessageChannel [uses]
  C2: Aura <lightning:messageChannel type="<Name>__c"/>           -> LightningMessageChannel [uses]
  C3: PermissionSet / Profile <customPermissions><name>           -> CustomPermission        [references]
  C4: CustomPermission <requiredPermission>                       -> CustomPermission        [references]
  C5: NamedCredential <externalCredential>                        -> ExternalCredential      [uses]
  C6: EmailTemplate <relatedEntityType>                           -> CustomObject            [references]
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from ._ids import (
    custom_permission_id,
    email_template_id,
    external_credential_id,
    message_channel_id,
    object_id,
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


def extract_lightning_message_channel(path: Path) -> dict:
    """Extract a LightningMessageChannel node from ``.messageChannel-meta.xml``."""
    str_path = str(path)
    try:
        _parse_xml(path)
    except (ET.ParseError, FileNotFoundError, OSError):
        return {"nodes": [], "edges": [], "_failed": True}

    api_name = _stem_strip(path, ".messageChannel-meta.xml")
    node = {
        "id": message_channel_id(api_name),
        "label": api_name,
        "sf_type": "LightningMessageChannel",
        "file_type": "config",
        "source_file": str_path,
        "source_location": None,
    }
    return {"nodes": [node], "edges": [], "_sites": 0, "_unresolved": 0}


def extract_custom_permission(path: Path) -> dict:
    """Extract a CustomPermission node and stage its ``<requiredPermission>`` refs (C4)."""
    str_path = str(path)
    try:
        root_el, ns = _parse_xml(path)
    except (ET.ParseError, FileNotFoundError, OSError):
        return {"nodes": [], "edges": [], "_failed": True}

    api_name = _stem_strip(path, ".customPermission-meta.xml")
    node: dict = {
        "id": custom_permission_id(api_name),
        "label": api_name,
        "sf_type": "CustomPermission",
        "file_type": "config",
        "source_file": str_path,
        "source_location": None,
    }

    req_perms: list[str] = []
    seen: set[str] = set()
    for el in _find_all(root_el, "requiredPermission", ns):
        if el.text:
            val = el.text.strip()
            if val and val not in seen:
                seen.add(val)
                req_perms.append(val)

    if req_perms:
        node["_connector_required_perms"] = req_perms

    return {"nodes": [node], "edges": [], "_sites": len(req_perms), "_unresolved": 0}


def extract_external_credential(path: Path) -> dict:
    """Extract an ExternalCredential node from ``.externalCredential-meta.xml``."""
    str_path = str(path)
    try:
        _parse_xml(path)
    except (ET.ParseError, FileNotFoundError, OSError):
        return {"nodes": [], "edges": [], "_failed": True}

    api_name = _stem_strip(path, ".externalCredential-meta.xml")
    node = {
        "id": external_credential_id(api_name),
        "label": api_name,
        "sf_type": "ExternalCredential",
        "file_type": "config",
        "source_file": str_path,
        "source_location": None,
    }
    return {"nodes": [node], "edges": [], "_sites": 0, "_unresolved": 0}


def extract_email_template(path: Path) -> dict:
    """Extract an EmailTemplate node and stage its ``<relatedEntityType>`` ref (C6)."""
    str_path = str(path)
    try:
        root_el, ns = _parse_xml(path)
    except (ET.ParseError, FileNotFoundError, OSError):
        return {"nodes": [], "edges": [], "_failed": True}

    api_name = _stem_strip(path, ".email-meta.xml")
    node: dict = {
        "id": email_template_id(api_name),
        "label": api_name,
        "sf_type": "EmailTemplate",
        "file_type": "config",
        "source_file": str_path,
        "source_location": None,
    }

    related_entity = _find_text(root_el, "relatedEntityType", ns)
    sites = 0
    if related_entity:
        node["_connector_related_entity"] = related_entity
        sites = 1

    return {"nodes": [node], "edges": [], "_sites": sites, "_unresolved": 0}


# ---------------------------------------------------------------------------
# Pass 2: strict target resolution for C1-C6
# ---------------------------------------------------------------------------


def resolve_connectors(nodes: list[dict], edges: list[dict]) -> dict[str, int]:
    """Resolve C1-C6 connector references against real project nodes.

    * Emits EXTRACTED edges only when the target exists as a real (non-stub) node.
    * Strips one trailing ``__c`` when resolving message channel references, and also
      accepts an exact apiName match.
    * Absent targets produce no edge and no stub node, incrementing the per-file
      unresolved count returned for ``connector.references``.
    * Never duplicates an edge when an existing extractor already links the same pair.
    * Removes all private ``_connector_*`` staging keys from nodes.
    """
    channels_by_id: set[str] = set()
    custom_perms_by_id: set[str] = set()
    ext_creds_by_id: set[str] = set()
    objects_by_id: set[str] = set()

    for node in nodes:
        if node.get("stub"):
            continue
        sf_type = node.get("sf_type")
        nid = node["id"]
        if sf_type == "LightningMessageChannel":
            channels_by_id.add(nid)
        elif sf_type == "CustomPermission":
            custom_perms_by_id.add(nid)
        elif sf_type == "ExternalCredential":
            ext_creds_by_id.add(nid)
        elif sf_type == "CustomObject":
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
        channel_refs = node.pop("_connector_channels", None)
        custom_perm_refs = node.pop("_connector_custom_perms", None)
        required_perm_refs = node.pop("_connector_required_perms", None)
        ext_cred_refs = node.pop("_connector_ext_creds", None)
        related_entity = node.pop("_connector_related_entity", None)

        nid = node["id"]
        src_file = node.get("source_file") or ""

        # C1 / C2: LWC / Aura -> LightningMessageChannel
        if channel_refs:
            for ref in channel_refs:
                exact_id = message_channel_id(ref)
                if exact_id in channels_by_id:
                    _add_edge(nid, exact_id, "uses", src_file)
                elif ref.endswith("__c"):
                    stripped_id = message_channel_id(ref[:-3])
                    if stripped_id in channels_by_id:
                        _add_edge(nid, stripped_id, "uses", src_file)
                    else:
                        _inc_unresolved(src_file)
                else:
                    _inc_unresolved(src_file)

        # C3: PermissionSet / Profile -> CustomPermission
        if custom_perm_refs:
            for cp_name in custom_perm_refs:
                tgt = custom_permission_id(cp_name)
                if tgt in custom_perms_by_id:
                    _add_edge(nid, tgt, "references", src_file)
                else:
                    _inc_unresolved(src_file)

        # C4: CustomPermission -> CustomPermission (requiredPermission)
        if required_perm_refs:
            for rp_name in required_perm_refs:
                tgt = custom_permission_id(rp_name)
                if tgt in custom_perms_by_id and tgt != nid:
                    _add_edge(nid, tgt, "references", src_file)
                else:
                    _inc_unresolved(src_file)

        # C5: NamedCredential -> ExternalCredential
        if ext_cred_refs:
            for ec_name in ext_cred_refs:
                tgt = external_credential_id(ec_name)
                if tgt in ext_creds_by_id:
                    _add_edge(nid, tgt, "uses", src_file)
                else:
                    _inc_unresolved(src_file)

        # C6: EmailTemplate -> CustomObject (only if object exists in project)
        if related_entity:
            tgt = object_id(related_entity)
            if tgt in objects_by_id:
                _add_edge(nid, tgt, "references", src_file)
            else:
                _inc_unresolved(src_file)

    edges.extend(new_edges)
    return unresolved_by_file
