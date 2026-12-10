from __future__ import annotations

import copy
import math

from PySide6.QtCore import Qt, QRect, Signal
from PySide6.QtGui import QImage, QPixmap, QPainter, QColor, QPen
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QVBoxLayout, QHBoxLayout, QFormLayout,
    QLabel, QDoubleSpinBox, QSpinBox, QCheckBox, QComboBox, QTabWidget, QWidget, QLineEdit,
    QMessageBox, QTableWidget, QTableWidgetItem, QTextEdit, QPushButton)

from .model import LEVELS, album_plan, natural_key


def spin(value, low=0, high=10000, decimals=2, suffix=""):
    s = QDoubleSpinBox()
    s.setRange(low, high)
    s.setDecimals(decimals)
    s.setValue(value)
    s.setSuffix(suffix)
    s.setMinimumWidth(120)
    return s


def integer(value, low=1, high=100000):
    s = QSpinBox()
    s.setRange(low, high)
    s.setValue(value)
    return s


def buttons(dialog, layout):
    b = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    b.button(QDialogButtonBox.Ok).setText("确定")
    b.button(QDialogButtonBox.Cancel).setText("取消")
    b.accepted.connect(dialog.accept)
    b.rejected.connect(dialog.reject)
    layout.addWidget(b)


def pil_image(im):
    im = im.convert("RGB")
    return QImage(im.tobytes(), im.width, im.height, im.width * 3, QImage.Format_RGB888).copy()


class SettingsDialog(QDialog):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("拼版参数 · 新相纸默认值与全局输出")
        self.resize(540, 660)
        self.value = copy.deepcopy(settings)
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs)
        self.fields = {}
        for title, definitions in [
            ("新相纸默认", [("width_mm", "相纸宽度", 20, 1000, 2, " mm"), ("height_mm", "相纸高度", 20, 1000, 2, " mm"),
                          ("margin", "四周安全白边", 0, 100, 2, " mm"), ("gap", "照片最小间隙", 0, 100, 2, " mm"),
                          ("dpi", "输出精度", 72, 1200, 0, " DPI"), ("quality", "JPG 质量", 1, 100, 0, ""),
                          ("snap", "拖动网格吸附（0 为关闭）", 0, 20, 2, " mm")]),
            ("费用与尺寸等级", [("price", "冲洗单价", 0, 100, 3, " 元"), ("target", "目标相纸数量", 1, 100000, 0, " 张")])]:
            tab = QWidget()
            form = QFormLayout(tab)
            tabs.addTab(tab, title)
            for key, label, lo, hi, dec, suf in definitions:
                self.fields[key] = spin(getattr(settings, key), lo, hi, dec, suf)
                form.addRow(label, self.fields[key])
            if title == "新相纸默认":
                self.bg = QLineEdit(settings.background)
                form.addRow("背景颜色 #RRGGBB", self.bg)
                self.rotate = QCheckBox("允许自动旋转 90°")
                self.rotate.setChecked(settings.rotate)
                form.addRow(self.rotate)
                self.pixels = QLabel()
                form.addRow("最终像素", self.pixels)
                for key in ("width_mm", "height_mm", "dpi"):
                    self.fields[key].valueChanged.connect(self.update_pixels)
            else:
                self.levels = {}
                for k, val in settings.levels.items():
                    self.levels[k] = spin(val, 1, 1000, 2, " mm")
                    form.addRow(f"{k} 目标长边", self.levels[k])
        tab = QWidget()
        form = QFormLayout(tab)
        tabs.addTab(tab, "裁剪辅助")
        for key, label in [("lines", "浅灰裁剪辅助线"), ("corners", "四角裁剪标记"), ("sheet_labels", "相纸编号"),
                           ("photo_labels", "照片编号"), ("location_labels", "日期地点标记")]:
            cb = QCheckBox(label)
            cb.setChecked(getattr(settings, key))
            self.fields[key] = cb
            form.addRow(cb)
        note = QLabel("标记仅出现在照片外的空白中。空白不足时会省略文字；完整信息始终保存在拼版索引。")
        note.setWordWrap(True)
        form.addRow(note)
        note2 = QLabel("这里的相纸宽高、DPI、边距和间隙用于后续新建相纸及自动拼版；不会改变已生成相纸。修改现有相纸请使用主界面右侧的“相纸设置”。")
        note2.setWordWrap(True)
        layout.addWidget(note2)
        buttons(self, layout)
        self.update_pixels()

    def update_pixels(self):
        w, h, dpi = (self.fields[k].value() for k in ("width_mm", "height_mm", "dpi"))
        self.pixels.setText(f"{round(w / 25.4 * dpi)} × {round(h / 25.4 * dpi)} px")

    def accept(self):
        s = copy.deepcopy(self.value)
        for k, widget in self.fields.items():
            val = widget.isChecked() if isinstance(widget, QCheckBox) else widget.value()
            if k in ("dpi", "quality", "target"):
                val = int(val)
            setattr(s, k, val)
        s.background = self.bg.text().strip()
        s.rotate = self.rotate.isChecked()
        s.levels = {k: v.value() for k, v in self.levels.items()}
        try:
            s.validate()
        except ValueError as e:
            QMessageBox.warning(self, "参数无效", str(e))
            return
        self.value = s
        super().accept()


