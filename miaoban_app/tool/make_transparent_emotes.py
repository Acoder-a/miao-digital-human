"""从原始黑底 GIF 制作透明动态 WebP 面部素材。

源表情属于项目原始素材，脚本只写入衍生显示文件：去除黑色像素，
同时保留动画、彩色装饰和五官的抗锯齿边缘。
"""

from pathlib import Path

from PIL import Image, ImageChops, ImageSequence


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "assets" / "emotes"
OUTPUT = ROOT / "assets" / "emote_faces"


def transparent_frame(frame: Image.Image) -> Image.Image:
    rgba = frame.convert("RGBA")
    red, green, blue, _ = rgba.split()
    luminance = ImageChops.lighter(red, ImageChops.lighter(green, blue))

    # 去掉不透明黑色圆底；短渐变保留原素材的抗锯齿边缘，避免变成锯齿状二值图。
    alpha = luminance.point(
        lambda value: 0 if value <= 8 else min(255, round((value - 8) * 1.12))
    )
    rgba.putalpha(alpha)
    return rgba


def convert(source: Path, output: Path) -> None:
    with Image.open(source) as image:
        frames = [transparent_frame(frame) for frame in ImageSequence.Iterator(image)]
        durations = [
            frame.info.get("duration", image.info.get("duration", 100))
            for frame in ImageSequence.Iterator(image)
        ]
        bounds = [frame.getchannel("A").getbbox() for frame in frames]
        visible = [bound for bound in bounds if bound is not None]
        if visible:
            left = min(bound[0] for bound in visible)
            top = min(bound[1] for bound in visible)
            right = max(bound[2] for bound in visible)
            bottom = max(bound[3] for bound in visible)
            pad_x = max(4, round((right - left) * 0.08))
            pad_y = max(4, round((bottom - top) * 0.10))
            crop = (
                max(0, left - pad_x),
                max(0, top - pad_y),
                min(image.width, right + pad_x),
                min(image.height, bottom + pad_y),
            )
            frames = [frame.crop(crop) for frame in frames]
        frames[0].save(
            output,
            format="WEBP",
            save_all=True,
            append_images=frames[1:],
            duration=durations,
            loop=image.info.get("loop", 0),
            lossless=True,
            method=6,
        )


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for source in sorted(SOURCE.glob("*.gif")):
        output = OUTPUT / f"{source.stem}.webp"
        convert(source, output)
        print(f"{source.name} -> {output.name}")


if __name__ == "__main__":
    main()
