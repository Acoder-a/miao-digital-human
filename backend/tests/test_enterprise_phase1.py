from pathlib import Path

from fastapi.testclient import TestClient

from miaoban.api.app import create_app
from miaoban.infra.config import Settings


def _client(tmp_path: Path) -> tuple[TestClient, dict[str, str]]:
    settings = Settings(
        base_url="http://127.0.0.1:9999",
        api_key="",
        flash="qwen-flash",
        plus="qwen-plus",
        image="wanx",
        data_dir=tmp_path / "data",
        app_token="test-token-123456",
        local_text_only=True,
    )
    app = create_app(settings)
    headers = {"X-Miaoban-Token": "test-token-123456"}
    return TestClient(app), headers


def test_scheduled_tasks_crud_and_run_now(tmp_path: Path):
    client, headers = _client(tmp_path)
    with client:
        created = client.post(
            "/api/v1/scheduled-tasks",
            headers=headers,
            json={
                "name": "每晚短视频日报",
                "action_kind": "video_digest_summary",
                "schedule_kind": "daily",
                "time_hhmm": "22:30",
            },
        )
        assert created.status_code == 200
        task = created.json()
        assert task["name"] == "每晚短视频日报"
        assert task["enabled"] is True
        assert task["next_run_at"] is not None

        ran = client.post(
            f"/api/v1/scheduled-tasks/{task['id']}/run-now",
            headers=headers,
        )
        assert ran.status_code == 200
        assert ran.json()["execution"]["status"] == "succeeded"

        execs = client.get(
            f"/api/v1/scheduled-tasks/{task['id']}/executions",
            headers=headers,
        )
        assert execs.status_code == 200
        assert len(execs.json()["items"]) == 1

        updated = client.patch(
            f"/api/v1/scheduled-tasks/{task['id']}",
            headers=headers,
            json={"enabled": False, "time_hhmm": "21:15"},
        )
        assert updated.status_code == 200
        assert updated.json()["enabled"] is False
        assert updated.json()["time_hhmm"] == "21:15"

        deleted = client.delete(
            f"/api/v1/scheduled-tasks/{task['id']}",
            headers=headers,
        )
        assert deleted.status_code == 200
        assert deleted.json()["deleted"] is True


def test_ops_summary_redacted_and_usage_policy(tmp_path: Path):
    client, headers = _client(tmp_path)
    with client:
        res = client.get("/api/v1/ops/summary", headers=headers)
        assert res.status_code == 200
        body = res.json()
        assert body["redacted"] is True
        assert "jobs" in body and "usage" in body and "policy" in body

        upd = client.put(
            "/api/v1/ops/usage-policy",
            headers=headers,
            json={
                "daily_token_limit": 500000,
                "daily_job_limit": 80,
                "daily_cny_limit": 35.5,
            },
        )
        assert upd.status_code == 200
        assert upd.json()["daily_token_limit"] == 500000
        assert upd.json()["daily_job_limit"] == 80
        assert upd.json()["daily_cny_limit"] == 35.5
        assert "X-Request-Id" in upd.headers

        toggled = client.patch(
            "/api/v1/harness/skills/reminder",
            headers=headers,
            json={"enabled": False},
        )
        assert toggled.status_code == 200
        assert toggled.json()["enabled"] is False
        restored = client.patch(
            "/api/v1/harness/skills/reminder",
            headers=headers,
            json={"enabled": True},
        )
        assert restored.status_code == 200
        assert restored.json()["enabled"] is True


def test_sandbox_dual_engine_and_traces(tmp_path: Path):
    client, headers = _client(tmp_path)
    with client:
        st = client.get("/api/v1/sandbox/status", headers=headers)
        assert st.status_code == 200
        assert "allowed_tools" in st.json()
        assert "REPL" not in st.json()["allowed_tools"]

        run = client.post(
            "/api/v1/sandbox/run",
            headers=headers,
            json={"instruction": "梳理当前工作区文件并生成摘要"},
        )
        assert run.status_code == 200
        job_id = run.json()["id"]
        assert job_id

        traces = client.get("/api/v1/ops/traces", headers=headers)
        assert traces.status_code == 200
        assert len(traces.json()["items"]) >= 1
