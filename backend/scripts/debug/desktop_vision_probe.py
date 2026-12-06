"""只使用合成视频帧，仅打印模型、状态和代码，不输出凭据。"""
import base64
import io
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit
import httpx
from PIL import Image
sys.path.insert(0, "/opt/miaoban/backend")
from miaoban.infra.config import Settings
for line in Path("/etc/miaoban.env").read_text().splitlines():
    if line and not line.startswith("#") and "=" in line:
        name, value = line.split("=", 1); os.environ[name] = value.strip().strip('"').strip("'")
s = Settings.from_env(); endpoint = urlsplit(s.image_endpoint)
out = io.BytesIO(); Image.new("RGB", (80, 80), "red").save(out, "JPEG")
with httpx.Client(timeout=35, trust_env=False) as client:
    for model in [os.getenv("MIAOBAN_COMPANION_VISION_MODEL", "qwen3-vl-flash"), "qwen3-vl-plus", "qwen-vl-plus"]:
        response = client.post(f"{endpoint.scheme}://{endpoint.netloc}/compatible-mode/v1/chat/completions",
            headers={"Authorization": "Bearer " + s.image_api_key},
            json={"model": model, "messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()}}, {"type": "text", "text": "请只回答画面的颜色。"}]}], "max_tokens": 30})
        data = response.json()
        print(json.dumps({"model": model, "status": response.status_code, "code": (data.get("error") or {}).get("code") or data.get("code"), "reply": data.get("choices", [{}])[0].get("message", {}).get("content")}, ensure_ascii=False), flush=True)
        if response.status_code == 200: break
