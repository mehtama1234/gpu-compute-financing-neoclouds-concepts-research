import pytest
from typing import get_args

from apps.api.radar import record as record_telemetry
from apps.api.reconciliation import Disposition
from apps.api.servicing import Posting
from tools import export_access_audit_link_inventory as inventory_tool


def test_registered_post_routes_have_resolved_audit_link_classification():
    rows = inventory_tool.build_inventory()

    assert len(rows) == 54
    assert all(not row["analysis_errors"] for row in rows)
    assert all(not row["dynamic_link_fields"] for row in rows)
    assert {row["classification"] for row in rows} == {
        "TRANSACTIONAL_LINK_HELPER_REACHABLE",
        "READ_ONLY_POST_EXCEPTION",
    }


def test_inventory_check_fails_closed_on_dynamic_link_fields(monkeypatch):
    monkeypatch.setattr(
        inventory_tool,
        "_analyze_endpoint",
        lambda _endpoint: ([], 1, [{"line": 12, "fields": ["action"]}]),
    )

    with pytest.raises(SystemExit, match="Unclassified API audit-link routes"):
        inventory_tool.main(["--check"])


def test_inventory_check_fails_closed_when_read_only_exception_is_stale(monkeypatch):
    monkeypatch.setattr(inventory_tool, "API_ROUTER_MODULES", [])

    with pytest.raises(SystemExit, match="Unclassified API audit-link routes"):
        inventory_tool.main(["--check"])


def test_expanded_dynamic_values_match_request_literals_and_loop_tuples():
    servicing_key = (
        "apps.api.facility",
        "post_servicing",
        "action",
        "f'servicing_{body.action}'",
    )
    disposition_key = (
        "apps.api.reconciliation",
        "dispose",
        "action",
        "f'disposition_{body.outcome}'",
    )
    assert inventory_tool.DYNAMIC_LINK_VALUES[servicing_key] == tuple(
        f"servicing_{value}" for value in get_args(Posting.model_fields["action"].annotation)
    )
    assert inventory_tool.DYNAMIC_LINK_VALUES[disposition_key] == tuple(
        f"disposition_{value}"
        for value in get_args(Disposition.model_fields["outcome"].annotation)
    )

    def loop_values(function, variable):
        import ast
        import inspect

        tree = ast.parse(inspect.getsource(function))
        values = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.For) or not isinstance(node.target, ast.Tuple):
                continue
            if not node.target.elts or not isinstance(node.target.elts[0], ast.Name):
                continue
            if node.target.elts[0].id != variable or not isinstance(node.iter, ast.Tuple):
                continue
            values.extend(
                pair.elts[0].value
                for pair in node.iter.elts
                if isinstance(pair, ast.Tuple)
                and pair.elts
                and isinstance(pair.elts[0], ast.Constant)
            )
        return tuple(values)

    radar_module = record_telemetry.__module__
    telemetry_key = (radar_module, "record", "resource_type", "resource_type")
    invoice_key = (radar_module, "_link_invoice_write", "resource_type", "resource_type")
    assert inventory_tool.DYNAMIC_LINK_VALUES[telemetry_key] == loop_values(
        record_telemetry, "resource_type"
    )
    from apps.api.radar import _link_invoice_write

    assert inventory_tool.DYNAMIC_LINK_VALUES[invoice_key] == loop_values(
        _link_invoice_write, "resource_type"
    )
