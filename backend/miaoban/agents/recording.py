import json
import re
from pathlib import Path
from typing import Any

from miaoban.agents.manager import BaseAgent, Context
from miaoban.models import ModelError


def _sentences(text: str) -> list[str]:
    """从转写原文切句；后续摘要只使用原文中出现的内容。"""
    strip_chars = " ，,。；;！？!?\n\t"
    return [item.strip(strip_chars) for item in
            re.split(r"(?<=[。！？!?；;])|\n+", text) if item.strip(strip_chars)]


def _local_report(kind: str, transcript: str) -> dict[str, Any]:
    """文本模型不可用时，从完整转写中提取可追溯的要点。"""
    labels = {"meeting": "会议录音", "group": "组会录音", "medical": "就诊录音",
              "class": "课堂录音", "memo": "语音备忘"}
    sentences = _sentences(transcript)
    # 分桶覆盖整段录音，再补充高权重要点，避免长录音只总结开头。
    markers = ("决定", "确定", "结论", "需要", "必须", "安排", "完成", "提交",
               "建议", "注意", "用药", "复查", "复诊", "检查", "时间", "日期")
    count = min(12, len(sentences))
    representative: set[int] = set()
    for bucket in range(count):
        start = bucket * len(sentences) // count
        end = (bucket + 1) * len(sentences) // count
        representative.add(max(range(start, end), key=lambda i: (
            sum(3 for marker in markers if marker in sentences[i])
            + min(len(sentences[i]), 100) / 100,
            -i,
        )))
    ranked = sorted(range(len(sentences)), key=lambda i: (
        -sum(3 for marker in markers if marker in sentences[i]), i))
    selected = set(representative)
    selected.update(ranked[:max(0, 24 - len(selected))])
    points = [sentences[i] for i in sorted(selected)]
    decisions = [item for item in sentences if any(
        marker in item for marker in ("决定", "确定", "结论", "同意", "通过"))][:24]
    actions = [item for item in sentences if any(
        marker in item for marker in ("需要", "要", "记得", "安排", "完成", "提交", "联系"))][:30]
    doctor_instructions = [item for item in sentences if any(
        marker in item for marker in (
            "医生", "建议", "注意", "用药", "服药", "剂量", "忌口", "休息",
            "观察", "如果", "不能", "不要", "少吃", "多喝", "保持",
        ))][:30] if kind == "medical" else []
    follow_up = [item for item in sentences if any(
        marker in item for marker in (
            "检查", "化验", "复查", "复诊", "门诊", "住院", "随访", "再来",
        ))][:24] if kind == "medical" else []
    summary = "；".join(sentences[i] for i in sorted(representative)) if sentences else "未识别到可整理内容"
    uncertainty_markers = ("没有提到", "未提到", "不清楚", "无法确认", "不能确认", "不知道")
    unknowns = [item for item in sentences if any(
        marker in item for marker in uncertainty_markers)][:24]
    def affirmative(items: list[str]) -> list[str]:
        return [item for item in items if not any(
            marker in item for marker in uncertainty_markers)]
    doctor_instructions = affirmative(doctor_instructions)
    follow_up = affirmative(follow_up)
    sections: list[dict[str, Any]] = []
    if points:
        sections.append({"title": "重要内容", "bullets": points})
    if decisions:
        sections.append({"title": "决定与结论", "bullets": decisions})
    if actions:
        sections.append({"title": "待办事项", "bullets": actions})
    if kind == "medical" and doctor_instructions:
        sections.append({"title": "医生嘱托与注意事项", "bullets": doctor_instructions})
    if kind == "medical" and follow_up:
        sections.append({"title": "检查与复诊事项", "bullets": follow_up})
    if unknowns:
        sections.append({"title": "需进一步确认", "bullets": unknowns})
    return {
        "title": labels.get(kind, "录音整理"),
        "summary": summary,
        "key_points": points,
        "decisions": decisions,
        "actions": actions,
        "doctor_instructions": doctor_instructions,
        "follow_up": follow_up,
        "unknowns": unknowns if sentences else ["录音内容无法确认"],
        "evidence": [sentences[i] for i in sorted(representative)],
        "sections": sections,
        "generation_mode": "local_source_grounded",
    }


