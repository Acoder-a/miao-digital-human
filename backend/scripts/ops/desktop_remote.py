"""通过 SSH 检查已部署的喵伴主后端与运行探测。"""
import argparse
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
AUDIT_FILES = ("api/app.py", "runtime/scheduler.py", "agents/evaluator.py",
               "runtime/state.py", "runtime/policy.py", "infra/config.py",
               "runtime/lifecycle.py", "agents/router.py")
PROBES = {"smoke": "desktop_watch_smoke.py", "vision": "desktop_vision_probe.py",
          "report": "report_import_smoke.py", "persona": "personality_smoke.py"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("audit", "deploy", *PROBES))
    mode = parser.parse_args().mode
    if mode == "deploy":
        parser.error("旧版逐文件部署入口已停用。请按 deploy/cloud-backend/README.md 完整部署后端。")
    host = os.getenv("MIAOBAN_SSH_HOST", "").strip()
    key = os.getenv("MIAOBAN_SSH_KEY_PATH", "").strip()
    if not host or not key:
        parser.error("请设置 MIAOBAN_SSH_HOST 和 MIAOBAN_SSH_KEY_PATH。")
    try:
        import paramiko
    except ImportError:
        parser.error("远程 SSH 探测需要在操作者环境安装 paramiko。")
    known_hosts = Path(os.getenv("MIAOBAN_SSH_KNOWN_HOSTS") or Path.home() / ".ssh" / "known_hosts")
    ssh = paramiko.SSHClient()
    ssh.load_host_keys(str(known_hosts.expanduser()))
    ssh.set_missing_host_key_policy(paramiko.RejectPolicy())
    ssh.connect(host, username=os.getenv("MIAOBAN_SSH_USER", "root"),
                key_filename=str(Path(key).expanduser()), timeout=12, auth_timeout=12,
                allow_agent=False, look_for_keys=False)
    try:
        if mode in PROBES:
            with ssh.open_sftp() as sftp:
                sftp.put(str(ROOT / "backend" / "scripts" / "debug" / PROBES[mode]), "/tmp/miaoban-watch-smoke.py")
            _, out, err = ssh.exec_command("/opt/miaoban/venv/bin/python /tmp/miaoban-watch-smoke.py", timeout=210)
            # 全量输出可能含用户数据或部署配置，远程探测仅汇报状态。
            out.read()
            err.read()
            if out.channel.recv_exit_status():
                raise RuntimeError("远程喵伴探测失败，请在目标服务器检查服务。")
            print(f"喵伴远程探测通过：{mode}")
            return
        with ssh.open_sftp() as sftp:
            for name in AUDIT_FILES:
                try:
                    with sftp.open(f"/opt/miaoban/backend/miaoban/{name}") as remote:
                        before = remote.read()
                except FileNotFoundError:
                    print(f"{name}: 远端缺失")
                    continue
                local = (ROOT / "backend" / "miaoban" / name).read_bytes()
                print(f"{name}: {'一致' if before.splitlines() == local.splitlines() else '有差异'}")
        _, out, _ = ssh.exec_command("systemctl is-active miaoban.service", timeout=10)
        if out.channel.recv_exit_status():
            raise RuntimeError("目标服务器喵伴服务未运行。")
        print("喵伴远程服务运行中。")
    finally:
        ssh.close()


if __name__ == "__main__":
    main()
