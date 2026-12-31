"""Config/labels/misc metadata extractor."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from ._ids import aura_id, label_id, lwc_id, make_sf_id, object_id, page_id

_BARE_COMPONENT_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


def _is_bare_local_component(comp_name: str) -> bool:
    """Return True if *comp_name* is an unprefixed candidate local LWC name.

    Excludes colon-namespaced components (``flexipage:``, ``force:``,
    ``lightning:``, ``aura:``, ``community:``, ``ns:``), managed-package
    double-underscore names (``ns__comp``), and Salesforce ``runtime_*``
    components.
    """
    if ":" in comp_name or "__" in comp_name:
        return False
    if comp_name.lower().startswith("runtime_"):
        return False
    return bool(_BARE_COMPONENT_RE.fullmatch(comp_name))


def _local_lwc_bundle_exists(flexipage_path: Path, comp_name: str) -> bool:
    """Return True if a sibling ``lwc/<comp_name>`` bundle exists next to the flexipages dir."""
    lwc_dir = flexipage_path.parent.parent / "lwc"
    if not lwc_dir.is_dir():
        return False
    exact = lwc_dir / comp_name
    if exact.is_dir() and (exact / f"{comp_name}.js").is_file():
        return True
    target_lower = comp_name.lower()
    try:
        for child in lwc_dir.iterdir():
            if child.is_dir() and child.name.lower() == target_lower and (child / f"{child.name}.js").is_file():
                return True
    except OSError:
        pass
    return False


def _get_ns(root_el: ET.Element) -> str:
    if root_el.tag.startswith("{"):
        return root_el.tag.split("}", 1)[0][1:]
    return ""


def _find_text(el: ET.Element, tag: str, ns: str = "") -> str | None:
    if ns:
        child = el.find(f"{{{ns}}}{tag}")
        if child is None:
            child = el.find(tag)
    else:
        child = el.find(tag)
    return child.text.strip() if child is not None and child.text else None


def _find_all(root: ET.Element, tag: str, ns: str = "") -> list[ET.Element]:
    if ns:
        result = root.findall(f".//{{{ns}}}{tag}")
        if not result:
            result = root.findall(f".//{tag}")
    else:
        result = root.findall(f".//{tag}")
    return result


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


def extract_custom_labels(path: Path) -> dict:
    """Extract CustomLabel nodes from CustomLabels.labels-meta.xml."""
    str_path = str(path)
    nodes: list[dict] = []
    edges: list[dict] = []

    try:
        tree = ET.parse(str_path)
        root_el = tree.getroot()
        ns = _get_ns(root_el)

        for label_el in _find_all(root_el, "labels", ns):
            full_name = _find_text(label_el, "fullName", ns)
            short_desc = _find_text(label_el, "shortDescription", ns)
            if full_name:
                nodes.append(
                    {
                        "id": label_id(full_name),
                        "label": full_name,
                        "sf_type": "CustomLabel",
                        "file_type": "config",
                        "source_file": str_path,
                        "source_location": None,
                        **({"description": short_desc[:200]} if short_desc else {}),
                    }
                )
    except ET.ParseError:
        pass

    return {"nodes": nodes, "edges": edges}


def extract_custom_metadata_record(path: Path) -> dict:
    """Extract a CustomMetadata record node from .md-meta.xml."""
    str_path = str(path)
    stem = path.stem
    if stem.endswith(".md-meta"):
        stem = stem[: -len(".md-meta")]
    # stem is typically "Type.Record" e.g. "MyType.MyRecord"
    record_nid = make_sf_id("custommetadata", stem)

    nodes: list[dict] = [
        {
            "id": record_nid,
            "label": stem,
            "sf_type": "CustomMetadataRecord",
            "file_type": "config",
            "source_file": str_path,
            "source_location": None,
        }
    ]

    return {"nodes": nodes, "edges": []}


def extract_named_credential(path: Path) -> dict:
    """Extract a NamedCredential node and stage any ``<externalCredential>`` refs (C5)."""
    str_path = str(path)
    stem = path.stem
    if stem.endswith(".namedCredential-meta"):
        stem = stem[: -len(".namedCredential-meta")]
    nid = make_sf_id("namedcredential", stem)

    node: dict = {
        "id": nid,
        "label": stem,
        "sf_type": "NamedCredential",
        "file_type": "config",
        "source_file": str_path,
        "source_location": None,
    }
    ext_creds: list[str] = []
    seen: set[str] = set()
    try:
        tree = ET.parse(str_path)
        root_el = tree.getroot()
        ns = _get_ns(root_el)
        for el in _find_all(root_el, "externalCredential", ns):
            if el.text:
                val = el.text.strip()
                if val and val not in seen:
                    seen.add(val)
                    ext_creds.append(val)
    except (ET.ParseError, FileNotFoundError, OSError):
        return {"nodes": [node], "edges": [], "_failed": True}

    if ext_creds:
        node["_connector_ext_creds"] = ext_creds

    return {"nodes": [node], "edges": [], "_sites": len(ext_creds), "_unresolved": 0}


def extract_external_service(path: Path) -> dict:
    """Extract an ExternalService node and its uses edge to NamedCredential."""
    str_path = str(path)
    stem = path.stem
    for suffix in (".externalServiceRegistration-meta", ".externalService-meta"):
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    nid = make_sf_id("externalservice", stem)

    nodes: list[dict] = [
        {
            "id": nid,
            "label": stem,
            "sf_type": "ExternalService",
            "file_type": "config",
            "source_file": str_path,
            "source_location": None,
        }
    ]
    edges: list[dict] = []

    try:
        tree = ET.parse(str_path)
        root_el = tree.getroot()
        ns = _get_ns(root_el)
        nc_type = _find_text(root_el, "namedCredentialType", ns)
        if nc_type:
            nodes[0]["named_credential_type"] = nc_type
        # Older registrations state ``<namedCredential>``; current ones ``<namedCredentialReference>``. One edge per
        # distinct credential the file names (a file naming two is not composed later).
        names = dict.fromkeys(
            n
            for n in (_find_text(root_el, "namedCredential", ns), _find_text(root_el, "namedCredentialReference", ns))
            if n
        )
        for nc in names:
            nc_edge = _make_edge(nid, make_sf_id("namedcredential", nc), "uses", "EXTRACTED", str_path)
            nc_edge["_tgt_name"] = nc  # original-case label for a stub node; consumed in extract()
            edges.append(nc_edge)
    except ET.ParseError:
        pass

    return {"nodes": nodes, "edges": edges}


def extract_flexipage(path: Path) -> dict:
    """Extract a FlexiPage node, its custom component references, and object link."""
    str_path = str(path)
    stem = path.stem
    if stem.endswith(".flexipage-meta"):
        stem = stem[: -len(".flexipage-meta")]
    nid = make_sf_id("flexipage", stem)

    nodes: list[dict] = [
        {
            "id": nid,
            "label": stem,
            "sf_type": "FlexiPage",
            "file_type": "config",
            "source_file": str_path,
            "source_location": None,
        }
    ]
    edges: list[dict] = []
    seen: set[str] = set()
    seen_targets: set[str] = set()
    bare_components: list[str] = []

    try:
        tree = ET.parse(str_path)
        root_el = tree.getroot()
        ns = _get_ns(root_el)

        sobject_type = _find_text(root_el, "sobjectType", ns)
        if sobject_type:
            edges.append(_make_edge(nid, object_id(sobject_type), "record_page_for", "EXTRACTED", str_path))

        for comp_el in _find_all(root_el, "componentName", ns):
            if not comp_el.text:
                continue
            comp_name = comp_el.text.strip()
            if comp_name in seen:
                continue
            seen.add(comp_name)

            if comp_name.startswith("c__"):
                # c__ prefix → custom LWC
                normalized = comp_name[3:].replace("__", "_")
                tgt = lwc_id(normalized)
                if tgt not in seen_targets:
                    seen_targets.add(tgt)
                    edges.append(_make_edge(nid, tgt, "contains", "INFERRED", str_path, 0.7))
            elif comp_name.startswith("c:"):
                inner = comp_name[2:]
                if inner and inner[0].isupper():
                    # D3: PascalCase after c: → Aura component by Salesforce naming convention
                    tgt = aura_id(inner)
                    if tgt not in seen_targets:
                        seen_targets.add(tgt)
                        edges.append(_make_edge(nid, tgt, "contains", "EXTRACTED", str_path))
                else:
                    # camelCase after c: → LWC (existing behaviour)
                    tgt = lwc_id(inner)
                    if tgt not in seen_targets:
                        seen_targets.add(tgt)
                        edges.append(_make_edge(nid, tgt, "contains", "INFERRED", str_path, 0.7))
            elif _is_bare_local_component(comp_name):
                # Bare component name with no namespace prefix: link to local LWC
                # only when a matching lwc/<name> bundle exists in the project
                # (INFERRED, since a bare name could be a managed-package component).
                tgt = lwc_id(comp_name)
                if _local_lwc_bundle_exists(path, comp_name):
                    if tgt not in seen_targets:
                        seen_targets.add(tgt)
                        edges.append(_make_edge(nid, tgt, "contains", "INFERRED", str_path, 0.7))
                else:
                    # Stash for Pass 2 in case the LWC bundle lives in another
                    # package directory of the scanned project.
                    bare_components.append(comp_name)
            # Other namespace:Component patterns (force:, lightning:, flexipage:,
            # aura:, community:, runtime_*, managed-package ns__*, etc.) are
            # non-local components — skip them.
    except ET.ParseError:
        pass

    if bare_components:
        nodes[0]["_bare_components"] = bare_components

    return {"nodes": nodes, "edges": edges}


def extract_remote_site_setting(path: Path) -> dict:
    """Extract a RemoteSiteSetting node with endpoint_url from <url>."""
    str_path = str(path)
    stem = path.stem
    for suffix in (".remoteSiteSetting-meta", ".remoteSite-meta"):
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    nid = make_sf_id("remotesitesetting", stem)
    node: dict = {
        "id": nid,
        "label": stem,
        "sf_type": "RemoteSiteSetting",
        "file_type": "config",
        "source_file": str_path,
        "source_location": None,
    }
    try:
        tree = ET.parse(str_path)
        root_el = tree.getroot()
        ns = _get_ns(root_el)
        url = _find_text(root_el, "url", ns)
        if url:
            node["endpoint_url"] = url
    except ET.ParseError:
        pass
    return {"nodes": [node], "edges": []}


def extract_external_data_source(path: Path) -> dict:
    """Extract an ExternalDataSource node; emit uses→NamedCredential if present."""
    str_path = str(path)
    stem = path.stem
    if stem.endswith(".externalDataSource-meta"):
        stem = stem[: -len(".externalDataSource-meta")]
    nid = make_sf_id("externaldatasource", stem)
    node: dict = {
        "id": nid,
        "label": stem,
        "sf_type": "ExternalDataSource",
        "file_type": "config",
        "source_file": str_path,
        "source_location": None,
    }
    edges: list[dict] = []
    try:
        tree = ET.parse(str_path)
        root_el = tree.getroot()
        ns = _get_ns(root_el)
        nc = _find_text(root_el, "namedCredential", ns)
        if nc:
            nc_edge = _make_edge(nid, make_sf_id("namedcredential", nc), "uses", "EXTRACTED", str_path)
            nc_edge["_tgt_name"] = nc  # original-case label for a stub node; consumed in extract()
            edges.append(nc_edge)
    except ET.ParseError:
        pass
    return {"nodes": [node], "edges": edges}


def extract_auth_provider(path: Path) -> dict:
    """Extract an AuthProvider node."""
    str_path = str(path)
    stem = path.stem
    if stem.endswith(".authprovider-meta"):
        stem = stem[: -len(".authprovider-meta")]
    nid = make_sf_id("authprovider", stem)
    return {
        "nodes": [
            {
                "id": nid,
                "label": stem,
                "sf_type": "AuthProvider",
                "file_type": "config",
                "source_file": str_path,
                "source_location": None,
            }
        ],
        "edges": [],
    }


def extract_csp_trusted_site(path: Path) -> dict:
    """Extract a CspTrustedSite node with endpoint_url from <endpointUrl> or <url>."""
    str_path = str(path)
    stem = path.stem
    if stem.endswith(".cspTrustedSite-meta"):
        stem = stem[: -len(".cspTrustedSite-meta")]
    nid = make_sf_id("csptrustedsite", stem)
    node: dict = {
        "id": nid,
        "label": stem,
        "sf_type": "CspTrustedSite",
        "file_type": "config",
        "source_file": str_path,
        "source_location": None,
    }
    try:
        tree = ET.parse(str_path)
        root_el = tree.getroot()
        ns = _get_ns(root_el)
        url = _find_text(root_el, "endpointUrl", ns) or _find_text(root_el, "url", ns)
        if url:
            node["endpoint_url"] = url
    except ET.ParseError:
        pass
    return {"nodes": [node], "edges": []}


def extract_cors_origin(path: Path) -> dict:
    """Extract a CorsOrigin node with url_pattern from <urlPattern>."""
    str_path = str(path)
    stem = path.stem
    if stem.endswith(".corsWhitelistOrigins-meta"):
        stem = stem[: -len(".corsWhitelistOrigins-meta")]
    nid = make_sf_id("corsorigin", stem)
    node: dict = {
        "id": nid,
        "label": stem,
        "sf_type": "CorsOrigin",
        "file_type": "config",
        "source_file": str_path,
        "source_location": None,
    }
    try:
        tree = ET.parse(str_path)
        root_el = tree.getroot()
        ns = _get_ns(root_el)
        url_pattern = _find_text(root_el, "urlPattern", ns)
        if url_pattern:
            node["url_pattern"] = url_pattern
    except ET.ParseError:
        pass
    return {"nodes": [node], "edges": []}


def extract_static_resource(path: Path) -> dict:
    """Extract a StaticResource node from .resource-meta.xml."""
    str_path = str(path)
    stem = path.stem
    if stem.endswith(".resource-meta"):
        stem = stem[: -len(".resource-meta")]
    nid = make_sf_id("staticresource", stem)
    return {
        "nodes": [
            {
                "id": nid,
                "label": stem,
                "sf_type": "StaticResource",
                "file_type": "config",
                "source_file": str_path,
                "source_location": None,
            }
        ],
        "edges": [],
    }


def extract_quick_action(path: Path) -> dict:
    """Extract a QuickAction node; emit references→object and uses→LWC/VF if present."""
    str_path = str(path)
    stem = path.stem
    if stem.endswith(".quickAction-meta"):
        stem = stem[: -len(".quickAction-meta")]
    nid = make_sf_id("quickaction", stem)
    nodes: list[dict] = [
        {
            "id": nid,
            "label": stem,
            "sf_type": "QuickAction",
            "file_type": "config",
            "source_file": str_path,
            "source_location": None,
        }
    ]
    edges: list[dict] = []

    try:
        tree = ET.parse(str_path)
        root_el = tree.getroot()
        ns = _get_ns(root_el)

        target_obj = _find_text(root_el, "targetObject", ns)
        if target_obj:
            edges.append(_make_edge(nid, make_sf_id("object", target_obj), "references", "EXTRACTED", str_path))

        lightning_comp = _find_text(root_el, "lightningComponent", ns)
        if lightning_comp:
            edges.append(_make_edge(nid, lwc_id(lightning_comp), "uses", "EXTRACTED", str_path))

        vf_page = _find_text(root_el, "page", ns)
        if vf_page:
            edges.append(_make_edge(nid, page_id(vf_page), "uses", "EXTRACTED", str_path))
    except ET.ParseError:
        pass

    return {"nodes": nodes, "edges": edges}


def extract_custom_tab(path: Path) -> dict:
    """Extract a CustomTab node; emit references→object or flexipage if present."""
    str_path = str(path)
    stem = path.stem
    if stem.endswith(".tab-meta"):
        stem = stem[: -len(".tab-meta")]
    nid = make_sf_id("customtab", stem)
    nodes: list[dict] = [
        {
            "id": nid,
            "label": stem,
            "sf_type": "CustomTab",
            "file_type": "config",
            "source_file": str_path,
            "source_location": None,
        }
    ]
    edges: list[dict] = []

    try:
        tree = ET.parse(str_path)
        root_el = tree.getroot()
        ns = _get_ns(root_el)

        custom_obj = _find_text(root_el, "customObject", ns)
        if custom_obj:
            edges.append(_make_edge(nid, make_sf_id("object", custom_obj), "references", "EXTRACTED", str_path))

        flexi = _find_text(root_el, "flexiPage", ns)
        if flexi:
            edges.append(_make_edge(nid, make_sf_id("flexipage", flexi), "references", "EXTRACTED", str_path))
    except ET.ParseError:
        pass

    return {"nodes": nodes, "edges": edges}


def extract_custom_app(path: Path) -> dict:
    """Extract a CustomApplication node; emit contains→CustomTab for each listed tab."""
    str_path = str(path)
    stem = path.stem
    if stem.endswith(".app-meta"):
        stem = stem[: -len(".app-meta")]
    nid = make_sf_id("customapplication", stem)
    nodes: list[dict] = [
        {
            "id": nid,
            "label": stem,
            "sf_type": "CustomApplication",
            "file_type": "config",
            "source_file": str_path,
            "source_location": None,
        }
    ]
    edges: list[dict] = []

    try:
        tree = ET.parse(str_path)
        root_el = tree.getroot()
        ns = _get_ns(root_el)

        for tab_el in _find_all(root_el, "tabs", ns):
            if tab_el.text and tab_el.text.strip():
                tab_name = tab_el.text.strip()
                edges.append(_make_edge(nid, make_sf_id("customtab", tab_name), "contains", "EXTRACTED", str_path))
    except ET.ParseError:
        pass

    return {"nodes": nodes, "edges": edges}


def extract_generic_config(path: Path) -> dict:
    """Generic extractor for config files not covered by specific extractors."""
    str_path = str(path)
    stem = path.stem
    # Remove compound suffix
    for suffix in (
        ".settings-meta",
        ".connectedApp-meta",
        ".app-meta",
        ".tab-meta",
        ".testSuite-meta",
        ".remoteSite-meta",
        ".role-meta",
        ".site-meta",
        ".network-meta",
    ):
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
            break

    # Determine sf_type from the extension
    sf_type_map = {
        "settings-meta.xml": "Settings",
        "connectedApp-meta.xml": "ConnectedApp",
        "app-meta.xml": "CustomApplication",
        "tab-meta.xml": "CustomTab",
        "testSuite-meta.xml": "ApexTestSuite",
        "remoteSite-meta.xml": "RemoteSiteSetting",
        "role-meta.xml": "UserRole",
        "site-meta.xml": "CustomSite",
        "network-meta.xml": "Network",
    }
    sf_type = "Config"
    for key, val in sf_type_map.items():
        if path.name.endswith(key):
            sf_type = val
            break

    nid = make_sf_id(sf_type.lower(), stem)
    nodes: list[dict] = [
        {
            "id": nid,
            "label": stem,
            "sf_type": sf_type,
            "file_type": "config",
            "source_file": str_path,
            "source_location": None,
        }
    ]
    return {"nodes": nodes, "edges": []}
