#!/usr/bin/env python3
"""Check transactional resource-link coverage for every API POST route.

The inventory proves static route-to-helper call-path coverage only. It does
not prove every runtime branch persists a link or that a linked business fact
is true; route integration tests and institutional review remain necessary.
"""

import argparse
import ast
import inspect
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apps.api.main import API_ROUTER_MODULES


READ_ONLY_POSTS = {
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/verify":
        "Read-only remittance-chain verification; does not append a business record.",
    "/api/v1/collateral/residual-bands":
        "Pure collateral-band calculation; does not append a business record.",
    "/api/v1/collateral/stress-test":
        "Pure collateral stress calculation; does not append a business record.",
    "/api/v1/collateral/size-rvi":
        "Pure RVI sizing calculation; does not append a business record.",
    "/api/v1/deals/{key}/simulate-structure":
        "Pure financing-structure simulation; does not append a business record.",
    "/api/v1/oracle/risk-transfer/quote":
        "Pure risk-transfer quote calculation; does not append a business record.",
    "/api/v1/portfolio/abs-pools/{pool_id}/verify":
        "Read-only ABS-pool replay; does not append a business record.",
    "/api/v1/portfolio/stress-test":
        "Pure portfolio stress calculation; does not append a business record.",
    "/api/v1/security/access-audit/worm-segment":
        "Read-only signed WORM audit export; does not append a business record.",
    "/api/v1/tabletop/rehearse":
        "Pure Wave 2 tabletop rehearsal calculation; does not append a business record.",
}

# Dynamic helper arguments are accepted only when their complete value set is
# pinned here and backed by a Literal request field or a literal loop tuple.
# Changing the expression or its input contract makes the inventory fail closed.
DYNAMIC_LINK_VALUES = {
    (
        "apps.api.facility",
        "post_servicing",
        "action",
        "f'servicing_{body.action}'",
    ): ("servicing_book", "servicing_release", "servicing_repay"),
    (
        "apps.api.reconciliation",
        "dispose",
        "action",
        "f'disposition_{body.outcome}'",
    ): ("disposition_explained", "disposition_escalated", "disposition_corrected"),
    (
        "apps.api.radar",
        "record",
        "resource_type",
        "resource_type",
    ): ("deal", "telemetry"),
    (
        "apps.api.radar",
        "_link_invoice_write",
        "resource_type",
        "resource_type",
    ): ("deal", "invoice"),
}

DEFAULT_OUTPUT = (
    Path(__file__).resolve().parents[2]
    / "platform-north-star"
    / "API-ACCESS-AUDIT-LINK-INVENTORY.json"
)


