"""将原始动态表情导出为可复用的透明素材。

只读取源 GIF，不修改原文件。每个表情导出为：

* Flutter 载体面部使用的无损动态 WebP；
* 便于普通图片查看器检查的动态 GIF；
* 用首帧制作的透明 PNG 预览图。
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from PIL import Image, ImageChops, ImageSequence


PROJECT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = PROJECT.parent / "emotes"
DEFAULT_OUTPUT = PROJECT.parent / "emotes_transparent"


def remove_black_background(frame: Image.Image) -> Image.Image:
    rgba = frame.convert("RGBA")
    red, green, blue, _ = rgba.split()
    luminance = ImageChops.lighter(red, ImageChops.lighter(green, blue))

    # 原素材使用不透明黑色圆底；短透明度渐变可保留白色五官和彩色点缀的平滑边缘。
    alpha = luminance.point(
        lambda value: 0 if value <= 8 else min(255, round((value - 8) * 1.12))
    )
    rgba.putalpha(alpha)
    return rgba


def crop_to_animation(frames: list[Image.Image]) -> list[Image.Image]:
    visible = [box for frame in frames if (box := frame.getchannel("A").getbbox())]
    if not visible:
        return frames

    left = min(box[0] for box in visible)
    top = min(box[1] for box in visible)
    right = max(box[2] for box in visible)
    bottom = max(box[3] for box in visible)
    pad_x = max(4, round((right - left) * 0.08))
    pad_y = max(4, round((bottom - top) * 0.10))
    canvas_width, canvas_height = frames[0].size
    crop = (
        max(0, left - pad_x),
        max(0, top - pad_y),
        min(canvas_width, right + pad_x),
        min(canvas_height, bottom + pad_y),
    )
    return [frame.crop(crop) for frame in frames]


def gif_frame(frame: Image.Image) -> Image.Image:
    # GIF 只有一个透明调色板索引，不支持半透明；预留 255 号索引，其余用于颜色。
    palette = frame.convert("RGB").quantize(colors=255)
    palette_data = palette.getpalette() or []
    palette_data = (palette_data + [0] * 768)[:768]
    palette_data[255 * 3 : 255 * 3 + 3] = [0, 0, 0]
    palette.putpalette(palette_data)
    transparent = frame.getchannel("A").point(lambda value: 255 if value < 32 else 0)
    palette.paste(255, mask=transparent)
    palette.info["transparency"] = 255
    palette.info["disposal"] = 2
    return palette


def export(source: Path, output_root: Path) -> dict[str, object]:
    webp_dir = output_root / "animated_webp"
    gif_dir = output_root / "animated_gif"
    preview_dir = output_root / "preview_png"
    for directory in (webp_dir, gif_dir, preview_dir):
        directory.mkdir(parents=True, exist_ok=True)

    with Image.open(source) as image:
        frames = []
        durations = []
        for frame in ImageSequence.Iterator(image):
            durations.append(
                max(
                    20,
                    int(frame.info.get("duration", image.info.get("duration", 100))),
                )
            )
            # ImageSequence 会复用解码画布，必须立即转换每帧，避免引用最终都指向末帧。
            frames.append(remove_black_background(frame))
        frames = crop_to_animation(frames)
        loop = int(image.info.get("loop", 0))

        webp_path = webp_dir / f"{source.stem}.webp"
        frames[0].save(
            webp_path,
            format="WEBP",
            save_all=True,
            append_images=frames[1:],
            duration=durations,
            loop=loop,
            lossless=True,
            method=6,
        )

        converted_gif = [gif_frame(frame) for frame in frames]
        gif_path = gif_dir / source.name
        converted_gif[0].save(
            gif_path,
            format="GIF",
            save_all=True,
            append_images=converted_gif[1:],
            duration=durations,
            loop=loop,
            transparency=255,
            disposal=2,
            optimize=False,
        )

        preview_path = preview_dir / f"{source.stem}.png"
        frames[0].save(preview_path, format="PNG", optimize=True)

    return {
        "name": source.stem,
        "frames": len(frames),
        "width": frames[0].width,
        "height": frames[0].height,
        "duration_ms": sum(durations),
        "webp": webp_path.relative_to(output_root).as_posix(),
        "gif": gif_path.relative_to(output_root).as_posix(),
        "preview": preview_path.relative_to(output_root).as_posix(),
    }


def write_readme(output_root: Path, count: int) -> None:
    (output_root / "README.txt").write_text(
        "喵伴透明表情素材\n"
        "==================\n\n"
        f"共 {count} 组表情，源文件位于 E:\\毕设设计\\emotes，源文件没有修改。\n\n"
        "animated_webp：透明动态 WebP，边缘平滑，推荐用于 Flutter 机器人面罩。\n"
        "animated_gif：透明动态 GIF，便于普通看图软件预览。\n"
        "preview_png：每个表情第一帧的透明 PNG，便于快速检查。\n"
        "manifest.csv：帧数、尺寸和动画时长清单。\n",
        encoding="utf-8-sig",
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    sources = sorted(args.source.glob("*.gif"))
    if not sources:
        raise SystemExit(f"No GIF files found in {args.source}")

    rows = []
    for source in sources:
        row = export(source, args.output)
        rows.append(row)
        print(
            f"{source.name}: {row['frames']} frames -> "
            f"{row['webp']} + {row['gif']}"
        )

    manifest = args.output / "manifest.csv"
    with manifest.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    write_readme(args.output, len(rows))
    print(f"Exported {len(rows)} expressions to {args.output}")


if __name__ == "__main__":
    main()
