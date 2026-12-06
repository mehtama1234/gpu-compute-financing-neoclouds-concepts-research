"""Check known non-ORM runtime data and service call sites."""

import json
from pathlib import Path

from packages.reviewer.runtime_data_surfaces import evaluate

APPLICATION_ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    report = evaluate(APPLICATION_ROOT)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] == "REPOSITORY_RUNTIME_SURFACES_MAPPED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
