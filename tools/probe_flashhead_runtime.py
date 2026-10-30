"""本机 FlashHead 视频帧实测：从授权演示语音生成短片。"""

import base64
import argparse
import json
import time
import wave
from pathlib import Path

import cv2
import numpy as np
import requests


ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "third_party" / "openavatarchat-extract" /
          "OpenAvatarChat-main" / "src" / "handlers" / "avatar" /
          "musetalk" / "MuseTalk" / "data" / "audio" / "yongen.wav")
OUTPUT = ROOT / "storage" / "flashhead" / "trial"
TOKEN = (ROOT / "backend" / "avatar_runtime" / ".local-avatar-token").read_text().strip()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", default="flashhead-trial")
    parser.add_argument("--through-proxy", action="store_true")
    args = parser.parse_args()
    output = OUTPUT / args.profile
    output.mkdir(parents=True, exist_ok=True)
    with wave.open(str(SOURCE), "rb") as original:
        count = original.getframerate() * 2
        frames = original.readframes(count)
        channels, width, rate = (original.getnchannels(), original.getsampwidth(),
                                 original.getframerate())
    audio_path = output / "voice-2s.wav"
    with wave.open(str(audio_path), "wb") as sample:
        sample.setnchannels(channels)
        sample.setsampwidth(width)
        sample.setframerate(rate)
        sample.writeframes(frames)

    session = requests.Session()
    session.trust_env = False
    start = time.monotonic()
    with audio_path.open("rb") as audio:
        headers = {"Authorization": f"Bearer {TOKEN}"}
        if args.through_proxy:
            headers["X-Miaoban-Avatar-Engine"] = "flashhead"
        port = 18080 if args.through_proxy else 18081
        response = session.post(
            f"http://127.0.0.1:{port}/v1/avatars/{args.profile}/animate",
            headers=headers,
            files={"audio": (audio_path.name, audio, "audio/wav")},
            timeout=600,
            stream=True,
        )
        print("http", response.status_code, flush=True)
        response.raise_for_status()
        writer = None
        count = 0
        first_at = None
        try:
            for line in response.iter_lines():
                if not line:
                    continue
                item = json.loads(line)
                if "error" in item:
                    print("frame_error", item["error"], flush=True)
                    break
                jpeg = base64.b64decode(item["jpeg"])
                frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
                if frame is None:
                    raise RuntimeError("无效 JPEG")
                if first_at is None:
                    first_at = time.monotonic()
                    print("first_frame_seconds", round(first_at - start, 2), flush=True)
                if writer is None:
                    writer = cv2.VideoWriter(str(output / "flashhead-trial.mp4"),
                                             cv2.VideoWriter_fourcc(*"mp4v"), 25,
                                             (frame.shape[1], frame.shape[0]))
                writer.write(frame)
                if count in (0, 10, 25, 40):
                    (output / f"frame-{count:03d}.jpg").write_bytes(jpeg)
                count += 1
                if count % 24 == 0:
                    print("frames", count, "elapsed", round(time.monotonic() - start, 1),
                          flush=True)
        finally:
            if writer is not None:
                writer.release()
    print("result_frames", count, "total_seconds", round(time.monotonic() - start, 2),
          flush=True)


if __name__ == "__main__":
    main()
