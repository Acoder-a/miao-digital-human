#!/bin/bash
set -euo pipefail
stamp=$(date -u +%Y%m%dT%H%M%SZ)
backup=/var/backups/miaoban-travel-$stamp
mkdir -m 700 "$backup"
tar -czf "$backup/backend.tar.gz" -C /opt/miaoban backend
cp -p /etc/miaoban.env "$backup/miaoban.env"
/opt/miaoban/venv/bin/pip freeze > "$backup/requirements-before.txt"
echo "Backup: $backup"
/opt/miaoban/venv/bin/pip install 'mcp>=1.28,<2' 'jsonschema>=4.23,<5' > "$backup/dependencies.log" 2>&1
rollback() {
  echo 'Deployment failed; restoring previous backend and configuration.'
  tar -xzf "$backup/backend.tar.gz" -C /opt/miaoban
  cp -p "$backup/miaoban.env" /etc/miaoban.env
  systemctl restart miaoban.service
}
trap rollback ERR
tar -xzf /root/travel-deploy.tar.gz -C /opt/miaoban/backend
/opt/miaoban/venv/bin/python - <<'PY'
import json,os
from pathlib import Path
p=Path('/etc/miaoban.env'); updates=json.loads(Path('/root/travel-private-config.json').read_text())
lines=[line for line in p.read_text().splitlines() if line.split('=',1)[0].strip() not in updates]
lines.extend(k+'='+v for k,v in updates.items())
p.write_text('\n'.join(lines)+'\n'); os.chmod(p,0o600)
Path('/root/travel-private-config.json').unlink()
PY
chown -R miaoban:miaoban /opt/miaoban/backend/miaoban /opt/miaoban/backend/assets/fonts
/opt/miaoban/venv/bin/python -m compileall -q /opt/miaoban/backend/miaoban
systemctl restart miaoban.service
sleep 5
systemctl is-active --quiet miaoban.service
curl -fsS http://127.0.0.1:18000/api/v1/health > "$backup/health.json"
code=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:18000/api/v1/travel/capabilities)
test "$code" = 401
echo "Travel route registered, unauthorized HTTP $code; service active."
trap - ERR
