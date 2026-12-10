import copy
import csv
import hashlib
import math
import random
from pathlib import Path

import pytest
from PIL import Image, ImageCms, ImageDraw

from memory_layout.exporting import export_project
from memory_layout.imaging import scan_folder, open_photo, render_sheet, Cancelled, SRGB_BYTES
from memory_layout.model import Photo, Project, Settings, Sheet, Placement, save_project, load_project, natural_key, album_plan
from memory_layout.packing import auto_layout, validate_layout, find_slot


def photos(n=60):
    rng = random.Random(20261124)
    result = []
    for i in range(n):
        w, h = rng.choice([(4000, 3000), (3000, 4000), (5000, 1000), (1000, 5000), (3000, 3000), (4000, 2250)])
        result.append(Photo(str(i), f"{2023 + i % 4}/{1 + i % 12}.{1 + i % 28}中文 & 地点/照片 {i}.jpg", w, h,
                            level=rng.choice(["L", "M", "S", "XS"])))
    return result


@pytest.mark.parametrize("mode", ["1", "2", "4", "6", "8", "9", "12", "free"])
@pytest.mark.parametrize("grouping", ["strict", "prefer", "global"])
@pytest.mark.parametrize("rotation", [True, False])
def test_modes_groups_geometry(mode, grouping, rotation):
    p = Project(photos=photos(81), settings=Settings(mode=mode, grouping=grouping, rotate=rotation))
    p.sheets = auto_layout(p)
    errors, _ = validate_layout(p)
    assert errors == []
    assert len(p.used) == 81
    for sheet in p.sheets:
        if grouping == "strict":
            assert len({p.by_id[q.photo_id].folder for q in sheet.placements}) == 1
        if grouping == "prefer":
            assert len({p.by_id[q.photo_id].year for q in sheet.placements}) == 1
        if mode != "free":
            assert len(sheet.placements) <= int(mode)
        else:
            for q in sheet.placements:
                assert max(q.w, q.h) == pytest.approx(max(p.by_id[q.photo_id].size(p.settings.levels)))
        if not rotation:
            assert all(q.rotation == 0 for q in sheet.placements)


def test_date_sort():
    values = ["2026/11.27武汉", "2024/12.26许昌", "2026/2.28武汉", "2026/10.4香港", "2026/1.1深圳"]
    assert sorted(values, key=natural_key) == [values[1], values[4], values[2], values[3], values[0]]


def test_oversize_never_shrinks():
    p = Project(photos=[Photo("1", "大.jpg", 1000, 1000, level="XL")], settings=Settings(mode="free"))
    with pytest.raises(ValueError, match="无法放入"):
        auto_layout(p)


def test_rotation_required():
    p = Project(photos=[Photo("1", "竖.jpg", 2000, 4000, level="XL")], settings=Settings(mode="free"))
    p.sheets = auto_layout(p)
    assert p.sheets[0].placements[0].rotation == 90
    assert validate_layout(p)[0] == []
    p.settings.rotate = False
    with pytest.raises(ValueError):
        auto_layout(p)


@pytest.fixture
def source(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMORY_LAYOUT_DATA", str(tmp_path / "cache"))
    root = tmp_path / "中文 路径 & 特殊字符"
    folder = root / "2026" / "2.28武汉"
    folder.mkdir(parents=True)
    image = Image.new("RGB", (1200, 800), "#347b65")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 299, 399), fill="red")
    draw.rectangle((900, 400, 1199, 799), fill="blue")
    for name in ("甲.JPG", "乙.png", "照片.webp"):
        image.save(folder / name)
    exif = Image.Exif()
    exif[274] = 6
    exif[36867] = "2026:02:28 10:20:30"
    image.save(folder / "手机方向.jpg", exif=exif)
    image.save(folder / "手机.heic")
    (folder / "损坏.jpg").write_bytes(b"bad-photo")
    return root


def test_import_formats_exif_and_corrupt(source):
    ps, errors = scan_folder(source)
    assert len(ps) == 5
    assert len(errors) == 1 and "损坏.jpg" in errors[0]
    oriented = next(p for p in ps if "手机方向" in p.relative_path)
    assert (oriented.width, oriented.height) == (800, 1200)
    assert oriented.taken == "2026:02:28 10:20:30"
    im = open_photo(source / oriented.relative_path)
    assert im.size == (800, 1200)
    r, g, b = im.getpixel((600, 150))
    assert r > 200 and b < 40


def test_crop_and_rotation_pixels(source):
    ps, _ = scan_folder(source)
    photo = next(p for p in ps if p.relative_path.endswith("甲.JPG"))
    photo.crop = [0, 0, .25, .5]
    p = Project(root=str(source), photos=[photo], settings=Settings(mode="free"))
    p.sheets = auto_layout(p)
    q = p.sheets[0].placements[0]
    q.rotation = (q.rotation + 90) % 360
    q.w, q.h = q.h, q.w
    assert validate_layout(p)[0] == []
    im = render_sheet(p, p.sheets[0])
    x = round((q.x + q.w / 2) / p.settings.width_mm * im.width)
    y = round((q.y + q.h / 2) / p.settings.height_mm * im.height)
    assert im.getpixel((x, y))[0] > 200


