"""本地生成图片配文建议，最终文字仍可由用户修改。"""
from __future__ import annotations

import threading
from functools import lru_cache
from pathlib import Path

from PIL import Image


SCENES = [
    ("火锅", "一张火锅美食照片", "吃火锅啦~"),
    ("美食", "一张餐厅饭菜照片", "今天吃好啦~"),
    ("学习", "一张书籍学习照片", "读书时间~"),
    ("工作", "一张电脑工作照片", "认真一下~"),
    ("合照", "一张人物合照", "一起的时光~"),
    ("宠物", "一张宠物照片", "萌宠出镜~"),
    ("风景", "一张户外风景照片", "风景真好~"),
    ("街景", "一张城市街景照片", "走走看看~"),
    ("路线", "一张地图导航截图", "出发吧~"),
    ("聊天", "一张手机聊天截图", "聊天碎片~"),
    ("好物", "一张商品照片", "好物发现~"),
    ("动漫", "一张动画人物照片", "漫画时刻~"),
]
NEUTRAL_CAPTIONS = (
    "这一刻~", "随手记下~", "生活切片~", "今日小记~", "留住时光~",
    "一个片段~", "当下的我~", "好好收藏~", "日常一页~",
)
_LOCK = threading.Lock()


@lru_cache(maxsize=1)
def _classifier():
    from transformers import ChineseCLIPModel, ChineseCLIPProcessor
    name = "OFA-Sys/chinese-clip-vit-base-patch16"
    model = ChineseCLIPModel.from_pretrained(
        name, use_safetensors=True, local_files_only=True).eval()
    processor = ChineseCLIPProcessor.from_pretrained(name, local_files_only=True, use_fast=False)
    return model, processor


def suggest_captions(paths: list[Path]) -> dict:
    """只判断粗场景；置信度低时使用中性建议。"""
    try:
        import torch
        with _LOCK:
            model, processor = _classifier()
            suggestions = []
            for position, path in enumerate(paths):
                with Image.open(path) as image:
                    inputs = processor(text=[x[1] for x in SCENES],
                                       images=image.convert("RGB"),
                                       return_tensors="pt", padding=True)
                with torch.inference_mode():
                    scores = model(**inputs).logits_per_image.softmax(dim=-1)[0]
                index = int(scores.argmax())
                confidence = float(scores[index])
                scene, _, caption = SCENES[index]
                suggestions.append({"caption": caption if confidence >= .42 else NEUTRAL_CAPTIONS[position % len(NEUTRAL_CAPTIONS)],
                                    "scene": scene if confidence >= .42 else "未确定",
                                    "confidence": round(confidence, 3)})
        return {"model": "local-chinese-clip", "suggestions": suggestions}
    except (ImportError, OSError, ValueError, RuntimeError):
        return {"model": "fallback", "suggestions": [
            {"caption": NEUTRAL_CAPTIONS[position % len(NEUTRAL_CAPTIONS)],
             "scene": "未确定", "confidence": 0.0}
            for position, _ in enumerate(paths)]}