class SizeDialog(QDialog):
    def __init__(self, photos, settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"设置 {len(photos)} 张照片的打印尺寸")
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.mode = QComboBox()
        self.mode.addItems(["尺寸等级", "自定义长边", "自定义宽度", "自定义高度"])
        self.level = QComboBox()
        self.level.addItems([f"{k} · {v:g} mm" for k, v in settings.levels.items()])
        self.level.setCurrentIndex(list(settings.levels).index(photos[0].level))
        self.value = spin(photos[0].custom_long or settings.levels[photos[0].level], 1, 2000, 2, " mm")
        form.addRow("设置方式", self.mode)
        form.addRow("尺寸等级", self.level)
        form.addRow("自定义尺寸", self.value)
        self.lock_size = QCheckBox("锁定目标打印尺寸；模板放不下时拒绝应用")
        self.lock_size.setChecked(photos[0].locked_size)
        self.mode.currentIndexChanged.connect(lambda index: self.lock_size.setChecked(index > 0))
        form.addRow("模板尺寸保护", self.lock_size)
        label = QLabel("始终锁定当前照片比例。修改后会将这些照片从相纸移出，避免旧布局继续使用旧尺寸。请随后自动拼版未排照片。")
        label.setWordWrap(True)
        layout.addWidget(label)
        buttons(self, layout)

    def apply(self, photos, settings):
        for p in photos:
            p.locked_size = self.lock_size.isChecked()
            if self.mode.currentIndex() == 0:
                p.level = list(settings.levels)[self.level.currentIndex()]
                p.custom_long = None
            else:
                val = self.value.value()
                p.custom_long = val if self.mode.currentIndex() == 1 else val * max(1, 1 / p.ratio) if self.mode.currentIndex() == 2 else val * max(1, p.ratio)


class CropCanvas(QLabel):
    changed = Signal(object)

    def __init__(self, image, crop=None):
        super().__init__()
        self.image = QPixmap.fromImage(image)
        self.setFixedSize(image.width(), image.height())
        self.box = crop or [0., 0., 1., 1.]
        self.anchor = None
        self.aspect = 0

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self.image)
        a, b, c, d = self.box
        painter.setPen(QPen(QColor("#f28b46"), 3))
        painter.drawRect(QRect(round(a * self.width()), round(b * self.height()),
                               round((c - a) * self.width()), round((d - b) * self.height())))

    def mousePressEvent(self, e):
        self.anchor = e.position()

    def mouseMoveEvent(self, e):
        if self.anchor is None:
            return
        x0, y0 = self.anchor.x(), self.anchor.y()
        x1, y1 = max(0, min(e.position().x(), self.width())), max(0, min(e.position().y(), self.height()))
        if self.aspect:
            w, h = abs(x1 - x0), abs(y1 - y0)
            w = min(w, h * self.aspect)
            h = w / self.aspect
            x1, y1 = x0 + math.copysign(w, x1 - x0), y0 + math.copysign(h, y1 - y0)
        a, c = sorted((x0 / self.width(), x1 / self.width()))
        b, d = sorted((y0 / self.height(), y1 / self.height()))
        if c - a > .005 and d - b > .005:
            self.box = [a, b, c, d]
            self.changed.emit(self.box)
            self.update()

    def mouseReleaseEvent(self, e):
        self.mouseMoveEvent(e)
        self.anchor = None


