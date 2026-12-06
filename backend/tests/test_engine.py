import asyncio
import tempfile
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from PIL import Image

from miaoban.api import create_app
from miaoban.infra.config import Settings
from miaoban.agents.planner import TaskPlanner
from miaoban.runtime.state import JobState
from miaoban.infra.store import Store


def settings(root):
    return Settings("https://api.qnaigc.com/v1", "test-key", "local-token", root,
                    "qwen/qwen3.7-flash", "qwen/qwen3.7-plus", "bytedance/doubao-seedream-5.0-flash")


def test_planner_dependencies_and_limits():
    plan = TaskPlanner().plan("comic", {"media_ids": ["a", "b"], "style": "日漫"})
    assert [s.step_id for s in plan.steps] == ["inspect_0", "edit_0", "inspect_1", "edit_1", "collage", "expression"]
    assert plan.steps[-2].dependencies == ["edit_0", "edit_1"]
    try:
        TaskPlanner().plan("comic", {"media_ids": ["x"] * 10})
        assert False
    except ValueError:
        pass


def test_single_owner_password_login_and_session_revocation(tmp_path):
    app = create_app(settings(tmp_path))
    with TestClient(app) as client:
        assert client.get("/api/v1/auth/status").json()["setup_required"] is True
        credentials = {"username": "owner_1", "password": "strong-password-123"}
        assert client.post("/api/v1/auth/setup", json=credentials).status_code == 403
        created = client.post("/api/v1/auth/setup", json=credentials,
                              headers={"X-Miaoban-Setup-Token": "local-token"})
        assert created.status_code == 200, created.text
        assert client.get("/api/v1/auth/status").json()["setup_required"] is False
        assert client.post("/api/v1/auth/setup", json=credentials,
                           headers={"X-Miaoban-Setup-Token": "local-token"}).status_code == 409
        token = created.json()["access_token"]
        session = {"Authorization": f"Bearer {token}"}
        assert client.get("/api/v1/auth/me", headers=session).json()["username"] == "owner_1"
        assert client.get("/api/v1/usage", headers=session).status_code == 200
        assert client.post("/api/v1/auth/login", json={**credentials,
                           "password": "wrong-password"}).status_code == 401
        assert client.post("/api/v1/auth/logout", headers=session).status_code == 200
        assert client.get("/api/v1/usage", headers=session).status_code == 401
        login = client.post("/api/v1/auth/login", json=credentials)
        assert login.status_code == 200
        assert login.json()["access_token"] != token
        for _ in range(5):
            assert client.post("/api/v1/auth/login", json={**credentials,
                               "password": "wrong-password"}).status_code == 401
        assert client.post("/api/v1/auth/login", json=credentials).status_code == 401


def test_public_accounts_have_isolated_media_and_jobs(tmp_path):
    from io import BytesIO

    app = create_app(settings(tmp_path))
    with TestClient(app) as client:
        users = [
            {"username": "13800000001", "password": "account-one"},
            {"username": "13800000002", "password": "account-two"},
        ]
        tokens = []
        for user in users:
            response = client.post("/api/v1/auth/register", json=user)
            assert response.status_code == 200, response.text
            tokens.append({"Authorization": f"Bearer {response.json()['access_token']}"})

        raw = BytesIO()
        Image.new("RGB", (24, 24), "purple").save(raw, "PNG")
        uploaded = client.post(
            "/api/v1/media/photos",
            headers=tokens[0],
            files={"image": ("private.png", raw.getvalue(), "image/png")},
        )
        assert uploaded.status_code == 200, uploaded.text
        media_id = uploaded.json()["id"]
        assert client.get(f"/api/v1/media/{media_id}/file", headers=tokens[0]).status_code == 200
        assert client.get(f"/api/v1/media/{media_id}/file", headers=tokens[1]).status_code == 404
        assert client.get("/api/v1/agent/jobs", headers=tokens[1]).json() == []


