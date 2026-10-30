"""用两个全新公开客户端验证连接，只清理本次探测创建的账户记录。"""
import json
import secrets
import sqlite3

import httpx


username = "network_probe_" + secrets.token_hex(6)
password = secrets.token_urlsafe(24)
origin = "https://47.93.229.148"
registered = False
try:
    with httpx.Client(base_url=origin, timeout=15, trust_env=False) as first:
        response = first.post("/api/v1/auth/register", json={"username": username, "password": password})
        response.raise_for_status()
        registered = True
        first_token = response.json()["access_token"]
    # 新客户端不继承首个客户端的 Cookie、URL 或会话状态。
    with httpx.Client(base_url=origin, timeout=15, trust_env=False) as second:
        login = second.post("/api/v1/auth/login", json={"username": username, "password": password})
        login.raise_for_status()
        second_token = login.json()["access_token"]
        headers = {"Authorization": "Bearer " + second_token}
        account = second.get("/api/v1/auth/me", headers=headers)
        account.raise_for_status()
        capabilities = second.get("/api/v1/companion/capabilities", headers=headers)
        capabilities.raise_for_status()
        print(json.dumps({"second_client_login": account.json()["username"] == username,
                          "independent_sessions": first_token != second_token,
                          "ai_capabilities_status": capabilities.status_code,
                          "speech_ready": capabilities.json().get("speech_ready")}))
finally:
    if registered:
        assert username.startswith("network_probe_") and len(username) == 26
        with sqlite3.connect("/var/lib/miaoban/auth.db", timeout=20) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("DELETE FROM sessions WHERE username=?", (username,))
            db.execute("DELETE FROM accounts WHERE username=?", (username,))
