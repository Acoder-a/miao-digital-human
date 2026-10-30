"""从官方 Lite APK 提取模型并校验上游哈希；不提取示例人物或原生库。"""
from __future__ import annotations

import argparse
import hashlib
import json
import lzma
from pathlib import Path
import shutil
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def digest(path: Path) -> str:
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def extract(apk: Path, destination: Path) -> dict:
    if destination.exists():
        raise ValueError('输出目录已存在，请保留现有版本并指定新目录')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as work:
        payload = Path(work) / 'payload'
        payload.mkdir()
        with zipfile.ZipFile(apk) as archive:
            prefix = 'assets/bundled/payload/'
            for entry in archive.infolist():
                if not entry.filename.startswith(prefix) or entry.is_dir():
                    continue
                relative = entry.filename[len(prefix):]
                if relative.endswith('.xz'):
                    relative = relative[:-3]
                output = (payload / relative).resolve()
                if not output.is_relative_to(payload.resolve()):
                    raise ValueError('模型归档包含不安全的路径')
                output.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(entry) as compressed, output.open('wb') as target:
                    if entry.filename.endswith('.xz'):
                        with lzma.LZMAFile(compressed) as source:
                            shutil.copyfileobj(source, target)
                    else:
                        shutil.copyfileobj(compressed, target)
        config = json.loads((payload / 'phone_config.json').read_text('utf-8'))
        checked = set()
        for component in ('hubert', 'audio1', 'audio10', 'face', 'generator'):
            item = config[component]
            for name, expected in item['sha256'].items():
                path = (payload / item['path']).parent / name
                if not path.resolve().is_relative_to(payload.resolve()) or digest(path) != expected:
                    raise ValueError(f'上游模型完整性校验失败：{component}/{name}')
                checked.add(str(path.relative_to(payload)).replace('\\', '/'))
        shutil.copyfile(ROOT / 'third_party/nanoavatar/LICENSE', payload / 'NanoAvatar-LICENSE.txt')
        (payload / 'ATTRIBUTION.txt').write_text(
            'NanoAvatar by wpydcr — https://github.com/wpydcr/NanoAvatar\n'
            'Official Lite v1.0.2-20261014 model payload, extracted without weight modifications.\n'
            'Lip-sync weights: CC BY-NC 4.0 (noncommercial); HuBERT: upstream MIT.\n'
            'See NanoAvatar-LICENSE.txt. User avatar materials are not included.\n', encoding='utf-8')
        package = Path(work) / 'models.zip'
        with zipfile.ZipFile(package, 'w', zipfile.ZIP_STORED) as archive:
            for path in sorted(payload.rglob('*')):
                if path.is_file():
                    archive.write(path, path.relative_to(payload).as_posix())
        manifest = {
            'version': 'nanoavatar-lite-1.0.2', 'sha256': digest(package),
            'bytes': package.stat().st_size, 'apk_sha256': digest(apk),
            'mouth_stride': 2, 'target_htp_arch': config['target_htp_arch'],
            'target_qnn_soc_enum': config['target_qnn_soc_enum'],
            'verified_model_files': sorted(checked), 'license': 'CC-BY-NC-4.0',
        }
        (Path(work) / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
        destination.mkdir()
        shutil.move(str(payload), destination / 'payload')
        shutil.move(str(package), destination / 'models.zip')
        shutil.copyfile(Path(work) / 'manifest.json', destination / 'manifest.json')
        return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('apk', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    print(json.dumps(extract(args.apk, args.destination), indent=2))