def _function_bodies(tree):
    return {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _direct_calls(function, module_name):
    class Calls(ast.NodeVisitor):
        def __init__(self):
            self.names = set()
            self.links = []

        def visit_FunctionDef(self, node):
            if node is function:
                for statement in node.body:
                    self.visit(statement)

        visit_AsyncFunctionDef = visit_FunctionDef

        def visit_Call(self, node):
            if isinstance(node.func, ast.Name):
                self.names.add(node.func.id)
                if node.func.id == "link_request_resource":
                    values = {}
                    for keyword in node.keywords:
                        if keyword.arg in {"action", "resource_type"}:
                            if isinstance(keyword.value, ast.Constant) and isinstance(
                                keyword.value.value, str
                            ):
                                values[keyword.arg] = keyword.value.value
                            else:
                                expression = ast.unparse(keyword.value)
                                resolved = DYNAMIC_LINK_VALUES.get(
                                    (
                                        module_name,
                                        function.name,
                                        keyword.arg,
                                        expression,
                                    )
                                )
                                if resolved and len(resolved) == 1:
                                    values[keyword.arg] = resolved[0]
                                elif resolved:
                                    values[keyword.arg] = list(resolved)
                    self.links.append(
                        {
                            "line": node.lineno,
                            "action": values.get("action"),
                            "resource_type": values.get("resource_type"),
                        }
                    )
            self.generic_visit(node)

        def visit_Lambda(self, node):
            return

    visitor = Calls()
    visitor.visit(function)
    return visitor.names, visitor.links


def _analyze_endpoint(endpoint):
    source_path = Path(inspect.getsourcefile(endpoint)).resolve()
    tree = ast.parse(source_path.read_text(encoding="utf-8"))
    functions = _function_bodies(tree)
    if endpoint.__name__ not in functions:
        return [], 0, [
            {"line": None, "fields": ["endpoint_source_function_not_found"]}
        ]

    module_name = endpoint.__module__
    graph = {
        name: _direct_calls(function, module_name)
        for name, function in functions.items()
    }
    pending = [endpoint.__name__]
    visited = set()
    links = []
    while pending:
        name = pending.pop()
        if name in visited:
            continue
        visited.add(name)
        calls, direct_links = graph.get(name, (set(), []))
        links.extend(direct_links)
        pending.extend(called for called in calls if called in functions)

    dynamic_fields = [
        {
            "line": link["line"],
            "fields": [
                field for field in ("action", "resource_type") if not link[field]
            ],
        }
        for link in links
            if not link["action"] or not link["resource_type"]
    ]
    resolved = []
    for link in links:
        if not link["action"] or not link["resource_type"]:
            continue
        actions = link["action"] if isinstance(link["action"], list) else [link["action"]]
        resource_types = (
            link["resource_type"]
            if isinstance(link["resource_type"], list)
            else [link["resource_type"]]
        )
        resolved.extend(
            {"action": action, "resource_type": resource_type}
            for action in actions
            for resource_type in resource_types
        )
    return sorted(
        {json.dumps(value, sort_keys=True) for value in resolved}
    ), len(links), dynamic_fields


def build_inventory():
    rows = []
    for module in API_ROUTER_MODULES:
        for route in module.router.routes:
            if not hasattr(route, "methods") or "POST" not in route.methods:
                continue
            path = "/api/v1" + route.path
            encoded_links, link_call_count, dynamic_fields = _analyze_endpoint(route.endpoint)
            link_calls = [json.loads(value) for value in encoded_links]
            if path in READ_ONLY_POSTS:
                classification = "READ_ONLY_POST_EXCEPTION"
                rationale = READ_ONLY_POSTS[path]
                if link_calls:
                    dynamic_fields.append(
                        {"line": None, "fields": ["unexpected_link_helper_on_read_only_route"]}
                    )
            elif link_call_count:
                classification = "TRANSACTIONAL_LINK_HELPER_REACHABLE"
                rationale = "The route endpoint reaches the transactional resource-link helper."
            else:
                classification = "UNCLASSIFIED"
                rationale = None
            rows.append(
                {
                    "method": "POST",
                    "path": path,
                    "endpoint": f"{route.endpoint.__module__}.{route.endpoint.__name__}",
                    "classification": classification,
                    "rationale": rationale,
                    "reachable_link_actions": sorted(
                        link_calls, key=lambda link: (link["action"], link["resource_type"])
                    ),
                    "reachable_link_call_count": link_call_count,
                    "dynamic_link_fields": dynamic_fields,
                    "analysis_errors": [],
                    "scope": "STATIC_CALL_PATH_ONLY_RUNTIME_BRANCHES_REQUIRE_INTEGRATION_TESTS",
                }
            )

    observed_paths = {row["path"] for row in rows}
    stale_exceptions = sorted(set(READ_ONLY_POSTS) - observed_paths)
    for path in stale_exceptions:
        rows.append(
            {
                "method": "POST",
                "path": path,
                "endpoint": None,
                "classification": "STALE_READ_ONLY_EXCEPTION",
                "rationale": READ_ONLY_POSTS[path],
                "reachable_link_actions": [],
                "reachable_link_call_count": 0,
                "dynamic_link_fields": [],
                "analysis_errors": ["read-only exception does not match a registered POST route"],
                "scope": "STATIC_CALL_PATH_ONLY_RUNTIME_BRANCHES_REQUIRE_INTEGRATION_TESTS",
            }
        )
    return sorted(rows, key=lambda row: (row["method"], row["path"], row["endpoint"] or ""))


def render_inventory(inventory):
    return json.dumps(
        {
            "format": "computecredit-api-audit-link-inventory/1",
            "route_count": len(inventory),
            "scope": "STATIC_CALL_PATH_ONLY_RUNTIME_BRANCHES_REQUIRE_INTEGRATION_TESTS",
            "routes": inventory,
        },
        indent=2,
        sort_keys=True,
    ) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    inventory = build_inventory()
    unclassified = [
        row for row in inventory
        if row["classification"] not in {
            "TRANSACTIONAL_LINK_HELPER_REACHABLE",
            "READ_ONLY_POST_EXCEPTION",
        }
        or row["analysis_errors"]
        or row["dynamic_link_fields"]
    ]
    if unclassified:
        raise SystemExit(
            "Unclassified API audit-link routes: "
            + ", ".join(f"{row['method']} {row['path']}" for row in unclassified)
        )

    rendered = render_inventory(inventory)
    if args.check:
        if not args.output.exists() or args.output.read_text(encoding="utf-8") != rendered:
            raise SystemExit(f"Audit-link inventory is stale: {args.output}")
        print(f"Audit-link inventory is current: {args.output}")
        return 0
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(rendered, encoding="utf-8")
    print(f"Wrote {len(inventory)} route records to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
