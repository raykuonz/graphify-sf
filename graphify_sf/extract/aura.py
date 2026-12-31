"""Aura bundle extractor."""

from __future__ import annotations

import re
from pathlib import Path

from ._ids import apex_class_id, apex_method_id, aura_id, make_sf_id

_CONTROLLER_ATTR_RE = re.compile(r'controller\s*=\s*["\'](\w+)["\']', re.IGNORECASE)
_EXTENDS_ATTR_RE = re.compile(r'extends\s*=\s*["\']([^"\']+)["\']', re.IGNORECASE)
_CHILD_COMPONENT_RE = re.compile(r"<(c:|lightning:|force:|ui:)\s*([\w-]+)")
_ENQUEUE_RE = re.compile(r"\$A\.enqueueAction\s*\(\s*(\w+)", re.IGNORECASE)
_ACTION_GET_RE = re.compile(r'\.get\s*\(\s*["\']c\.(\w+)["\']', re.IGNORECASE)
_METHOD_RE = re.compile(r"^(\w+)\s*:\s*function\s*\(", re.MULTILINE)
# C2 (IT-0703): <lightning:messageChannel type="<Channel>__c" .../>
_XML_COMMENT_RE = re.compile(r"<!--[\s\S]*?-->")
_MSG_CHANNEL_TAG_RE = re.compile(r"<lightning:messageChannel\b([^>]*)/?>", re.IGNORECASE)
_TYPE_ATTR_RE = re.compile(r"""\btype\s*=\s*(['"])([^'"]+)\1""", re.IGNORECASE)


def _make_edge(src: str, tgt: str, relation: str, confidence: str, source_file: str, weight: float = 1.0) -> dict:
    return {
        "source": src,
        "target": tgt,
        "relation": relation,
        "confidence": confidence,
        "source_file": source_file,
        "source_location": None,
        "weight": weight,
        "_src": src,
        "_tgt": tgt,
    }


def extract_aura_bundle(bundle_dir: Path) -> dict:
    """Extract nodes and edges from an Aura bundle directory."""
    bundle_dir = Path(bundle_dir)
    name = bundle_dir.name
    nid = aura_id(name)
    cmp_file = bundle_dir / f"{name}.cmp"
    str_cmp = str(cmp_file)

    nodes: list[dict] = [
        {
            "id": nid,
            "label": name,
            "sf_type": "AuraComponent",
            "file_type": "aura",
            "source_file": str_cmp,
            "source_location": None,
        }
    ]
    edges: list[dict] = []
    seen: set[str] = set()
    ctrl_class: str | None = None  # resolved from controller= attr for D2 method edges

    def add_edge(tgt: str, relation: str, confidence: str, weight: float = 1.0) -> None:
        key = f"{relation}:{tgt}"
        if key not in seen:
            seen.add(key)
            edges.append(_make_edge(nid, tgt, relation, confidence, str_cmp, weight))

    # Parse .cmp file
    if cmp_file.exists():
        try:
            cmp_text = cmp_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            cmp_text = ""

        # Controller attribute
        m = _CONTROLLER_ATTR_RE.search(cmp_text)
        if m:
            ctrl_class = m.group(1)
            add_edge(apex_class_id(ctrl_class), "references", "EXTRACTED")

        # Extends attribute (Aura component inheritance)
        for em in _EXTENDS_ATTR_RE.finditer(cmp_text):
            parent = em.group(1)
            if ":" in parent:
                parent_name = parent.split(":")[1]
                add_edge(aura_id(parent_name), "extends", "INFERRED", 0.8)

        # Child components used in the template
        for cm in _CHILD_COMPONENT_RE.finditer(cmp_text):
            prefix = cm.group(1)
            comp_name = cm.group(2)
            if prefix == "c:":
                add_edge(aura_id(comp_name), "uses", "EXTRACTED")

    # Parse Controller.js
    ctrl_file = bundle_dir / f"{name}Controller.js"
    if ctrl_file.exists():
        try:
            ctrl_text = ctrl_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            ctrl_text = ""

        for m in _METHOD_RE.finditer(ctrl_text):
            method_name = m.group(1)
            method_nid = make_sf_id("auramethod", name, method_name)
            nodes.append(
                {
                    "id": method_nid,
                    "label": f"{name}.{method_name}()",
                    "sf_type": "AuraControllerMethod",
                    "file_type": "aura",
                    "source_file": str(ctrl_file),
                    "source_location": None,
                }
            )
            edges.append(_make_edge(nid, method_nid, "contains", "EXTRACTED", str(ctrl_file)))

        # D2: scan for server-action calls via .get("c.MethodName")
        if ctrl_class:
            for m in _ACTION_GET_RE.finditer(ctrl_text):
                server_method = m.group(1)
                add_edge(apex_method_id(ctrl_class, server_method), "calls", "INFERRED", 0.7)

    # Parse Helper.js
    helper_file = bundle_dir / f"{name}Helper.js"
    if helper_file.exists():
        try:
            helper_text = helper_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            helper_text = ""

        for m in _METHOD_RE.finditer(helper_text):
            method_name = m.group(1)
            method_nid = make_sf_id("aurahelper", name, method_name)
            nodes.append(
                {
                    "id": method_nid,
                    "label": f"{name}Helper.{method_name}()",
                    "sf_type": "AuraHelperMethod",
                    "file_type": "aura",
                    "source_file": str(helper_file),
                    "source_location": None,
                }
            )
            edges.append(_make_edge(nid, method_nid, "contains", "EXTRACTED", str(helper_file)))

        # D2: scan Helper.js too for server-action calls
        if ctrl_class:
            for m in _ACTION_GET_RE.finditer(helper_text):
                server_method = m.group(1)
                add_edge(apex_method_id(ctrl_class, server_method), "calls", "INFERRED", 0.7)

    # C2 (IT-0703): scan bundle *.cmp files (comments stripped) for <lightning:messageChannel type="..."/>.
    channel_refs: list[str] = []
    seen_channels: set[str] = set()
    if bundle_dir.is_dir():
        for cmp_path in sorted(bundle_dir.glob("*.cmp")):
            try:
                raw_cmp = cmp_path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            uncommented = _XML_COMMENT_RE.sub("", raw_cmp)
            for tag_m in _MSG_CHANNEL_TAG_RE.finditer(uncommented):
                type_m = _TYPE_ATTR_RE.search(tag_m.group(1))
                if not type_m:
                    continue
                ch_name = type_m.group(2).strip()
                if ch_name and not ch_name.startswith("{!") and ch_name not in seen_channels:
                    seen_channels.add(ch_name)
                    channel_refs.append(ch_name)

    if channel_refs:
        nodes[0]["_connector_channels"] = channel_refs

    return {"nodes": nodes, "edges": edges, "_sites": len(channel_refs), "_unresolved": 0}
