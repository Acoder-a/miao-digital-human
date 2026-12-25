"""大肥鱼日常说话 RVC 模型（HermitST/dafeiyu-rvc Speech v1, 48k / RMVPE / ContentVec）本地 GPU 推理封装。

归属与许可：YinZilu / 尹紫鹭幻想社（CC BY-NC 4.0），权重与索引来自
https://github.com/HermitST/dafeiyu-rvc (v1.0.0 dafeiyu-rvc-speech-v1)。
"""
from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path
import sys
import threading

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_APPLIO_DIR = _PROJECT_ROOT / "third_party" / "applio"
_MODEL_DIR = (
    _PROJECT_ROOT
    / "third_party"
    / "feiyu_voice"
    / "server"
    / "models"
    / "dafeiyu-rvc-speech-v1"
)
_MODEL_PTH = _MODEL_DIR / "dafeiyu-speech-rvc-v1.pth"
_MODEL_INDEX = _MODEL_DIR / "dafeiyu-speech-rvc-v1.index"
_ASCII_INDEX = Path("D:/miaoban-toolchain/rvc/dafeiyu-speech-rvc-v1.index")


def _effective_index_path() -> Path:
    """FAISS C++ FileIOReader 在 Windows 下不支持含中文的路径，优先使用 ASCII 路径副本。"""
    if _ASCII_INDEX.is_file():
        return _ASCII_INDEX
    return _MODEL_INDEX


class DafeiyuRvcConverter:
    """单例缓存 Applio VoiceConverter（RTX 3060 CUDA），把 Kokoro 基础女声转为大肥鱼日常说话声线。"""

    _instance: "DafeiyuRvcConverter | None" = None
    _init_lock = threading.Lock()

    def __init__(self):
        self._vc = None
        self._convert_lock = threading.Lock()

    @classmethod
    def shared(cls) -> "DafeiyuRvcConverter":
        if cls._instance is None:
            with cls._init_lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def ready(self) -> bool:
        rmvpe = _APPLIO_DIR / "rvc" / "models" / "predictors" / "rmvpe.pt"
        cv_bin = _APPLIO_DIR / "rvc" / "models" / "embedders" / "contentvec" / "pytorch_model.bin"
        return (
            _APPLIO_DIR.is_dir()
            and _MODEL_PTH.is_file()
            and _MODEL_INDEX.is_file()
            and rmvpe.is_file()
            and cv_bin.is_file()
        )

    def _ensure_vc(self):
        if self._vc is not None:
            return self._vc
        applio_str = str(_APPLIO_DIR.resolve())
        if applio_str not in sys.path:
            sys.path.insert(0, applio_str)
        prev_cwd = os.getcwd()
        try:
            os.chdir(applio_str)
            from rvc.infer.infer import VoiceConverter  # type: ignore

            self._vc = VoiceConverter()
            return self._vc
        finally:
            os.chdir(prev_cwd)

    def _convert_sync(self, input_wav: Path, output_wav: Path) -> bool:
        src = input_wav.resolve()
        dst = output_wav.resolve()
        if not self.ready() or not src.is_file():
            return False
        with self._convert_lock:
            applio_str = str(_APPLIO_DIR.resolve())
            prev_cwd = os.getcwd()
            try:
                os.chdir(applio_str)
                vc = self._ensure_vc()
                dst.parent.mkdir(parents=True, exist_ok=True)
                vc.convert_audio(
                    audio_input_path=str(src),
                    audio_output_path=str(dst),
                    model_path=str(_MODEL_PTH.resolve()),
                    index_path=str(_effective_index_path().resolve()),
                    pitch=int(os.getenv("DAFEIYU_RVC_PITCH", "0")),
                    f0_method="rmvpe",
                    index_rate=float(os.getenv("DAFEIYU_RVC_INDEX_RATE", "0.25")),
                    volume_envelope=float(os.getenv("DAFEIYU_RVC_VOLUME_ENVELOPE", "0.5")),
                    protect=float(os.getenv("DAFEIYU_RVC_PROTECT", "0.33")),
                    embedder_model="contentvec",
                    export_format="WAV",
                    sid=0,
                )
                return dst.is_file() and dst.stat().st_size > 44
            except Exception as exc:
                logger.warning("dafeiyu-rvc conversion failed: %s", exc)
                return False
            finally:
                os.chdir(prev_cwd)

    async def convert(self, input_wav: Path, output_wav: Path) -> bool:
        return await asyncio.to_thread(self._convert_sync, input_wav, output_wav)

    def _warmup_sync(self) -> bool:
        if not self.ready():
            return False
        with self._convert_lock:
            applio_str = str(_APPLIO_DIR.resolve())
            prev_cwd = os.getcwd()
            try:
                os.chdir(applio_str)
                vc = self._ensure_vc()
                vc.get_vc(str(_MODEL_PTH.resolve()), 0, None, "auto")
                if not vc.hubert_model:
                    vc.load_hubert("contentvec", None)
                return True
            except Exception as exc:
                logger.warning("dafeiyu-rvc warmup skipped: %s", exc)
                return False
            finally:
                os.chdir(prev_cwd)

    async def warmup(self) -> bool:
        return await asyncio.to_thread(self._warmup_sync)
