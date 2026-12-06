import hashlib
from pathlib import Path

from PIL import Image

from miaoban.agents.comic_art import compose_comic
from miaoban.agents.comic_captions import suggest_captions
from miaoban.agents.manager import BaseAgent


class ComicAgent(BaseAgent):
    """复用图像编辑与拼版流水线，生成物限制在当前存储目录。"""
    agent_id = "comic"
    capabilities = ("image_edit", "collage")
    prompt_file = "comic.md"

    async def execute(self, action, payload, context):
        if action == "edit":
            media = context.store.get_media(payload["media_id"])
            if not media or media["kind"] != "photo":
                raise ValueError("原始照片不存在")
            original = Path(media["path"])
            if not original.resolve().is_relative_to(context.settings.data_dir):
                raise ValueError("媒体路径超出存储目录")
            prompt = self.prompt() + "\n统一画风：" + payload["style"]
            digest = hashlib.sha256(original.read_bytes() + prompt.encode()).hexdigest()[:24]
            output = context.settings.data_dir / "generated" / f"{digest}.png"
            # 同一原图和提示词命中缓存时校验文件，再复用已生成结果。
            if output.exists():
                with Image.open(output) as cached:
                    cached.verify()
                return {"media_id": payload["media_id"], "path": str(output), "bytes": output.stat().st_size, "cached": True}
            result = await context.image.edit(original, prompt, output)
            return {"media_id": payload["media_id"], **result}
        if action == "collage":
            paths = [Path(item["path"]) for item in payload["edits"]]
            if not 1 <= len(paths) <= 9:
                raise ValueError("需要1到9张真实生成图片")
            captions = payload.get("captions")
            if captions is None:
                source_paths = [Path(context.store.get_media(item["media_id"])["path"])
                                for item in payload["edits"]]
                captions = [item["caption"] for item in suggest_captions(source_paths)["suggestions"]]
            output = context.settings.data_dir / "generated" / f"{context.job_id}-collage.jpg"
            return compose_comic(paths, captions, payload.get("layout", "auto"), output,
                                 payload.get("anchors"))
        raise ValueError("不支持的漫画动作")
