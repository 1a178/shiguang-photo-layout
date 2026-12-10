"""Millimetre MaxRects (best short-side / area fit), with exact gap inflation."""
from __future__ import annotations

import math
import copy
from collections import Counter, defaultdict
from dataclasses import dataclass

from .imaging import check_cancel
from .model import Placement, Sheet, natural_key

EPS = 1e-7


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float


class Bin:
    def __init__(self, settings):
        self.s = settings
        self.free = [Rect(0, 0, settings.width_mm - 2 * settings.margin + settings.gap,
                          settings.height_mm - 2 * settings.margin + settings.gap)]
        self.sheet = Sheet()

    def fit(self, w, h, rotate=True, strategy="short"):
        best = None
        for f in self.free:
            for a, b, r in [(w, h, 0)] + ([(h, w, 90)] if rotate else []):
                a, b = a + self.s.gap, b + self.s.gap
                if a <= f.w + EPS and b <= f.h + EPS:
                    short, long = sorted((f.w - a, f.h - b))
                    score = (short, long, f.y, f.x) if strategy == "short" else (f.w * f.h - a * b, short, f.y, f.x)
                    if best is None or score < best[0]:
                        best = (score, Rect(f.x, f.y, a, b), r)
        return best

    def place(self, photo_id, fit):
        _, used, rotation = fit
        self.occupy(used)
        self.sheet.placements.append(Placement(photo_id, used.x + self.s.margin, used.y + self.s.margin,
                                              used.w - self.s.gap, used.h - self.s.gap, rotation))

    def occupy(self, used):
        new = []
        for f in self.free:
            if used.x >= f.x + f.w - EPS or used.x + used.w <= f.x + EPS or used.y >= f.y + f.h - EPS or used.y + used.h <= f.y + EPS:
                new.append(f)
                continue
            if used.x > f.x + EPS:
                new.append(Rect(f.x, f.y, used.x - f.x, f.h))
            if used.x + used.w < f.x + f.w - EPS:
                new.append(Rect(used.x + used.w, f.y, f.x + f.w - used.x - used.w, f.h))
            if used.y > f.y + EPS:
                new.append(Rect(f.x, f.y, f.w, used.y - f.y))
            if used.y + used.h < f.y + f.h - EPS:
                new.append(Rect(f.x, used.y + used.h, f.w, f.y + f.h - used.y - used.h))
        # Dedup before containment removal; equal rectangles must not remove each other.
        unique = list(dict.fromkeys(new))
        self.free = [f for i, f in enumerate(unique) if not any(
            i != j and f.x >= g.x - EPS and f.y >= g.y - EPS and
            f.x + f.w <= g.x + g.w + EPS and f.y + f.h <= g.y + g.h + EPS
            for j, g in enumerate(unique))]


def grouping_key(photo, grouping):
    return photo.folder if grouping == "strict" else photo.year if grouping == "prefer" else "all"


def pack_free(photos, settings, progress=None, cancel=None):
    groups = defaultdict(list)
    folder_ids = defaultdict(set)
    for p in photos:
        groups[grouping_key(p, settings.grouping)].append(p)
        folder_ids[p.folder].add(p.id)
    output = []
    done = 0
    for group in sorted(groups, key=natural_key):
        items = groups[group]
        best_bins = None
        best_score = None
        for sort_kind in ("area", "long", "short", "ratio"):
            for strategy in ("short", "area"):
                check_cancel(cancel)
                bins = []
                def key(p):
                    w, h = p.size(settings.levels)
                    k = {"area": w * h, "long": max(w, h), "short": min(w, h), "ratio": max(w / h, h / w)}[sort_kind]
                    return (natural_key(p.folder), -k, p.id) if settings.grouping == "prefer" else (-k, p.id)
                for p in sorted(items, key=key):
                    check_cancel(cancel)
                    w, h = p.size(settings.levels)
                    candidates = [(b.fit(w, h, settings.rotate, strategy), b) for b in bins]
                    candidates = [(f, b) for f, b in candidates if f is not None]
                    if candidates:
                        # Prefer an existing same-date sheet, but fill same-year leftovers.
                        fit, chosen = min(candidates, key=lambda fb: (
                            0 if settings.grouping != "prefer" or any(
                                q.photo_id in folder_ids[p.folder] for q in fb[1].sheet.placements) else 1,
                            fb[0][0]))
                    else:
                        chosen = Bin(settings)
                        fit = chosen.fit(w, h, settings.rotate, strategy)
                        if fit is None:
                            raise ValueError(f"{p.relative_path} 指定 {w:.2f} × {h:.2f} mm，无法放入安全区域；请明确调整尺寸。")
                        bins.append(chosen)
                    chosen.place(p.id, fit)
                # Prefer fewer sheets, then concentrate emptiness in the last sheets.
                areas = sorted(sum(q.w * q.h for q in b.sheet.placements) for b in bins)
                score = (len(bins), tuple(areas))
                if best_score is None or score < best_score:
                    best_bins, best_score = bins, score
        output.extend(b.sheet for b in best_bins or [])
        done += len(items)
        if progress:
            progress(done, len(photos), f"自由拼版：{group}")
    return output