def test_aliyun_image_adapter_request_and_result(tmp_path):
    from io import BytesIO
    from miaoban.models import LLMClient, ImageClient
    original = tmp_path / "source.png"
    Image.new("RGB", (512, 512), "red").save(original)
    raw = BytesIO()
    Image.new("RGB", (512, 512), "blue").save(raw, "PNG")
    import base64
    settings_image = Settings("https://api.qnaigc.com/v1", "chat-key", "app-token",
        tmp_path, "qwen/qwen3.7-flash", "qwen/qwen3.7-plus", "qwen-image-3.0",
        "image-key", "https://image.example.test/api/v1/services/aigc/multimodal-generation/generation")

    def responder(request):
        assert request.headers["Authorization"] == "Bearer image-key"
        payload = __import__("json").loads(request.content)
        assert payload["model"] == "qwen-image-3.0"
        content = payload["input"]["messages"][0]["content"]
        assert content[0]["image"].startswith("data:image/png;base64,")
        assert content[1]["text"] == "日漫"
        return httpx.Response(200, json={"output": {"choices": [{"message": {
            "content": [{"image": "data:image/png;base64," + base64.b64encode(raw.getvalue()).decode()}]
        }}]}})

    async def run():
        llm = LLMClient(settings_image, Store(tmp_path / "image.db"), httpx.MockTransport(responder))
        try:
            result = await ImageClient(llm).edit(original, "日漫", tmp_path / "result.png")
            assert result["bytes"] == len(raw.getvalue())
            assert (tmp_path / "result.png").is_file()
            assert llm.store.usage_summary()["calls"] == 1
        finally:
            await llm.close()
    asyncio.run(run())


def test_store_literal_search_and_reopen(tmp_path):
    first = Store(tmp_path / "test.db")
    first.add_memory("m", "meeting", "讨论预算100%_完成", "audio1", "2026-10-12")
    second = Store(tmp_path / "test.db")
    assert [x["source_id"] for x in second.search("100%_")] == ["audio1"]
    assert second.search("100XY") == []
    assert second.search("上次讨论预算100%_完成了吗")


def test_api_auth_upload_real_file_and_reject_invalid_audio(tmp_path):
    app = create_app(settings(tmp_path))
    with TestClient(app) as client:
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/api/v1/agent/jobs").status_code == 401
        headers = {"X-Miaoban-Token": "local-token"}
        from io import BytesIO
        data = BytesIO()
        Image.new("RGB", (32, 32), "red").save(data, "PNG")
        response = client.post("/api/v1/media/photos", headers=headers,
            files={"image": ("test.png", data.getvalue(), "image/png")})
        assert response.status_code == 200, response.text
        media_id = response.json()["id"]
        assert app.state.store.get_media(media_id)["path"].startswith(str(tmp_path))
        assert client.get("/api/v1/agent/jobs", headers=headers).status_code == 200
        bad = client.post("/api/v1/recordings", headers=headers,
            files={"audio": ("x.m4a", b"audio", "audio/mp4")})
        assert bad.status_code == 200
        report = client.post("/api/v1/reports/generate", headers=headers,
            params={"recording_id": bad.json()["id"], "kind": "medical"})
        assert report.status_code == 200
        job_id = report.json()["id"]
        import time
        for _ in range(120):
            state = client.get(f"/api/v1/agent/jobs/{job_id}", headers=headers).json()
            if state["state"] == "failed":
                break
            time.sleep(0.1)
        assert state["state"] == "failed"
        assert "录音转写失败" in state["error"]
        assert app.state.store.report(job_id) is None


def test_recording_transcript_reaches_report_and_tasks(tmp_path, monkeypatch):
    import json
    import time
    from miaoban.models import AudioInputAdapter

    async def transcribe(self, audio):
        assert audio.is_file()
        return {"transcript": "明天下午三点开会，带上项目资料。",
                "segments": [{"start": 0.0, "end": 2.0,
                              "text": "明天下午三点开会，带上项目资料。"}]}

    monkeypatch.setattr(AudioInputAdapter, "transcribe", transcribe)

    def responder(request):
        payload = json.loads(request.content)
        if payload["model"].endswith("plus"):
            content = {"title": "项目会议", "summary": "明天下午三点开会，带上项目资料。",
                       "key_points": [], "decisions": [], "actions": [], "unknowns": [],
                       "evidence": ["带上项目资料"]}
        else:
            content = {"tasks": [{"title": "带上项目资料", "due_at": None, "note": ""}]}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(content)}}]})

    app = create_app(settings(tmp_path), httpx.MockTransport(responder))
    headers = {"X-Miaoban-Token": "local-token"}
    with TestClient(app) as client:
        media = client.post("/api/v1/recordings", headers=headers,
            files={"audio": ("meeting.wav", b"synthetic-audio", "audio/wav")},
            data={"mode": "meeting"})
        assert media.status_code == 200
        response = client.post("/api/v1/reports/generate", headers=headers,
            params={"recording_id": media.json()["id"], "kind": "meeting"})
        assert response.status_code == 200
        job_id = response.json()["id"]
        for _ in range(40):
            state = client.get(f"/api/v1/agent/jobs/{job_id}", headers=headers).json()
            if state["state"] in ("succeeded", "failed"):
                break
            time.sleep(0.05)
        assert state["state"] == "succeeded", state.get("error")
        assert state["result"]["transcript"] == "明天下午三点开会，带上项目资料。"
        assert state["steps"][0]["verification"]["check"] == "transcript"
        assert state["steps"][1]["verification"]["check"] == "source_bound_report"
        assert state["steps"][2]["verification"]["check"] == "pending_user_confirmation"
        assert app.state.store.report(job_id)["data"]["transcript"] == state["result"]["transcript"]
        assert len(app.state.store.suggestions()) == 1


