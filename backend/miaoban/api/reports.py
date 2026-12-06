import asyncio
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import Depends, HTTPException
from fastapi.responses import Response

from miaoban.agents.report_docx import build_report_docx

from .schemas import ReportEditRequest, TextReportRequest


def register_reports(app, authorized, store, submit):
    @app.post("/api/v1/reports/generate", dependencies=[Depends(authorized)])
    async def report(recording_id: str, kind: str):
        return submit("report", {"recording_id": recording_id, "kind": kind})

    @app.get("/api/v1/reports", dependencies=[Depends(authorized)])
    async def reports(kind: str | None = None):
        return store.reports(kind)

    @app.get("/api/v1/reports/{report_id}", dependencies=[Depends(authorized)])
    async def get_report(report_id: str):
        value = store.report(report_id)
        if not value:
            raise HTTPException(404, "报告不存在")
        return value

    @app.get("/api/v1/reports/{report_id}/docx", dependencies=[Depends(authorized)])
    async def download_report_docx(report_id: str):
        value = store.report(report_id)
        if not value:
            raise HTTPException(404, "报告不存在")
        job_value = store.job(report_id)
        created_at = job_value.created_at if job_value else None
        content = await asyncio.to_thread(
            build_report_docx, value["data"], kind=value["kind"], created_at=created_at)
        safe_kind = {"meeting": "会议", "group": "组会", "medical": "就诊嘱托",
                     "class": "课堂", "memo": "语音备忘"}.get(value["kind"], "录音")
        filename = f"{safe_kind}报告-{report_id[:8]}.docx"
        from urllib.parse import quote
        disposition = f"attachment; filename=report-{report_id[:8]}.docx; filename*=UTF-8''{quote(filename)}"
        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": disposition, "Content-Length": str(len(content))},
        )

    @app.post("/api/v1/reports/from-text", dependencies=[Depends(authorized)])
    async def report_from_text(request: TextReportRequest):
        source_id = str(uuid4())
        store.add_memory(source_id, "transcript", request.transcript, source_id,
                         datetime.now(timezone.utc).isoformat())
        return submit("report_text", {"kind": request.kind, "recording_id": source_id,
                                      "transcript": request.transcript})

    @app.patch("/api/v1/reports/{report_id}", dependencies=[Depends(authorized)])
    async def edit_report(report_id: str, request: ReportEditRequest):
        value = store.report(report_id)
        if not value:
            raise HTTPException(404, "报告不存在")
        data = value["data"]
        data["title"] = request.title
        data["summary"] = request.summary
        data["edited_by_user"] = True
        store.save_report(report_id, value["kind"], value["recording_id"], data)
        return store.report(report_id)
