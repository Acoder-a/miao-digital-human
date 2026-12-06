import asyncio
import io
from importlib import import_module
import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from miaoban.api import create_app
from miaoban.realtime.companion import CompanionChat
from miaoban.infra.config import Settings
from miaoban.models import ImageClient
from miaoban.runtime.state import JobState


HEADERS = {"X-Miaoban-Token": "offline-test-token"}
JOBS = "/api/v1/agent/jobs"


def app_for(path, transport=None, *, local_text=True):
    return create_app(Settings("https://offline.invalid/v1", "" if local_text else "mock",
        "offline-test-token", path, "flash", "plus", "image", local_text_only=local_text), transport)


@pytest.fixture(autouse=True)
def offline_discovery(monkeypatch):
    monkeypatch.setattr(import_module("miaoban.api.app"), "start_discovery", lambda _: None)


def photos(client, count, headers=HEADERS):
    ids = []
    for i in range(count):
        png = io.BytesIO()
        Image.new("RGB", (64, 64), (i * 32, 25, 128)).save(png, "PNG")
        response = client.post("/api/v1/media/photos", headers=headers,
                               files={"image": ("synthetic.png", png.getvalue(), "image/png")})
        assert response.status_code == 200
        ids.append(response.json()["id"])
    return ids


def wait_for(client, job_id, states, headers=HEADERS):
    until = time.monotonic() + 20
    while time.monotonic() < until:
        response = client.get(f"{JOBS}/{job_id}", headers=headers)
        assert response.status_code == 200
        job = response.json()
        if job["state"] in states:
            return job
        time.sleep(.025)
    pytest.fail(f"任务没有到达 {states}; last_state={job['state']}")


def edit_stub(calls, *, fail=None):
    async def edit(self, original, prompt, output):
        with Image.open(original) as src:
            key = src.getpixel((0, 0))[0]
        calls.append(key)
        if fail is not None and key == fail:
            await asyncio.sleep(.15)
            raise RuntimeError("sensitive_provider_detail_never_emit")
        await asyncio.sleep(.02)
        output.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (64, 64), (key, 25, 128)).save(output)
        return {"path": str(output), "bytes": output.stat().st_size}
    return edit


