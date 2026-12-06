import pytest

from tools.synthetic_restore_rehearsal import (
    _storage_manifest,
    _verify_storage_manifest,
)


def test_storage_backup_manifest_rejects_changed_and_unexpected_files(tmp_path):
    backup = tmp_path / "backup"
    backup.mkdir()
    retained = backup / "sealed-record.json"
    retained.write_bytes(b"synthetic sealed evidence")
    manifest = _storage_manifest(backup)

    _verify_storage_manifest(backup, manifest)
    retained.write_bytes(b"modified synthetic evidence")
    with pytest.raises(ValueError, match="different digest"):
        _verify_storage_manifest(backup, manifest)

    retained.write_bytes(b"synthetic sealed evidence")
    (backup / "unexpected.bin").write_bytes(b"unexpected")
    with pytest.raises(ValueError, match="file inventory differs"):
        _verify_storage_manifest(backup, manifest)