def pack_grid(photos, settings, count, progress=None, cancel=None):
    groups = defaultdict(list)
    for p in photos:
        groups[grouping_key(p, settings.grouping)].append(p)
    sheets = []
    done = 0
    for group in sorted(groups, key=natural_key):
        items = sorted(groups[group], key=lambda p: (natural_key(p.folder), natural_key(p.relative_path)))
        for start in range(0, len(items), count):
            check_cancel(cancel)
            batch = items[start:start + count]
            candidates = []
            # Evaluate every rectangular factorization and per-photo rotation.
            for cols in range(1, count + 1):
                if count % cols:
                    continue
                rows = count // cols
                cw = (settings.width_mm - 2 * settings.margin - (cols - 1) * settings.gap) / cols
                ch = (settings.height_mm - 2 * settings.margin - (rows - 1) * settings.gap) / rows
                if min(cw, ch) <= 0:
                    continue
                placements = []
                for i, p in enumerate(batch):
                    w, h = p.size(settings.levels)
                    options = [(min(cw / w, ch / h), w, h, 0)]
                    if settings.rotate:
                        options.append((min(cw / h, ch / w), h, w, 90))
                    scale, w, h, rotation = max(options, key=lambda v: v[0])
                    w, h = w * scale, h * scale
                    placements.append(Placement(p.id, settings.margin + i % cols * (cw + settings.gap) + (cw - w) / 2,
                                                settings.margin + i // cols * (ch + settings.gap) + (ch - h) / 2,
                                                w, h, rotation, "grid"))
                candidates.append(placements)
            if not candidates:
                raise ValueError("当前边距和间隙无法容纳此固定数量网格")
            sheets.append(Sheet(max(candidates, key=lambda ps: sum(p.w * p.h for p in ps))))
            done += len(batch)
            if progress:
                progress(done, len(photos), f"{count} 图拼版")
    return sheets


def auto_layout(project, photo_ids=None, progress=None, cancel=None, paper=None):
    paper = copy.deepcopy(paper) if paper is not None else project.paper_for(Sheet())
    paper.validate()
    settings = project.settings_for(Sheet(paper=paper))
    settings.validate()
    photos = [p for p in project.photos if not p.excluded and (photo_ids is None or p.id in photo_ids)]
    if not photos:
        return []
    # Membership index is local to the task (no global mutable packing state).
    if settings.mode == "free":
        sheets = pack_free(photos, settings, progress, cancel)
    else:
        sheets = pack_grid(photos, settings, int(settings.mode), progress, cancel)
    for sheet in sheets:
        sheet.paper = copy.deepcopy(paper)
    return sheets


def find_slot(sheet, photo, settings):
    b = Bin(settings)
    for q in sheet.placements:
        b.occupy(Rect(q.x - settings.margin, q.y - settings.margin, q.w + settings.gap, q.h + settings.gap))
    w, h = photo.size(settings.levels)
    fit = b.fit(w, h, settings.rotate)
    if not fit:
        raise ValueError("当前相纸放不下指定尺寸，可新建相纸或调整尺寸。")
    b.place(photo.id, fit)
    return b.sheet.placements[0]


