"""LWC bundle extractor."""

from __future__ import annotations

import re
from pathlib import Path

from ._ids import apex_class_id, apex_method_id, field_id, label_id, lwc_id, make_sf_id, object_id

_IMPORT_RE = re.compile(r"""import\s+(?:\{[^}]+\}|\w+)\s+from\s+['"]([^'"]+)['"]""")
_CLASS_RE = re.compile(r"export\s+default\s+class\s+(\w+)\s+extends\s+(\w+)", re.IGNORECASE)
_WIRE_RE = re.compile(r"@wire\(\s*(\w+)")
_APEX_IMPORT_RE = re.compile(r"@salesforce/apex/([\w.]+)")
# D1: @salesforce/schema/Object.Field or @salesforce/schema/Object
_SCHEMA_IMPORT_RE = re.compile(r"@salesforce/schema/([\w]+)(?:\.([\w]+))?")
# D1: @salesforce/label/c.LabelName
_LABEL_IMPORT_RE = re.compile(r"@salesforce/label/c\.([\w]+)")
# D1: @salesforce/resourceUrl/ResourceName
_RESOURCE_IMPORT_RE = re.compile(r"@salesforce/resourceUrl/([\w]+)")
# C1 (IT-0703): @salesforce/messageChannel/<Channel>__c (or exact apiName)
_MESSAGE_CHANNEL_IMPORT_RE = re.compile(
    r"""\bimport\s+(?:\*\s+as\s+\w+|\{[^}]+\}|\w+)\s+from\s+['"]@salesforce/messageChannel/([A-Za-z0-9_]+)['"]"""
)
_JS_STRING_OR_COMMENT_RE = re.compile(
    r"""'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|`(?:\\.|[^`\\])*`|//[^\n]*|/\*[\s\S]*?\*/"""
)
_CHILD_TAG_RE = re.compile(r"<(c-[\w-]+|lightning-[\w-]+)")
_METHOD_RE = re.compile(r"^\s{4}(\w+)\s*\([^)]*\)\s*\{", re.MULTILINE)

_LWC_KEYWORDS = frozenset({"LightningElement", "NavigationMixin", "Wire", "api", "wire", "track"})


def _strip_js_comments(text: str) -> str:
    """Remove JS // and /* */ comments while leaving string and template literals intact."""
    return _JS_STRING_OR_COMMENT_RE.sub(
        lambda m: "" if m.group(0).startswith(("//", "/*")) else m.group(0),
        text,
    )


def _kebab_to_camel(name: str) -> str:
    """Convert kebab-case to camelCase."""
    parts = name.split("-")
    if not parts:
        return name
    return parts[0] + "".join(p.capitalize() for p in parts[1:])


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


