from pathlib import Path

from PIL import Image

from .agents import Context
from .schemas import Step


class ExecutionEvaluator:
    """逐步核对真实产物与来源，不额外调用模型做自我评价。"""

    def validate(self, step: Step, result: dict, context: Context) -> dict:
        """图像查文件和尺寸，报告查原文绑定，待办查待确认状态。"""
        if step.action in ("edit", "collage"):
            raw = result.get("path")
            if not isinstance(raw, str):
                raise ValueError("图像步骤没有输出文件")
            path = Path(raw).resolve()
            if not path.is_relative_to(context.settings.data_dir) or not path.is_file() or path.stat().st_size == 0:
                raise ValueError("生成图片不存在或越界")
            with Image.open(path) as image:
                dimensions = image.size
                image.verify()
            if step.action == "collage" and (dimensions != (1440, 1440) or
                    (result.get("width"), result.get("height")) != dimensions):
                raise ValueError("漫画成图尺寸不正确")
            return {"check": "image_file", "width": dimensions[0],
                    "height": dimensions[1], "bytes": path.stat().st_size}
        elif step.action == "inspect_image":
            if result.get("media_id") != step.input.get("media_id") or not all(
                    isinstance(result.get(key), int) and result[key] > 0
                    for key in ("width", "height")):
                raise ValueError("照片检查结果无效")
            return {"check": "source_image", "width": result["width"],
                    "height": result["height"]}
        elif step.action == "transcribe":
            transcript = result.get("transcript")
            if not isinstance(transcript, str) or not transcript.strip():
                raise ValueError("录音未识别到可整理的原文")
            return {"check": "transcript", "characters": len(transcript),
                    "segments": len(result.get("segments") or [])}
        elif step.action == "report":
            saved = context.store.report(context.job_id)
            if not saved or saved["recording_id"] != step.input["recording_id"]:
                raise ValueError("报告未与真实来源绑定")
            if not result.get("transcript") or saved["data"].get("transcript") != result["transcript"]:
                raise ValueError("报告缺少真实原文")
            return {"check": "source_bound_report",
                    "transcript_characters": len(result["transcript"]),
                    "summary_characters": len(str(result.get("summary") or ""))}
        elif step.action == "extract":
            if not isinstance(result.get("tasks"), list):
                raise ValueError("任务抽取结果格式无效")
            for task in result["tasks"]:
                if task.get("status") != "pending_confirmation" or not context.store.suggestion(task["id"]):
                    raise ValueError("模型任务未经确认或未保存")
            return {"check": "pending_user_confirmation", "suggestions": len(result["tasks"])}
        elif step.action == "search":
            if not isinstance(result.get("sources"), list):
                raise ValueError("记忆结果缺少来源列表")
            return {"check": "sourced_memory", "sources": len(result["sources"])}
        elif step.action == "event":
            if not isinstance(result.get("expression_id"), str):
                raise ValueError("表情事件结果无效")
            return {"check": "expression_event", "expression_id": result["expression_id"]}
        raise ValueError("缺少 Agent 步骤校验规则")