def validate_layout(project, require_all=True, check_files=False, cancel=None):
    errors, warnings = [], []
    try:
        project.settings.validate()
    except ValueError as e:
        return [str(e)], []
    photos = project.by_id
    counts = Counter()
    for i, sheet in enumerate(project.sheets, 1):
        check_cancel(cancel)
        try:
            paper = project.paper_for(sheet)
            paper.validate()
            s = project.settings_for(sheet)
        except ValueError as e:
            errors.append(f"相纸 {i:03d}：{e}")
            continue
        if paper.template_id:
            from .templates import TEMPLATES
            template = TEMPLATES.get(paper.template_id)
            if template is None or len(sheet.placements) != template.count or any(q.frame is None for q in sheet.placements):
                errors.append(f"相纸 {i:03d}：模板图框数量与照片不一致，请重新应用模板")
        if not sheet.placements:
            warnings.append(f"相纸 {i:03d} 为空白，导出前请删除")
        for q in sheet.placements:
            counts[q.photo_id] += 1
            p = photos.get(q.photo_id)
            if p is None:
                errors.append(f"相纸 {i:03d} 引用了不存在的照片")
                continue
            prefix = f"相纸 {i:03d} / {p.relative_path}"
            if p.excluded:
                errors.append(prefix + " 已排除但仍在拼版中")
            vals = (q.x, q.y, q.w, q.h)
            if not all(math.isfinite(v) for v in vals) or min(q.w, q.h) <= 0 or q.rotation not in (0, 90, 180, 270):
                errors.append(prefix + " 布局数值无效")
                continue
            if q.x < s.margin - EPS or q.y < s.margin - EPS or q.x + q.w > s.width_mm - s.margin + EPS or q.y + q.h > s.height_mm - s.margin + EPS:
                errors.append(prefix + " 超出安全区域")
            if q.fill not in {"contain", "cover"} or not 0 <= q.focus_x <= 1 or not 0 <= q.focus_y <= 1 or not 1 <= q.zoom <= 8:
                errors.append(prefix + " 图框填充参数无效")
            if q.frame:
                if len(q.frame) != 4 or not all(math.isfinite(v) for v in q.frame) or min(q.frame[2:]) <= 0:
                    errors.append(prefix + " 模板图框无效")
                    continue
                fx, fy, fw, fh = q.frame
                if fx < s.margin - EPS or fy < s.margin - EPS or fx + fw > s.width_mm - s.margin + EPS or fy + fh > s.height_mm - s.margin + EPS:
                    errors.append(prefix + " 模板图框超出安全区域")
                if q.x < fx - EPS or q.y < fy - EPS or q.x + q.w > fx + fw + EPS or q.y + q.h > fy + fh + EPS:
                    errors.append(prefix + " 照片超出模板图框")
            ratio = p.ratio if q.rotation % 180 == 0 else 1 / p.ratio
            if q.fill == "contain" and abs(q.w / q.h - ratio) > max(1e-5, ratio * 1e-4):
                errors.append(prefix + " 照片长宽比已改变")
            if q.source == "free" and abs(max(q.w, q.h) - max(p.size(s.levels))) > 0.01:
                errors.append(prefix + " 与指定尺寸不一致（请重新拼版）")
            if p.locked_size and q.source == "template" and max(q.w, q.h) + .01 < max(p.size(s.levels)):
                errors.append(prefix + " 已锁定目标尺寸，模板不能缩小")
            pixels = max(p.width * (p.crop[2] - p.crop[0]), p.height * (p.crop[3] - p.crop[1])) if p.crop else max(p.width, p.height)
            dpi = pixels / (max(q.w, q.h) / 25.4)
            if dpi < 200:
                warnings.append(prefix + f" 清晰度约 {dpi:.0f} DPI，低于 200 DPI")
            if min(q.w / s.width_mm * s.pixels[0], q.h / s.height_mm * s.pixels[1]) < 1:
                errors.append(prefix + " 打印尺寸不足一个像素")
        for a, q in enumerate(sheet.placements):
            for r in sheet.placements[a + 1:]:
                ax, ay, aw, ah = q.frame or (q.x, q.y, q.w, q.h)
                bx, by, bw, bh = r.frame or (r.x, r.y, r.w, r.h)
                if not (ax + aw + s.gap <= bx + EPS or bx + bw + s.gap <= ax + EPS or
                        ay + ah + s.gap <= by + EPS or by + bh + s.gap <= ay + EPS):
                    errors.append(f"相纸 {i:03d}：照片重叠或间隙不足 {s.gap:g} mm")
    for p in project.photos:
        check_cancel(cancel)
        if counts[p.id] > 1:
            errors.append(p.relative_path + " 重复参与拼版")
        if not p.excluded and not counts[p.id] and require_all:
            errors.append(p.relative_path + " 尚未拼版")
        if check_files and counts[p.id]:
            try:
                path = project.path(p)
                stat = path.stat()
                if p.fingerprint and f"{stat.st_size}:{stat.st_mtime_ns}" != p.fingerprint:
                    errors.append(p.relative_path + " 源文件已变化；请重新导入核对尺寸和裁剪")
            except (OSError, ValueError) as e:
                errors.append(p.relative_path + " 无法读取：" + str(e))
    return list(dict.fromkeys(errors)), warnings
