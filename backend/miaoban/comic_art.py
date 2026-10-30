"""将完整照片铺入相邻异形分镜，合成单页漫画。"""
from __future__ import annotations

import math
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps


SIDE = 1440
PAPER = "#fff8ed"
INK = "#292534"
LAYOUTS = {"auto", "story", "scrapbook", "grid", "diagonal", "custom", "circle"}
Polygon = list[tuple[float, float]]


def validate_captions(captions: list[str], count: int) -> list[str]:
    if not isinstance(captions, list) or len(captions) != count:
        raise ValueError("配文数量必须与照片数量一致")
    result = []
    for value in captions:
        if not isinstance(value, str):
            raise ValueError("配文必须是文字")
        caption = " ".join(value.split())
        if len(caption) > 12:
            raise ValueError("每条配文最多12个字符；不确定时可以留空")
        result.append(caption)
    return result


def validate_anchors(anchors: list[list[float]] | None, count: int, layout: str):
    if layout != "custom":
        return None
    if not isinstance(anchors, list) or len(anchors) != count:
        raise ValueError("自定义拼片须为每张图设置一个形状控制点")
    result = []
    for value in anchors:
        if (not isinstance(value, list) or len(value) != 2 or
                not all(isinstance(item, (int, float)) and math.isfinite(item) and
                        .06 <= item <= .94 for item in value)):
            raise ValueError("形状控制点必须位于画布内")
        point = (float(value[0]), float(value[1]))
        if any(math.dist(point, previous) < .09 for previous in result):
            raise ValueError("形状控制点之间距离过近")
        result.append(point)
    return result


def _font(size: int):
    bundled = Path(__file__).resolve().parent.parent / "assets" / "fonts" / "NotoSansSC-Bold.otf"
    for path in (os.getenv("MIAOBAN_CJK_FONT", ""), bundled,
                 "C:/Windows/Fonts/Noto Sans SC Bold (TrueType).otf",
                 "C:/Windows/Fonts/FZSTK.TTF", "C:/Windows/Fonts/STXINGKA.TTF",
                 "C:/Windows/Fonts/msyhbd.ttc",
                 "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
                 "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc"):
        if path and Path(path).is_file():
            return ImageFont.truetype(path, size=size)
    raise RuntimeError("缺少支持中文的绘图字体，无法生成漫画配文")


def _clip_half_plane(polygon: Polygon, a: float, b: float, c: float) -> Polygon:
    if not polygon:
        return []
    output: Polygon = []
    previous = polygon[-1]
    previous_value = a * previous[0] + b * previous[1] - c
    for current in polygon:
        current_value = a * current[0] + b * current[1] - c
        if (current_value <= 0) != (previous_value <= 0):
            fraction = previous_value / (previous_value - current_value)
            output.append((previous[0] + fraction * (current[0] - previous[0]),
                           previous[1] + fraction * (current[1] - previous[1])))
        if current_value <= 0:
            output.append(current)
        previous, previous_value = current, current_value
    return output


def _voronoi(sites: list[tuple[float, float]], bounds: tuple[float, float, float, float]) -> list[Polygon]:
    x0, y0, x1, y1 = bounds
    outer = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    polygons = []
    for index, (x, y) in enumerate(sites):
        polygon = outer[:]
        for other_index, (ox, oy) in enumerate(sites):
            if index == other_index:
                continue
            polygon = _clip_half_plane(polygon, ox - x, oy - y,
                                       (ox * ox + oy * oy - x * x - y * y) / 2)
        polygons.append(polygon)
    return polygons


