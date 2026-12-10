from __future__ import annotations

import json
import math
import os
import re
import tempfile
from collections import Counter
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

LEVELS = {"XL": 120.0, "L": 80.0, "M": 60.0, "S": 45.0, "XS": 30.0}
PAPER_PRESETS = {
    "3寸": (76.2, 50.8), "4寸": (101.6, 76.2),
    "5寸": (127.0, 88.9), "6寸": (152.4, 101.6),
    "7寸": (177.8, 127.0), "8寸": (203.2, 152.4),
    "10寸": (254.0, 203.2), "A4": (297.0, 210.0),
}


def natural_key(value: str):
    # Numeric components make 2.28 precede 10.1, including nested year folders.
    return tuple((0, int(p)) if p.isdigit() else (1, p.casefold())
                 for p in re.split(r"(\d+)", value.replace("\\", "/")))


@dataclass
class Photo:
    id: str
    relative_path: str
    width: int
    height: int
    taken: str = ""
    level: str = "M"
    custom_long: float | None = None
    important: bool = False
    excluded: bool = False
    locked_size: bool = False
    crop: list[float] | None = None  # normalized rectangle after EXIF orientation
    fingerprint: str = ""

    @property
    def folder(self):
        p = Path(self.relative_path).parent.as_posix()
        return "" if p == "." else p

    @property
    def year(self):
        return next((p for p in Path(self.relative_path).parts[:-1]
                     if re.fullmatch(r"(?:19|20)\d{2}", p)), "未分年")

    @property
    def ratio(self):
        if self.crop:
            a, b, c, d = self.crop
            return self.width * (c - a) / (self.height * (d - b))
        return self.width / self.height

    def size(self, levels):
        long = self.custom_long if self.custom_long is not None else levels[self.level]
        r = self.ratio
        return (long, long / r) if r >= 1 else (long * r, long)


@dataclass
class Settings:
    width_mm: float = 152.4
    height_mm: float = 101.6
    dpi: int = 300
    margin: float = 2.0
    gap: float = 1.5
    quality: int = 98
    background: str = "#ffffff"
    rotate: bool = True
    mode: str = "6"
    grouping: str = "prefer"
    levels: dict = field(default_factory=lambda: dict(LEVELS))
    price: float = 0.228
    target: int = 100
    lines: bool = False
    corners: bool = False
    sheet_labels: bool = False
    photo_labels: bool = False
    location_labels: bool = False
    snap: float = 1.0
    prices: dict = field(default_factory=dict)

    @property
    def pixels(self):
        return round(self.width_mm / 25.4 * self.dpi), round(self.height_mm / 25.4 * self.dpi)

    def validate(self):
        vals = [self.width_mm, self.height_mm, self.dpi, self.margin, self.gap,
                self.price, self.snap, *self.levels.values()]
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in vals):
            raise ValueError("参数必须为有限数值")
        if self.width_mm <= 0 or self.height_mm <= 0 or not 72 <= self.dpi <= 1200:
            raise ValueError("相纸尺寸或 DPI 无效（DPI 为 72—1200）")
        if self.margin < 0 or self.gap < 0 or 2 * self.margin >= min(self.width_mm, self.height_mm):
            raise ValueError("安全边距或间隙无效")
        if not 1 <= self.quality <= 100 or self.price < 0 or self.target < 1 or self.snap < 0:
            raise ValueError("质量、价格、目标数量或吸附参数无效")
        if set(self.levels) != set(LEVELS) or min(self.levels.values()) <= 0:
            raise ValueError("五个尺寸等级必须为正数")
        if self.mode not in {"free", "1", "2", "4", "6", "8", "9", "12"}:
            raise ValueError("未知拼版模式")
        if self.grouping not in {"strict", "prefer", "global"}:
            raise ValueError("未知分组策略")
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", self.background):
            raise ValueError("背景颜色应为 #RRGGBB")
        if max(self.pixels) > 16000 or self.pixels[0] * self.pixels[1] > 100_000_000:
            raise ValueError("输出图像过大，请降低纸张尺寸或 DPI")
        if not isinstance(self.prices, dict) or any(
            not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0
            for v in self.prices.values()
        ):
            raise ValueError("相纸单价必须为非负数")