def test_local_recording_report_stays_grounded_without_provider(tmp_path):
    from dataclasses import replace
    from miaoban.agents import _local_report, _local_tasks

    transcript = "今天确定下周提交材料。小王需要联系老师。没有提到具体日期。"
    report = _local_report("meeting", transcript)
    assert report["generation_mode"] == "local_source_grounded"
    assert "下周提交材料" in report["summary"]
    assert all(item in transcript for item in report["evidence"])
    assert _local_tasks(report["summary"])
    assert replace(settings(tmp_path), local_text_only=True).local_text_only is True


def test_model_adapter_with_mock_transport(tmp_path):
    from miaoban.models import LLMClient
    from miaoban.agents import TaskAgent, Context, ToolRegistry
    from miaoban.models import ImageClient, AudioInputAdapter
    import json

    def responder(request):
        assert request.headers["Authorization"] == "Bearer test-key"
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({"tasks": [{"title": "交材料", "due_at": None}]})}}], "usage": {"prompt_tokens": 20, "completion_tokens": 10}})

    async def run():
        config = settings(tmp_path)
        store = Store(tmp_path / "mock.db")
        llm = LLMClient(config, store, httpx.MockTransport(responder))
        try:
            result = await TaskAgent().execute("extract", {"text": "交材料"},
                Context(config, store, llm, ImageClient(llm), AudioInputAdapter(), ToolRegistry(), "job"))
            assert result["tasks"][0]["status"] == "pending_confirmation"
            assert store.suggestion(result["tasks"][0]["id"])["confirmed"] == 0
            assert store.usage_summary()["calls"] == 1
        finally:
            await llm.close()
    asyncio.run(run())


def test_comic_api_uses_generated_images_and_authenticated_download(tmp_path):
    from io import BytesIO
    import time

    app = create_app(settings(tmp_path))
    async def fake_edit(original, prompt, output):
        output.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (80, 80), "blue").save(output)
        return {"path": str(output), "bytes": output.stat().st_size}
    app.state.image.edit = fake_edit
    headers = {"X-Miaoban-Token": "local-token"}
    original = BytesIO()
    Image.new("RGB", (80, 80), "red").save(original, "PNG")
    with TestClient(app) as client:
        media = client.post("/api/v1/media/photos", headers=headers,
            files={"image": ("source.png", original.getvalue(), "image/png")}).json()
        response = client.post("/api/v1/comics/generate?style=日漫",
            headers=headers, json=[media["id"]])
        assert response.status_code == 200, response.text
        job_id = response.json()["id"]
        for _ in range(30):
            job = client.get(f"/api/v1/comics/jobs/{job_id}", headers=headers).json()
            if job["state"] in ("succeeded", "failed"):
                break
            time.sleep(0.05)
        assert job["state"] == "succeeded", job.get("error")
        assert job["progress"] == 100
        denied = client.get(f"/api/v1/agent/jobs/{job_id}/file")
        assert denied.status_code == 401
        output = client.get(f"/api/v1/agent/jobs/{job_id}/file", headers=headers)
        assert output.status_code == 200
        with Image.open(BytesIO(output.content)) as collage:
            assert collage.size == (1440, 1440)
            assert collage.getpixel((100, 100))[2] > 100

        edited = client.patch(f"/api/v1/comics/jobs/{job_id}/composition",
            headers=headers, json={"captions": ["吃火锅啦~"], "layout": "scrapbook"})
        assert edited.status_code == 200, edited.text
        assert edited.json()["captions"] == ["吃火锅啦~"]
        changed = client.get(f"/api/v1/agent/jobs/{job_id}/file", headers=headers)
        assert changed.content != output.content
        assert client.patch(f"/api/v1/comics/jobs/{job_id}/composition",
            headers=headers, json={"captions": ["太长的配文不应该允许被保存下来哦"],
                                   "layout": "grid"}).status_code == 400

        # 当前 Flutter 客户端发送带字段名的 JSON 对象；仍兼容旧版列表格式，供已安装客户端恢复。
        named = client.post("/api/v1/comics/generate", headers=headers,
            json={"media_ids": [media["id"]], "style": "治愈水彩"})
        assert named.status_code == 200, named.text
        named_job_id = named.json()["id"]
        for _ in range(30):
            named_job = client.get(
                f"/api/v1/comics/jobs/{named_job_id}", headers=headers).json()
            if named_job["state"] in ("succeeded", "failed"):
                break
            time.sleep(0.05)
        assert named_job["state"] == "succeeded", named_job.get("error")

        invalid = client.post("/api/v1/comics/generate", headers=headers,
            json={"media_ids": [], "style": "治愈水彩"})
        assert invalid.status_code == 400
        assert "1至9个照片ID" in invalid.json()["error"]["message"]


