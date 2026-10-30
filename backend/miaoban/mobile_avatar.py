"""手机数字人的 CPU 素材制作与分发；模型推理留在手机，不依赖 GPU 服务。"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]


def file_hash(path: Path) -> str:
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


class MobileAvatarService:
    def __init__(self):
        self.models = Path(os.getenv('MIAOBAN_MOBILE_MODELS', str(ROOT / 'models/nanoavatar-mobile/lite-v1.0.2')))
        self.faces = Path(os.getenv('MIAOBAN_FACE_MODELS', str(ROOT / 'models/nanoavatar-face')))
        self.python = os.getenv('MIAOBAN_AVATAR_PYTHON', sys.executable)
        self.ffmpeg = os.getenv('MIAOBAN_FFMPEG', 'ffmpeg')
        # 视频解码及人脸对齐较占内存：同一进程只制作一个人物，其余排队。
        self.gate = asyncio.Semaphore(1)
        self.jobs: dict[Path, asyncio.Task] = {}

    def directory(self, account: Path, profile_id: str) -> Path:
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', profile_id):
            raise ValueError('人物编号无效')
        return account.resolve() / 'companion/mobile_avatars' / profile_id

    def model_manifest(self) -> dict:
        if not (self.models / 'models.zip').is_file():
            return {'available': False, 'message': '手机口型模型尚未发布'}
        try:
            value = json.loads((self.models / 'manifest.json').read_text('utf-8'))
            return {**value, 'available': True}
        except (OSError, ValueError):
            return {'available': False, 'message': '手机口型模型清单不可用'}

    def status(self, account: Path, profile_id: str) -> dict:
        directory = self.directory(account, profile_id)
        try:
            value = json.loads((directory / 'status.json').read_text('utf-8'))
        except (OSError, ValueError):
            return {'state': 'pending', 'message': '尚未制作人物素材'}
        # 重启留下的任务不会永远停在“正在制作”；用户可显式重试。
        if value.get('state') in {'queued', 'processing'} and directory not in self.jobs:
            return {'state': 'failed', 'message': '制作被中断，请重试'}
        if value.get('state') == 'ready' and not (directory / 'avatar.zip').is_file():
            return {'state': 'failed', 'message': '人物素材已失效，请重试'}
        return value

    @staticmethod
    def write_state(directory: Path, value: dict):
        directory.mkdir(parents=True, exist_ok=True)
        temporary = directory / 'status.tmp'
        temporary.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
        temporary.replace(directory / 'status.json')

    def queue(self, account: Path, profile: dict) -> dict:
        directory = self.directory(account, profile['id'])
        if directory in self.jobs:
            return self.status(account, profile['id'])
        source = Path(profile.get('avatar_video_path') or profile.get('photo_path') or '').resolve()
        if not source.is_relative_to(account.resolve()) or not source.is_file():
            raise ValueError('请先上传人物视频或照片')
        if not all((self.faces / name).is_file() for name in ('det_10g.onnx', '2d106det.onnx')):
            raise ValueError('人物素材制作服务尚未安装人脸模型')
        self.write_state(directory, {'state': 'queued', 'message': '人物素材正在排队制作'})
        task = asyncio.create_task(self._prepare(directory, source))
        self.jobs[directory] = task
        return self.status(account, profile['id'])

    async def _prepare(self, directory: Path, source: Path):
        process = None
        try:
            async with self.gate:
                self.write_state(directory, {'state': 'processing', 'message': '正在提取人物动作并对齐人脸'})
                with tempfile.TemporaryDirectory(prefix='prepare-', dir=directory) as temporary:
                    package = Path(temporary) / 'avatar'
                    # 不拼接 shell；人物路径不参与命令解释。详细错误写在私有账户目录。
                    with (directory / 'prepare.log').open('wb') as log:
                        process = await asyncio.create_subprocess_exec(
                            self.python, str(ROOT / 'tools/prepare_mobile_avatar.py'),
                            '--source', str(source), '--output', str(package), '--face-models', str(self.faces),
                            '--ffmpeg', self.ffmpeg, stdout=log, stderr=log)
                        try:
                            code = await asyncio.wait_for(process.wait(), 900)
                        finally:
                            if process.returncode is None:
                                process.kill()
                                await process.wait()
                    if code != 0:
                        raise ValueError('视频制作失败，请使用面部清晰、无遮挡的单人短视频')
                    archive = Path(temporary) / 'avatar.zip'
                    def pack():
                        with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=3) as target:
                            for item in sorted(package.rglob('*')):
                                if item.is_file():
                                    target.write(item, item.relative_to(package).as_posix())
                        return {'sha256': file_hash(archive), 'bytes': archive.stat().st_size}
                    metadata = await asyncio.to_thread(pack)
                    archive.replace(directory / 'avatar.zip')
                    self.write_state(directory, {'state': 'ready', 'message': '人物素材已制作，手机下载后检查推理兼容性', **metadata})
        except asyncio.CancelledError:
            self.write_state(directory, {'state': 'failed', 'message': '人物制作已取消'})
            raise
        except Exception as exc:
            # 只向客户端返回素材问题，不泄露服务器目录、命令或堆栈。
            message = str(exc) if isinstance(exc, ValueError) else '人物制作暂时失败，请重试'
            self.write_state(directory, {'state': 'failed', 'message': message})
        finally:
            self.jobs.pop(directory, None)

    async def delete(self, account: Path, profile_id: str):
        directory = self.directory(account, profile_id)
        task = self.jobs.get(directory)
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        if directory.exists():
            await asyncio.to_thread(shutil.rmtree, directory)

    async def close(self):
        tasks = list(self.jobs.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
