"""用户手动运行的真实业务验收；必须显式允许外部调用，不启动/部署服务。"""
import argparse
import json
import os
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--allow-external-calls", action="store_true")
    parser.add_argument("--destination", default="成都")
    parser.add_argument("--days", type=int, default=1)
    parser.add_argument("--output", default="travel-verification")
    args = parser.parse_args()
    if not args.allow_external_calls:
        parser.error("真实规划会调用地图/Jev/Qwen，需明确传 --allow-external-calls")
    token = os.environ.get("MIAOBAN_TEST_BEARER", "")
    if not token:
        parser.error("请在进程环境变量 MIAOBAN_TEST_BEARER 中设置当前账户登录 token")
    root = args.base_url.rstrip("/") + "/api/v1/travel"
    def request(path, method="GET", body=None, binary=False):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(root+path, data=data, method=method,
            headers={"Authorization": "Bearer "+token, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=150) as response:
            content = response.read()
        return content if binary else json.loads(content)
    try:
        cap = request("/capabilities")
        if not cap["maps_configured"]:
            raise RuntimeError("后端未配置地图 AK")
        result = request("/plans", "POST", {"destination": args.destination, "days": args.days,
            "start_date": (date.today()+timedelta(days=1)).isoformat(), "people": 1,
            "budget": 2000, "preferences": ["自然风光", "省钱优先"]})
        plan_id = result["id"]
        print("Created travel plan:", plan_id)
        deadline, previous = time.monotonic()+1250, None
        while time.monotonic() < deadline:
            plan = request("/plans/"+plan_id)
            if plan["stage"] != previous:
                print(plan["state"], plan["stage"])
                previous = plan["stage"]
            if plan["state"] in {"completed", "failed", "cancelled"}:
                break
            time.sleep(3)
        else:
            request(f"/plans/{plan_id}/cancel", "POST")
            raise RuntimeError("验收超时，已请求取消")
        output = Path(args.output)
        output.mkdir(parents=True, exist_ok=True)
        (output/"plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        if plan["state"] != "completed":
            raise RuntimeError(plan.get("error") or plan["state"])
        if not plan["audit"]:
            raise RuntimeError("缺少真实工具调用记录")
        image_count = 0
        for day in plan["days"]:
            for stop in day["stops"]:
                assert stop["id"] and stop["crs"] == "BD09" and stop["source"]
            for leg in day["legs"]:
                assert leg["recommended"]["distance_m"] >= 0
                assert leg["recommended"]["duration_s"] >= 0
                assert leg["recommended"]["source"]
            if day.get("map"):
                png = request(f"/plans/{plan_id}/maps/{day['day']}.png", binary=True)
                assert png.startswith(b"\x89PNG\r\n\x1a\n")
                (output/f"day-{day['day']}.png").write_bytes(png)
                image_count += 1
        if not image_count:
            raise RuntimeError("未生成任何漫画地图，请检查字体配置和 plan.json 中的 warnings")
        print("API and file assertions passed. Manually inspect the PNG and verify navigation in the APK.")
        print("Plan and images saved in", str(output.resolve()))
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"HTTP {exc.code}; inspect server configuration and account permission") from None
    except urllib.error.URLError:
        raise SystemExit("Cannot connect to the requested backend") from None


if __name__ == "__main__":
    main()
