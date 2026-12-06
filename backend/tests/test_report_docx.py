from io import BytesIO

from docx import Document
from docx.oxml.ns import qn
from fastapi.testclient import TestClient

from miaoban.api import create_app
from miaoban.infra.config import Settings
from miaoban.agents.report_docx import build_report_docx
from miaoban.agents import _local_report


def _settings(root):
    return Settings("https://api.qnaigc.com/v1", "test-key", "local-token", root,
                    "qwen/qwen3.7-flash", "qwen/qwen3.7-plus",
                    "bytedance/doubao-seedream-5.0-flash")


def _sample():
    return {
        "title": "门诊复诊记录",
        "summary": "医生建议按时休息，并在两周后复查。",
        "key_points": ["本次沟通围绕恢复情况展开。"],
        "doctor_instructions": ["医生建议按时休息。"],
        "follow_up": ["两周后复查。"],
        "unknowns": ["录音中没有明确提到药物剂量。"],
        "evidence": ["按时休息，两周后再来复查。"],
        "transcript": "您好。最近恢复得不错，建议按时休息，两周后再来复查。",
        "segments": [
            {"start": 0.0, "end": 2.0, "text": "您好。"},
            {"start": 2.0, "end": 8.5,
             "text": "最近恢复得不错，建议按时休息，两周后再来复查。"},
        ],
    }


def test_docx_contains_full_source_and_required_body_format():
    document = Document(BytesIO(build_report_docx(_sample(), kind="medical")))
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    assert "医生嘱托与注意事项" in text
    assert "两周后再来复查" in text
    assert "录音完整原文" in text
    source = next(p for p in document.paragraphs if "最近恢复得不错" in p.text)
    assert round(source.paragraph_format.first_line_indent.pt) == 24
    assert source.paragraph_format.line_spacing == 1.5
    run = source.runs[0]
    assert run.font.size.pt == 12
    fonts = run._element.rPr.rFonts
    assert fonts.get(qn("w:eastAsia")) == "宋体"
    assert fonts.get(qn("w:ascii")) == "Times New Roman"


def test_authenticated_docx_download_endpoint(tmp_path):
    app = create_app(_settings(tmp_path))
    headers = {"X-Miaoban-Token": "local-token"}
    with TestClient(app) as client:
        app.state.store.save_report("report-12345678", "medical", "recording-1", _sample())
        denied = client.get("/api/v1/reports/report-12345678/docx")
        assert denied.status_code == 401
        response = client.get("/api/v1/reports/report-12345678/docx", headers=headers)
        assert response.status_code == 200, response.text
        assert response.content[:2] == b"PK"
        assert response.headers["content-type"].startswith(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        assert "attachment" in response.headers["content-disposition"]


def test_medical_report_extracts_only_grounded_instructions():
    transcript = "医生建议饭后服药，注意休息。两周后复诊并复查血常规。录音没有提到剂量。"
    report = _local_report("medical", transcript)
    assert report["doctor_instructions"] == ["医生建议饭后服药，注意休息"]
    assert report["follow_up"] == ["两周后复诊并复查血常规"]
    assert all(item in transcript for item in report["doctor_instructions"] + report["follow_up"])
