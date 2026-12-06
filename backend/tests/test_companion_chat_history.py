import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from miaoban.api import HarnessEventRequest, create_app
from miaoban.infra.config import Settings


EVENTS = "/api/v1/harness/events"


def _create_app(root):
    app = create_app(Settings("https://example.invalid/v1", "", "test-app-token", root,
                              "unused", "unused", "unused"))
    received = []

    async def fake_reply(profile, history, memories, user_text, provider):
        received.append((user_text, history))
        return "我在这里。"

    app.state.companion_chat.reply = fake_reply
    return app, received


def _auth(client, username):
    response = client.post("/api/v1/auth/register", json={
        "username": username, "password": "test-password-123",
    })
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def test_recent_chat_context_can_be_recovered_after_server_restart(tmp_path):
    request = {"session_id": "dialogue-1", "text": "继续刚才的话题"}
    app, _ = _create_app(tmp_path)
    with TestClient(app) as client:
        assert client.post(EVENTS, json=request).status_code == 401
        alice = _auth(client, "alice")
        bob = _auth(client, "bob")
        assert client.post(EVENTS, headers=alice, json={
            **request, "text": "我想做一个天气小工具",
        }).status_code == 200

    app, received = _create_app(tmp_path)
    with TestClient(app) as client:
        response = client.post(EVENTS, headers=alice, json={**request, "history": [
            {"role": "user", "text": "我想做一个天气小工具"},
            {"role": "assistant", "text": "我在这里。先聊聊天气提醒我需要哪些信息。"},
        ]})
        assert response.status_code == 200, response.text
        assert response.json()["route"] == "chat"
        assert received == [(request["text"], [{
            "user_text": "我想做一个天气小工具",
            "reply_text": "我在这里。先聊聊天气提醒我需要哪些信息。",
        }])]

        assert client.post(EVENTS, headers=bob, json=request).status_code == 200
        assert received[-1] == (request["text"], [])
        assert client.post(EVENTS, headers=alice, json=request).status_code == 200
        assert received[-1] == (request["text"], [{
            "user_text": "我想做一个天气小工具", "reply_text": "我在这里。",
        }])

        # 显式空历史会忽略旧客户端在相同会话留下的上下文。
        assert client.post(EVENTS, headers=alice, json={**request, "history": []}).status_code == 200
        assert received[-1] == (request["text"], [])


def test_explicit_chat_keeps_task_keywords_in_conversation(tmp_path):
    app, received = _create_app(tmp_path)
    with TestClient(app) as client:
        account = _auth(client, "alice")
        request = {"session_id": "dialogue-1", "text": "跟你聊天很开心", "history": []}
        chat = client.post(EVENTS, headers=account, json={**request, "mode": "chat"})
        assert chat.status_code == 200, chat.text
        assert chat.json()["route"] == "chat"
        assert chat.json()["provider"] == "explicit"
        assert received == [(request["text"], [])]

        automatic = client.post(EVENTS, headers=account, json=request)
        assert automatic.status_code == 200, automatic.text
        assert automatic.json()["route"] == "expression"
        assert len(received) == 1


@pytest.mark.parametrize("history", [
    [{"role": "user", "text": "只提供一半的问答"}],
    [{"role": "assistant", "text": "答"}, {"role": "user", "text": "问"}],
    [{"role": "system", "text": "错误的角色"}, {"role": "assistant", "text": "答"}],
    [{"role": "user", "text": "字" * 2001}, {"role": "assistant", "text": "答"}],
    [{"role": "user", "text": "问"}, {"role": "assistant", "text": "答"}] * 7,
])
def test_chat_rejects_invalid_or_unbounded_context(history):
    with pytest.raises(ValidationError):
        HarnessEventRequest(session_id="dialogue-1", text="继续", history=history)
