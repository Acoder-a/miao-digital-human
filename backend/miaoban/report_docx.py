"""根据已保存的录音原文和摘要生成可核对的 Word 报告。"""

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt


KIND_LABELS = {
    "meeting": "会议录音报告",
    "group": "组会录音报告",
    "medical": "就诊嘱托报告",
    "class": "课堂录音报告",
    "memo": "语音备忘报告",
}


def _text_items(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


_CN_NUMERALS = ["一", "二", "三", "四", "五", "六", "七", "八", "九", "十",
                "十一", "十二", "十三", "十四", "十五", "十六", "十七", "十八"]


def _cn(n: int) -> str:
    return _CN_NUMERALS[n - 1] if 1 <= n <= len(_CN_NUMERALS) else str(n)


def _set_run_font(run, *, chinese: str = "宋体", western: str = "Times New Roman",
                  size: int = 12, bold: bool = False) -> None:
    run.font.name = western
    run.font.size = Pt(size)
    run.font.bold = bold
    fonts = run._element.get_or_add_rPr().get_or_add_rFonts()
    fonts.set(qn("w:ascii"), western)
    fonts.set(qn("w:hAnsi"), western)
    fonts.set(qn("w:eastAsia"), chinese)


def _body_paragraph(document: Document, text: str, *, indent: bool = True):
    paragraph = document.add_paragraph()
    fmt = paragraph.paragraph_format
    fmt.first_line_indent = Pt(24) if indent else None
    fmt.line_spacing = 1.5
    fmt.space_after = Pt(0)
    _set_run_font(paragraph.add_run(text), size=12)
    return paragraph


def _heading(document: Document, text: str):
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(10)
    paragraph.paragraph_format.space_after = Pt(4)
    paragraph.paragraph_format.keep_with_next = True
    _set_run_font(paragraph.add_run(text), chinese="黑体", size=14, bold=True)
    return paragraph


def _section(document: Document, title: str, values: Iterable[str]) -> None:
    items = [item.strip() for item in values if item and item.strip()]
    if not items:
        return
    _heading(document, title)
    for item in items:
        _body_paragraph(document, item)


def _timestamp(seconds: Any) -> str:
    try:
        value = max(0, int(float(seconds)))
    except (TypeError, ValueError):
        value = 0
    return f"{value // 60:02d}:{value % 60:02d}"


def build_report_docx(report: dict[str, Any], *, kind: str,
                      created_at: datetime | None = None) -> bytes:
    """只使用已保存报告与转写内容，输出完整的 docx 文件。"""
    document = Document()
    section = document.sections[0]
    section.top_margin = Cm(2.54)
    section.bottom_margin = Cm(2.54)
    section.left_margin = Cm(2.8)
    section.right_margin = Cm(2.8)

    normal = document.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(12)
    normal._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "宋体")
    normal.paragraph_format.first_line_indent = Pt(24)
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.space_after = Pt(0)

    title_text = str(report.get("title") or KIND_LABELS.get(kind, "录音整理报告")).strip()
    title = document.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.space_after = Pt(12)
    _set_run_font(title.add_run(title_text), chinese="黑体", size=22, bold=True)

    created = created_at or datetime.now()
    if created.tzinfo is not None:
        created = created.astimezone(ZoneInfo("Asia/Shanghai"))
    meta = document.add_paragraph()
    meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    meta.paragraph_format.space_after = Pt(14)
    _set_run_font(
        meta.add_run(f"类型：{KIND_LABELS.get(kind, '录音报告')}　生成时间：{created:%Y-%m-%d %H:%M}"),
        size=10,
    )

    def _numbered_section(idx: int, title: str, items: Any) -> int:
        rendered = _text_items(items)
        if not rendered:
            return idx
        _heading(document, f"{_cn(idx)}、{title}")
        for item in rendered:
            _body_paragraph(document, item)
        return idx + 1

    idx = 1
    summary = str(report.get("summary") or "").strip()
    if summary:
        _heading(document, f"{_cn(idx)}、内容摘要")
        _body_paragraph(document, summary)
        idx += 1

    # 优先使用按内容生成的章节，让组会和就诊报告各有合适标题。
    sections = report.get("sections")
    if isinstance(sections, list) and sections:
        for sec in sections:
            if not isinstance(sec, dict):
                continue
            title = str(sec.get("title") or "").strip()
            if not title:
                continue
            bullets = _text_items(sec.get("bullets"))
            if not bullets:
                continue
            _heading(document, f"{_cn(idx)}、{title}")
            idx += 1
            for bullet in bullets:
                _body_paragraph(document, bullet)
    else:
        # 旧报告没有动态章节时沿用固定版式。
        idx = _numbered_section(idx, "重要内容", report.get("key_points"))
        if kind == "medical":
            idx = _numbered_section(idx, "医生嘱托与注意事项", report.get("doctor_instructions"))
            idx = _numbered_section(idx, "检查与复诊事项", report.get("follow_up"))
            idx = _numbered_section(idx, "需进一步确认", report.get("unknowns"))
            idx = _numbered_section(idx, "原文重点证据", report.get("evidence"))
        else:
            idx = _numbered_section(idx, "决定与结论", report.get("decisions"))
            idx = _numbered_section(idx, "待办事项", report.get("actions"))
            idx = _numbered_section(idx, "需进一步确认", report.get("unknowns"))
            idx = _numbered_section(idx, "原文重点证据", report.get("evidence"))

    transcript_heading = f"{_cn(idx)}、录音完整原文"
    # 完整原文单独分页，便于核对摘要且避免孤行。
    document.add_page_break()
    _heading(document, transcript_heading)
    segments = report.get("segments")
    usable_segments = [] if not isinstance(segments, list) else [
        segment for segment in segments
        if isinstance(segment, dict) and str(segment.get("text") or "").strip()
    ]
    # 时间戳片段若不完整，就使用已保存的完整原文。
    complete_transcript = str(report.get("transcript") or "").strip()
    if usable_segments and "".join(str(s["text"]).strip() for s in usable_segments) == complete_transcript:
        for segment in usable_segments:
            text = str(segment.get("text") or "").strip()
            start, end = _timestamp(segment.get("start")), _timestamp(segment.get("end"))
            _body_paragraph(document, f"[{start}–{end}] {text}")
    else:
        _body_paragraph(document, complete_transcript or "未保存可供核对的录音原文。")

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_run_font(footer.add_run("喵伴 · 随行　AI 整理内容请结合录音原文核对"), size=9)
    run = footer.add_run("　第 ")
    _set_run_font(run, size=9)
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    run._r.addnext(field)
    _set_run_font(footer.add_run(" 页"), size=9)

    document.core_properties.title = title_text
    document.core_properties.subject = KIND_LABELS.get(kind, "录音整理报告")
    document.core_properties.author = "喵伴 · 随行"
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()
