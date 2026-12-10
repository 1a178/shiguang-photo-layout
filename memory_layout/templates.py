"""Data-driven rectangular collage templates, expressed in normalized coordinates."""
from __future__ import annotations

from dataclasses import dataclass

from .model import Placement


@dataclass(frozen=True)
class Template:
    id: str
    name: str
    count: int
    category: str
    frames: tuple[tuple[float, float, float, float], ...]
    hero: int = -1


def bands(axis, counts, weights=None):
    """Split the canvas into bands, then split every band evenly across its other axis."""
    weights = weights or [1] * len(counts)
    total = sum(weights)
    start = 0.0
    frames = []
    for count, weight in zip(counts, weights):
        span = weight / total
        for i in range(count):
            if axis == "rows":
                frames.append((i / count, start, 1 / count, span))
            else:
                frames.append((start, i / count, span, 1 / count))
        start += span
    return tuple(frames)


def hero(axis, small_count, weight=.57, side="first", small_axis="rows"):
    if axis == "cols":
        main = (0 if side == "first" else 1 - weight, 0, weight, 1)
        rest = (weight if side == "first" else 0, 0, 1 - weight, 1)
    else:
        main = (0, 0 if side == "first" else 1 - weight, 1, weight)
        rest = (0, weight if side == "first" else 0, 1, 1 - weight)
    if small_axis == "vertical":
        counts = [1] * small_count
    elif small_axis == "horizontal":
        counts = [small_count]
    else:
        counts = [(small_count + 1) // 2, small_count // 2] if small_count > 1 else [1]
    cells = []
    x, y, w, h = rest
    for row, cols in enumerate(counts):
        for col in range(cols):
            cells.append((x + col * w / cols, y + row * h / len(counts),
                          w / cols, h / len(counts)))
    return (main, *cells)


_DEFINITIONS = [
    ("single", "单图完整", "经典宫格", bands("rows", [1])),
    ("single_cover", "单图满幅", "大小混合", bands("rows", [1])),
    ("two_lr", "左右双图", "经典宫格", bands("cols", [1, 1])),
    ("two_tb", "上下双图", "经典宫格", bands("rows", [1, 1])),
    ("two_left", "左大右小", "大小混合", bands("cols", [1, 1], [3, 2])),
    ("two_top", "上大下小", "大小混合", bands("rows", [1, 1], [3, 2])),
    ("three_left", "左一右二", "大小混合", hero("cols", 2)),
    ("three_right", "左二右一", "大小混合", hero("cols", 2, side="last")),
    ("three_top", "上一下二", "大小混合", bands("rows", [1, 2], [3, 2])),
    ("three_bottom", "上二下一", "大小混合", bands("rows", [2, 1], [2, 3])),
    ("three_rows", "横向三图", "经典宫格", bands("rows", [1, 1, 1])),
    ("three_cols", "纵向三图", "经典宫格", bands("cols", [1, 1, 1])),
    ("four_grid", "四宫格", "经典宫格", bands("rows", [2, 2])),
    ("four_left", "左一右三", "大小混合", hero("cols", 3, .60, small_axis="vertical")),
    ("four_right", "左三右一", "大小混合", hero("cols", 3, .60, "last", "vertical")),
    ("four_top", "上一下三", "大小混合", bands("rows", [1, 3], [3, 2])),
    ("four_bottom", "上三下一", "大小混合", bands("rows", [3, 1], [2, 3])),
    ("four_stripes", "四条横幅", "横竖混合", bands("rows", [1, 1, 1, 1])),
    ("five_hero", "一大四小", "大小混合", hero("cols", 4)),
    ("five_23", "上二下三", "经典宫格", bands("rows", [2, 3])),
    ("five_32", "上三下二", "经典宫格", bands("rows", [3, 2])),
    ("five_right", "四小一大", "大小混合", hero("cols", 4, side="last")),
    ("six_23", "两行三列", "经典宫格", bands("rows", [3, 3])),
    ("six_32", "三行两列", "经典宫格", bands("rows", [2, 2, 2])),
    ("six_hero", "一大五小", "大小混合", hero("cols", 5)),
    ("six_42", "上四下二", "横竖混合", bands("rows", [4, 2], [2, 3])),
    ("six_24", "上二下四", "横竖混合", bands("rows", [2, 4], [3, 2])),
    ("seven_hero", "一大六小", "大小混合", hero("cols", 6)),
    ("seven_34", "上三下四", "经典宫格", bands("rows", [3, 4])),
    ("seven_43", "上四下三", "经典宫格", bands("rows", [4, 3])),
    ("eight_24", "两行四列", "经典宫格", bands("rows", [4, 4])),
    ("eight_42", "四行两列", "经典宫格", bands("rows", [2, 2, 2, 2])),
    ("eight_hero", "一大七小", "大小混合", hero("rows", 7, .40)),
    ("eight_35", "上三下五", "横竖混合", bands("rows", [3, 5])),
    ("nine_grid", "九宫格", "经典宫格", bands("rows", [3, 3, 3])),
    ("nine_hero", "一大八小", "大小混合", hero("rows", 8, .40)),
    ("nine_45", "上四下五", "横竖混合", bands("rows", [4, 5])),
    ("ten_25", "两行五列", "经典宫格", bands("rows", [5, 5])),
    ("ten_433", "上四中三下三", "经典宫格", bands("rows", [4, 3, 3])),
    ("ten_hero", "一大九小", "大小混合", hero("rows", 9, .40)),
    ("eleven_56", "上五下六", "经典宫格", bands("rows", [5, 6])),
    ("eleven_hero", "一大十小", "大小混合", hero("rows", 10, .40)),
    ("twelve_34", "三行四列", "经典宫格", bands("rows", [4, 4, 4])),
    ("twelve_43", "四行三列", "经典宫格", bands("rows", [3, 3, 3, 3])),
    ("twelve_hero", "一大十一小", "大小混合", hero("rows", 11, .40)),
]

TEMPLATES = {id: Template(id, name, len(frames), category, frames, 0 if "hero" in id else -1)
             for id, name, category, frames in _DEFINITIONS}


def frames_mm(template, paper):
    paper.validate()
    usable_w = paper.width_mm - 2 * paper.margin
    usable_h = paper.height_mm - 2 * paper.margin
    result = []
    for nx, ny, nw, nh in template.frames:
        if paper.orientation == "纵向":
            nx, ny, nw, nh = ny, nx, nh, nw
        left = paper.margin + nx * usable_w + (paper.gap / 2 if nx > 1e-8 else 0)
        top = paper.margin + ny * usable_h + (paper.gap / 2 if ny > 1e-8 else 0)
        right = paper.margin + (nx + nw) * usable_w - (paper.gap / 2 if nx + nw < 1 - 1e-8 else 0)
        bottom = paper.margin + (ny + nh) * usable_h - (paper.gap / 2 if ny + nh < 1 - 1e-8 else 0)
        if min(right - left, bottom - top) < 8:
            raise ValueError("当前相纸、边距和间隙使模板图框小于 8 mm；请调整参数。")
        result.append((left, top, right - left, bottom - top))
    return result


def apply_template(project, sheet, template_id):
    template = TEMPLATES[template_id]
    if len(sheet.placements) != template.count:
        raise ValueError(f"“{template.name}”需要 {template.count} 张照片，当前相纸有 {len(sheet.placements)} 张；请先补充或移出照片。")
    paper = project.paper_for(sheet)
    frames = frames_mm(template, paper)
    result = []
    for old, frame in zip(sheet.placements, frames):
        fill = "cover" if template_id == "single_cover" else "contain"
        q = Placement(old.photo_id, *frame, old.rotation, "template", list(frame), fill)
        refit_placement(project, q)
        photo = project.by_id[q.photo_id]
        if photo.locked_size and max(q.w, q.h) + .01 < max(photo.size(project.settings.levels)):
            raise ValueError(f"{photo.relative_path} 已锁定目标打印尺寸，当前模板图框放不下；请换模板或相纸规格。")
        result.append(q)
    return result


def refit_placement(project, q):
    if not q.frame:
        raise ValueError("当前照片不在模板图框内")
    fx, fy, fw, fh = q.frame
    if q.fill == "cover":
        q.x, q.y, q.w, q.h = fx, fy, fw, fh
    else:
        photo = project.by_id[q.photo_id]
        ratio = photo.ratio if q.rotation % 180 == 0 else 1 / photo.ratio
        w, h = (fw, fw / ratio) if fw / ratio <= fh else (fh * ratio, fh)
        q.x, q.y, q.w, q.h = fx + (fw - w) / 2, fy + (fh - h) / 2, w, h


def detach_template(project, sheet):
    """Keep all photos when a template sheet returns to freely editable layout."""
    paper = project.paper_for(sheet)
    paper.template_id = ""
    paper.mode = "free"
    for q in sheet.placements:
        if q.frame:
            q.fill = "contain"
            refit_placement(project, q)
            q.frame = None
            q.source = "manual"
            q.zoom = 1
