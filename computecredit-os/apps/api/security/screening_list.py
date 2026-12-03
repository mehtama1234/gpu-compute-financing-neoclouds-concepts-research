"""Load a signed-off local snapshot of the ITA Consolidated Screening List."""

import hashlib
import json
import os
import re
import tempfile
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen

SOURCE = "https://data.trade.gov/downloadable_consolidated_screening_list/v1/consolidated.json"


def normalize(value):
    text = unicodedata.normalize("NFKD", value).casefold()
    return " ".join(re.findall(r"[^\W_]+", text))


def check_name(buyer):
    location = os.environ.get("CSL_SNAPSHOT")
    if not location:
        return {"status": "HOLD", "reason": "Current screening snapshot required"}
    try:
        raw = Path(location).read_bytes()
        data = json.loads(raw)
        rows = data["results"]
        stamp = datetime.fromisoformat(data["snapshot_fetched_at"]).astimezone(
            timezone.utc
        )
        hours = (datetime.now(timezone.utc) - stamp).total_seconds() / 3600
        if not rows or not 0 <= hours <= 24:
            raise ValueError("Stale or empty screening list")
        sought = normalize(buyer)
        if not sought:
            raise ValueError("Buyer name required")
        matches = []
        for record in rows:
            aliases = record.get("alt_names") or []
            if isinstance(aliases, str):
                aliases = aliases.split(";")
            for name in [record["name"], *aliases]:
                normalized = normalize(name)
                if normalized and (
                    normalized == sought
                    or (
                        min(len(normalized), len(sought)) >= 5
                        and (normalized in sought or sought in normalized)
                    )
                ):
                    matches.append(
                        {
                            "name": name,
                            "source": record.get("source"),
                            "id": record.get("id"),
                        }
                    )
                    break
        return {
            "status": "HOLD" if matches else "NO_NAME_MATCH",
            "matches": matches,
            "snapshot_sha256": hashlib.sha256(raw).hexdigest(),
            "fetched_at": stamp.isoformat(),
        }
    except (ValueError, OSError, KeyError, TypeError):
        return {"status": "HOLD", "reason": "Screening snapshot unavailable or invalid"}


def refresh():
    target = Path(os.environ["CSL_SNAPSHOT"]).resolve()
    with urlopen(SOURCE, timeout=60) as response:
        data = json.load(response)
    if not data.get("results") or not all(
        isinstance(r.get("name"), str) for r in data["results"]
    ):
        raise ValueError("Unrecognized CSL feed")
    data["snapshot_fetched_at"] = datetime.now(timezone.utc).isoformat()
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=target.parent, delete=False
    ) as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(f.name, target)


if __name__ == "__main__":
    refresh()
