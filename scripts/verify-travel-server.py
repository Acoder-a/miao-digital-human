"""已授权后的服务器端单次旅行验证，密钥只在服务器内读取。"""
import argparse
import json
import time
from datetime import date, timedelta
from pathlib import Path
import httpx

parser = argparse.ArgumentParser(description="已授权的单次真实旅行规划验证")
parser.add_argument('--destination', default='杭州')
parser.add_argument('--days', type=int, default=1)
parser.add_argument('--people', type=int, default=1)
parser.add_argument('--budget', type=float, default=1000)
args = parser.parse_args()

env = dict(line.split('=', 1) for line in Path('/etc/miaoban.env').read_text().splitlines()
           if '=' in line and not line.startswith('#'))
client = httpx.Client(base_url='http://127.0.0.1:18000/api/v1/travel',
    headers={'X-Miaoban-Token': env['MIAOBAN_APP_TOKEN'].strip().strip('"')}, timeout=150)
cap = client.get('/capabilities'); cap.raise_for_status()
print('Capabilities:', cap.json(), flush=True)
response = client.post('/plans', json={'destination': args.destination, 'days': args.days, 'people': args.people,
    'start_date': (date.today()+timedelta(days=1)).isoformat(), 'budget': args.budget,
    'preferences': ['自然风光', '人文历史', '拍照打卡']})
if response.status_code != 202:
    print('Submission failed:', response.status_code, response.text[:500], flush=True)
    raise SystemExit(1)
pid = response.json()['id']
print('Plan:', pid, 'Decision:', response.json().get('decision_provider'), flush=True)
last = None
for _ in range(400):
    response = client.get('/plans/'+pid); response.raise_for_status(); plan=response.json()
    stage=(plan['state'],plan.get('stage'))
    if stage != last: print('Progress:', stage, flush=True); last=stage
    if plan['state'] in {'completed','failed','cancelled'}: break
    time.sleep(3)
else:
    client.post('/plans/'+pid+'/cancel')
    raise SystemExit('Timed out and cancelled')
out=Path('/var/backups/miaoban-travel-validation'); out.mkdir(exist_ok=True)
(out/'plan.json').write_text(json.dumps(plan,ensure_ascii=False,indent=2))
print('State:',plan['state'],'Error:',plan.get('error'),'Warnings:',plan.get('warnings'),flush=True)
print('Audit:',[(x.get('tool'),x.get('success')) for x in plan.get('audit',[])],flush=True)
for day in plan.get('days',[]):
    print('Day',day['day'],'Stops',len(day.get('stops',[])),'Legs',len(day.get('legs',[])),flush=True)
    if day.get('map'):
        img=client.get(f'/plans/{pid}/maps/{day["day"]}.png'); img.raise_for_status()
        assert img.content.startswith(b'\x89PNG\r\n\x1a\n')
        (out/f'day-{day["day"]}.png').write_bytes(img.content)
        print('Map PNG verified:',len(img.content),'bytes',flush=True)
assert plan['state']=='completed', 'Travel failed; inspect stored plan'
assert plan.get('days') and any(d.get('map') for d in plan['days']), 'No map generated'
assert any(d.get('stops') for d in plan['days']), 'No verified places'
print('PASS: complete real travel flow',flush=True)
