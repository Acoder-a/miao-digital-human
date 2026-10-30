"""将用户照片/短视频转换为喵伴 Android 人物包；不训练模型、不上传素材。

基于 NanoAvatar Web 对齐流程适配 Android 的 24 fps 往返播放格式。
这是喵伴新增的转换器，并非上游提供或验证过的 Android 制作工具。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile

import av
import numpy as np
from PIL import Image


ROOT = Path(__file__).resolve().parents[1]


def _write_video(path: Path, frames: list[np.ndarray], width: int, height: int) -> None:
    """用后端已有的 PyAV/libav 编码，不要求另装 ffmpeg 命令行程序。"""
    with av.open(str(path), mode="w", format="mp4") as container:
        stream = container.add_stream("libx264", rate=24)
        stream.width, stream.height = width, height
        stream.pix_fmt = "yuv420p"
        stream.options = {"preset": "veryfast", "crf": "22", "g": "24"}
        for pixels in frames:
            frame = av.VideoFrame.from_ndarray(pixels, format="rgb24")
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)


def _read_source(source: Path, is_image: bool) -> list[np.ndarray]:
    """取前 10 秒，规范成 24 fps；缩到 540×960 以内，控制 CPU 和内存占用。"""
    sampled: list[np.ndarray] = []
    if is_image:
        with Image.open(source) as image:
            image = image.convert("RGB")
            image.thumbnail((540, 960), Image.Resampling.LANCZOS)
            pixel = np.asarray(image, dtype=np.uint8)
        pixel = pixel[:pixel.shape[0] // 2 * 2, :pixel.shape[1] // 2 * 2]
        return [pixel.copy() for _ in range(24)]
    with av.open(str(source)) as container:
        stream = next((item for item in container.streams if item.type == "video"), None)
        if stream is None:
            raise ValueError("视频中没有可读取的画面")
        stream.thread_type = "AUTO"
        previous = None
        next_output = 0
        for index, frame in enumerate(container.decode(stream)):
            seconds = float(frame.time) if frame.time is not None else index / float(stream.average_rate or 24)
            if seconds >= 10:
                break
            target = min(239, max(0, int(seconds * 24 + 0.5)))
            if previous is not None:
                while next_output < target:
                    sampled.append(previous)
                    next_output += 1
            pixels = frame.to_ndarray(format="rgb24")
            image = Image.fromarray(pixels)
            image.thumbnail((540, 960), Image.Resampling.LANCZOS)
            pixels = np.asarray(image, dtype=np.uint8).copy()
            if pixels.shape[0] % 2 or pixels.shape[1] % 2:
                pixels = pixels[:pixels.shape[0] // 2 * 2, :pixels.shape[1] // 2 * 2]
            previous = pixels
            if next_output == target:
                sampled.append(previous)
                next_output += 1
            if next_output >= 240:
                break
        if previous is None:
            raise ValueError("视频中没有有效画面")
        while len(sampled) < min(240, max(24, int(next_output))):
            sampled.append(previous)
    return sampled


def prepare(source: Path, output: Path, face_models: Path, ffmpeg: str = "") -> None:
    if not source.is_file():
        raise ValueError("找不到人物照片或视频")
    if output.exists():
        raise ValueError("输出目录已经存在，请指定新的目录，避免覆盖现有人物")
    for name in ("det_10g.onnx", "2d106det.onnx"):
        if not (face_models / name).is_file():
            raise ValueError(f"缺少人脸对齐模型：{face_models / name}")
    # 按独立包加载，保留上游 source.py 的相对导入，不污染应用的模块名。
    directory = ROOT / "third_party/nanoavatar/preparation"
    spec = importlib.util.spec_from_file_location(
        "nanoavatar_preparation", directory / "__init__.py",
        submodule_search_locations=[str(directory)],
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    from nanoavatar_preparation.source import VideoSource

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="avatar-prepare-", dir=output.parent) as temporary:
        work = Path(temporary)
        image = source.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
        pixels = _read_source(source, image)
        height, width = pixels[0].shape[:2]
        height, width = height // 2 * 2, width // 2 * 2
        if any(frame.shape != (height, width, 3) for frame in pixels):
            pixels = [np.asarray(Image.fromarray(frame).resize((width, height), Image.Resampling.LANCZOS))
                      for frame in pixels]
        normalized = work / "source.mp4"
        _write_video(normalized, pixels, width, height)
        avatar = VideoSource(normalized, work / "cache", face_models)
        try:
            if avatar.fps != 24:
                raise ValueError("素材未能转换为 24 fps")
            package = work / "package"
            (package / "masks").mkdir(parents=True)
            frames = []
            for index, (geometry, mask) in enumerate(zip(avatar.geometry, avatar.masks)):
                mask_name = f"masks/{index:04d}.png"
                (package / mask_name).write_bytes(mask)
                frames.append({**geometry, "crop_width": 210, "crop_height": 280,
                               "mask": mask_name})
            # Android 按连续前进的解码序号播放往返视频，脸部元数据只存正向帧。
            indices = list(range(avatar.count)) + list(range(avatar.count - 2, 0, -1))
            _write_video(package / "loop.mp4",
                         [avatar.frames[index] for index in indices], avatar.width, avatar.height)
            (package / "aligned_faces_rgb.bin").write_bytes(avatar._faces_rgb.tobytes())
            (package / "repair_rgb.raw").write_bytes(avatar.repair.tobytes())
            manifest = {
                "version": 1, "width": avatar.width, "height": avatar.height,
                "source_fps": 24, "frame_count": avatar.count,
                "loop_frames": 2 * (avatar.count - 1), "video": "loop.mp4", "frames": frames,
                "miaoban_source_kind": "photo" if image else "video",
                "miaoban_preparer": "experimental-v1",
            }
            (package / "avatar.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
            shutil.copyfile(ROOT / "third_party/nanoavatar/LICENSE", package / "NanoAvatar-LICENSE.txt")
            package.rename(output)
        finally:
            avatar.close()
    print(f"人物包已写入：{output}。仍需真机验证口型、遮罩和音画同步。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--face-models", type=Path, required=True)
    parser.add_argument("--ffmpeg", default="", help=argparse.SUPPRESS)
    args = parser.parse_args()
    prepare(args.source.resolve(), args.output.resolve(), args.face_models.resolve())
