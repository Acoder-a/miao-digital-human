"""Restore a Miaoban full backup into a new, empty data directory."""
from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path, PurePosixPath


def _safe_member(name: str) -> bool:
    path = PurePosixPath(name)
    return not path.is_absolute() and ".." not in path.parts


def restore(archive_path: Path, target: Path) -> Path:
    archive_path = archive_path.resolve()
    target = target.resolve()
    if not archive_path.is_file():
        raise SystemExit(f"Backup does not exist: {archive_path}")
    if target.exists() and any(target.iterdir()):
        raise SystemExit(
            f"Restore target must be empty: {target}\n"
            "Choose a new directory so existing local data is never overwritten."
        )
    target.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(archive_path) as archive:
        names = archive.namelist()
        if "backup-manifest.json" not in names:
            raise SystemExit("Not a Miaoban full backup: manifest is missing")
        if any(not _safe_member(name) for name in names):
            raise SystemExit("Backup contains an unsafe path")
        manifest = json.loads(archive.read("backup-manifest.json"))
        if manifest.get("format") != 2:
            raise SystemExit("Unsupported Miaoban backup format")
        archive.extractall(target)
    (target / "backup-manifest.json").unlink(missing_ok=True)
    print(f"Backup restored without overwriting existing data: {target}")
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description="Restore a Miaoban full backup")
    parser.add_argument("archive", type=Path)
    parser.add_argument("--target", required=True, type=Path)
    args = parser.parse_args()
    restore(args.archive, args.target)


if __name__ == "__main__":
    main()