@dataclass
class PaperSpec:
    """Actual physical dimensions belong to a sheet, independent of photo rotation."""
    preset: str = "6寸"
    width_mm: float = 152.4
    height_mm: float = 101.6
    orientation: str = "横向"
    dpi: int = 300
    margin: float = 2.0
    gap: float = 1.5
    mode: str = "6"
    template_id: str = ""

    @property
    def pixels(self):
        return round(self.width_mm / 25.4 * self.dpi), round(self.height_mm / 25.4 * self.dpi)

    @property
    def price_key(self):
        return self.preset if self.preset != "自定义" else f"{self.width_mm:g}x{self.height_mm:g}mm_{self.dpi}DPI"

    @classmethod
    def from_settings(cls, settings):
        dimensions = (settings.width_mm, settings.height_mm)
        preset = next((name for name, size in PAPER_PRESETS.items()
                       if all(abs(a - b) < .001 for a, b in zip(size, sorted(dimensions, reverse=True)))), "自定义")
        return cls(preset, *dimensions, "横向" if dimensions[0] >= dimensions[1] else "纵向",
                   settings.dpi, settings.margin, settings.gap, settings.mode)

    def set_preset(self, preset, orientation=None):
        if preset not in PAPER_PRESETS:
            raise ValueError("请选择有效的相纸规格")
        self.preset = preset
        self.orientation = orientation or self.orientation
        self.width_mm, self.height_mm = PAPER_PRESETS[preset]
        if self.orientation == "纵向":
            self.width_mm, self.height_mm = self.height_mm, self.width_mm

    def set_orientation(self, orientation):
        if orientation not in {"横向", "纵向"}:
            raise ValueError("相纸方向无效")
        if orientation != self.orientation:
            self.width_mm, self.height_mm = self.height_mm, self.width_mm
            self.orientation = orientation

    def validate(self):
        if self.preset not in {*PAPER_PRESETS, "自定义"} or self.orientation not in {"横向", "纵向"}:
            raise ValueError("相纸规格或方向无效")
        if not all(isinstance(v, (int, float)) and math.isfinite(v)
                   for v in (self.width_mm, self.height_mm, self.dpi, self.margin, self.gap)):
            raise ValueError("相纸参数必须为有限数值")
        if not 20 <= self.width_mm <= 1000 or not 20 <= self.height_mm <= 1000 or not 72 <= self.dpi <= 1200:
            raise ValueError("相纸宽高需为 20–1000 mm，DPI 需为 72–1200")
        if self.margin < 0 or self.gap < 0 or self.margin * 2 >= min(self.width_mm, self.height_mm):
            raise ValueError("相纸边距或间隙无效")
        if min(self.pixels) < 1 or max(self.pixels) > 16000 or math.prod(self.pixels) > 100_000_000:
            raise ValueError("输出像素过高，请降低尺寸或 DPI")
        if self.mode not in {"free", "template", "1", "2", "4", "6", "8", "9", "12"}:
            raise ValueError("相纸拼版模式无效")


@dataclass
class Placement:
    photo_id: str
    x: float
    y: float
    w: float
    h: float
    rotation: int = 0
    source: str = "free"  # free, grid, manual; manual explicitly authorizes resizing
    frame: list[float] | None = None  # template slot in mm; actual image may be smaller
    fill: str = "contain"
    focus_x: float = .5
    focus_y: float = .5
    zoom: float = 1.0


@dataclass
class Sheet:
    placements: list[Placement] = field(default_factory=list)
    paper: PaperSpec | None = None


@dataclass
class Album:
    pages: int = 80
    expected: int = 600
    outside_w: float = 227
    outside_h: float = 285
    inside_w: float = 0
    inside_h: float = 0
    photo_fraction: float = 0.6


