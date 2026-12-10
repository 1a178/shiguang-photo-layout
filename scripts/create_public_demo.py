"""Create six original, nonprivate illustrations and export a real 6-inch layout."""
from __future__ import annotations

import shutil
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from memory_layout.exporting import export_project
from memory_layout.imaging import scan_folder
from memory_layout.model import PaperSpec, Project
from memory_layout.packing import auto_layout, validate_layout
from memory_layout.templates import apply_template

SOURCE = ROOT / "示例" / "示例照片"
RESULT = ROOT / "示例" / "成品"
TEMP = ROOT / ".runtime-data" / f"public-demo-export-{time.time_ns()}"
SOURCE.mkdir(parents=True, exist_ok=True)
RESULT.mkdir(parents=True, exist_ok=True)

SCENES = [
    ("01_海边日落.jpg", (1500, 1000), (246, 180, 137), (93, 151, 165), "coast"),
    ("02_山间小路.jpg", (1000, 1500), (185, 209, 188), (74, 117, 106), "mountain"),
    ("03_午后咖啡.jpg", (1200, 1200), (217, 184, 149), (126, 92, 76), "coffee"),
    ("04_夜色街景.jpg", (1500, 1000), (130, 139, 178), (54, 69, 114), "city"),
    ("05_森林散步.jpg", (1000, 1500), (187, 214, 167), (61, 112, 83), "forest"),
    ("06_花与手账.jpg", (1200, 1200), (241, 211, 202), (188, 132, 126), "flowers"),
]


def scene(path, size, top, bottom, kind):
    width, height = size
    image = Image.new("RGB", size)
    pixels = image.load()
    for y in range(height):
        t = y / max(1, height - 1)
        color = tuple(round(a * (1 - t) + b * t) for a, b in zip(top, bottom))
        for x in range(width):
            pixels[x, y] = color
    d = ImageDraw.Draw(image)
    if kind == "coast":
        d.ellipse((width*.62, height*.12, width*.81, height*.40), fill=(255, 228, 175))
        d.polygon([(0,height*.62),(width*.32,height*.59),(width,height*.65),(width,height),(0,height)], fill=(65,128,145))
        d.polygon([(0,height*.76),(width*.46,height*.70),(width,height*.80),(width,height),(0,height)], fill=(222,190,153))
    elif kind in {"mountain", "forest"}:
        d.polygon([(0,height*.56),(width*.33,height*.21),(width*.7,height*.62)], fill=(84,126,110))
        d.polygon([(width*.33,height*.61),(width*.82,height*.28),(width,height*.54),(width,height),(0,height)], fill=(52,95,79))
        d.polygon([(width*.20,height),(width*.48,height*.64),(width*.58,height*.64),(width*.80,height)], fill=(207,174,129))
        if kind == "forest":
            for x in (.12,.28,.76,.90):
                d.rectangle((width*x,height*.34,width*(x+.025),height*.88),fill=(64,72,52))
                d.ellipse((width*(x-.07),height*.22,width*(x+.10),height*.52),fill=(57,110,70))
    elif kind == "coffee":
        d.rounded_rectangle((width*.08,height*.13,width*.92,height*.86),radius=70,fill=(228,207,174))
        d.ellipse((width*.27,height*.25,width*.72,height*.72),fill=(245,242,226))
        d.ellipse((width*.34,height*.32,width*.65,height*.65),fill=(126,78,52))
        d.arc((width*.35,height*.33,width*.64,height*.64),20,170,fill=(238,206,161),width=28)
    elif kind == "city":
        for x,w,h in ((.04,.15,.43),(.23,.18,.62),(.45,.14,.50),(.65,.13,.72),(.81,.15,.55)):
            d.rectangle((width*x,height*(1-h),width*(x+w),height),fill=(44,54,83))
            for yy in range(int(height*(1-h)+45),height,85):
                for xx in range(int(width*x+34),int(width*(x+w)-25),70):
                    d.rectangle((xx,yy,xx+17,yy+25),fill=(246,207,139))
    else:
        d.rounded_rectangle((width*.10,height*.14,width*.88,height*.82),radius=32,fill=(249,239,223))
        for i,(x,y) in enumerate(((.36,.33),(.62,.47),(.42,.64))):
            d.line((width*x,height*y,width*(x+.08),height*(y+.30)),fill=(76,125,86),width=14)
            d.ellipse((width*(x-.06),height*(y-.06),width*(x+.06),height*(y+.06)),fill=(218,135+i*18,147))
    image.save(path, "JPEG", quality=94, exif=b"")
    image.close()


for name, size, top, bottom, kind in SCENES:
    scene(SOURCE / name, size, top, bottom, kind)

photos, errors = scan_folder(SOURCE)
assert len(photos) == 6 and not errors
project = Project(root=str(SOURCE), photos=photos)
project.settings.mode = "6"
project.sheets = auto_layout(project)
assert len(project.sheets) == 1
issues, _ = validate_layout(project, require_all=True, check_files=True)
assert not issues, issues
TEMP.parent.mkdir(exist_ok=True)
export_project(project, TEMP)
exported = list((TEMP / "冲洗照片").rglob("*.jpg"))
assert len(exported) == 1
final = RESULT / "六寸六图_1800x1200.jpg"
shutil.copy2(exported[0], final)
with Image.open(final) as check:
    assert check.size == (1800, 1200)
    assert tuple(round(v) for v in check.info["dpi"]) == (300, 300)
    check.verify()

thumbs = [Image.open(SOURCE / item[0]) for item in SCENES]
comparison = Image.new("RGB", (1600, 650), "#f7f3ec")
for i, photo in enumerate(thumbs):
    photo.thumbnail((250, 265))
    x, y = 25 + (i % 3) * 260, 35 + (i // 3) * 300
    comparison.paste(photo, (x + (250-photo.width)//2, y + (265-photo.height)//2))
    photo.close()
with Image.open(final) as sheet:
    sheet.thumbnail((750, 540))
    comparison.paste(sheet, (825, 60))
comparison.save(RESULT / "六张原图到六寸冲洗图.png", optimize=True)
comparison.close()
print(f"6 sources -> {final}")

# Two more real exports show portrait template and proportional free layout.
portrait = Project(root=str(SOURCE), photos=photos[:4])
portrait_spec = PaperSpec(preset="5寸", width_mm=88.9, height_mm=127,
                          orientation="纵向", mode="4")
portrait.sheets = auto_layout(portrait, paper=portrait_spec)
portrait.sheets[0].placements = apply_template(portrait, portrait.sheets[0], "four_left")
portrait.sheets[0].paper.mode = "template"
portrait.sheets[0].paper.template_id = "four_left"
export_project(portrait, TEMP.parent / f"portrait-{time.time_ns()}")
portrait_output = sorted(TEMP.parent.glob("portrait-*/冲洗照片/**/*.jpg"))[-1]
shutil.copy2(portrait_output, RESULT / "五寸纵向一大三小_1050x1500.jpg")

free = Project(root=str(SOURCE), photos=photos[:4])
free.settings.mode = "free"
for photo in free.photos:
    photo.level = "S"
free.sheets = auto_layout(free)
assert len(free.sheets) == 1
export_project(free, TEMP.parent / f"free-{time.time_ns()}")
free_output = sorted(TEMP.parent.glob("free-*/冲洗照片/**/*.jpg"))[-1]
shutil.copy2(free_output, RESULT / "六寸自由混合_1800x1200.jpg")
