r"""Recreate the public seaside showcase with MemoryLayout's real export pipeline.

Run from the repository root: .venv\Scripts\python.exe scripts\export_seaside_showcase.py
Only the two JPGs in examples/seaside/prints are copied into the showcase.
"""
from __future__ import annotations

import shutil
import sys
import time
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from memory_layout.exporting import export_project  # noqa: E402
from memory_layout.imaging import scan_folder  # noqa: E402
from memory_layout.model import PaperSpec, Project  # noqa: E402
from memory_layout.packing import auto_layout, validate_layout  # noqa: E402
from memory_layout.templates import apply_template  # noqa: E402

PHOTOS = ROOT / "examples" / "seaside" / "photos"
PRINTS = ROOT / "examples" / "seaside" / "prints"
ART = ROOT / "docs" / "images"
TEMP = ROOT / ".runtime-data" / f"seaside-export-{time.time_ns()}"


def export_case(project: Project, name: str, expected_size: tuple[int, int]) -> Path:
    problems, warnings = validate_layout(project, require_all=True, check_files=True)
    if problems:
        raise RuntimeError("; ".join(problems))
    if warnings:
        print(name, "warnings:", warnings)
    target = TEMP / name
    export_project(project, target)
    exported = list((target / "冲洗照片").rglob("*.jpg"))
    if len(exported) != 1:
        raise RuntimeError(f"Expected one exported JPEG, got {len(exported)}")
    PRINTS.mkdir(parents=True, exist_ok=True)
    result = PRINTS / f"{name}.jpg"
    shutil.copyfile(exported[0], result)  # byte-for-byte copy, no image editing
    with Image.open(result) as image:
        image.load()
        if image.size != expected_size or tuple(round(v) for v in image.info.get("dpi", (0, 0))) != (300, 300):
            raise RuntimeError(f"Unexpected print dimensions or DPI: {result}")
    print(name, result, result.stat().st_size)
    return result


def make_comparison(originals: list[Path], print_jpg: Path) -> None:
    """Show original crops above a copied preview of the real print JPG."""
    canvas = Image.new("RGB", (1200, 2050), "#f8f4ed")
    cell_w, cell_h = 590, 390
    for i, path in enumerate(originals):
        with Image.open(path) as source:
            photo = ImageOps.contain(source.convert("RGB"), (cell_w - 20, cell_h - 20))
        x = 5 + (i % 2) * 600 + (cell_w - photo.width) // 2
        y = 5 + (i // 2) * 400 + (cell_h - photo.height) // 2
        canvas.paste(photo, (x, y))
    with Image.open(print_jpg) as print_image:
        preview = print_image.convert("RGB")
        preview.thumbnail((1160, 775), Image.Resampling.LANCZOS)
        canvas.paste(preview, ((1200 - preview.width) // 2, 1255))
    ART.mkdir(parents=True, exist_ok=True)
    canvas.save(ART / "seaside-six-to-one.jpg", "JPEG", quality=86, optimize=True, exif=b"")


def main() -> None:
    photos, errors = scan_folder(PHOTOS)
    if errors or len(photos) != 6:
        raise RuntimeError(f"Expected six source photos: {errors}; found {len(photos)}")

    six = Project(root=str(PHOTOS), photos=photos)
    six.settings.mode = "6"
    six.settings.rotate = False  # keep horizon and people upright for a cut-and-paste album
    six.sheets = auto_layout(six)
    if len(six.sheets) != 1 or any(q.rotation for q in six.sheets[0].placements):
        raise RuntimeError("Six-photo layout did not fit upright on one sheet")
    six_print = export_case(six, "six-inch-six-up", (1800, 1200))

    selected = [p for p in photos if Path(p.relative_path).name in
                {"02-alley.jpg", "03-boats.jpg", "04-breakfast.jpg", "06-flowers.jpg"}]
    if len(selected) != 4:
        raise RuntimeError("Portrait photo selection is incomplete")
    portrait = Project(root=str(PHOTOS), photos=selected)
    portrait.settings.rotate = False
    paper = PaperSpec(preset="5寸", width_mm=88.9, height_mm=127.0,
                      orientation="纵向", mode="4")
    portrait.sheets = auto_layout(portrait, paper=paper)
    if len(portrait.sheets) != 1:
        raise RuntimeError("Four photos did not fit on one portrait sheet")
    sheet = portrait.sheets[0]
    sheet.placements.sort(key=lambda q: next(p.relative_path for p in selected if p.id == q.photo_id))
    # Existing four_top template turns its hero column upright on portrait paper.
    sheet.placements = apply_template(portrait, sheet, "four_top")
    sheet.paper.mode = "template"
    sheet.paper.template_id = "four_top"
    if sheet.placements[0].photo_id != selected[0].id:
        raise RuntimeError("The alley photo is not in the hero slot")
    export_case(portrait, "five-inch-portrait-hero", (1050, 1500))

    make_comparison([PHOTOS / p.relative_path for p in photos], six_print)


if __name__ == "__main__":
    main()