def _transcript_chunks(transcript: str, limit: int = 16000) -> list[str]:
    """按字符顺序切分原文，限制单次模型输入而不遗漏末尾内容。"""
    return [transcript[i:i + limit] for i in range(0, len(transcript), limit)]


async def _model_report(kind: str, transcript: str, context: "Context", prompt: str) -> dict[str, Any]:
    """逐段生成报告并合并条目；每段只能引用自己的转写内容。"""
    chunks = _transcript_chunks(transcript)
    parts = []
    for index, chunk in enumerate(chunks, 1):
        # 明确告知段号和总长度，让模型按本段篇幅提取要点。
        part_prompt = (
            f"{prompt}\n\n[分段整理指令] 以下是完整录音转写的第 {index} 段，共 {len(chunks)} 段"
            f"（整段转写约 {len(transcript)} 字）。请只依据本段内容整理，提取本段中"
            f"**所有**重要的要点、决定、待办、就诊事项与不确定项；不要只写开头几句，"
            f"也不要编造其他段落。条目数量应与本段篇幅成比例，本段越长条目越多；"
            f"若某字段在本段确实无对应内容则为空数组。"
        )
        parts.append(await context.llm.json(
            context.settings.plus, part_prompt,
            json.dumps({"kind": kind, "part": index, "total_parts": len(chunks),
                        "transcript": chunk}, ensure_ascii=False),
            max_tokens=6144))
    if len(parts) == 1:
        return parts[0]
    merged: dict[str, Any] = {
        "title": parts[0].get("title") or "录音整理报告",
        "summary": "\n".join(
            f"（第{i}段）{str(part.get('summary') or '').strip()}"
            for i, part in enumerate(parts, 1)
            if str(part.get("summary") or "").strip()),
        "generation_mode": "model_chunked",
    }
    seen_sections: set[tuple[str, int]] = set()
    sections: list[dict[str, Any]] = []
    for part in parts:
        for sec in part.get("sections", []):
            if not isinstance(sec, dict):
                continue
            title = str(sec.get("title") or "").strip()
            if not title:
                continue
            bullets = [str(b).strip() for b in sec.get("bullets", []) if str(b).strip()]
            key = (title, len(bullets))
            if key in seen_sections:
                continue
            seen_sections.add(key)
            sections.append({"title": title, "bullets": bullets})
    merged["sections"] = sections
    for field in ("key_points", "decisions", "actions", "doctor_instructions",
                  "follow_up", "unknowns", "evidence"):
        seen: set[str] = set()
        items = []
        for part in parts:
            for value in part.get(field, []):
                if isinstance(value, str) and value.strip() and value.strip() not in seen:
                    seen.add(value.strip())
                    items.append(value.strip())
        merged[field] = items
    return merged


class RecordingAgent(BaseAgent):
    """先转写真实录音，再生成包含原文及重要内容的报告。"""
    agent_id = "recording"
    capabilities = ("transcribe", "report")
    prompt_file = "recording.md"

    async def execute(self, action, payload, context):
        if action == "transcribe":
            media = context.store.get_media(payload["recording_id"])
            if not media or media["kind"] != "recording":
                raise ValueError("录音不存在")
            return await context.audio.transcribe(Path(media["path"]))
        if action == "report":
            # 无真实转写时拒绝生成，避免模型凭空补出会议或医嘱。
            transcript = payload.get("transcript")
            if not transcript:
                raise ModelError("缺少真实转写，不能生成报告")
            if context.settings.local_text_only or payload["kind"] == "medical":
                data = _local_report(payload["kind"], transcript)
            else:
                try:
                    data = await _model_report(payload["kind"], transcript,
                                               context, self.prompt())
                except ModelError:
                    data = _local_report(payload["kind"], transcript)
            data["recording_id"] = payload["recording_id"]
            data["transcript"] = transcript
            data["segments"] = payload.get("segments", [])
            if payload["kind"] == "medical":
                # 医疗段落缺失时从原文回填，不推断原文没有的医嘱。
                grounded = _local_report("medical", transcript)
                if not data.get("doctor_instructions"):
                    data["doctor_instructions"] = grounded["doctor_instructions"]
                if not data.get("follow_up"):
                    data["follow_up"] = grounded["follow_up"]
            return data
        raise ValueError("不支持的录音动作")
