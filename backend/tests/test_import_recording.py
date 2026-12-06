"""用真实 WAV 容器时长检查导入音频的一小时边界。"""
from io import BytesIO
import wave

import pytest
from fastapi.testclient import TestClient

from miaoban.api import create_app
from miaoban.infra.config import Settings


@pytest.mark.parametrize("seconds,expected", [(3599, 200), (3600, 200), (3601, 422)])
def test_import_duration_and_failed_upload_cleanup(tmp_path, seconds, expected):
    # 低采样率让元数据测试保持轻量；解码另由 ASR 测试覆盖。这里使用完整 WAV，非模拟媒体探测。
    content = BytesIO()
    with wave.open(content, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8)
        audio.writeframes(b"\0\0" * (8 * seconds))
    settings = Settings("https://api.qnaigc.com/v1", "test-key", "local-token", tmp_path,
                        "qwen/qwen3.7-flash", "qwen/qwen3.7-plus",
                        "bytedance/doubao-seedream-5.0-flash")
    with TestClient(create_app(settings)) as client:
        response = client.post("/api/v1/recordings", headers={"X-Miaoban-Token": "local-token"},
                               files={"audio": ("imported.wav", content.getvalue(), "audio/wav")},
                               data={"mode": "meeting"})
        assert response.status_code == expected, response.text
        if expected == 422:
            assert "1小时" in response.json()["error"]["message"]
            assert not list(tmp_path.rglob("uploads/recording/*.wav"))
