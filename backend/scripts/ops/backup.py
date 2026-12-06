"""Create a complete, consistent account/media backup for server migration."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import argparse
import json
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from miaoban.infra.config import Settings


def _snapshot_database(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    source_db = sqlite3.connect(source)
    target_db = sqlite3.connect(target)
    try:
        source_db.backup(target_db)
    finally:
        target_db.close()
        source_db.close()


def backup(data_dir: Path | None = None, output_dir: Path | None = None) -> Path:
    root = (data_dir or Settings.from_env().data_dir).resolve()
    if not root.is_dir():
        raise SystemExit(f"Data directory does not exist: {root}")
    backup_dir = (output_dir or root / "backups").resolve()
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = backup_dir / f"miaoban-full-{datetime.now():%Y%m%d-%H%M%S}.zip"

    files = [
        path
        for path in root.rglob("*")
        if path.is_file()
        and not path.resolve().is_relative_to(backup_dir)
        and path.suffix not in {".db-wal", ".db-shm"}
    ]
    if not any(path.name == "auth.db" for path in files):
        raise SystemExit(f"No account database found in {root}")

    with tempfile.TemporaryDirectory() as folder:
        snapshots = Path(folder)
        manifest = {
            "format": 2,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source": str(root),
            "sqlite_files": [],
        }
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in files:
                relative = path.relative_to(root)
                if path.suffix == ".db":
                    snapshot = snapshots / relative
                    _snapshot_database(path, snapshot)
                    archive.write(snapshot, relative.as_posix())
                    manifest["sqlite_files"].append(relative.as_posix())
                else:
                    archive.write(path, relative.as_posix())
            archive.writestr(
                "backup-manifest.json",
                json.dumps(manifest, ensure_ascii=False, indent=2),
            )
    print(f"Backup created: {target}")
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description="Back up all Miaoban accounts and media")
    parser.add_argument("--data-dir", type=Path, help="Override MIAOBAN_DATA_DIR")
    parser.add_argument("--output-dir", type=Path, help="Where to write the ZIP")
    args = parser.parse_args()
    backup(args.data_dir, args.output_dir)


if __name__ == "__main__":
    main()
