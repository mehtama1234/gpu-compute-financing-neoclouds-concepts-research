from pathlib import Path
import zipfile

import pytest

from packages.reviewer.lifecycle_dossier import verify_dossier


FIXTURE = (
    Path(__file__).parents[1]
    / "fixtures"
    / "synthetic-lifecycle-dossier-stage0-v2.zip"
)


def _tamper_entry(source: Path, destination: Path, entry_name: str, addition: bytes):
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(
        destination, "w", compression=zipfile.ZIP_DEFLATED
    ) as changed:
        for entry in original.infolist():
            data = original.read(entry.filename)
            if entry.filename == entry_name:
                data += addition
            changed.writestr(entry, data)


def test_reference_dossier_replays_and_rejects_component_and_source_tampering(
    tmp_path,
):
    report = verify_dossier(FIXTURE)

    assert report["integrity_verified"] is True
    assert report["evidence_status"] == "SYNTHETIC_DEMONSTRATION"
    assert report["component_count"] == 4
    assert report["servicing_source_count"] == 2
    assert report["signer_trust"] == "NOT_ESTABLISHED"
    assert report["source_authenticity"] == "NOT_ESTABLISHED_BY_DOSSIER"
    assert report["scope"] == (
        "COMPONENTS_AND_SERVICING_SOURCE_SNAPSHOTS_REPLAYED; "
        "NOT_INSTITUTIONAL_EVIDENCE"
    )
    source_checks = [
        check
        for item in report["verification"]
        if item.get("kind") == "facility"
        for check in item["verification"].get("statement_source_snapshot_checks", [])
    ]
    assert len(source_checks) == 2
    assert {item["status"] for item in source_checks} == {
        "SNAPSHOT_AND_ALL_ROWS_MATCHED"
    }
    assert [item["row_counts"] for item in source_checks] == [
        {
            "snapshot_rows": 3,
            "included_rows_bound": 3,
            "excluded_rows_bound": 0,
            "all_snapshot_rows_bound": True,
        },
        {
            "snapshot_rows": 3,
            "included_rows_bound": 3,
            "excluded_rows_bound": 0,
            "all_snapshot_rows_bound": True,
        },
    ]

    with zipfile.ZipFile(FIXTURE) as archive:
        source_entry = next(
            name for name in archive.namelist() if name.startswith("sources/")
        )

    tampered_component = tmp_path / "tampered-component.zip"
    _tamper_entry(
        FIXTURE,
        tampered_component,
        "components/facility-01.json",
        b" ",
    )
    with pytest.raises(ValueError, match="Dossier component digest differs"):
        verify_dossier(tampered_component)

    tampered_source = tmp_path / "tampered-source.zip"
    _tamper_entry(FIXTURE, tampered_source, source_entry, b"\n")
    with pytest.raises(ValueError, match="Dossier servicing source digest differs"):
        verify_dossier(tampered_source)