def extract_lwc_bundle(bundle_dir: Path) -> dict:
    """Extract nodes and edges from an LWC bundle directory."""
    bundle_dir = Path(bundle_dir)
    name = bundle_dir.name
    nid = lwc_id(name)
    str_dir = str(bundle_dir / f"{name}.js")

    nodes: list[dict] = [
        {
            "id": nid,
            "label": name,
            "sf_type": "LWCComponent",
            "file_type": "lwc",
            "source_file": str_dir,
            "source_location": None,
        }
    ]
    edges: list[dict] = []
    seen_targets: set[str] = set()

    def add_edge(tgt: str, relation: str, confidence: str, weight: float = 1.0) -> None:
        key = f"{relation}:{tgt}"
        if key not in seen_targets:
            seen_targets.add(key)
            edges.append(_make_edge(nid, tgt, relation, confidence, str_dir, weight))

    js_file = bundle_dir / f"{name}.js"
    if js_file.exists():
        try:
            text = js_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            text = ""

        # Process imports
        for m in _IMPORT_RE.finditer(text):
            module = m.group(1)

            # @salesforce/apex/ClassName.methodName — D1: prefer method-level id
            apex_m = _APEX_IMPORT_RE.match(module)
            if apex_m:
                apex_qualified = apex_m.group(1)  # e.g. "AccountService.findByName"
                parts = apex_qualified.split(".", 1)
                class_name = parts[0]
                if len(parts) == 2 and parts[1]:
                    # Emit to method-level id; cross-ref pass downgrades if method absent
                    add_edge(apex_method_id(class_name, parts[1]), "calls", "EXTRACTED")
                else:
                    add_edge(apex_class_id(class_name), "calls", "EXTRACTED")
                continue

            # D1: @salesforce/schema/Object.Field or @salesforce/schema/Object
            schema_m = _SCHEMA_IMPORT_RE.match(module)
            if schema_m:
                obj_name = schema_m.group(1)
                field_name = schema_m.group(2)
                if field_name:
                    add_edge(field_id(obj_name, field_name), "references", "EXTRACTED")
                else:
                    add_edge(object_id(obj_name), "references", "EXTRACTED")
                continue

            # D1: @salesforce/label/c.LabelName
            label_m = _LABEL_IMPORT_RE.match(module)
            if label_m:
                add_edge(label_id(label_m.group(1)), "uses", "EXTRACTED")
                continue

            # D1: @salesforce/resourceUrl/ResourceName
            resource_m = _RESOURCE_IMPORT_RE.match(module)
            if resource_m:
                add_edge(make_sf_id("staticresource", resource_m.group(1)), "uses", "EXTRACTED")
                continue

            # c/componentName (camelCase) → another LWC
            if module.startswith("c/"):
                child_name = module[2:]
                add_edge(lwc_id(child_name), "calls", "EXTRACTED")
                continue

        # @wire adapters
        for m in _WIRE_RE.finditer(text):
            adapter = m.group(1)
            if adapter not in _LWC_KEYWORDS:
                add_edge(make_sf_id("wireadapter", adapter), "uses", "INFERRED", 0.5)

        # Method nodes
        for m in _METHOD_RE.finditer(text):
            method_name = m.group(1)
            if method_name in ("constructor",) or method_name[0] in ("_",):
                continue
            method_nid = make_sf_id("lwcmethod", name, method_name)
            nodes.append(
                {
                    "id": method_nid,
                    "label": f"{name}.{method_name}()",
                    "sf_type": "LWCMethod",
                    "file_type": "lwc",
                    "source_file": str_dir,
                    "source_location": None,
                }
            )
            edges.append(_make_edge(nid, method_nid, "contains", "EXTRACTED", str_dir))

    html_file = bundle_dir / f"{name}.html"
    if html_file.exists():
        try:
            html_text = html_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            html_text = ""

        for m in _CHILD_TAG_RE.finditer(html_text):
            tag = m.group(1)
            if tag.startswith("c-"):
                # c-account-card → accountCard
                child_kebab = tag[2:]
                child_camel = _kebab_to_camel(child_kebab)
                add_edge(lwc_id(child_camel), "uses", "EXTRACTED")
            # lightning-* are platform components — create stub nodes if not seen
            # (keep weight low since these don't produce SF metadata nodes)

    # C1 (IT-0703): scan all bundle *.js files (comments stripped) for @salesforce/messageChannel/ imports.
    channel_refs: list[str] = []
    seen_channels: set[str] = set()
    if bundle_dir.is_dir():
        for js_path in sorted(bundle_dir.glob("*.js")):
            try:
                js_src = js_path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            code = _strip_js_comments(js_src)
            for cm in _MESSAGE_CHANNEL_IMPORT_RE.finditer(code):
                ch_name = cm.group(1)
                if ch_name not in seen_channels:
                    seen_channels.add(ch_name)
                    channel_refs.append(ch_name)

    if channel_refs:
        nodes[0]["_connector_channels"] = channel_refs

    return {"nodes": nodes, "edges": edges, "_sites": len(channel_refs), "_unresolved": 0}
