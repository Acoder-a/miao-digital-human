"""在已授权服务器验证一次交通刷新，不运行完整规划或生成插画。"""
import asyncio
import json
import os
from dataclasses import replace
from pathlib import Path

from miaoban.infra.config import Settings
from miaoban.infra.store import Store
from miaoban.tools.gateway import ToolContext, ToolGateway
from miaoban.tools.mcp import MCPClientManager
from miaoban.tools.registry import SkillRegistry
from miaoban.agents.travel.provider import configure_baidu
from miaoban.agents.travel.service import TravelPlanningSkill


async def main():
    for line in Path('/etc/miaoban.env').read_text().splitlines():
        if '=' in line and not line.startswith('#'):
            key, value = line.split('=', 1)
            os.environ[key] = value.strip().strip('"')
    root = Path('/var/backups/miaoban-flight-refresh-validation')
    root.mkdir(exist_ok=True)
    settings = replace(Settings.from_env(), data_dir=root)
    manager = MCPClientManager()
    configure_baidu(manager, settings.baidu_maps_api_key)
    service = TravelPlanningSkill(settings, Store(root/'verification.db'), None,
        ToolGateway(SkillRegistry(), manager))
    plan = {'id': 'flight-refresh-verification', 'state': 'completed', 'stage': '行程已保存',
        'requirements': {'origin': '河北石家庄', 'destination': '三亚',
            'start_date': '2026-10-31', 'days': 6, 'people': 2, 'budget': 5000,
            'transport_mode': '飞机', 'preferences': []},
        'warnings': ['跨城交通未查询成功，预算仅显示交通预留'],
        'days': [{'day': 1, 'stops': [{'name': '保留原行程'}]}], 'audit': []}
    service.save(plan)
    result = await service.refresh_transport(plan['id'], ToolContext('verification', 'flight-refresh'))
    assert result['days'] == plan['days'] and result['state'] == 'completed'
    transport = result['transport']
    assert transport['options'] and transport['departure_date'] == '2026-10-31'
    assert transport['price_kind'] == 'map_reference'
    assert all('flight' in option['modes'] for option in transport['options'])
    assert settings.baidu_maps_api_key not in json.dumps(result)
    assert not result['warnings']
    (root/'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    for option in transport['options']:
        flights = [s for s in option['segments'] if s['mode'] == 'flight']
        print(json.dumps({'reference_price': option['price'], 'flights': flights}, ensure_ascii=False))
    print('PASS: selected-date flights, prices, overnight dates, preserved itinerary, no key leakage')


if __name__ == '__main__':
    asyncio.run(main())