def _sites(count: int, bounds: tuple[float, float, float, float], diagonal: bool = False):
    x0, y0, x1, y1 = bounds
    columns = math.ceil(math.sqrt(count))
    rows = math.ceil(count / columns)
    sites = []
    index = 0
    for row in range(rows):
        in_row = min(columns, count - index)
        for column in range(in_row):
            jitter_x = .08 if (row + column) % 2 else -.07
            jitter_y = .08 if column % 2 else -.07
            stagger = (.15 if row % 2 else -.1) if diagonal else 0.0
            x = x0 + (x1 - x0) * ((column + .5 + jitter_x + stagger) / in_row)
            y = y0 + (y1 - y0) * ((row + .5 + jitter_y) / rows)
            sites.append((max(x0 + .04, min(x1 - .04, x)),
                          max(y0 + .04, min(y1 - .04, y))))
            index += 1
    return sites


def _grid_polygons(count: int, bounds: tuple[float, float, float, float]) -> list[Polygon]:
    x0, y0, x1, y1 = bounds
    columns = math.ceil(math.sqrt(count))
    rows = math.ceil(count / columns)
    polygons = []
    index = 0
    for row in range(rows):
        in_row = min(columns, count - index)
        for column in range(in_row):
            left = x0 + (x1 - x0) * column / in_row
            right = x0 + (x1 - x0) * (column + 1) / in_row
            top = y0 + (y1 - y0) * row / rows
            bottom = y0 + (y1 - y0) * (row + 1) / rows
            polygons.append([(left, top), (right, top), (right, bottom), (left, bottom)])
            index += 1
    return polygons


def _panel_polygons(count: int, layout: str, anchors=None) -> list[Polygon]:
    whole = (0.0, 0.0, float(SIDE), float(SIDE))
    if count == 1:
        return [[(0, 0), (SIDE, 0), (SIDE, SIDE), (0, SIDE)]]
    if layout == "grid":
        return _grid_polygons(count, whole)
    if layout == "story":
        split = SIDE * (.54 if count <= 4 else .43)
        hero = [(0, 0), (SIDE, 0), (SIDE, split), (0, split)]
        lower = (0.0, split, float(SIDE), float(SIDE))
        return [hero] + _voronoi(_sites(count - 1, lower), lower)
    if layout == "custom":
        return _voronoi([(x * SIDE, y * SIDE) for x, y in anchors], whole)
    return _voronoi(_sites(count, whole, diagonal=layout == "diagonal"), whole)


