"""Re-process an existing server recording: trigger report generation and
download the corrected Word document as proof."""
from __future__ import annotations

import os
import sys
import time

import httpx

BASE = "https://47.93.229.148"
TOKEN = os.environ.get(
    "MIAOBAN_APP_TOKEN", "934babfc22e7b6c0ebefcfa45f0659e75d9379a043a0ae3c1969c04f37ac7c8f")
HDR = {"x-miaoban-token": TOKEN}
REC_ID = "258350e4-6275-4b4d-9aca-bcb0213c59be"
KIND = "meeting"


def main() -> None:
    r = httpx.post(
        f"{BASE}/api/v1/reports/generate",
        params={"recording_id": REC_ID, "kind": KIND},
        headers=HDR, timeout=60, verify=False,
    )
    print("GENERATE", r.status_code, r.text[:200])
    r.raise_for_status()
    job_id = r.json()["id"]
    print("JOB_ID", job_id)

    for i in range(240):
        r = httpx.get(f"{BASE}/api/v1/agent/jobs/{job_id}", headers=HDR,
                      timeout=30, verify=False)
        j = r.json()
        st = j.get("state")
        print(f"POLL[{i}] state={st} progress={j.get('progress')} err={(j.get('error') or '')[:160]}")
        if st in ("succeeded", "failed", "cancelled"):
            break
        time.sleep(5)
    else:
        print("TIMEOUT")
        sys.exit(2)
    if st != "succeeded":
        print("JOB FAILED:", j.get("error"))
        sys.exit(1)

    r = httpx.get(f"{BASE}/api/v1/reports/{job_id}/docx", headers=HDR,
                  timeout=180, verify=False)
    print("DOCX", r.status_code, "bytes", len(r.content))
    out = os.path.abspath(
        os.path.join(os.path.join(os.path.dirname(__file__), "..", ".."),
                     "dist", f"REPORT_SERVER_{REC_ID}.docx"))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "wb") as fh:
        fh.write(r.content)
    print("SAVED", out)


if __name__ == "__main__":
    main()