@dataclass
class Project:
    root: str = ""
    photos: list[Photo] = field(default_factory=list)
    sheets: list[Sheet] = field(default_factory=list)
    settings: Settings = field(default_factory=Settings)
    album: Album = field(default_factory=Album)
    current_sheet: int = 0
    selected_folder: str = ""
    import_errors: list[str] = field(default_factory=list)
    schema_version: int = 2

    @property
    def by_id(self):
        return {p.id: p for p in self.photos}

    @property
    def used(self):
        return {p.photo_id for s in self.sheets for p in s.placements}

    def path(self, photo):
        root = Path(self.root).resolve()
        candidate = (root / photo.relative_path).resolve()
        if not candidate.is_relative_to(root):
            raise ValueError("照片相对路径越出根目录")
        return candidate

    def data(self):
        return asdict(self)

    def paper_for(self, sheet):
        return sheet.paper if sheet.paper is not None else PaperSpec.from_settings(self.settings)

    def settings_for(self, sheet):
        paper = self.paper_for(sheet)
        return replace(self.settings, width_mm=paper.width_mm, height_mm=paper.height_mm,
                       dpi=paper.dpi, margin=paper.margin, gap=paper.gap,
                       mode=paper.mode if paper.mode != "template" else "free")

    def price_for(self, sheet):
        paper = self.paper_for(sheet)
        return self.settings.prices.get(paper.price_key, self.settings.price)

    @classmethod
    def from_data(cls, data):
        version = data.get("schema_version", 1)
        if version not in (1, 2):
            raise ValueError("不支持的项目文件版本")
        settings = Settings(**data["settings"])
        sheets = []
        for raw in data["sheets"]:
            paper = PaperSpec(**raw["paper"]) if version == 2 and raw.get("paper") else PaperSpec.from_settings(settings)
            paper.validate()
            sheets.append(Sheet([Placement(**p) for p in raw["placements"]], paper))
        obj = cls(root=data["root"], photos=[Photo(**p) for p in data["photos"]],
                  sheets=sheets, settings=settings, album=Album(**data.get("album", {})),
                  current_sheet=data.get("current_sheet", 0), selected_folder=data.get("selected_folder", ""),
                  import_errors=data.get("import_errors", []))
        obj.settings.validate()
        obj.loaded_schema_version = version
        if len(obj.by_id) != len(obj.photos):
            raise ValueError("项目包含重复照片 ID")
        for p in obj.photos:
            obj.path(p)
            if p.width <= 0 or p.height <= 0 or p.level not in LEVELS:
                raise ValueError("照片元数据无效")
            if p.custom_long is not None and (not math.isfinite(p.custom_long) or p.custom_long <= 0):
                raise ValueError("自定义照片尺寸无效")
            if p.crop and (len(p.crop) != 4 or not all(math.isfinite(v) for v in p.crop)
                           or not (0 <= p.crop[0] < p.crop[2] <= 1 and 0 <= p.crop[1] < p.crop[3] <= 1)):
                raise ValueError("照片裁剪范围无效")
        return obj


def save_project(project: Project, path):
    path = Path(path)
    if path.suffix.lower() != ".json":
        raise ValueError("项目文件必须使用 .json 扩展名")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".memory-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(project.data(), f, ensure_ascii=False, indent=2, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def load_project(path):
    with open(path, encoding="utf-8") as f:
        return Project.from_data(json.load(f))


def statistics(project):
    active = [p for p in project.photos if not p.excluded]
    placed = {q.photo_id: q for s in project.sheets for q in s.placements}
    area = sum((placed[p.id].w * placed[p.id].h if p.id in placed else math.prod(p.size(project.settings.levels)))
               for p in active)
    n = len(project.sheets)
    printed_area = sum(q.w * q.h for s in project.sheets for q in s.placements)
    return dict(total=len(project.photos), active=len(active), used=len(project.used),
                remaining=sum(p.id not in project.used for p in active), sheets=n,
                average=len(project.used) / n if n else 0,
                utilization=printed_area / sum(project.paper_for(s).width_mm * project.paper_for(s).height_mm
                                                for s in project.sheets) if n else 0,
                area=area, cost=sum(project.price_for(s) for s in project.sheets),
                levels=dict(Counter(p.level for p in active)))


def album_plan(project):
    a = project.album
    stats = statistics(project)
    total_area = a.pages * a.inside_w * a.inside_h
    groups = {}
    placed = {q.photo_id: q for s in project.sheets for q in s.placements}
    for p in project.photos:
        if p.excluded:
            continue
        area = placed[p.id].w * placed[p.id].h if p.id in placed else math.prod(p.size(project.settings.levels))
        groups[p.folder or "根目录"] = groups.get(p.folder or "根目录", 0) + area
    per_page = a.inside_w * a.inside_h * a.photo_fraction
    return dict(**stats, available=total_area, fraction=stats["area"] / total_area if total_area else None,
                decoration=total_area - stats["area"], per_page=stats["active"] / a.pages,
                groups={k: math.ceil(v / per_page) if per_page else None for k, v in groups.items()})
