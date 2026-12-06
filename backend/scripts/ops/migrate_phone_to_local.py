"""一次性把已授权手机账号与视频人物复制到本机后端。

仅读取旧服务的账户/人物元数据和手机私有文件，绝不修改旧服务。
运行时传入从本人手机导出的 prefs、应用数据库及已授权视频文件路径。
"""
from __future__ import annotations

import argparse
import hashlib
import os
import secrets
import shutil
import sqlite3
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2
import requests
import urllib3

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from miaoban.infra.auth import AuthStore
from miaoban.realtime.companion import CompanionStore


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--prefs', type=Path, required=True)
    parser.add_argument('--device-db', type=Path, required=True)
    parser.add_argument('--source-video', type=Path, required=True)
    parser.add_argument('--data-dir', type=Path, required=True)
    args = parser.parse_args()

    values = {node.get('name'): node.text for node in ET.parse(args.prefs).getroot()}
    token = values.get('flutter.backend_token') or ''
    origin = values.get('flutter.backend_url') or ''
    if not token or not origin.startswith('https://'):
        raise RuntimeError('手机中没有可验证的旧账户会话')

    # 旧服务使用 IP 证书；此处只读取登录账户名和三个资料字段。
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    session = requests.Session()
    session.trust_env = False
    headers = {'Authorization': f'Bearer {token}'}
    account_response = session.get(origin + '/api/v1/auth/me', headers=headers,
                                   verify=False, timeout=15)
    account_response.raise_for_status()
    username = account_response.json()['username']
    if username != values.get('flutter.backend_user'):
        raise RuntimeError('手机保存的会话与旧服务账户不一致')

    profiles_response = session.get(origin + '/api/v1/companion/profiles',
                                    headers=headers, verify=False, timeout=15)
    profiles_response.raise_for_status()
    profiles = profiles_response.json()
    if not isinstance(profiles, list):
        raise RuntimeError('旧服务没有返回人物列表')

    with sqlite3.connect(args.device_db) as device_db:
        device_row = device_db.execute(
            'SELECT salt,hash FROM accounts WHERE phone=?', (username,)).fetchone()
    if device_row is None:
        raise RuntimeError('本人手机没有对应账号的本机密码校验值')

    auth_path = args.data_dir / 'auth.db'
    auth_path.parent.mkdir(parents=True, exist_ok=True)
    AuthStore(auth_path)  # 建表与迁移兼容列。
    backup = auth_path.with_suffix('.before-phone-migration.db')
    if not backup.exists():
        shutil.copy2(auth_path, backup)
    with sqlite3.connect(auth_path, timeout=30) as auth_db:
        existing = auth_db.execute(
            'SELECT 1 FROM accounts WHERE username=?', (username,)).fetchone()
        if not existing:
            salt = secrets.token_bytes(16)
            placeholder = AuthStore._hash(secrets.token_urlsafe(40), salt)
            auth_db.execute('INSERT INTO accounts(username,salt,password_hash) VALUES(?,?,?)',
                            (username, salt, placeholder))
            auth_db.execute(
                'INSERT INTO migrated_device_passwords(username,salt,password_hash) VALUES(?,?,?)',
                (username, device_row[0], device_row[1]))
        # App 已登录时复用其经旧服务验证过的会话；本机签发同一令牌的校验值。
        expiry = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
        auth_db.execute('INSERT OR REPLACE INTO sessions(token_hash,username,expires_at) VALUES(?,?,?)',
                        (hashlib.sha256(token.encode()).hexdigest(), username, expiry))

    account_id = hashlib.sha256(username.encode()).hexdigest()[:32]
    user_dir = args.data_dir / 'users' / account_id
    store_path = user_dir / 'companion.db'
    store_path.parent.mkdir(parents=True, exist_ok=True)
    CompanionStore(store_path)
    if store_path.exists() and store_path.stat().st_size:
        backup = store_path.with_suffix('.before-phone-migration.db')
        if not backup.exists():
            shutil.copy2(store_path, backup)

    capture = cv2.VideoCapture(str(args.source_video))
    try:
        success, frame = capture.read()
    finally:
        capture.release()
    if not success:
        raise RuntimeError('无法读取手机上传视频的首帧')

    videos = user_dir / 'companion' / 'avatar_videos'
    photos = user_dir / 'companion' / 'photos'
    videos.mkdir(parents=True, exist_ok=True)
    photos.mkdir(parents=True, exist_ok=True)
    count = 0
    with sqlite3.connect(store_path, timeout=30) as db:
        for profile in profiles:
            profile_id = profile['id']
            if db.execute('SELECT 1 FROM profiles WHERE id=?', (profile_id,)).fetchone():
                continue
            has_video = profile.get('has_source_video') is True
            video_path = videos / f'{profile_id}.mp4' if has_video else None
            if video_path and not video_path.exists():
                try:
                    os.link(args.source_video, video_path)
                except OSError:
                    shutil.copy2(args.source_video, video_path)
            photo_path = photos / f'{profile_id}.jpg' if has_video else None
            if photo_path and not photo_path.exists():
                encoded, jpeg = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 88])
                if not encoded:
                    raise RuntimeError('无法写入人物封面')
                photo_path.write_bytes(jpeg.tobytes())
            clone_ready = profile.get('clone_state') == 'ready'
            db.execute('''INSERT INTO profiles(
                id,name,voice,sample_path,photo_path,avatar_video_path,avatar_path,
                avatar_state,clone_voice_id,clone_state,avatar_talking_path,consent_at,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                (profile_id, profile['name'], profile['voice'], None,
                 str(photo_path) if photo_path else None,
                 str(video_path) if video_path else None, None,
                 'unavailable', profile.get('clone_voice_id') if clone_ready else None,
                 'ready' if clone_ready else 'none', None,
                 profile.get('created_at'), profile.get('created_at')))
            count += 1
    print(f'本机账户会话已迁移；原人物 {len(profiles)} 个，新增 {count} 个。')


if __name__ == '__main__':
    main()
