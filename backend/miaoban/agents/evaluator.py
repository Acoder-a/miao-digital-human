import json
from pathlib import Path

from PIL import Image

from miaoban.agents import Context, _local_report
from miaoban.models import ModelError
from miaoban.runtime.state import Step


class RepairableValidationError(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class ExecutionEvaluator:
    """逐步核对真实产物与来源，不额外调用模型做自我评价。"""

    def validate(self, step: Step, result: dict, context: Context, inputs=None) -> dict:
        """图像查文件和尺寸，报告查原文绑定，待办查待确认状态。"""
        if not isinstance(result, dict):
            if step.action in ("report", "compose_narrative"):
                raise RepairableValidationError("invalid_result_shape")
            raise ValueError("无效产物")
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
            source = inputs if inputs is not None else step.input
            if result.get("recording_id") != step.input["recording_id"]:
                raise ValueError("报告未与真实来源绑定")
            if not result.get("transcript") or source.get("transcript") != result["transcript"]:
                raise ValueError("报告缺少真实原文")
            keys = ["key_points", "decisions", "actions", "unknowns"]
            if step.input["kind"] == "medical":
                keys += ["doctor_instructions", "follow_up"]
            if (not all(isinstance(result.get(key), str) and result[key].strip() for key in ("title", "summary"))
                    or not all(isinstance(result.get(key), list) for key in keys)):
                raise RepairableValidationError("report_fields")
            if step.input["kind"] == "medical":
                from miaoban.agents import _sentences
                if any(not isinstance(value, str) or value not in _sentences(source["transcript"])
                       for key in ("doctor_instructions", "follow_up") for value in result[key]):
                    raise RepairableValidationError("medical_evidence")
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
        elif step.action == "plan_travel":
            if not isinstance(result.get("plan_id"), str) or result.get("state") != "completed":
                raise ValueError("旅行未完成")
            return {"check": "travel_plan"}
        elif step.agent_id == "chronicle":
            from miaoban.agents.chronicle import verify_chronicle
            return verify_chronicle(step.action, result, inputs or {}, context)
        elif step.action == "workspace_task":
            if not isinstance(result.get("summary"), str) or not result["summary"].strip():
                raise ValueError("工作区沙箱结果无效")
            return {"check": "sandbox_workspace", "engine": str(result.get("engine") or "unknown")}
        raise ValueError("缺少 Agent 步骤校验规则")

    async def repair(self, step, inputs, context):
        """Reformat a trusted artifact; never rerun ASR or paid image generation."""
        prompt = (Path(__file__).parents[1] / "prompts" / "reflector.md").read_text(encoding="utf-8")
        if step.action == "report":
            transcript = inputs["transcript"]
            kind = inputs["kind"]
            result = _local_report(kind, transcript)
            if kind != "medical" and context.settings.api_key and not context.settings.local_text_only:
                # Only offer existing excerpt choices; never accept new facts or free text.
                excerpts = result["evidence"][:12]
                try:
                    selection = await context.llm.json(context.settings.flash, prompt,
                        json.dumps({"excerpt_count": len(excerpts), "task": "choose_summary_indices"}),
                        max_tokens=75)
                    ids = selection.get("indices")
                    if (isinstance(ids, list) and 1 <= len(ids) <= len(excerpts)
                            and len(ids) == len(set(ids))
                            and all(type(i) is int and 0 <= i < len(excerpts) for i in ids)):
                        result["summary"] = "；".join(excerpts[i] for i in sorted(ids))
                except (ModelError, ValueError, TypeError):
                    pass
            return {**result, "recording_id": inputs["recording_id"], "transcript": transcript,
                    "segments": inputs.get("segments", [])}
        if step.action == "compose_narrative":
            from miaoban.agents.chronicle import grounded_narrative
            return {**grounded_narrative(inputs["sources"]), "title": inputs["title"]}
        raise ValueError("该产物不支持安全修复")
