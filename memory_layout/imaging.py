from __future__ import annotations

import hashlib
import io
import os
import uuid
from pathlib import Path

from PIL import Image, ImageCms, ImageDraw, ImageFont, ImageOps
from pillow_heif import register_heif_opener

from .model import Photo, natural_key

register_heif_opener()
EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".tif", ".tiff", ".bmp"}
SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
SRGB_BYTES = SRGB.tobytes()


class Cancelled(Exception):
    pass


def check_cancel(cancel):
    if cancel and cancel():
        raise Cancelled("操作已取消，原项目保持不变")


def data_dir():
    path = Path(os.environ.get("MEMORY_LAYOUT_DATA", str(Path(os.environ.get("LOCALAPPDATA", Path.home())) / "MemoryLayout")))
    path.mkdir(parents=True, exist_ok=True)
    return path


def open_photo(path, crop=None, limit=None):
    with Image.open(path) as src:
        icc = src.info.get("icc_profile")
        # JPEG draft decoding bounds thumbnail working memory. Crop uses normalized coordinates.
        if limit:
            src.draft("RGB", (limit * 2, limit * 2))
        im = ImageOps.exif_transpose(src)
        im.load()
        if crop:
            a, b, c, d = crop
            box = (round(a * im.width), round(b * im.height), round(c * im.width), round(d * im.height))
            if box[2] <= box[0] or box[3] <= box[1]:
                raise ValueError("裁剪区域过小")
            im = im.crop(box)
        if limit:
            im.thumbnail((limit, limit), Image.Resampling.LANCZOS)
        alpha = im.getchannel("A") if "A" in im.getbands() else None
        if im.mode == "P" and "transparency" in im.info:
            alpha = im.convert("RGBA").getchannel("A")
        if icc:
            # Invalid embedded profiles are reported, not silently treated as sRGB.
            mode = "CMYK" if im.mode == "CMYK" else "RGB"
            im = ImageCms.profileToProfile(im.convert(mode), ImageCms.ImageCmsProfile(io.BytesIO(icc)), SRGB, outputMode="RGB")
        else:
            im = im.convert("RGB")
        if alpha is not None:
            bg = Image.new("RGB", im.size, "white")
            bg.paste(im, mask=alpha)
            im = bg
        return im.copy()


def thumbnail(project, photo, size=384):
    path = project.path(photo)
    stat = path.stat()
    key = hashlib.sha256(f"{path}|{stat.st_mtime_ns}|{stat.st_size}|{photo.crop}|{size}|v2".encode()).hexdigest()
    dest = data_dir() / "thumbnails" / f"{key}.jpg"
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        im = open_photo(path, photo.crop, size)
        tmp = dest.with_suffix(f".{uuid.uuid4().hex}.tmp")
        try:
            im.save(tmp, "JPEG", quality=88)
            os.replace(tmp, dest)
        finally:
            tmp.unlink(missing_ok=True)
    return dest


def scan_folder(root, progress=None, cancel=None):
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError("照片根目录不存在")
    paths, errors = [], []
    def walk_error(exc):
        errors.append(str(exc))
    for folder, dirs, names in os.walk(root, followlinks=False, onerror=walk_error):
        check_cancel(cancel)
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in
                   {"冲洗照片", "拼版索引", "恋爱手账_冲洗版", "node_modules", "build", "dist"}
                   and not (Path(folder) / d).is_symlink()
                   and not any((Path(folder) / d / marker).exists() for marker in
                               (".memory-layout-export", ".memory-layout-incomplete.json", ".memory-layout-complete.json"))]
        paths.extend(Path(folder) / n for n in names if Path(n).suffix.lower() in EXTENSIONS)
    paths.sort(key=lambda p: natural_key(p.relative_to(root).as_posix()))
    photos = []
    for i, path in enumerate(paths):
        check_cancel(cancel)
        try:
            if not path.resolve().is_relative_to(root):
                raise ValueError("符号链接越出根目录")
            with Image.open(path) as verify_image:
                verify_image.verify()
            with Image.open(path) as im:
                exif = im.getexif()
                w, h = im.size
                if exif.get(274, 1) in (5, 6, 7, 8):
                    w, h = h, w
                taken = str(exif.get(36867, "") or exif.get_ifd(34665).get(36867, ""))
            # Read pixels once to identify truncated/corrupt images during import.
            open_photo(path, limit=384).close()
            rel = path.relative_to(root).as_posix()
            st = path.stat()
            photos.append(Photo(hashlib.sha256(rel.encode()).hexdigest()[:24], rel, w, h, taken,
                                fingerprint=f"{st.st_size}:{st.st_mtime_ns}"))
        except Exception as e:
            errors.append(f"{path.relative_to(root)}：{e}")
        if progress:
            progress(i + 1, len(paths), path.name)
    return photos, errors


