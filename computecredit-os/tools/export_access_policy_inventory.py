#!/usr/bin/env python3
"""Generate the API resource-scope inventory used by access review."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apps.api.main import app
from apps.api.security.access import build_resource_scope_inventory


DEFAULT_OUTPUT = (
    Path(__file__).resolve().parents[2]
    / "platform-north-star"
    / "API-ACCESS-POLICY-INVENTORY.json"
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail if the checked-in inventory differs from generated policy",
    )
    args = parser.parse_args()

    inventory = build_resource_scope_inventory(app)
    unclassified = [row for row in inventory if row["classification"] == "UNCLASSIFIED"]
    if unclassified:
        raise SystemExit(
            "Unclassified API access routes: "
            + ", ".join(f"{row['method']} {row['path']}" for row in unclassified)
        )

    rendered = json.dumps(inventory, indent=2, sort_keys=True) + "\n"
    if args.check:
        if not args.output.exists() or args.output.read_text() != rendered:
            raise SystemExit(f"Access inventory is stale: {args.output}")
        print(f"Access inventory is current: {args.output}")
        return

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(rendered)
    print(f"Wrote {len(inventory)} route/action records to {args.output}")


if __name__ == "__main__":
    main()