def _safe_rectangle(mask: Image.Image, source_size: tuple[int, int]) -> tuple[int, int, int, int]:
    """在异形画面内部寻找不遮挡边缘的配文区域。"""
    width, height = mask.size
    sample_width = min(180, max(40, width // 5))
    sample_height = min(180, max(40, height // 5))
    small = mask.resize((sample_width, sample_height), Image.Resampling.NEAREST)
    small = small.filter(ImageFilter.MinFilter(5))
    pixels = small.load()
    heights = [0] * sample_width
    best = (0.0, (0, 0, sample_width, sample_height))
    source_width, source_height = source_size
    for bottom in range(sample_height):
        for x in range(sample_width):
            heights[x] = heights[x] + 1 if pixels[x, bottom] >= 128 else 0
        stack: list[int] = []
        for x in range(sample_width + 1):
            current_height = heights[x] if x < sample_width else 0
            while stack and heights[stack[-1]] > current_height:
                top_height = heights[stack.pop()]
                left = stack[-1] + 1 if stack else 0
                rectangle_width = x - left
                physical_width = rectangle_width * width / sample_width
                physical_height = top_height * height / sample_height
                scale = min(physical_width / source_width, physical_height / source_height)
                if scale > best[0]:
                    best = (scale, (left, bottom - top_height + 1, x, bottom + 1))
            stack.append(x)
    left, top, right, bottom = best[1]
    return (round(left * width / sample_width), round(top * height / sample_height),
            round(right * width / sample_width), round(bottom * height / sample_height))


def _fixed_safe_rectangle(mask: Image.Image, source_size: tuple[int, int]) -> tuple[int, int, int, int]:
    """按原图宽高比寻找画面内最大矩形，尽量保留完整照片。"""
    width, height = mask.size
    source_width, source_height = source_size
    if source_width <= 0 or source_height <= 0:
        return (0, 0, width, height)
    ratio = source_width / source_height
    sample_width = min(120, width)
    sample_height = min(120, height)
    small = mask.resize((sample_width, sample_height), Image.Resampling.NEAREST)
    pixels = small.load()
    valid = [[pixels[x, y] >= 128 for x in range(sample_width)] for y in range(sample_height)]
    best_metric = 0.0
    best_rect = (0, 0, sample_width, sample_height)
    for top in range(sample_height):
        good = [True] * sample_width
        for bottom in range(top, sample_height):
            row = valid[bottom]
            for x in range(sample_width):
                good[x] = good[x] and row[x]
            run_start = 0
            run_len = 0
            cur_start = 0
            cur_len = 0
            for x in range(sample_width):
                if good[x]:
                    cur_len += 1
                else:
                    if cur_len > run_len:
                        run_len = cur_len
                        run_start = cur_start
                    cur_start = x + 1
                    cur_len = 0
            if cur_len > run_len:
                run_len = cur_len
                run_start = cur_start
            h = bottom - top + 1
            if run_len >= ratio * h * 0.96 and h > best_metric:
                best_metric = float(h)
                best_rect = (run_start, top, run_start + run_len, bottom + 1)
    if best_metric == 0:
        return _safe_rectangle(mask, source_size)
    left_s, top_s, right_s, bottom_s = best_rect
    left = round(left_s * width / sample_width)
    top = round(top_s * height / sample_height)
    right = round(right_s * width / sample_width)
    bottom = round(bottom_s * height / sample_height)
    rect_width = max(1, right - left)
    rect_height = max(1, bottom - top)
    scale = min(rect_width / ratio, rect_height)
    final_height = int(round(scale))
    final_width = int(round(scale * ratio))
    cx = (left + right) // 2
    cy = (top + bottom) // 2
    x0 = max(0, cx - final_width // 2)
    y0 = max(0, cy - final_height // 2)
    x1 = min(width, x0 + final_width)
    y1 = min(height, y0 + final_height)
    return (x0, y0, x1, y1)


def _caption(canvas: Image.Image, area: tuple[int, int, int, int], caption: str):
    if not caption:
        return
    x0, y0, x1, y1 = area
    width = max(1, x1 - x0)
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    size = max(18, min(64, int(width / max(4, len(caption) + 1))))
    while True:
        font = _font(size)
        text_box = draw.textbbox((0, 0), caption, font=font)
        pad = max(8, size // 3)
        if text_box[2] - text_box[0] + 2 * pad <= width - 16 or size <= 12:
            break
        size -= 2
    text_width = text_box[2] - text_box[0]
    text_height = text_box[3] - text_box[1]
    bubble_width = min(width - 16, text_width + 2 * pad)
    bubble_height = text_height + 2 * pad
    bx = x0 + (width - bubble_width) // 2
    by = max(y0 + 8, y1 - bubble_height - 12)
    draw.rounded_rectangle(
        (bx, by, bx + bubble_width, by + bubble_height),
        radius=18, fill=(0, 0, 0, 170), outline=(255, 255, 255, 180), width=2,
    )
    draw.text(
        (bx + pad, by + pad - text_box[1]), caption, font=font,
        fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(30, 30, 30, 255),
    )
    canvas.paste(overlay, (0, 0), overlay)


def _paste_panel(canvas: Image.Image, path: Path, polygon: Polygon, caption: str,
                 single: bool = False):
    """等比例铺图并用形状蒙版裁切，不拉伸人物或物体。"""
    coordinates = [(round(x), round(y)) for x, y in polygon]
    x0 = max(0, min(x for x, _ in coordinates))
    y0 = max(0, min(y for _, y in coordinates))
    x1 = min(SIDE, max(x for x, _ in coordinates))
    y1 = min(SIDE, max(y for _, y in coordinates))
    width, height = x1 - x0, y1 - y0
    if width <= 0 or height <= 0:
        raise ValueError("拼片形状无效")
    local = [(x - x0, y - y0) for x, y in coordinates]
    mask = Image.new("L", (width, height), 0)
    ImageDraw.Draw(mask).polygon(local, fill=255)
    with Image.open(path) as opened:
        source = ImageOps.exif_transpose(opened).convert("RGB")
    # 等比例缩放保留面部与透视；异形边缘只做必要裁切。
    covered = ImageOps.fit(source, (width, height), Image.Resampling.LANCZOS)
    canvas.paste(covered, (x0, y0), mask)
    if caption:
        safe = (0, 0, width, height) if single else _safe_rectangle(mask, source.size)
        sx0, sy0, sx1, sy1 = safe
        _caption(canvas, (x0 + sx0, y0 + sy0, x0 + sx1, y0 + sy1), caption)


def _paste_circle(canvas: Image.Image, path: Path, caption: str):
    """在其他画面上方叠加圆形分镜。"""
    diameter = round(SIDE * .31)
    left = round(SIDE * .50 - diameter / 2)
    top = round(SIDE * .035)
    with Image.open(path) as opened:
        source = ImageOps.exif_transpose(opened).convert("RGB")
    covered = ImageOps.fit(source, (diameter, diameter), Image.Resampling.LANCZOS)
    mask_large = Image.new("L", (diameter * 3, diameter * 3), 0)
    ImageDraw.Draw(mask_large).ellipse((0, 0, diameter * 3 - 1, diameter * 3 - 1), fill=255)
    mask = mask_large.resize((diameter, diameter), Image.Resampling.LANCZOS)
    canvas.paste(covered, (left, top), mask)
    draw = ImageDraw.Draw(canvas)
    draw.ellipse((left, top, left + diameter - 1, top + diameter - 1),
                 outline=PAPER, width=12)
    draw.ellipse((left + 6, top + 6, left + diameter - 7, top + diameter - 7),
                 outline=INK, width=4)
    if caption:
        _caption(canvas, (left + 50, top + diameter // 2,
                          left + diameter - 50, top + diameter - 30), caption)


def compose_comic(paths: list[Path], captions: list[str], layout: str, output: Path,
                  anchors: list[list[float]] | None = None) -> dict:
    if not 1 <= len(paths) <= 9:
        raise ValueError("请选择1至9张图片")
    captions = validate_captions(captions, len(paths))
    if layout not in LAYOUTS:
        raise ValueError("不支持的漫画排版")
    anchors = validate_anchors(anchors, len(paths), layout)
    chosen = "single" if len(paths) == 1 else "mosaic" if layout in {"auto", "scrapbook"} else layout
    base_count = len(paths) - 1 if chosen == "circle" else len(paths)
    polygons = _panel_polygons(base_count, "auto" if chosen == "circle" else chosen, anchors)
    canvas = Image.new("RGB", (SIDE, SIDE), PAPER)
    for path, caption, polygon in zip(paths[:base_count], captions[:base_count], polygons):
        _paste_panel(canvas, path, polygon, caption, single=base_count == 1)
    if base_count > 1:
        seams = ImageDraw.Draw(canvas)
        for polygon in polygons:
            points = [(round(x), round(y)) for x, y in polygon]
            seams.line(points + points[:1], fill=PAPER, width=8, joint="curve")
            seams.line(points + points[:1], fill=INK, width=2, joint="curve")
    if chosen == "circle":
        _paste_circle(canvas, paths[-1], captions[-1])
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_suffix(".pending.jpg")
    canvas.save(temp, format="JPEG", quality=93, optimize=True)
    temp.replace(output)
    return {"path": str(output), "count": len(paths), "width": SIDE, "height": SIDE,
            "captions": captions, "layout": layout, "actual_layout": chosen,
            "anchors": [list(point) for point in anchors] if anchors else None}
