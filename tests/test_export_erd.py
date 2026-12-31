"""Locked acceptance tests for IT-0711 — ``graphify-sf export erd`` (P1.1–P4.2).

Tests run against the fixture project ``tests/fixtures/erd_project/`` scanned
through the normal CLI pipeline (``Account__c``, ``Order__c`` with a Lookup
to ``Account__c``, ``LineItem__c`` with a MasterDetail to ``Order__c``, and
standalone ``AuditNote__c`` with no fields or relationships), plus hand-built
``graph.json`` documents for edge cases.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).parent.parent
FIXTURE_PROJECT = Path(__file__).parent / "fixtures" / "erd_project"


def _scan_fixture(tmp_path: Path) -> Path:
    """Scan ``erd_project`` via the normal pipeline and return ``graph.json``."""
    from graphify_sf.__main__ import _run_pipeline

    out_dir = tmp_path / "scan_out"
    _run_pipeline(
        FIXTURE_PROJECT,
        out_dir,
        update=False,
        directed=False,
        no_viz=True,
        max_workers=1,
        force=True,
    )
    return out_dir / "graph.json"


def _write_hand_graph(path: Path, nodes: list[dict], links: list[dict], *, directed: bool = True) -> Path:
    """Write a minimal node-link ``graph.json`` file for edge-case tests."""
    payload = {
        "directed": directed,
        "multigraph": directed,
        "graph": {},
        "nodes": nodes,
        "links": links,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def _run_cli(monkeypatch, capsys, argv: list[str]) -> tuple[int, str, str]:
    """Invoke ``graphify_sf.__main__.main`` with *argv* and return (exit_code, stdout, stderr)."""
    from graphify_sf.__main__ import main

    monkeypatch.setattr("sys.argv", ["graphify-sf", *argv])
    exit_code = 0
    try:
        main()
    except SystemExit as exc:
        code = exc.code
        exit_code = 0 if code is None else (int(code) if isinstance(code, int) else 1)
    captured = capsys.readouterr()
    return exit_code, captured.out, captured.err


def _extract_mermaid_block(md_text: str) -> list[str]:
    """Return the lines inside the first ```mermaid ... ``` fenced block."""
    match = re.search(r"^```mermaid\s*\n(.*?)^```\s*$", md_text, flags=re.MULTILINE | re.DOTALL)
    assert match is not None, f"expected ```mermaid fenced block in:\n{md_text}"
    return match.group(1).splitlines()


def _parse_er_diagram(md_text: str) -> tuple[list[str], dict[str, list[str]], list[str]]:
    """Parse entity tokens, per-entity field lines, and relationship lines from ``erd.md``."""
    block_lines = _extract_mermaid_block(md_text)
    assert block_lines and block_lines[0].strip() == "erDiagram", f"expected erDiagram header, got: {block_lines[:3]}"

    entities: list[str] = []
    fields: dict[str, list[str]] = {}
    relationships: list[str] = []
    current_entity: str | None = None

    for raw_line in block_lines[1:]:
        line = raw_line.strip()
        if not line:
            continue
        if current_entity is not None:
            if line == "}":
                current_entity = None
            else:
                fields[current_entity].append(line)
            continue
        if "}o--||" in line or "||--o{" in line:
            relationships.append(line)
        elif line.endswith("{"):
            token = line[:-1].strip()
            entities.append(token)
            fields[token] = []
            current_entity = token
        else:
            entities.append(line)
            fields[line] = []

    assert current_entity is None, f"unclosed entity block: {current_entity}"
    return entities, fields, relationships


@pytest.fixture(scope="module")
def fixture_graph(tmp_path_factory) -> Path:
    """Module-scoped scanned ``graph.json`` for ``tests/fixtures/erd_project``."""
    return _scan_fixture(tmp_path_factory.mktemp("erd_fixture"))


# ---------------------------------------------------------------------------
# P1 — command and file
# ---------------------------------------------------------------------------


def test_p1_1_export_erd_writes_erd_md(fixture_graph, tmp_path, monkeypatch, capsys):
    """P1.1: graphify-sf export erd --graph <graph.json> exits 0 and writes erd.md under the out directory."""
    import graphify_sf.__main__ as cli_mod

    out_dir = tmp_path / "custom_out"
    code, out, err = _run_cli(
        monkeypatch,
        capsys,
        ["export", "erd", "--graph", str(fixture_graph), "--out", str(out_dir)],
    )
    assert code == 0, f"expected exit 0, got {code}; stderr={err!r}"
    erd_path = out_dir / "erd.md"
    assert erd_path.is_file(), f"expected {erd_path} to be created"

    # Also check default out directory convention (<default_out>/erd.md).
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli_mod, "_DEFAULT_OUT", "graphify-sf-out")
    code_def, _out_def, err_def = _run_cli(
        monkeypatch,
        capsys,
        ["export", "erd", "--graph", str(fixture_graph)],
    )
    assert code_def == 0, f"expected exit 0 with default out dir, got {code_def}; stderr={err_def!r}"
    assert (tmp_path / "graphify-sf-out" / "erd.md").is_file()


def test_p1_2_erd_contains_mermaid_erdiagram_block(fixture_graph, tmp_path, monkeypatch, capsys):
    """P1.2: erd.md starts with a heading and contains a ```mermaid fenced block starting with erDiagram."""
    out_dir = tmp_path / "out"
    code, _out, err = _run_cli(
        monkeypatch,
        capsys,
        ["export", "erd", "--graph", str(fixture_graph), "--out", str(out_dir)],
    )
    assert code == 0, err
    text = (out_dir / "erd.md").read_text(encoding="utf-8")
    assert text.startswith("# ")
    block_lines = _extract_mermaid_block(text)
    assert block_lines[0].strip() == "erDiagram"


def test_p1_3_missing_and_unreadable_graph_exits_nonzero_and_writes_nothing(tmp_path, monkeypatch, capsys):
    """P1.3: a missing or unreadable graph exits non-zero with a message and writes no file."""
    missing = tmp_path / "does_not_exist.json"
    out_missing = tmp_path / "out_missing"
    code, out, err = _run_cli(
        monkeypatch,
        capsys,
        ["export", "erd", "--graph", str(missing), "--out", str(out_missing)],
    )
    assert code != 0
    assert err.strip() != ""
    assert out == ""
    assert not (out_missing / "erd.md").exists()
    assert not out_missing.exists()

    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{not valid json", encoding="utf-8")
    out_corrupt = tmp_path / "out_corrupt"
    code_c, out_c, err_c = _run_cli(
        monkeypatch,
        capsys,
        ["export", "erd", "--graph", str(corrupt), "--out", str(out_corrupt)],
    )
    assert code_c != 0
    assert err_c.strip() != ""
    assert out_c == ""
    assert not (out_corrupt / "erd.md").exists()
    assert not out_corrupt.exists()

    dir_as_graph = tmp_path / "a_directory"
    dir_as_graph.mkdir()
    out_dir_err = tmp_path / "out_dir_err"
    code_d, out_d, err_d = _run_cli(
        monkeypatch,
        capsys,
        ["export", "erd", "--graph", str(dir_as_graph), "--out", str(out_dir_err)],
    )
    assert code_d != 0
    assert err_d.strip() != ""
    assert out_d == ""
    assert not (out_dir_err / "erd.md").exists()


def test_p1_4_deterministic_byte_identical_output(fixture_graph, tmp_path, monkeypatch, capsys):
    """P1.4: running twice on the same graph produces byte-identical erd.md output."""
    out1 = tmp_path / "run1"
    out2 = tmp_path / "run2"

    c1, _, e1 = _run_cli(monkeypatch, capsys, ["export", "erd", "--graph", str(fixture_graph), "--out", str(out1)])
    c2, _, e2 = _run_cli(monkeypatch, capsys, ["export", "erd", "--graph", str(fixture_graph), "--out", str(out2)])
    assert c1 == 0, e1
    assert c2 == 0, e2

    bytes1 = (out1 / "erd.md").read_bytes()
    bytes2 = (out2 / "erd.md").read_bytes()
    assert bytes1 == bytes2
    assert len(bytes1) > 0


# ---------------------------------------------------------------------------
# P2 — content
# ---------------------------------------------------------------------------


def test_p2_1_one_entity_per_custom_object_sorted_including_standalone(fixture_graph, tmp_path, monkeypatch, capsys):
    """P2.1: one entity per CustomObject sorted alphabetically; standalone object with no fields/edges still appears."""
    out_dir = tmp_path / "fixture_out"
    code, _, err = _run_cli(
        monkeypatch,
        capsys,
        ["export", "erd", "--graph", str(fixture_graph), "--out", str(out_dir)],
    )
    assert code == 0, err
    entities, fields, _rels = _parse_er_diagram((out_dir / "erd.md").read_text(encoding="utf-8"))
    assert entities == ["Account__c", "AuditNote__c", "LineItem__c", "Order__c"]
    assert fields["AuditNote__c"] == []

    # Hand-built graph with out-of-order CustomObjects and non-CustomObject nodes.
    hand = _write_hand_graph(
        tmp_path / "hand.json",
        nodes=[
            {"id": "obj_z", "label": "Zebra__c", "sf_type": "CustomObject"},
            {"id": "apex_1", "label": "MyService", "sf_type": "ApexClass"},
            {"id": "obj_a", "label": "Alpha__c", "sf_type": "CustomObject"},
            {"id": "flow_1", "label": "MyFlow", "sf_type": "Flow"},
            {"id": "obj_m", "label": "Middle__c", "sf_type": "CustomObject"},
        ],
        links=[],
    )
    out_hand = tmp_path / "hand_out"
    code_h, _, err_h = _run_cli(monkeypatch, capsys, ["export", "erd", "--graph", str(hand), "--out", str(out_hand)])
    assert code_h == 0, err_h
    h_entities, _, _ = _parse_er_diagram((out_hand / "erd.md").read_text(encoding="utf-8"))
    assert h_entities == ["Alpha__c", "Middle__c", "Zebra__c"]


def test_p2_2_fields_inside_entity_block_sorted_with_field_type(fixture_graph, tmp_path, monkeypatch, capsys):
    """P2.2: fields of an object appear inside its entity block, sorted, as '<field_type> <name>'."""
    out_dir = tmp_path / "fixture_out"
    code, _, err = _run_cli(
        monkeypatch,
        capsys,
        ["export", "erd", "--graph", str(fixture_graph), "--out", str(out_dir)],
    )
    assert code == 0, err
    _entities, fields, _rels = _parse_er_diagram((out_dir / "erd.md").read_text(encoding="utf-8"))

    assert fields["Account__c"] == ["Text Description__c", "Picklist Industry__c"]
    assert fields["Order__c"] == ["Lookup Account__c", "Picklist Status__c"]
    assert fields["LineItem__c"] == ["MasterDetail Order__c", "Number Quantity__c"]
    assert fields["AuditNote__c"] == []

    # Hand-built graph: unsorted fields, one field without field_type, and a non-CustomField contains child.
    hand = _write_hand_graph(
        tmp_path / "hand_fields.json",
        nodes=[
            {"id": "obj_acct", "label": "Account", "sf_type": "CustomObject"},
            {"id": "f_z", "label": "ZField", "sf_type": "CustomField", "field_type": "string"},
            {"id": "f_a", "label": "AField", "sf_type": "CustomField", "field_type": "picklist"},
            {"id": "f_notype", "label": "UntypedField", "sf_type": "CustomField"},
            {"id": "vr_1", "label": "Account.CheckRule", "sf_type": "ValidationRule"},
        ],
        links=[
            {"source": "obj_acct", "target": "f_z", "relation": "contains", "confidence": "EXTRACTED"},
            {"source": "obj_acct", "target": "f_a", "relation": "contains", "confidence": "EXTRACTED"},
            {"source": "obj_acct", "target": "f_notype", "relation": "contains", "confidence": "EXTRACTED"},
            {"source": "obj_acct", "target": "vr_1", "relation": "contains", "confidence": "EXTRACTED"},
        ],
    )
    out_hand = tmp_path / "hand_fields_out"
    code_h, _, err_h = _run_cli(monkeypatch, capsys, ["export", "erd", "--graph", str(hand), "--out", str(out_hand)])
    assert code_h == 0, err_h
    text_h = (out_hand / "erd.md").read_text(encoding="utf-8")
    _, h_fields, _ = _parse_er_diagram(text_h)
    assert h_fields["Account"] == ["picklist AField", "string ZField"]
    assert "UntypedField" not in text_h
    assert "CheckRule" not in text_h


def test_p2_3_relationship_lines_for_extracted_references_and_master_detail(
    fixture_graph, tmp_path, monkeypatch, capsys
):
    """P2.3: one relationship line per EXTRACTED references/master_detail edge from CustomField to CustomObject."""
    out_dir = tmp_path / "fixture_out"
    code, _, err = _run_cli(
        monkeypatch,
        capsys,
        ["export", "erd", "--graph", str(fixture_graph), "--out", str(out_dir)],
    )
    assert code == 0, err
    _entities, _fields, rels = _parse_er_diagram((out_dir / "erd.md").read_text(encoding="utf-8"))
    assert rels == [
        'LineItem__c }o--|| Order__c : "LineItem__c.Order__c"',
        'Order__c }o--|| Account__c : "Order__c.Account__c"',
    ]

    # Deterministic ordering: source label, field label, target label, all ascending.
    hand = _write_hand_graph(
        tmp_path / "hand_order.json",
        nodes=[
            {"id": "obj_acct", "label": "Account", "sf_type": "CustomObject"},
            {"id": "obj_case", "label": "Case", "sf_type": "CustomObject"},
            {"id": "obj_contact", "label": "Contact", "sf_type": "CustomObject"},
            {"id": "f_b", "label": "B_Ref", "sf_type": "CustomField", "field_type": "Lookup"},
            {"id": "f_a", "label": "A_Ref", "sf_type": "CustomField", "field_type": "MasterDetail"},
        ],
        links=[
            {"source": "obj_case", "target": "f_b", "relation": "contains", "confidence": "EXTRACTED"},
            {"source": "obj_case", "target": "f_a", "relation": "contains", "confidence": "EXTRACTED"},
            {"source": "f_b", "target": "obj_contact", "relation": "references", "confidence": "EXTRACTED"},
            {"source": "f_b", "target": "obj_acct", "relation": "references", "confidence": "EXTRACTED"},
            {"source": "f_a", "target": "obj_acct", "relation": "master_detail", "confidence": "EXTRACTED"},
        ],
    )
    out_hand = tmp_path / "hand_order_out"
    code_h, _, err_h = _run_cli(monkeypatch, capsys, ["export", "erd", "--graph", str(hand), "--out", str(out_hand)])
    assert code_h == 0, err_h
    _, _, h_rels = _parse_er_diagram((out_hand / "erd.md").read_text(encoding="utf-8"))
    assert h_rels == [
        'Case }o--|| Account : "A_Ref"',
        'Case }o--|| Account : "B_Ref"',
        'Case }o--|| Contact : "B_Ref"',
    ]


def test_p2_4_inferred_field_to_object_edge_produces_no_relationship_line(tmp_path, monkeypatch, capsys):
    """P2.4: an INFERRED edge from a CustomField to a CustomObject does not produce a relationship line."""
    hand = _write_hand_graph(
        tmp_path / "inferred.json",
        nodes=[
            {"id": "obj_acct", "label": "Account", "sf_type": "CustomObject"},
            {"id": "obj_case", "label": "Case", "sf_type": "CustomObject"},
            {"id": "f_inf_ref", "label": "Case.GuessedAcct__c", "sf_type": "CustomField", "field_type": "Lookup"},
            {"id": "f_inf_md", "label": "Case.GuessedMd__c", "sf_type": "CustomField", "field_type": "MasterDetail"},
            {"id": "f_ext", "label": "Case.RealAcct__c", "sf_type": "CustomField", "field_type": "Lookup"},
        ],
        links=[
            {"source": "obj_case", "target": "f_inf_ref", "relation": "contains", "confidence": "EXTRACTED"},
            {"source": "obj_case", "target": "f_inf_md", "relation": "contains", "confidence": "EXTRACTED"},
            {"source": "obj_case", "target": "f_ext", "relation": "contains", "confidence": "EXTRACTED"},
            {"source": "f_inf_ref", "target": "obj_acct", "relation": "references", "confidence": "INFERRED"},
            {"source": "f_inf_md", "target": "obj_acct", "relation": "master_detail", "confidence": "INFERRED"},
            {"source": "f_ext", "target": "obj_acct", "relation": "references", "confidence": "EXTRACTED"},
        ],
    )
    out_dir = tmp_path / "inferred_out"
    code, _, err = _run_cli(monkeypatch, capsys, ["export", "erd", "--graph", str(hand), "--out", str(out_dir)])
    assert code == 0, err
    _, _, rels = _parse_er_diagram((out_dir / "erd.md").read_text(encoding="utf-8"))
    assert rels == ['Case }o--|| Account : "Case.RealAcct__c"']


def test_p2_5_non_custom_field_source_produces_no_relationship_line(tmp_path, monkeypatch, capsys):
    """P2.5: an edge from something other than a CustomField produces no relationship line."""
    hand = _write_hand_graph(
        tmp_path / "non_field_src.json",
        nodes=[
            {"id": "obj_acct", "label": "Account", "sf_type": "CustomObject"},
            {"id": "obj_order", "label": "Order", "sf_type": "CustomObject"},
            {"id": "apex_svc", "label": "OrderService", "sf_type": "ApexClass"},
            {"id": "flow_1", "label": "SyncOrder", "sf_type": "Flow"},
        ],
        links=[
            {"source": "apex_svc", "target": "obj_acct", "relation": "references", "confidence": "EXTRACTED"},
            {"source": "flow_1", "target": "obj_acct", "relation": "references", "confidence": "EXTRACTED"},
            {"source": "obj_order", "target": "obj_acct", "relation": "references", "confidence": "EXTRACTED"},
            {"source": "obj_order", "target": "obj_acct", "relation": "master_detail", "confidence": "EXTRACTED"},
        ],
    )
    out_dir = tmp_path / "non_field_src_out"
    code, _, err = _run_cli(monkeypatch, capsys, ["export", "erd", "--graph", str(hand), "--out", str(out_dir)])
    assert code == 0, err
    entities, _, rels = _parse_er_diagram((out_dir / "erd.md").read_text(encoding="utf-8"))
    assert entities == ["Account", "Order"]
    assert rels == []


def test_p2_6_quoting_names_with_spaces_only(tmp_path, monkeypatch, capsys):
    """P2.6: names with spaces are double-quoted in the diagram; names without spaces are not."""
    hand = _write_hand_graph(
        tmp_path / "quoting.json",
        nodes=[
            {"id": "obj_sales", "label": "Sales Account", "sf_type": "CustomObject"},
            {"id": "obj_line", "label": "Order Line", "sf_type": "CustomObject"},
            {"id": "obj_case", "label": "Case__c", "sf_type": "CustomObject"},
            {"id": "f_desc", "label": "Description", "sf_type": "CustomField", "field_type": "string"},
            {"id": "f_ref1", "label": "AccountRef", "sf_type": "CustomField", "field_type": "Lookup"},
            {"id": "f_ref2", "label": "OwnerAccount", "sf_type": "CustomField", "field_type": "Lookup"},
        ],
        links=[
            {"source": "obj_sales", "target": "f_desc", "relation": "contains", "confidence": "EXTRACTED"},
            {"source": "obj_line", "target": "f_ref1", "relation": "contains", "confidence": "EXTRACTED"},
            {"source": "obj_case", "target": "f_ref2", "relation": "contains", "confidence": "EXTRACTED"},
            {"source": "f_ref1", "target": "obj_sales", "relation": "references", "confidence": "EXTRACTED"},
            {"source": "f_ref2", "target": "obj_sales", "relation": "references", "confidence": "EXTRACTED"},
        ],
    )
    out_dir = tmp_path / "quoting_out"
    code, _, err = _run_cli(monkeypatch, capsys, ["export", "erd", "--graph", str(hand), "--out", str(out_dir)])
    assert code == 0, err
    text = (out_dir / "erd.md").read_text(encoding="utf-8")
    entities, _, rels = _parse_er_diagram(text)

    assert entities == ["Case__c", '"Order Line"', '"Sales Account"']
    assert '"Case__c"' not in text
    assert rels == [
        'Case__c }o--|| "Sales Account" : "OwnerAccount"',
        '"Order Line" }o--|| "Sales Account" : "AccountRef"',
    ]


# ---------------------------------------------------------------------------
# P3 — details
# ---------------------------------------------------------------------------


def test_p3_1_non_custom_object_target_produces_no_relationship_line(tmp_path, monkeypatch, capsys):
    """P3.1: no relationship line is emitted when the target node is not a CustomObject."""
    hand = _write_hand_graph(
        tmp_path / "non_co_target.json",
        nodes=[
            {"id": "obj_order", "label": "Order__c", "sf_type": "CustomObject"},
            {"id": "ext_1", "label": "ExternalObj__x", "sf_type": "ExternalObject"},
            {"id": "pe_1", "label": "OrderEvent__e", "sf_type": "PlatformEvent"},
            {"id": "cs_1", "label": "AppSettings__c", "sf_type": "CustomSetting"},
            {"id": "apex_1", "label": "HelperClass", "sf_type": "ApexClass"},
            {"id": "f_ext", "label": "Order__c.ExtRef__c", "sf_type": "CustomField", "field_type": "ExternalLookup"},
            {"id": "f_pe", "label": "Order__c.EventRef__c", "sf_type": "CustomField", "field_type": "Lookup"},
            {"id": "f_cs", "label": "Order__c.SettingRef__c", "sf_type": "CustomField", "field_type": "MasterDetail"},
            {"id": "f_apex", "label": "Order__c.ApexRef__c", "sf_type": "CustomField", "field_type": "Lookup"},
        ],
        links=[
            {"source": "obj_order", "target": "f_ext", "relation": "contains", "confidence": "EXTRACTED"},
            {"source": "obj_order", "target": "f_pe", "relation": "contains", "confidence": "EXTRACTED"},
            {"source": "obj_order", "target": "f_cs", "relation": "contains", "confidence": "EXTRACTED"},
            {"source": "obj_order", "target": "f_apex", "relation": "contains", "confidence": "EXTRACTED"},
            {"source": "f_ext", "target": "ext_1", "relation": "references", "confidence": "EXTRACTED"},
            {"source": "f_pe", "target": "pe_1", "relation": "references", "confidence": "EXTRACTED"},
            {"source": "f_cs", "target": "cs_1", "relation": "master_detail", "confidence": "EXTRACTED"},
            {"source": "f_apex", "target": "apex_1", "relation": "references", "confidence": "EXTRACTED"},
        ],
    )
    out_dir = tmp_path / "non_co_target_out"
    code, _, err = _run_cli(monkeypatch, capsys, ["export", "erd", "--graph", str(hand), "--out", str(out_dir)])
    assert code == 0, err
    entities, _, rels = _parse_er_diagram((out_dir / "erd.md").read_text(encoding="utf-8"))
    assert entities == ["Order__c"]
    assert rels == []


def test_p3_2_no_none_nan_or_empty_entity_artifacts(tmp_path, monkeypatch, capsys):
    """P3.2: output contains no 'None', 'nan', or empty entity name artifacts."""
    hand = _write_hand_graph(
        tmp_path / "artifacts.json",
        nodes=[
            {"id": "obj_ok", "label": "Account__c", "sf_type": "CustomObject"},
            {"id": "obj_none", "label": None, "sf_type": "CustomObject"},
            {"id": "obj_empty", "label": "", "sf_type": "CustomObject"},
            {"id": "obj_ws", "label": "   ", "sf_type": "CustomObject"},
            {"id": "obj_str_none", "label": "None", "sf_type": "CustomObject"},
            {"id": "obj_nan", "label": "nan", "sf_type": "CustomObject"},
            {"id": "obj_NaN", "label": "NaN", "sf_type": "CustomObject"},
            {"id": "obj_missing_label", "sf_type": "CustomObject"},
            {"id": "obj_newline", "label": "Bad\nObject", "sf_type": "CustomObject"},
            {"id": "f_ok", "label": "Account__c.Status__c", "sf_type": "CustomField", "field_type": "Picklist"},
            {"id": "f_none_lbl", "label": None, "sf_type": "CustomField", "field_type": "Text"},
            {"id": "f_none_type", "label": "Account__c.BadType__c", "sf_type": "CustomField", "field_type": None},
            {"id": "f_nan_type", "label": "Account__c.NanType__c", "sf_type": "CustomField", "field_type": "nan"},
            {
                "id": "f_str_none_type",
                "label": "Account__c.NoneType__c",
                "sf_type": "CustomField",
                "field_type": "None",
            },
            {"id": "f_none_name", "label": "Account__c.None", "sf_type": "CustomField", "field_type": "Text"},
        ],
        links=[
            {"source": "obj_ok", "target": "f_ok", "relation": "contains", "confidence": "EXTRACTED"},
            {"source": "obj_ok", "target": "f_none_lbl", "relation": "contains", "confidence": "EXTRACTED"},
            {"source": "obj_ok", "target": "f_none_type", "relation": "contains", "confidence": "EXTRACTED"},
            {"source": "obj_ok", "target": "f_nan_type", "relation": "contains", "confidence": "EXTRACTED"},
            {"source": "obj_ok", "target": "f_str_none_type", "relation": "contains", "confidence": "EXTRACTED"},
            {"source": "obj_ok", "target": "f_none_name", "relation": "contains", "confidence": "EXTRACTED"},
            {"source": "f_ok", "target": "obj_none", "relation": "references", "confidence": "EXTRACTED"},
            {"source": "f_none_lbl", "target": "obj_ok", "relation": "references", "confidence": "EXTRACTED"},
        ],
    )
    out_dir = tmp_path / "artifacts_out"
    code, _, err = _run_cli(monkeypatch, capsys, ["export", "erd", "--graph", str(hand), "--out", str(out_dir)])
    assert code == 0, err
    text = (out_dir / "erd.md").read_text(encoding="utf-8")
    block_text = "\n".join(_extract_mermaid_block(text))

    entities, fields, rels = _parse_er_diagram(text)
    assert entities == ["Account__c"]
    assert fields == {"Account__c": ["Picklist Status__c"]}
    assert rels == []
    assert "None" not in block_text
    assert "nan" not in block_text.lower()
    assert '""' not in block_text


# ---------------------------------------------------------------------------
# P4 — docs
# ---------------------------------------------------------------------------


def test_p4_1_readme_documents_export_erd():
    """P4.1: README export section documents export erd (what it produces and the --out/--graph flags)."""
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    export_start = readme.index("### Export Formats")
    next_heading = re.search(r"\n#{2,3} ", readme[export_start + len("### Export Formats") :])
    assert next_heading is not None
    export_section = readme[export_start : export_start + len("### Export Formats") + next_heading.start()]

    assert "graphify-sf export erd" in export_section
    assert "erd.md" in export_section
    assert "--graph" in export_section
    assert "--out" in export_section


def test_p4_2_changelog_unreleased_documents_erd_export():
    """P4.2: CHANGELOG [Unreleased] -> Added mentions the ERD export."""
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

    assert "export erd" in added.lower()
    assert "erd" in added.lower()