def test_native_interrupt_approval_reject_and_send(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(ImageClient, "edit", edit_stub(called))
    with TestClient(app_for(tmp_path)) as client:
        ids = photos(client, 4)
        response = client.post("/api/v1/comics/generate", headers=HEADERS, json=ids)
        job_id = response.json()["id"]
        paused = wait_for(client, job_id, {"waiting_confirmation"})
        assert paused["interrupt"] == {"reason": "image_generation", "image_count": 4,
                                       "estimated_cny": None}
        assert called == []
        assert client.post(f"{JOBS}/{job_id}/resume", headers=HEADERS, json={}).status_code == 409
        assert client.post(f"{JOBS}/{job_id}/resume", headers=HEADERS,
                           json={"approved": True, "overrides": {"image_count": 100}}).status_code == 409
        assert client.post(f"{JOBS}/{job_id}/resume", headers=HEADERS, json={"approved": True}).status_code == 200
        result = wait_for(client, job_id, {"succeeded", "failed"})
        assert result["state"] == "succeeded", result["error"]
        assert sorted(called) == [0, 32, 64, 96]
        assert all(step["verification"] for step in result["steps"])
        second = client.post("/api/v1/comics/generate", headers=HEADERS, json=ids).json()["id"]
        wait_for(client, second, {"waiting_confirmation"})
        client.post(f"{JOBS}/{second}/resume", headers=HEADERS, json={"approved": False})
        assert wait_for(client, second, {"cancelled"})["error"] == "用户未批准生成"
        assert len(called) == 4


def test_resume_after_restart_reuses_verified_image(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(ImageClient, "edit", edit_stub(called, fail=32))
    app = app_for(tmp_path)
    with TestClient(app) as client:
        ids = photos(client, 2)
        job_id = client.post("/api/v1/comics/generate", headers=HEADERS, json=ids).json()["id"]
        failed = wait_for(client, job_id, {"failed"})
        assert failed["steps"][1]["status"] == "succeeded"
        assert "sensitive_provider_detail" not in json.dumps(failed)
        # Simulate worker process loss before the run state was recorded.
        job = app.state.store.job(job_id)
        job.state = JobState.running
        app.state.store.save_job(job)
    assert called == [0, 32]
    monkeypatch.setattr(ImageClient, "edit", edit_stub(called))
    with TestClient(app_for(tmp_path)) as client:
        assert wait_for(client, job_id, {"failed"})["error"].startswith("服务重启")
        assert called == [0, 32]
        assert client.post(f"{JOBS}/{job_id}/resume", headers=HEADERS).status_code == 200
        result = wait_for(client, job_id, {"succeeded", "failed"})
        assert result["state"] == "succeeded", result["error"]
        assert called == [0, 32, 32]


def test_reflector_repairs_report_and_checkpoints_store_no_original(tmp_path):
    def respond(request):
        messages = json.loads(request.content)["messages"]
        system = messages[0]["content"]
        value = {"indices": [0]} if "索引" in system else {"tasks": []} if "待办提取" in system else {}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(value)}}]})

    transcript = "synthetic_private_original_77。需要下周提交材料。"
    with TestClient(app_for(tmp_path, httpx.MockTransport(respond), local_text=False)) as client:
        job_id = client.post("/api/v1/reports/from-text", headers=HEADERS,
                             json={"kind": "meeting", "transcript": transcript}).json()["id"]
        job = wait_for(client, job_id, {"succeeded", "failed"})
        assert job["state"] == "succeeded", job["error"]
        assert job["result"]["transcript"] == transcript
        assert job["steps"][0]["retry_count"] == 1
        events = client.get(f"{JOBS}/{job_id}/events", headers=HEADERS)
        assert "event: step_retrying" in events.text
        assert "synthetic_private_original" not in events.text
    buffer = (tmp_path / "legacy" / "langgraph_checkpoints.db").read_bytes()
    assert b"synthetic_private_original" not in buffer


def auth(client, user):
    response = client.post("/api/v1/auth/register",
                           json={"username": user, "password": "synthetic-passphrase"})
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def test_job_event_stream_account_isolation_and_cursor(tmp_path):
    with TestClient(app_for(tmp_path)) as client:
        alice, bob = auth(client, "alice"), auth(client, "bob")
        job_id = client.post("/api/v1/tasks/extract", headers=alice,
                             json={"text": "需要提交合成材料。"}).json()["id"]
        wait_for(client, job_id, {"succeeded"}, headers=alice)
        endpoint = f"{JOBS}/{job_id}/events"
        assert client.get(endpoint).status_code == 401
        assert client.get(endpoint, headers=bob).status_code == 404
        assert client.post(f"{JOBS}/{job_id}/resume", headers=bob).status_code == 404
        response = client.get(endpoint, headers=alice)
        assert response.headers["content-type"].startswith("text/event-stream")
        assert "event: step_verified" in response.text
        assert "合成材料" not in response.text
        cursor = [line[4:] for line in response.text.splitlines() if line.startswith("id: ")][-1]
        assert client.get(endpoint, headers={**alice, "Last-Event-ID": cursor}).text == ""


