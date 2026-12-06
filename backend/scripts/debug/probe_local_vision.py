"""Check cached Chinese CLIP against a user-selected comic photo."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import os
from pathlib import Path

import torch
from PIL import Image
from transformers import ChineseCLIPModel, ChineseCLIPProcessor

from miaoban.infra.config import Settings
from miaoban.infra.store import Store


for line in (Path(__file__).resolve().parents[2] / ".env").read_text(encoding="utf-8").splitlines():
    if line and not line.startswith("#") and "=" in line:
        name, value = line.split("=", 1)
        os.environ[name] = value
settings = Settings.from_env()
store = Store(settings.data_dir / "miaoban.db")
job = next(j for j in store.jobs() if j.kind == "comic" and j.state == "failed" and len(j.steps) > 10)
media_ids = [s.input["media_id"] for s in job.steps if s.action == "inspect_image"]
labels = ["一张火锅美食照片", "一张餐厅饭菜照片", "一张书籍学习照片", "一张电脑工作照片",
          "一张人物合照", "一张宠物照片", "一张户外风景照片", "一张街景照片",
          "一张地图导航截图", "一张手机聊天截图", "一张商品照片", "一张动画人物照片"]
model = ChineseCLIPModel.from_pretrained("OFA-Sys/chinese-clip-vit-base-patch16", use_safetensors=True, local_files_only=True)
processor = ChineseCLIPProcessor.from_pretrained("OFA-Sys/chinese-clip-vit-base-patch16", local_files_only=True)
for index, media_id in enumerate(media_ids):
    path = Path(store.get_media(media_id)["path"])
    with Image.open(path) as image:
        inputs = processor(text=labels, images=image.convert("RGB"), return_tensors="pt", padding=True)
    with torch.inference_mode():
        values = model(**inputs).logits_per_image.softmax(dim=-1)[0]
    top = torch.topk(values, 1)
    print(index + 1, labels[int(top.indices[0])].encode('unicode_escape').decode(), round(float(top.values[0]), 3))
