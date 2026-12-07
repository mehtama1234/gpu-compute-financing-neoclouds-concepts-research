#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SOURCE="$HERE/site/sd-kit"
DEST="$HERE/computecredit-os/apps/web/app/welcome/sd-kit"
MODE="${1:-sync}"

case "$MODE" in
  sync|--check) ;;
  *) echo "Usage: $0 [--check]" >&2; exit 2 ;;
esac

[ -f "$SOURCE/site.css" ] || { echo "Missing Signal Desk UI export stylesheet: $SOURCE/site.css" >&2; exit 1; }
if [ "$MODE" = "sync" ]; then
  mkdir -p "$DEST"
fi

python3 - "$MODE" "$SOURCE" "$DEST" "$HERE/site/site.json" <<'PY'
import hashlib
import json
import shutil
import sys
from pathlib import Path

mode, source_arg, destination_arg, site_json_arg = sys.argv[1:]
mode = "check" if mode == "--check" else "sync"
source = Path(source_arg)
destination = Path(destination_arg)
record = json.loads(Path(site_json_arg).read_text(encoding="utf-8"))
if record.get("kit") != "signal-desk-ui" or not record.get("kitCommit"):
    raise SystemExit("site/site.json does not pin the Signal Desk UI export")
files = [source / "site.css", *sorted(source.glob("*.woff2"))]
manifest = {
    "kit": record["kit"],
    "kit_commit": record["kitCommit"],
    "source_site_exported": record.get("exported"),
    "assets": [
        {
            "file": path.name,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "size_bytes": path.stat().st_size,
        }
        for path in files
    ],
}
if mode == "sync":
    destination.mkdir(parents=True, exist_ok=True)
    for old_font in destination.glob("*.woff2"):
        old_font.unlink()
    for source_file in files:
        shutil.copyfile(source_file, destination / source_file.name)
    (destination / "provenance.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
else:
    expected_names = {path.name for path in files}
    actual_names = {path.name for path in destination.glob("*.woff2")}
    if (destination / "site.css").exists():
        actual_names.add("site.css")
    if actual_names != expected_names:
        raise SystemExit("Signal Desk UI app asset filenames differ from site/sd-kit")
    for source_file in files:
        copied = destination / source_file.name
        if not copied.is_file() or hashlib.sha256(copied.read_bytes()).digest() != hashlib.sha256(source_file.read_bytes()).digest():
            raise SystemExit(f"Signal Desk UI app asset differs from site export: {source_file.name}")
    try:
        copied_manifest = json.loads((destination / "provenance.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit("Signal Desk UI app provenance manifest is absent or invalid") from exc
    if copied_manifest != manifest:
        raise SystemExit("Signal Desk UI app provenance manifest does not match the pinned export")
PY

if [ "$MODE" = "--check" ]; then
  echo "Pinned Signal Desk UI app assets match site/sd-kit"
else
  echo "Synced pinned Signal Desk UI assets to $DEST"
fi
