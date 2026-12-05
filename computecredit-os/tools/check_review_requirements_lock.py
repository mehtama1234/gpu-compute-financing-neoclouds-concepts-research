"""Check that the Stage 0 review lock covers pinned, hashed direct requirements."""

from __future__ import annotations

import re
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[1]
DIRECT_REQUIREMENT = re.compile(
    r"^([A-Za-z0-9_.-]+)(?:\[[A-Za-z0-9_,.-]+\])?==([^\s;]+)(?:\s*;.*)?$"
)
LOCK_PACKAGE = re.compile(r"^([A-Za-z0-9_.-]+)==([^\s\\]+)\s*\\?$")
LOCK_HASH = re.compile(r"^\s+--hash=sha256:([0-9a-f]{64})\s*\\?$", re.IGNORECASE)


def normalize_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def direct_requirements(path: Path) -> dict[str, str]:
    requirements = {}
    for number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw_line.partition("#")[0].strip()
        if not line:
            continue
        match = DIRECT_REQUIREMENT.fullmatch(line)
        if not match:
            raise ValueError(
                f"{path}:{number} must use an exact == version pin for review dependencies"
            )
        name, version = match.groups()
        normalized = normalize_name(name)
        if normalized in requirements:
            raise ValueError(f"{path}:{number} repeats dependency {name}")
        requirements[normalized] = version
    return requirements


def locked_packages(path: Path) -> dict[str, tuple[str, int]]:
    packages = {}
    current_name = None
    current_version = None
    current_hashes = 0

    def finish() -> None:
        if current_name is None:
            return
        if current_hashes == 0:
            raise ValueError(f"Lock entry {current_name} has no artifact hashes")
        packages[current_name] = (current_version, current_hashes)

    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        package = LOCK_PACKAGE.fullmatch(line)
        if package:
            finish()
            name, current_version = package.groups()
            current_name = normalize_name(name)
            current_hashes = 0
            if current_name in packages:
                raise ValueError(f"{path}:{number} repeats lock entry {name}")
            continue
        if current_name is not None and line.lstrip().startswith("--hash="):
            if not LOCK_HASH.fullmatch(line):
                raise ValueError(f"{path}:{number} contains a malformed package hash")
            current_hashes += 1
    finish()
    if not packages:
        raise ValueError(f"No hashed package entries found in {path}")
    return packages


def check(requirements_path: Path, lock_path: Path) -> int:
    direct = direct_requirements(requirements_path)
    locked = locked_packages(lock_path)
    mismatches = []
    for name, version in sorted(direct.items()):
        locked_entry = locked.get(name)
        if locked_entry is None:
            mismatches.append(f"{name} is absent from the review lock")
        elif locked_entry[0] != version:
            mismatches.append(
                f"{name} direct version {version} differs from lock {locked_entry[0]}"
            )
    if mismatches:
        raise ValueError("; ".join(mismatches))
    print(
        f"Review dependency lock is current: {len(direct)} direct requirements, "
        f"{len(locked)} hashed packages"
    )
    return 0


def main() -> int:
    try:
        return check(
            APP_ROOT / "requirements.txt",
            APP_ROOT / "requirements-review.lock",
        )
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise SystemExit(f"Review dependency lock check failed: {exc}") from exc


if __name__ == "__main__":
    raise SystemExit(main())
