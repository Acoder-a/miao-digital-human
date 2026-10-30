"""Apply the recording-duration backend update without replacing other server code.

Run on the isolated /opt/miaoban deployment. Every edit requires the exact
previous source fragment, then saves the original file under /opt/miaoban/backups.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import os


ROOT = Path("/opt/miaoban/backend/miaoban")
BACKUP = Path("/opt/miaoban/backups") / (
    "recording-082-" + datetime.now().strftime("%Y%m%d-%H%M%S")
)

CHANGES = {
    "api.py": [
        (
            "MAX_UPLOAD = 30 * 1024 * 1024\n",
            "MAX_UPLOAD = 30 * 1024 * 1024\n"
            "MAX_RECORDING_UPLOAD = 128 * 1024 * 1024\n",
        ),
        (
            "                    if count > MAX_UPLOAD:\n"
            "                        raise HTTPException(413, \"上传文件不能超过30MB\")",
            "                    limit = MAX_RECORDING_UPLOAD if kind == \"recording\" else MAX_UPLOAD\n"
            "                    if count > limit:\n"
            "                        raise HTTPException(413, f\"上传文件不能超过{limit // 1024 // 1024}MB\")",
        ),
    ],
    "engine.py": [
        (
            'else 3600 if step.action == "transcribe" else 180),',
            'else 21600 if step.action == "transcribe"\n'
            '                         else 1800 if step.action == "report" else 180),',
        ),
    ],
    "models.py": [
        (
            "def _recognize_chunk(args: tuple[Path, float]) -> list[dict]:",
            "def _recognize_chunk(args: tuple[Path, float]) -> list[dict] | None:",
        ),
        (
            '            if getattr(result, "status_code", None) != 200:\n'
            '                return []',
            '            if getattr(result, "status_code", None) != 200:\n'
            '                return None',
        ),
        (
            "        except Exception:\n"
            "            return []\n\n"
            "    @staticmethod\n"
            "    def _paraformer(wav: Path) -> dict | None:",
            "        except Exception:\n"
            "            return None\n\n"
            "    @staticmethod\n"
            "    def _paraformer(wav: Path) -> dict | None:",
        ),
        (
            '        pieces: list[dict] = []\n'
            '        for part in results:\n'
            '            pieces.extend(part)',
            '        if any(part is None for part in results):\n'
            '            return None\n'
            '        pieces: list[dict] = []\n'
            '        for part in results:\n'
            '            pieces.extend(part)',
        ),
    ],
}


def main() -> None:
    if not ROOT.is_dir():
        raise SystemExit(f"Not a Miaoban deployment: {ROOT}")
    prepared: dict[Path, tuple[str, str]] = {}
    for name, changes in CHANGES.items():
        path = ROOT / name
        before = path.read_text(encoding="utf-8")
        after = before
        for old, new in changes:
            if after.count(old) != 1:
                raise SystemExit(f"Source mismatch, leaving deployment untouched: {path.name}")
            after = after.replace(old, new, 1)
        compile(after, str(path), "exec")
        prepared[path] = before, after
    BACKUP.mkdir(parents=True, exist_ok=False)
    for path, (before, after) in prepared.items():
        (BACKUP / path.name).write_text(before, encoding="utf-8")
        staged = path.with_suffix(path.suffix + ".recording082.tmp")
        staged.write_text(after, encoding="utf-8")
        staged.chmod(path.stat().st_mode)
        os.replace(staged, path)
        print(f"Updated {path}")
    print(f"Backups: {BACKUP}")


if __name__ == "__main__":
    main()