def font(size):
    for name in ("C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def pixel_box(q, settings, width, height):
    return (round(q.x / settings.width_mm * width), round(q.y / settings.height_mm * height),
            round((q.x + q.w) / settings.width_mm * width), round((q.y + q.h) / settings.height_mm * height))


def cover_crop(image, q):
    """Crop in source pixels before resampling; identical for preview and export."""
    ratio = q.w / q.h
    if image.width / image.height >= ratio:
        crop_h = image.height / q.zoom
        crop_w = crop_h * ratio
    else:
        crop_w = image.width / q.zoom
        crop_h = crop_w / ratio
    x = max(0, min(image.width - crop_w, q.focus_x * (image.width - crop_w)))
    y = max(0, min(image.height - crop_h, q.focus_y * (image.height - crop_h)))
    return image.crop((round(x), round(y), round(x + crop_w), round(y + crop_h)))


def render_sheet(project, sheet, index=0, preview_width=None, cancel=None):
    s = project.settings_for(sheet)
    width, height = s.pixels
    if preview_width:
        width, height = preview_width, round(preview_width * s.pixels[1] / s.pixels[0])
    canvas = Image.new("RGB", (width, height), s.background)
    occupied = Image.new("L", canvas.size, 0)
    mask_draw = ImageDraw.Draw(occupied)
    by_id = project.by_id
    boxes = []
    for q in sheet.placements:
        check_cancel(cancel)
        p = by_id[q.photo_id]
        if preview_width:
            with Image.open(thumbnail(project, p, max(384, preview_width))) as thumb:
                im = thumb.copy()
        else:
            im = open_photo(project.path(p), p.crop)
        if q.rotation % 360:
            im = im.rotate(-q.rotation, expand=True)
        if q.fill == "cover":
            cropped = cover_crop(im, q)
            im.close()
            im = cropped
        box = pixel_box(q, s, width, height)
        if box[2] <= box[0] or box[3] <= box[1]:
            raise ValueError("照片尺寸不足一个输出像素")
        scaled = im.resize((box[2] - box[0], box[3] - box[1]), Image.Resampling.LANCZOS)
        im.close()
        canvas.paste(scaled, box[:2])
        scaled.close()
        mask_draw.rectangle((box[0], box[1], box[2] - 1, box[3] - 1), fill=255)
        boxes.append((p, q, box))
    # Draw all guides on a separate layer, then mask EVERY photo, including neighbors.
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    gray = (160, 150, 140, 230)
    pxmm = width / s.width_mm
    pen = max(1, round(pxmm * 0.08))
    text_font = font(max(7, round(pxmm * 1.15)))
    for number, (p, q, (x0, y0, x1, y1)) in enumerate(boxes, 1):
        if s.lines:
            d.rectangle((x0 - pen, y0 - pen, x1, y1), outline=gray, width=pen)
        if s.corners:
            arm = round(pxmm * 0.7)
            for x, dx in ((x0, -1), (x1, 1)):
                for y, dy in ((y0, -1), (y1, 1)):
                    d.line((x + dx, y + dy, x + dx * arm, y + dy), fill=gray, width=pen)
                    d.line((x + dx, y + dy, x + dx, y + dy * arm), fill=gray, width=pen)
        label = f"{number:02d}" if s.photo_labels else ""
        if s.location_labels:
            label += " " + (p.folder or "根目录")
        if label.strip():
            # Never partially clip a label. If the blank strip is too small, omit it.
            bounds = d.textbbox((0, 0), label, font=text_font)
            tw, th = bounds[2] - bounds[0], bounds[3] - bounds[1]
            tx, ty = x0, y1 + pen
            if tx + tw <= width and ty + th < height and not occupied.crop((tx, ty, tx + tw, ty + th)).getbbox():
                d.text((tx - bounds[0], ty - bounds[1]), label, fill=gray, font=text_font)
    if s.sheet_labels:
        label = f"{index + 1:03d}"
        bounds = d.textbbox((0, 0), label, font=text_font)
        tw, th = bounds[2] - bounds[0], bounds[3] - bounds[1]
        tx, ty = width - tw - 2, 1
        if not occupied.crop((tx, ty, tx + tw, ty + th)).getbbox():
            d.text((tx - bounds[0], ty - bounds[1]), label, fill=gray, font=text_font)
    overlay.putalpha(Image.composite(Image.new("L", canvas.size, 0), overlay.getchannel("A"), occupied))
    canvas.paste(overlay, (0, 0), overlay.getchannel("A"))
    return canvas
