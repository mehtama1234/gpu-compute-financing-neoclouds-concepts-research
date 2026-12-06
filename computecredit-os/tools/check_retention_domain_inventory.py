#!/usr/bin/env python3
"""Check ORM and raw-migration table coverage in the retention inventory."""

import json
from pathlib import Path
import sys

from apps.api.main import app  # noqa: F401 - imports every API model
from apps.api.db import Base
from packages.reviewer.retention_inventory import evaluate

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    report = evaluate(Base.metadata, REPOSITORY_ROOT / "migrations" / "versions")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] == "REPOSITORY_SCHEMA_COVERED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
