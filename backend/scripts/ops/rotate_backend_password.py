"""Interactively rotate the local backend owner password without printing it."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from argparse import ArgumentParser
from getpass import getpass
from pathlib import Path

from miaoban.infra.auth import AuthStore


def main():
    parser = ArgumentParser(description="Rotate the private Miaoban backend password")
    parser.add_argument("--database", type=Path,
                        default=Path(__file__).resolve().parent / "storage" / "miaoban.db")
    args = parser.parse_args()
    if not args.database.is_file():
        parser.error("数据库文件不存在")
    password = getpass("新的后端密码（至少10位）: ")
    repeated = getpass("再次输入新密码: ")
    if password != repeated:
        parser.error("两次输入的密码不一致")
    username = AuthStore(args.database).rotate_password_local(password)
    print(f"后端账号 {username} 的密码已更新；旧会话已失效。请在APP设备设置中重新登录。")


if __name__ == "__main__":
    main()
