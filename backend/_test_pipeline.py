"""End-to-end test client: upload a recording, generate an adaptive report,
and download the resulting Word document as proof of the new pipeline."""
from __future__ import annotations

import os
import sys
import time
import json

import httpx

BASE = "http://127.0.0.1:8011"
TOKEN = os.environ.get(
    "MIAOBAN_APP_TOKEN", "934babfc22e7b6c0ebefcfa45f0659e75d9379a043a0ae3c1969c04f37ac7c8f"
)
HDR = {"x-miaoban-token": TOKEN}


def main() -> None:
    audio = sys.argv[1]
    kind = sys.argv[2] if len(sys.argv) > 2 else "memo"

    with open(audio, "rb") as fh:
        r = httpx.post(
            f"{BASE}/api/v1/recordings?mode={kind}",
            data={"mode": kind},
            files={"audio": ("rec.m4a", fh, "audio/x-m4a")},
            headers=HDR,
            timeout=300,
        )
    print("UPLOAD", r.status_code, r.text[:200])
    r.raise_for_status()
    rec_id = r.json()["id"]

    r = httpx.post(
        f"{BASE}/api/v1/reports/generate",
        params={"recording_id": rec_id, "kind": kind},
        headers=HDR,
        timeout=60,
    )
    print("GENERATE", r.status_code, r.text[:200])
    r.raise_for_status()
    job_id = r.json()["id"]
    print("JOB_ID", job_id)

    for i in range(240):
        r = httpx.get(f"{BASE}/api/v1/agent/jobs/{job_id}", headers=HDR, timeout=30)
        j = r.json()
        st = j.get("state")
        print(f"POLL[{i}] state={st} progress={j.get('progress')} err={(j.get('error') or '')[:160]}")
        if st in ("succeeded", "failed", "cancelled"):
            break
        time.sleep(5)
    else:
        print("TIMEOUT waiting for job")
        sys.exit(2)

    if st != "succeeded":
        print("JOB FAILED:", j.get("error"))
        sys.exit(1)

    r = httpx.get(f"{BASE}/api/v1/reports/{job_id}/docx", headers=HDR, timeout=180)
    print("DOCX", r.status_code, "bytes", len(r.content))
    out = os.path.join(os.path.dirname(audio), "REPORT_" + os.path.basename(audio).replace(".m4a", "") + ".docx")
    out_path = os.path.abspath(out)
    with open(out_path, "wb") as fh:
        fh.write(r.content)
    print("SAVED", out_path)


if __name__ == "__main__":
    main()