class CropDialog(QDialog):
    def __init__(self, image, photo, parent=None):
        super().__init__(parent)
        self.setWindowTitle("非破坏性裁剪 · 在照片上拖出保留区域")
        layout = QVBoxLayout(self)
        self.canvas = CropCanvas(image, photo.crop)
        layout.addWidget(self.canvas, alignment=Qt.AlignCenter)
        row = QHBoxLayout()
        self.ratios = QComboBox()
        self.ratios.addItems(["自由比例", "1:1", "4:3", "3:2", "16:9"])
        self.ratios.currentIndexChanged.connect(self.set_ratio)
        row.addWidget(self.ratios)
        reset = QPushButton("恢复完整原图")
        reset.clicked.connect(self.reset)
        row.addWidget(reset)
        layout.addLayout(row)
        self.info = QLabel()
        self.canvas.changed.connect(lambda b: self.info.setText(f"保留区域：{b[0]:.1%}, {b[1]:.1%} → {b[2]:.1%}, {b[3]:.1%}"))
        layout.addWidget(self.info)
        buttons(self, layout)

    def set_ratio(self, i):
        r = [0, 1, 4 / 3, 3 / 2, 16 / 9][i]
        self.canvas.aspect = r
        if r:
            iw, ih = self.canvas.width(), self.canvas.height()
            w, h = min(iw, ih * r), min(ih, iw / r)
            self.canvas.box = [(iw - w) / 2 / iw, (ih - h) / 2 / ih, (iw + w) / 2 / iw, (ih + h) / 2 / ih]
            self.canvas.update()

    def reset(self):
        self.ratios.setCurrentIndex(0)
        self.canvas.box = [0., 0., 1., 1.]
        self.canvas.update()


class AlbumDialog(QDialog):
    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.setWindowTitle("纪念册容量规划")
        self.resize(780, 780)
        self.project = copy.deepcopy(project)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        a = self.project.album
        self.fields = {}
        for key, label, low, high in [("pages", "可使用面数", 1, 10000), ("expected", "预计照片数量（未导入时参考）", 1, 100000),
                                      ("outside_w", "相册外宽 mm", 1, 2000), ("outside_h", "相册外高 mm", 1, 2000),
                                      ("inside_w", "内页实际可粘贴宽度 mm（请实测）", 0, 2000),
                                      ("inside_h", "内页实际可粘贴高度 mm（请实测）", 0, 2000),
                                      ("photo_fraction", "建议照片面积占比", .05, 1)]:
            widget = spin(getattr(a, key), low, high, 0 if key in ("pages", "expected") else 2)
            self.fields[key] = widget
            form.addRow(label, widget)
            widget.valueChanged.connect(self.update_report)
        self.report = QLabel()
        self.report.setWordWrap(True)
        layout.addWidget(self.report)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["年份 / 日期地点", "建议面数（按面积上取整）"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 420)
        layout.addWidget(self.table)
        note = QLabel("外部尺寸不用于推断内页尺寸。未拼版照片按目标尺寸估算；已拼版照片按最终尺寸计算。\n面积足够不代表实际摆放一定能放下。按文件夹分别取整后，面数合计可能更多。")
        note.setWordWrap(True)
        layout.addWidget(note)
        buttons(self, layout)
        self.update_report()

    def update_report(self):
        if not hasattr(self, "report"):
            return
        for k, widget in self.fields.items():
            setattr(self.project.album, k, int(widget.value()) if k in ("pages", "expected") else widget.value())
        r = album_plan(self.project)
        a = self.project.album
        count = r["active"] if self.project.photos else a.expected
        text = f"平均每面 {count / a.pages:.2f} 张照片；照片总面积 {r['area'] / 100:.1f} cm²。\n"
        if r["fraction"] is None:
            text += "填写内页可粘贴宽高后，可计算面积占比和建议面数。"
        else:
            text += f"可用总面积 {r['available'] / 100:.1f} cm²；照片占 {r['fraction']:.1%}；剩余文字装饰面积 {r['decoration'] / 100:.1f} cm²。"
            if r["fraction"] > a.photo_fraction:
                text += "\n提醒：超过建议照片面积占比，建议减少尺寸或增加页面。"
        self.report.setText(text)
        rows = []
        year_areas = {}
        placed = {q.photo_id: q for sh in self.project.sheets for q in sh.placements}
        for p in self.project.photos:
            if not p.excluded:
                area = placed[p.id].w * placed[p.id].h if p.id in placed else math.prod(p.size(self.project.settings.levels))
                year_areas[p.year] = year_areas.get(p.year, 0) + area
        unit = a.inside_w * a.inside_h * a.photo_fraction
        rows.extend((f"年份合计 · {year}", math.ceil(area / unit) if unit else None) for year, area in sorted(year_areas.items()))
        rows.extend(sorted(r["groups"].items(), key=lambda x: natural_key(x[0])))
        self.table.setRowCount(len(rows))
        for i, (name, pages) in enumerate(rows):
            self.table.setItem(i, 0, QTableWidgetItem(name))
            self.table.setItem(i, 1, QTableWidgetItem(str(pages) if pages is not None else "待填写内页尺寸"))


def show_report(parent, title, text):
    d = QDialog(parent)
    d.setWindowTitle(title)
    d.resize(800, 600)
    layout = QVBoxLayout(d)
    edit = QTextEdit()
    edit.setReadOnly(True)
    edit.setPlainText(text)
    layout.addWidget(edit)
    close = QPushButton("关闭")
    close.clicked.connect(d.accept)
    layout.addWidget(close)
    d.exec()