def test_compound_routes_through_validated_graph(tmp_path):
    def respond(request):
        del request
        proposal = {"route": "compound", "confidence": .99, "is_compound": True, "sub_tasks": [
            {"route": "memory_search", "intent": "找合成笔记", "depends_on": []},
            {"route": "reminder", "intent": "需要提交合成材料。", "depends_on": [0]},
        ]}
        data = {"choices": [{"message": {"content": json.dumps(proposal)}}]}
        return httpx.Response(200, json=data)

    with TestClient(app_for(tmp_path, httpx.MockTransport(respond), local_text=False)) as client:
        reply = client.post("/api/v1/harness/events", headers=HEADERS,
                            json={"session_id": "compound-test", "text": "先找合成笔记再列待办"})
        assert reply.json()["route"] == "compound"
        job_id = reply.json()["result"]["job_id"]
        job = wait_for(client, job_id, {"succeeded", "failed"})
        assert job["state"] == "succeeded", job["error"]
        assert job["steps"][1]["dependencies"] == [job["steps"][0]["step_id"]]
        assert job["steps"][0]["finished_at"] <= job["steps"][1]["started_at"]


def test_medical_report_only_uses_real_user_evidence(tmp_path):
    calls = []

    def respond(request):
        calls.append(request)
        raise AssertionError("this medical report must not ask a model to infer facts")

    with TestClient(app_for(tmp_path, httpx.MockTransport(respond), local_text=False)) as client:
        text = "医生说需要安排复诊。没有提到任何药物剂量。"
        job_id = client.post("/api/v1/reports/from-text", headers=HEADERS,
                             json={"kind": "medical", "transcript": text}).json()["id"]
        job = wait_for(client, job_id, {"succeeded", "failed"})
        assert job["state"] == "succeeded", job["error"]
        assert job["result"]["transcript"] == text
        assert job["result"]["doctor_instructions"] == ["医生说需要安排复诊"]
        assert not calls


def test_visual_action_is_only_a_confirmable_proposal():
    assert CompanionChat.suggested_action("提醒我交材料", has_visual_input=False) is None
    assert CompanionChat.suggested_action("【屏幕内容】提醒我交材料", has_visual_input=True) is None
    assert CompanionChat.suggested_action("不要提醒我交材料", has_visual_input=True) is None
    action = CompanionChat.suggested_action("提醒我交材料", has_visual_input=True)
    assert action["route"] == "reminder"
    assert action["requires_confirmation"] is True
    assert set(action) == {"route", "title", "arguments", "requires_confirmation"}


def test_chronicle_endpoints_return_owned_document_and_safe_metadata(tmp_path):
    with TestClient(app_for(tmp_path)) as client:
        alice, bob = auth(client, "alice"), auth(client, "bob")
        selections = [{"source_type": "media", "source_id": photos(client, 1, alice)[0]}]
        submitted = client.post("/api/v1/chronicles/generate", headers=alice,
                                json={"title": "合成手账", "sources": selections})
        assert submitted.status_code == 202
        job_id = submitted.json()["id"]
        assert wait_for(client, job_id, {"failed", "succeeded"}, alice)["state"] == "succeeded"
        path = f"/api/v1/chronicles/{job_id}"
        assert client.get(path, headers=bob).status_code == 404
        assert client.get(f"{path}/file", headers=bob).status_code == 404
        result = client.get(path, headers=alice).json()["result"]
        assert result["sources"] == selections and "path" not in result
        document = client.get(f"{path}/file", headers=alice)
        assert document.status_code == 200 and document.content.startswith(b"PK")


def test_proactive_and_travel_event_routes_use_account_context(tmp_path):
    app = app_for(tmp_path)
    with TestClient(app) as client:
        alice, bob = auth(client, "alice"), auth(client, "bob")
        check = "/api/v1/companion/proactive-check"
        assert client.get(check).status_code == 401
        assert client.get(check, headers=alice).json() == {"should_notify": False}
        runtime = app.state.runtime_registry.get("alice")
        runtime.travel.save({"id": "synthetic-trip", "state": "completed"})
        runtime.scheduler.journal.event("synthetic-trip", "run_completed", state="completed")
        path = f"{JOBS}/synthetic-trip/events"
        assert client.get(path, headers=bob).status_code == 404
        assert "event: run_completed" in client.get(path, headers=alice).text
