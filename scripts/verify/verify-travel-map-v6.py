"""在服务器上用已有行程验证地图升级；不创建新计划，也不输出密钥。"""
import json
from pathlib import Path

import httpx
from PIL import Image

validation = Path("/var/backups/miaoban-travel-validation")
plan_id = json.loads((validation / "plan.json").read_text(encoding="utf-8"))["id"]
env = dict(line.split("=", 1) for line in Path("/etc/miaoban.env").read_text().splitlines()
           if "=" in line and not line.startswith("#"))
token = env["MIAOBAN_APP_TOKEN"].strip().strip('"')
with httpx.Client(base_url="http://127.0.0.1:18000/api/v1/travel",
                  headers={"X-Miaoban-Token": token}, timeout=360) as client:
    before = client.get(f"/plans/{plan_id}")
    before.raise_for_status()
    days = before.json()["days"]
    day = next(item["day"] for item in days if item.get("map"))
    old_version = next(item["map"].get("render_version") for item in days if item["day"] == day)
    response = client.get(f"/plans/{plan_id}/maps/{day}.png")
    response.raise_for_status()
    image_path = validation / "day-v6.png"
    image_path.write_bytes(response.content)
    with Image.open(image_path) as image:
        image.verify()
    after = client.get(f"/plans/{plan_id}")
    after.raise_for_status()
    item = next(item for item in after.json()["days"] if item["day"] == day)
    print({"old_version": old_version,
           "new_version": item["map"].get("render_version"),
           "scenic_background": item["map"].get("scenic_background"),
           "png_bytes": len(response.content)})
    assert item["map"].get("render_version") == 6
    assert response.content.startswith(b"\x89PNG\r\n\x1a\n")


