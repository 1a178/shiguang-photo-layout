import copy
import json

import pytest
from PIL import Image

from memory_layout.exporting import export_project, print_relative
from memory_layout.imaging import scan_folder
from memory_layout.model import PAPER_PRESETS, PaperSpec, Project, Settings, Sheet, load_project, save_project
from memory_layout.packing import validate_layout
from memory_layout.templates import TEMPLATES, apply_template, frames_mm


@pytest.fixture
def demo(tmp_path):
    root = tmp_path / "演示 照片" / "2026" / "11.26上海"
    root.mkdir(parents=True)
    for i in range(12):
        sizes = [(1200, 800), (800, 1200), (900, 900), (1500, 700)]
        Image.new("RGB", sizes[i % 4], (25 + i * 12, 85, 160)).save(root / f"演示{i:02d}.jpg")
    photos, errors = scan_folder(root.parent.parent)
    assert not errors
    return Project(root=str(root.parent.parent), photos=photos)


@pytest.mark.parametrize("preset,pixels", [
    ("3寸", (900, 600)), ("4寸", (1200, 900)), ("5寸", (1500, 1050)),
    ("6寸", (1800, 1200)), ("7寸", (2100, 1500)), ("8寸", (2400, 1800)),
    ("10寸", (3000, 2400)), ("A4", (3508, 2480)),
])
def test_presets_and_orientation(preset, pixels):
    paper = PaperSpec()
    paper.set_preset(preset)
    paper.validate()
    assert paper.pixels == pixels
    paper.set_orientation("纵向")
    paper.validate()
    assert paper.pixels == pixels[::-1]


def test_custom_paper_dpi_and_limits():
    paper = PaperSpec("自定义", 100, 150, "纵向", 240)
    assert paper.pixels == (945, 1417)
    paper.validate()
    paper.dpi = 1200
    paper.width_mm = 1000
    paper.height_mm = 1000
    with pytest.raises(ValueError, match="像素"):
        paper.validate()


def test_all_templates_across_papers(demo):
    assert len(TEMPLATES) >= 30
    for preset in PAPER_PRESETS:
        for orientation in ("横向", "纵向"):
            paper = PaperSpec()
            paper.set_preset(preset, orientation)
            for template in TEMPLATES.values():
                boxes = frames_mm(template, paper)
                assert len(boxes) == template.count
                sheet = Sheet(paper=copy.deepcopy(paper))
                sheet.placements = [__import__("memory_layout.model", fromlist=["Placement"]).Placement(p.id, 2, 2, 10, 10)
                                    for p in demo.photos[:template.count]]
                sheet.placements = apply_template(demo, sheet, template.id)
                sheet.paper.template_id = template.id
                sheet.paper.mode = "template"
                temp = Project(root=demo.root, photos=demo.photos, sheets=[sheet])
                errors, _ = validate_layout(temp, require_all=False)
                assert not errors, (preset, orientation, template.id, errors[:2])


def test_v1_project_migration_keeps_original(tmp_path, demo):
    paper = PaperSpec("自定义", 130, 90, "横向", 320)
    demo.settings = Settings(width_mm=paper.width_mm, height_mm=paper.height_mm, dpi=paper.dpi)
    demo.sheets = [Sheet()]
    raw = demo.data()
    raw["schema_version"] = 1
    raw["sheets"] = [{"placements": []}]
    old = tmp_path / "旧项目.json"
    old.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    before = old.read_bytes()
    restored = load_project(old)
    assert restored.loaded_schema_version == 1
    assert restored.sheets[0].paper.pixels == (1638, 1134)
    newer = tmp_path / "升级项目.json"
    save_project(restored, newer)
    assert json.loads(newer.read_text(encoding="utf-8"))["schema_version"] == 2
    assert old.read_bytes() == before


def test_template_respects_locked_print_size(demo):
    demo.photos[0].locked_size = True
    demo.photos[0].custom_long = 120
    sheet = Sheet(paper=PaperSpec())
    from memory_layout.model import Placement
    sheet.placements = [Placement(p.id, 2, 2, 10, 10) for p in demo.photos[:4]]
    with pytest.raises(ValueError, match="已锁定"):
        apply_template(demo, sheet, "four_grid")


def test_mixed_paper_export_and_roundtrip(tmp_path, demo):
    presets = [("4寸", "横向"), ("5寸", "纵向"), ("6寸", "横向"), ("7寸", "纵向")]
    for n, (preset, orientation) in enumerate(presets):
        paper = PaperSpec()
        paper.set_preset(preset, orientation)
        sh = Sheet(paper=paper)
        sh.placements = [__import__("memory_layout.model", fromlist=["Placement"]).Placement(p.id, 2, 2, 10, 10)
                         for p in demo.photos[n * 3:n * 3 + 3]]
        sh.placements = apply_template(demo, sh, "three_left")
        sh.paper.mode = "template"
        sh.paper.template_id = "three_left"
        demo.sheets.append(sh)
    path = tmp_path / "混合项目.json"
    save_project(demo, path)
    assert load_project(path).data() == demo.data()
    target = tmp_path / "中文 输出" / "结果"
    export_project(demo, target)
    files = list((target / "冲洗照片").rglob("*.jpg"))
    assert len(files) == 4
    for i, sh in enumerate(demo.sheets):
        path = target / "冲洗照片" / print_relative(demo, sh, i)
        with Image.open(path) as image:
            assert image.size == sh.paper.pixels
            assert tuple(round(v) for v in image.info["dpi"]) == (300, 300)
            image.verify()


def test_every_preset_and_custom_actual_jpeg(tmp_path, demo):
    from memory_layout.model import Placement
    papers = []
    for preset in PAPER_PRESETS:
        paper = PaperSpec()
        paper.set_preset(preset)
        papers.append(paper)
    for preset in ("4寸", "5寸", "6寸"):
        paper = PaperSpec()
        paper.set_preset(preset, "纵向")
        papers.append(paper)
    papers.append(PaperSpec("自定义", 100, 150, "纵向", 240))
    assert len(papers) == len(demo.photos)
    for photo, paper in zip(demo.photos, papers):
        sheet = Sheet([Placement(photo.id, 2, 2, 10, 10)], paper)
        sheet.placements = apply_template(demo, sheet, "single")
        sheet.paper.mode, sheet.paper.template_id = "template", "single"
        demo.sheets.append(sheet)
    out = tmp_path / "全部规格 实际 JPG"
    export_project(demo, out)
    assert len(list((out / "冲洗照片").rglob("*.jpg"))) == 12
    for i, sheet in enumerate(demo.sheets):
        with Image.open(out / "冲洗照片" / print_relative(demo, sheet, i)) as image:
            assert image.size == papers[i].pixels
            assert tuple(round(v) for v in image.info["dpi"]) == (papers[i].dpi,) * 2
            image.verify()