def test_comic_captions_endpoint_and_variable_layouts(tmp_path, monkeypatch):
    from io import BytesIO
    from miaoban.agents.comic_art import compose_comic

    paths = []
    for index in range(9):
        path = tmp_path / f"panel-{index}.png"
        Image.new("RGB", (100, 120), (30 * index, 120, 180)).save(path)
        paths.append(path)
    results = []
    for count, layout in ((1, "auto"), (2, "story"), (5, "scrapbook"), (9, "grid")):
        output = tmp_path / f"{count}-{layout}.jpg"
        result = compose_comic(paths[:count], ["今天真好~"] * count, layout, output)
        assert result["count"] == count
        with Image.open(output) as image:
            assert image.size == (1440, 1440)
            image.verify()
        results.append(output.stat().st_size)
    assert len(set(results)) == 4

    monkeypatch.setattr("miaoban.api.comic.suggest_captions", lambda items: {
        "model": "local-test", "suggestions": [
            {"caption": "吃火锅啦~", "scene": "火锅", "confidence": .9} for _ in items]})
    app = create_app(settings(tmp_path / "api"))
    headers = {"X-Miaoban-Token": "local-token"}
    with TestClient(app) as client:
        raw = BytesIO()
        Image.new("RGB", (64, 64), "red").save(raw, "PNG")
        media = client.post("/api/v1/media/photos", headers=headers,
            files={"image": ("food.png", raw.getvalue(), "image/png")}).json()
        assert client.post("/api/v1/comics/captions",
            json={"media_ids": [media["id"]]}).status_code == 401
        response = client.post("/api/v1/comics/captions", headers=headers,
            json={"media_ids": [media["id"]]})
        assert response.status_code == 200
        assert response.json()["suggestions"][0]["caption"] == "吃火锅啦~"


def test_private_data_clear_requires_token_and_explicit_phrase(tmp_path):
    from io import BytesIO
    app = create_app(settings(tmp_path))
    image = BytesIO()
    Image.new("RGB", (32, 32), "green").save(image, "PNG")
    headers = {"X-Miaoban-Token": "local-token"}
    with TestClient(app) as client:
        uploaded = client.post("/api/v1/media/photos", headers=headers,
            files={"image": ("private.png", image.getvalue(), "image/png")}).json()
        path = Path(app.state.store.get_media(uploaded["id"])["path"])
        assert path.is_file()
        assert client.delete("/api/v1/data?confirm=DELETE_MY_DATA").status_code == 401
        assert client.delete("/api/v1/data?confirm=no", headers=headers).status_code == 400
        assert path.is_file()
        assert client.delete("/api/v1/data?confirm=DELETE_MY_DATA", headers=headers).status_code == 200
        assert not path.exists()
        assert app.state.store.get_media(uploaded["id"]) is None
        assert app.state.store.search("private") == []
