#!/usr/bin/env bash
# 已授权的旅行模块修复；先备份、校验，再重启，失败时恢复旧代码。
set -euo pipefail
backup=/var/backups/miaoban-travel-repair-$(date -u +%Y%m%dT%H%M%SZ)
mkdir -m 700 "$backup"
tar -czf "$backup/travel-before.tar.gz" -C /opt/miaoban/backend miaoban/travel
rollback() {
  trap - ERR
  tar -xzf "$backup/travel-before.tar.gz" -C /opt/miaoban/backend
  systemctl restart miaoban.service
}
trap rollback ERR
tar -xzf "${1:-/root/travel-repair-0938.tar.gz}" -C /opt/miaoban/backend
cd /opt/miaoban/backend
/opt/miaoban/venv/bin/python -m compileall -q miaoban/travel
/opt/miaoban/venv/bin/python -c 'from miaoban.travel.models import TravelPreferences; p=TravelPreferences(destination="上海",start_date="2026-10-24",budget=2000); assert p.origin is None; assert p.transport_mode == "智能选择"; print("Travel fields: PASS")'
chown -R miaoban:miaoban miaoban/travel
systemctl restart miaoban.service
sleep 3
systemctl is-active --quiet miaoban.service
curl -fsS http://127.0.0.1:18000/api/v1/health
trap - ERR
printf '\nBackup: %s\n' "$backup"
