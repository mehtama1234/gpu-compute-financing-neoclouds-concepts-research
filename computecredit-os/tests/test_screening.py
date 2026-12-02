import json
from datetime import datetime, timedelta, timezone
from apps.api.security.screening_list import check_name


def test_screening_fails_closed(monkeypatch, tmp_path):
    file = tmp_path / "list.json"
    monkeypatch.setenv("CSL_SNAPSHOT", str(file))
    assert check_name("Example buyer")["status"] == "HOLD"
    for age, expected in [(0, "NO_NAME_MATCH"), (25, "HOLD")]:
        file.write_text(
            json.dumps(
                {
                    "results": [
                        {"name": "Restricted Fixture", "alt_names": ["Fixture Alias"]}
                    ],
                    "snapshot_fetched_at": (
                        datetime.now(timezone.utc) - timedelta(hours=age)
                    ).isoformat(),
                }
            )
        )
        assert check_name("Example buyer")["status"] == expected
        assert check_name("Fixture Alias")["status"] == "HOLD"
