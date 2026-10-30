"""备份已安装调试版应用的私有目录，不打印数据内容。

用法：python tool/backup_phone_app.py <adb-serial> <output.tar>
归档中含个人媒体和会话信息，应妥善保管。
"""

import subprocess
import sys
import tarfile
from pathlib import Path


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("Usage: backup_phone_app.py <adb-serial> <output.tar>")
    serial, output = sys.argv[1], Path(sys.argv[2])
    adb = Path(r"E:\miaoban-toolchain\android\platform-tools\adb.exe")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("wb") as archive:
        result = subprocess.run(
            [str(adb), "-s", serial, "exec-out", "run-as",
             "cn.miaoban.miaoban_app", "tar", "-cf", "-", "."],
            stdout=archive, stderr=subprocess.PIPE, check=False,
        )
    if result.returncode:
        output.unlink(missing_ok=True)
        raise SystemExit(f"ADB backup failed: {result.stderr.decode(errors='replace')}")
    with tarfile.open(output, "r:") as archive:
        members = archive.getmembers()
        if not any(member.name.startswith("./databases/") for member in members):
            raise SystemExit("Backup has no database directory")
    print(f"Backup verified: {output} ({output.stat().st_size} bytes, {len(members)} entries)")


if __name__ == "__main__":
    main()
