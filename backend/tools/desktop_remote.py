"""仅通过 SSH 操作现有喵伴服务，不影响其他服务。"""
import argparse
import difflib
from pathlib import Path
import paramiko

ROOT = Path(__file__).resolve().parents[2]
FILES = ("api.py", "engine.py", "evaluator.py", "schemas.py", "harness.py", "jev.py")
NEW_FILES = {"harness.py", "jev.py"}
STAMP = "agent-harness-20261021"

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("audit", "deploy", "smoke", "vision", "report", "persona"))
    mode = parser.parse_args().mode
    ssh = paramiko.SSHClient()
    ssh.load_host_keys("C:/Users/Administrator/.ssh/known_hosts")
    ssh.set_missing_host_key_policy(paramiko.RejectPolicy())
    ssh.connect("47.93.229.148", username="root", key_filename="C:/Users/Administrator/.ssh/id_ed25519_aliyun_47_93_229_148", timeout=12, auth_timeout=12, allow_agent=False, look_for_keys=False)
    try:
        if mode in ("smoke", "vision", "report", "persona"):
            source = {"smoke": "desktop_watch_smoke.py", "vision": "desktop_vision_probe.py", "report": "report_import_smoke.py", "persona": "personality_smoke.py"}[mode]
            with ssh.open_sftp() as sftp:
                sftp.put(str(ROOT / "backend/tools" / source), "/tmp/miaoban-watch-smoke.py")
            _, out, err = ssh.exec_command("/opt/miaoban/venv/bin/python /tmp/miaoban-watch-smoke.py", timeout=210)
            print(out.read().decode()); print(err.read().decode())
            if out.channel.recv_exit_status(): raise RuntimeError("Screen + TTS smoke test failed")
            return
        with ssh.open_sftp() as sftp:
            backup = ROOT / "backups" / STAMP
            backup.mkdir(parents=True, exist_ok=True)
            for name in FILES:
                remote = "/opt/miaoban/backend/miaoban/" + name
                try:
                    before = sftp.open(remote).read()
                except FileNotFoundError:
                    if name not in NEW_FILES: raise
                    before = b""
                destination = backup / name
                if not destination.exists(): destination.write_bytes(before)
                audited = backup / (name + ".audited")
                local = (ROOT / "backend" / "miaoban" / name).read_bytes()
                if mode == "audit":
                    audited.write_bytes(before)
                    changes = list(difflib.unified_diff(before.decode().splitlines(), local.decode().splitlines(), fromfile="remote/"+name, tofile="local/"+name))
                    print("\n".join(changes))
                else:
                    # 审核后远端源文件若发生变化，立即停止部署。
                    if not audited.exists() or before != audited.read_bytes(): raise RuntimeError("Remote changed since audit: " + name)
                    sftp.put(str(ROOT / "backend" / "miaoban" / name), "/tmp/miaoban-" + STAMP + "-" + name)
        if mode == "deploy":
            commands = "set -eu\n"
            for name in FILES:
                target = "/opt/miaoban/backend/miaoban/" + name
                commands += f"if [ -f {target} ]; then cp -n {target} {target}.{STAMP}.bak; fi\n"
                commands += f"install -o miaoban -g miaoban -m 644 /tmp/miaoban-{STAMP}-{name} {target}\n"
            commands += "/opt/miaoban/venv/bin/python -m py_compile " + " ".join("/opt/miaoban/backend/miaoban/" + name for name in FILES) + "\n"
            commands += "systemctl restart miaoban.service\nsystemctl is-active miaoban.service\n"
            _, out, err = ssh.exec_command(commands, timeout=40)
            print(out.read().decode()); errors = err.read().decode()
            if errors: print(errors)
            if out.channel.recv_exit_status(): raise RuntimeError("Deployment failed; inspect service and restore the named backup if necessary")
        else:
            _, out, err = ssh.exec_command("systemctl is-active miaoban.service", timeout=10)
            print(out.read().decode()); print(err.read().decode())
    finally:
        ssh.close()

if __name__ == "__main__": main()