def test_export_roundtrip_and_read_only(source, tmp_path):
    paths = list(source.rglob("*"))
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths if p.is_file()}
    ps, _ = scan_folder(source)
    p = Project(root=str(source), photos=ps, settings=Settings(mode="free"))
    p.sheets = auto_layout(p)
    save_project(p, tmp_path / "项目.json")
    restored = load_project(tmp_path / "项目.json")
    assert restored.data() == p.data()
    out = tmp_path / "冲洗结果"
    export_project(p, out)
    files = list((out / "冲洗照片").rglob("*.jpg"))
    assert len(files) == len(p.sheets)
    for path in files:
        with Image.open(path) as im:
            assert im.size == (1800, 1200)
            assert im.info["dpi"] == (300, 300)
            assert im.mode == "RGB"
            assert im.info["icc_profile"] == SRGB_BYTES
    with (out / "拼版明细.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len(ps)
    assert {r["相对路径"] for r in rows} == {q.relative_path for q in ps}
    assert (out / "拼版索引" / "2026" / "001.jpg").exists()
    assert all(hashlib.sha256(path.read_bytes()).hexdigest() == digest for path, digest in before.items())
    with pytest.raises(ValueError, match="已存在"):
        export_project(p, out)


def test_guides_never_touch_photo_pixels(source):
    ps, _ = scan_folder(source)
    p = Project(root=str(source), photos=ps, settings=Settings(mode="6"))
    p.sheets = auto_layout(p)
    plain = render_sheet(p, p.sheets[0])
    p.settings.lines = p.settings.corners = p.settings.sheet_labels = p.settings.photo_labels = p.settings.location_labels = True
    marked = render_sheet(p, p.sheets[0])
    from memory_layout.imaging import pixel_box
    for q in p.sheets[0].placements:
        box = pixel_box(q, p.settings, *plain.size)
        assert plain.crop(box).tobytes() == marked.crop(box).tobytes()


def test_validators_reject_each_failure():
    p = Project(photos=photos(10), settings=Settings(mode="free", grouping="global"))
    p.sheets = auto_layout(p)
    assert not validate_layout(p)[0]
    base = copy.deepcopy(p)
    q = p.sheets[0].placements[0]
    p.sheets[0].placements.append(copy.deepcopy(q))
    assert any("重复" in e for e in validate_layout(p)[0])
    assert any("重叠" in e for e in validate_layout(p)[0])
    p = copy.deepcopy(base)
    p.sheets[0].placements[0].x = 0
    assert any("安全区域" in e for e in validate_layout(p)[0])
    p = copy.deepcopy(base)
    p.sheets[0].placements.pop()
    assert any("尚未拼版" in e for e in validate_layout(p)[0])
    p = copy.deepcopy(base)
    q = p.sheets[0].placements[0]
    q.w *= .5
    q.h *= .5
    assert any("指定尺寸" in e for e in validate_layout(p)[0])
    q.source = "manual"
    assert not any("指定尺寸" in e for e in validate_layout(p)[0])
    q.w *= .5
    assert any("长宽比" in e for e in validate_layout(p)[0])


def test_gap_violation():
    p = Project(photos=[Photo("a", "a.jpg", 1000, 1000), Photo("b", "b.jpg", 1000, 1000)])
    p.sheets = [Sheet([Placement("a", 2, 2, 30, 30, source="manual"), Placement("b", 33, 2, 30, 30, source="manual")])]
    assert any("间隙不足" in e for e in validate_layout(p)[0])
    p.sheets[0].placements[1].x = 33.5
    assert validate_layout(p)[0] == []


def test_cancel_import_layout_export(source, tmp_path):
    with pytest.raises(Cancelled):
        scan_folder(source, cancel=lambda: True)
    p = Project(photos=photos(), settings=Settings(mode="free"))
    with pytest.raises(Cancelled):
        auto_layout(p, cancel=lambda: True)
    ps, _ = scan_folder(source)
    p = Project(root=str(source), photos=ps)
    p.sheets = auto_layout(p)
    stop = [False]
    def progress(*args):
        stop[0] = True
    out = tmp_path / "取消结果"
    with pytest.raises(Cancelled):
        export_project(p, out, progress, lambda: stop[0])
    assert out.exists()
    assert (out / ".memory-layout-incomplete.json").is_file()
    assert len(list((out / "冲洗照片").rglob("*.jpg"))) == 1
    export_project(p, out)
    assert not (out / ".memory-layout-incomplete.json").exists()
    assert len(list((out / "冲洗照片").rglob("*.jpg"))) == len(p.sheets)


def test_missing_changed_files_block_export(source, tmp_path):
    ps, _ = scan_folder(source)
    p = Project(root=str(source), photos=ps)
    p.sheets = auto_layout(p)
    path = p.path(ps[0])
    path.write_bytes(path.read_bytes() + b"changed")
    assert any("已变化" in e for e in validate_layout(p, check_files=True)[0])
    path.unlink()
    with pytest.raises(ValueError, match="导出前检查"):
        export_project(p, tmp_path / "不应导出")


def test_album_and_paths(tmp_path):
    p = Project(root=str(tmp_path), photos=[Photo("a", "2026/1.1深圳/a.jpg", 4000, 3000)])
    p.album.inside_w = 200
    p.album.inside_h = 250
    r = album_plan(p)
    assert r["area"] == 60 * 45
    assert r["available"] == 80 * 200 * 250
    assert r["groups"]["2026/1.1深圳"] == 1
    p.photos[0].relative_path = "../outside.jpg"
    with pytest.raises(ValueError):
        Project.from_data(p.data())


def test_randomized_physical_constraints():
    for seed in range(15):
        rng = random.Random(seed)
        p = Project(photos=photos(120), settings=Settings(mode="free", grouping="global", gap=rng.uniform(0, 4), margin=rng.uniform(0, 8)))
        p.sheets = auto_layout(p)
        assert validate_layout(p)[0] == []


def test_find_slot_preserves_existing():
    p = Project(photos=photos(2), settings=Settings(mode="free"))
    sh = Sheet()
    for photo in p.photos:
        sh.placements.append(find_slot(sh, photo, p.settings))
    p.sheets = [sh]
    assert validate_layout(p)[0] == []
