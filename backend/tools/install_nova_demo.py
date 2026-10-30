"""把 Mynah 的 Nova 动态演示人物加入当前本机喵伴账户。"""
from __future__ import annotations

import argparse
import xml.etree.ElementTree as ET
from pathlib import Path

import requests


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--phone-prefs', type=Path, required=True)
    parser.add_argument('--api-url', default='http://127.0.0.1:8001')
    args = parser.parse_args()
    values = {element.get('name'): element.text
              for element in ET.parse(args.phone_prefs).getroot()}
    token = values.get('flutter.backend_token') or ''
    if not token:
        raise RuntimeError('当前手机没有可用的本机账号会话')
    headers = {'Authorization': f'Bearer {token}'}
    client = requests.Session()
    client.trust_env = False
    listing = client.get(args.api_url + '/api/v1/companion/profiles',
                         headers=headers, timeout=20)
    listing.raise_for_status()
    for profile in listing.json():
        if profile['name'] == 'Nova · 动态演示':
            print('Nova 演示人物已存在，跳过重复创建。')
            return
    asset = Path(__file__).resolve().parents[1] / 'assets' / 'demo' / 'mynah-nova-motion.mp4'
    with asset.open('rb') as video:
        result = client.post(
            args.api_url + '/api/v1/companion/profiles',
            headers=headers,
            data={'name': 'Nova · 动态演示', 'voice': 'longanlingxin_v3.1',
                  'consent': 'true'},
            files={'avatar_video': (asset.name, video, 'video/mp4')},
            timeout=60)
    result.raise_for_status()
    print('Nova 演示人物已加入本机人物列表；ID：' + result.json()['id'])


if __name__ == '__main__':
    main()
