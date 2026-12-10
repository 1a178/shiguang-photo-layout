"""Resumable Windows export: write into the final directory, never rename it."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import os
import time
import uuid
from pathlib import Path

from PIL import Image, ImageCms, ImageDraw

from .imaging import SRGB_BYTES, Cancelled, check_cancel, font, render_sheet
from .model import save_project, statistics
from .packing import validate_layout

MARKER = ".memory-layout-incomplete.json"
COMPLETE = ".memory-layout-complete.json"


class ExportError(ValueError):
    """An actionable export failure; already written files remain available."""


def _identity(project):
    snapshot = project.data()
    payload = {key: snapshot[key] for key in ("root", "photos", "sheets", "settings")}
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _replace_with_retry(source, target, attempts=4, delay=.15):
    """Retry a single file publication after transient Windows sharing violations."""
    last_error = None
    for attempt in range(attempts):
        try:
            os.replace(source, target)
            return
        except PermissionError as exc:
            last_error = exc
            if attempt < attempts - 1:
                time.sleep(delay * (attempt + 1))
    # On some Windows folders, creation is allowed although rename is denied.
    # Copy only to a NEW name, never over an existing user file. The incomplete
    # marker stays until a separate full verification succeeds.
    if target.exists():
        raise last_error
    try:
        digest = hashlib.sha256()
        with source.open("rb") as src, target.open("xb") as dst:
            for block in iter(lambda: src.read(1024 * 1024), b""):
                dst.write(block)
                digest.update(block)
            dst.flush()
            os.fsync(dst.fileno())
        copied = hashlib.sha256()
        with target.open("rb") as f:
            for block in iter(lambda: f.read(1024 * 1024), b""):
                copied.update(block)
        if copied.digest() != digest.digest():
            raise OSError("备用复制校验失败；未完成文件已保留")
        try:
            source.unlink(missing_ok=True)
        except OSError:
            logging.warning("Could not remove validated temporary copy: %s", source)
    except OSError as exc:
        raise ExportError(f"文件发布被 Windows 拒绝，备用复制也失败：{exc}") from exc


def _atomic_text(target, content, encoding="utf-8"):
    part = target.with_name(target.name + "." + uuid.uuid4().hex + ".part")
    with part.open("w", encoding=encoding, newline="") as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())
    _replace_with_retry(part, target)


def _atomic_jpeg(image, target, **options):
    # Keep transient bytes OUTSIDE 冲洗照片: that folder contains final JPGs only.
    part = target.parent.parent / ("." + target.name + "." + uuid.uuid4().hex + ".part")
    with part.open("wb") as f:
        image.save(f, "JPEG", **options)
        f.flush()
        os.fsync(f.fileno())
    _replace_with_retry(part, target)


def _jpeg_ok(path, pixels=None, dpi=None, icc=False):
    try:
        with Image.open(path) as im:
            if im.format != "JPEG" or im.mode != "RGB":
                return False
            if pixels and im.size != pixels:
                return False
            if dpi and tuple(round(v) for v in im.info.get("dpi", (0, 0))) != (dpi, dpi):
                return False
            if icc:
                profile_bytes = im.info.get("icc_profile")
                if not profile_bytes:
                    return False
                profile = ImageCms.ImageCmsProfile(io.BytesIO(profile_bytes))
                if not ImageCms.getProfileName(profile).strip().casefold().startswith("srgb"):
                    return False
            im.verify()
        with Image.open(path) as decoded:
            decoded.load()
        return True
    except (OSError, SyntaxError, ValueError, TypeError):
        return False


def _index_image(print_image, project, sheet, index, photos):
    paper = project.paper_for(sheet)
    thumb = print_image.copy()
    thumb.thumbnail((1000, 1000))
    result = Image.new("RGB", (1000, thumb.height + 45 + 25 * len(sheet.placements)), "white")
    result.paste(thumb, (0, 0))
    draw = ImageDraw.Draw(result)
    face = font(16)
    draw.text((10, thumb.height + 6), f"相纸 {index + 1:03d} · 仅供核对，勿发送冲洗商家", font=face, fill="#805536")
    for j, q in enumerate(sheet.placements, 1):
        p = photos[q.photo_id]
        cx = round((q.x + q.w / 2) / paper.width_mm * thumb.width)
        cy = round((q.y + q.h / 2) / paper.height_mm * thumb.height)
        draw.rectangle((cx - 14, cy - 12, cx + 16, cy + 13), fill="white", outline="#805536")
        draw.text((cx - 10, cy - 10), str(j), font=face, fill="black")
        draw.text((10, thumb.height + 35 + (j - 1) * 25),
                  f"{j:02d} | {p.relative_path} | {q.w:.2f} × {q.h:.2f} mm | 旋转 {q.rotation}°",
                  font=face, fill="black")
    thumb.close()
    return result


def print_relative(project, sheet, index):
    paper = project.paper_for(sheet)
    folder = paper.preset
    if folder == "自定义":
        folder = f"自定义规格/{paper.width_mm:g}x{paper.height_mm:g}mm_{paper.dpi}DPI"
    safe = paper.preset if paper.preset != "自定义" else "自定义"
    return Path(folder) / f"{index + 1:03d}_{safe}_{paper.orientation}.jpg"


def _write_metadata(project, destination, photos, warnings):
    target = destination / "拼版明细.csv"
    part = target.with_name(target.name + "." + uuid.uuid4().hex + ".part")
    with part.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["相纸", "照片序号", "原始文件名", "原始路径", "相对路径", "年份", "日期地点", "尺寸等级", "重要照片",
                         "打印宽_mm", "打印高_mm", "顺时针旋转角度", "左上角X_mm", "左上角Y_mm", "归一化裁剪范围", "尺寸来源",
                         "相纸规格", "相纸方向", "相纸宽_mm", "相纸高_mm", "输出DPI", "输出文件", "模板ID", "填充方式"])
        for i, sheet in enumerate(project.sheets, 1):
            paper = project.paper_for(sheet)
            rel = print_relative(project, sheet, i)
            for j, q in enumerate(sheet.placements, 1):
                p = photos[q.photo_id]
                row = [f"{i:03d}", j, Path(p.relative_path).name, str(project.path(p)), p.relative_path,
                       p.year, p.folder, p.level, p.important, round(q.w, 4), round(q.h, 4), q.rotation,
                       round(q.x, 4), round(q.y, 4), json.dumps(p.crop), q.source,
                       paper.preset, paper.orientation, paper.width_mm, paper.height_mm, paper.dpi,
                       rel.as_posix(), paper.template_id, q.fill]
                writer.writerow(["'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@", "\t", "\r")) else v for v in row])
        f.flush()
        os.fsync(f.fileno())
    _replace_with_retry(part, target)
    stats = statistics(project)
    from collections import Counter
    by_size = Counter(project.paper_for(sheet).preset for sheet in project.sheets)
    report = (f"拾光 · 冲洗统计\n原始照片：{stats['total']}\n待打印：{stats['active']}\n已拼版：{stats['used']}\n"
              f"相纸总数：{stats['sheets']}\n各规格：{dict(by_size)}\n预计费用：{stats['cost']:.2f} 元\n"
              f"平均每张：{stats['average']:.2f} 张照片\n平均利用率：{stats['utilization']:.1%}\n"
              f"尺寸等级：{stats['levels']}\n各相纸输出像素与 DPI 见拼版明细 CSV；色彩空间 sRGB。\n"
              "请商家按原尺寸打印，关闭自动裁切、自动美化及自动满幅放大。先试印一张并实测尺寸。\n"
              "标签在空白不足时省略；完整信息请查看拼版索引和 CSV。\n\n清晰度提醒：\n" + "\n".join(warnings))
    _atomic_text(destination / "冲洗统计.txt", report, "utf-8-sig")
    save_project(project, destination / "project.json")


def _verify_export(project, destination, photos):
    prints = destination / "冲洗照片"
    expected = {print_relative(project, sheet, i).as_posix() for i, sheet in enumerate(project.sheets)}
    actual = {p.relative_to(prints).as_posix() for p in prints.rglob("*.jpg")}
    if actual != expected:
        raise ExportError(f"冲洗照片数量/编号不完整：应有 {len(expected)} 张，现有 {len(actual)} 张。")
    for i, sheet in enumerate(project.sheets, 1):
        paper = project.paper_for(sheet)
        rel = print_relative(project, sheet, i - 1)
        filename = rel.name
        if not _jpeg_ok(prints / rel, paper.pixels, paper.dpi, icc=True):
            raise ExportError(f"冲洗照片 {rel} 无法通过像素、DPI 或文件完整性检查。")
        for year in {photos[q.photo_id].year for q in sheet.placements}:
            index_name = f"{i:03d}.jpg"
            if not _jpeg_ok(destination / "拼版索引" / year / index_name):
                raise ExportError(f"索引 {year}/{index_name} 缺失或损坏。")
    with (destination / "拼版明细.csv").open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if len(rows) != sum(len(sheet.placements) for sheet in project.sheets):
        raise ExportError("拼版明细 CSV 记录数量不完整。")
    if not (destination / "冲洗统计.txt").is_file() or not (destination / "project.json").is_file():
        raise ExportError("统计或项目文件缺失。")


def _prepare(project, destination, identity):
    if destination.is_symlink():
        raise ExportError("导出位置是符号链接，请选择普通文件夹。")
    if destination.exists():
        marker = destination / MARKER
        if not destination.is_dir() or not marker.is_file():
            raise ExportError("目标文件夹已存在且不是可继续的未完成导出。请选择新名称，避免覆盖已有文件。")
        try:
            state = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise ExportError(f"未完成标记无法读取；现有文件已保留在 {destination}。") from e
        if state.get("project_fingerprint") != identity or state.get("sheet_count") != len(project.sheets):
            raise ExportError("这个未完成目录来自另一份项目或拼版；请使用新名称，现有文件不会被修改。")
        return True
    destination.mkdir(parents=True, exist_ok=False)
    _atomic_text(destination / MARKER, json.dumps({"schema": 1, "project_fingerprint": identity,
                                                     "sheet_count": len(project.sheets)}, ensure_ascii=False))
    return False


def export_project(project, destination, progress=None, cancel=None):
    errors, warnings = validate_layout(project, require_all=True, check_files=True, cancel=cancel)
    if errors:
        raise ExportError("导出前检查未通过：\n" + "\n".join(errors[:40]))
    if not project.sheets or any(not s.placements for s in project.sheets):
        raise ExportError("请先拼版，并删除空白相纸。")
    destination = Path(destination).resolve()
    root = Path(project.root).resolve()
    if destination == root or any(destination == project.path(p).parent for p in project.photos):
        raise ExportError("导出目录不能直接使用原始照片目录；请在旁边创建独立的新目录。")
    identity = _identity(project)
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        resumed = _prepare(project, destination, identity)
        prints = destination / "冲洗照片"
        prints.mkdir(exist_ok=True)
        photos = project.by_id
        for i, sheet in enumerate(project.sheets):
            check_cancel(cancel)
            paper = project.paper_for(sheet)
            rel = print_relative(project, sheet, i)
            filename = rel.name
            path = prints / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            if _jpeg_ok(path, paper.pixels, paper.dpi, icc=True):
                with Image.open(path) as existing:
                    image = existing.copy()
            else:
                image = render_sheet(project, sheet, i, cancel=cancel)
                _atomic_jpeg(image, path, quality=project.settings.quality, subsampling=0,
                             dpi=(paper.dpi,) * 2, icc_profile=SRGB_BYTES)
            try:
                for year in {photos[q.photo_id].year for q in sheet.placements}:
                    folder = destination / "拼版索引" / year
                    folder.mkdir(parents=True, exist_ok=True)
                    index_path = folder / f"{i + 1:03d}.jpg"
                    if not _jpeg_ok(index_path):
                        index = _index_image(image, project, sheet, i, photos)
                        try:
                            _atomic_jpeg(index, index_path, quality=90)
                        finally:
                            index.close()
            finally:
                image.close()
            if progress:
                progress(i + 1, len(project.sheets), ("继续检查 " if resumed else "高清导出 ") + filename)
        _write_metadata(project, destination, photos, warnings)
        check_cancel(cancel)
        _verify_export(project, destination, photos)
        _atomic_text(destination / COMPLETE, json.dumps({"schema": 1, "project_fingerprint": identity,
                                                          "sheet_count": len(project.sheets)}, ensure_ascii=False))
        (destination / MARKER).unlink()
        return str(destination)
    except Cancelled:
        logging.info("Export cancelled; retained partial output: %s", destination)
        raise
    except ExportError:
        raise
    except Exception as exc:
        logging.exception("Export failed; retained partial output: %s", destination)
        if (destination / MARKER).exists():
            raise ExportError(f"导出中断，已生成文件保留在：{destination}\n再次选择相同的上级目录和文件夹名称即可继续。原因：{exc}") from exc
        raise ExportError(f"导出失败：{exc}\n请检查目录权限和剩余空间，详情见软件日志。") from exc
