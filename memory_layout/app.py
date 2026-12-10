from __future__ import annotations

import copy
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QSize, QTimer, QThreadPool
from PySide6.QtGui import QAction, QIcon, QPixmap, QKeySequence, QPixmapCache, QPainter, QColor, QPen
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QToolBar, QSplitter, QTreeWidget, QTreeWidgetItem, QListWidget, QListWidgetItem,
    QAbstractItemView, QComboBox, QCheckBox, QSlider, QFileDialog, QMessageBox, QInputDialog,
    QDialog, QProgressDialog, QGraphicsScene, QScrollArea, QFrame, QDoubleSpinBox, QSpinBox,
    QFormLayout, QTabWidget)

from .canvas import Canvas, PhotoList, ZoomView
from .dialogs import SettingsDialog, SizeDialog, AlbumDialog, CropDialog, pil_image, show_report
from .exporting import export_project
from .imaging import data_dir, scan_folder, thumbnail, render_sheet, open_photo, check_cancel
from .model import Project, Sheet, Placement, PaperSpec, PAPER_PRESETS, load_project, save_project, statistics, natural_key
from .templates import TEMPLATES, apply_template, refit_placement, detach_template
from .packing import auto_layout, validate_layout, find_slot
from .workers import Job, Task
from . import __version__

APP_TITLE = f"拾光 · 照片拼版工具 V{__version__}"

STYLE = """
QMainWindow, QDialog {background: #f7f3ed;}
QWidget {font-family: 'Microsoft YaHei UI', 'Microsoft YaHei'; font-size: 12px; color: #42372e;}
QToolBar {background: #fffaf4; border: 0; spacing: 4px; padding: 8px;}
QToolButton, QPushButton {background: #eee4d8; border: 1px solid #dfd0be; border-radius: 5px; padding: 6px 10px;}
QToolButton:hover, QPushButton:hover {background: #f3d6bd;}
QPushButton#primary {background: #d98249; color: white; font-weight: bold; border: 0; padding: 9px 18px;}
QPushButton:disabled, QToolButton:disabled {color: #b3aaa1; background: #eee9e3;}
QListWidget, QTreeWidget, QTableWidget, QTextEdit {background: #fffdf9; border: 1px solid #e5ddd2; border-radius: 6px;}
QListWidget::item:selected, QTreeWidget::item:selected {background: #f3d7bf; color: #493121;}
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {background: white; border: 1px solid #d9cdbf; border-radius: 4px; padding: 4px;}
QLabel#heading {font-size: 17px; font-weight: bold; color: #79573e;}
QLabel#muted {color: #8a7869;}
QLabel#stats {background: #efe4d6; border-radius: 6px; padding: 9px;}
QStatusBar {background: #eee5da;}
QSplitter::handle {background: #e9dfd2; width: 5px; height: 5px;}
"""


def button(text, callback, primary=False):
    b = QPushButton(text)
    if primary:
        b.setObjectName("primary")
    b.clicked.connect(callback)
    return b


class MainWindow(QMainWindow):
    def __init__(self, project_path=None):
        super().__init__()
        self.project = Project()
        self.project_path = None
        self.dirty = False
        self.undo_stack, self.redo_stack = [], []
        self.job = None
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.tasks = set()
        self.generation = 0
        self.preview_ticket = 0
        self.preview_busy = False
        self.preview_pending = False
        self.thumb_busy = False
        self.sheet_thumb_busy = False
        self.icon_rows = set()
        self.items_by_id = {}
        self.setWindowTitle(APP_TITLE)
        self.resize(1640, 960)
        self.setMinimumSize(1100, 720)
        self.build_ui()
        self.autosave_timer = QTimer(self)
        self.autosave_timer.timeout.connect(self.autosave)
        self.autosave_timer.start(60000)
        self.thumb_timer = QTimer(self)
        self.thumb_timer.timeout.connect(self.load_visible_thumbnails)
        self.thumb_timer.start(200)
        self.sheet_timer = QTimer(self)
        self.sheet_timer.timeout.connect(self.load_sheet_thumbnail)
        self.sheet_timer.start(400)
        self.refresh()
        if project_path:
            QTimer.singleShot(100, lambda: self.open_project(project_path))
        else:
            QTimer.singleShot(200, self.offer_recovery)

    def build_ui(self):
        self.toolbar = QToolBar("功能")
        self.toolbar.setMovable(False)
        self.addToolBar(self.toolbar)
        self.actions = {}
        for label, callback, shortcut in [
            ("新建项目", self.new_project, "Ctrl+N"), ("导入文件夹", self.import_folder, "Ctrl+I"),
            ("打开项目", self.open_project, "Ctrl+O"), ("保存项目", self.save, "Ctrl+S"),
            ("自动拼版", self.layout_all, "Ctrl+L"), ("批量尺寸", self.set_sizes, ""),
            ("拼版参数", self.settings, ""), ("相册容量", self.album, ""),
            ("检查完整性", self.check, ""), ("批量导出", self.export, "Ctrl+E"),
            ("撤销", self.undo, "Ctrl+Z"), ("恢复", self.redo, "Ctrl+Y")]:
            action = QAction(label, self)
            action.triggered.connect(lambda checked=False, f=callback: f())
            if shortcut:
                action.setShortcut(QKeySequence(shortcut))
            self.toolbar.addAction(action)
            self.actions[label] = action
        menu = self.menuBar().addMenu("项目")
        menu.addAction("另存项目…", lambda: self.save(force=True))
        menu.addAction("重新定位照片根目录…", self.relocate)
        menu.addAction("恢复自动保存…", self.recover)
        menu.addAction("查看导入报告", lambda: show_report(self, "导入报告", "\n".join(self.project.import_errors) or "所有照片均已成功读取。"))
        help_menu = self.menuBar().addMenu("帮助")
        help_menu.addAction("使用说明", self.help)
        help_menu.addAction("关于拾光", self.about)
        self.central = QWidget()
        self.setCentralWidget(self.central)
        outer = QVBoxLayout(self.central)
        self.stats = QLabel()
        self.stats.setObjectName("stats")
        self.stats.setWordWrap(True)
        outer.addWidget(self.stats)
        self.vertical_split = QSplitter(Qt.Vertical)
        outer.addWidget(self.vertical_split, 1)
        self.main_split = QSplitter(Qt.Horizontal)
        self.vertical_split.addWidget(self.main_split)

        left = QWidget()
        ll = QVBoxLayout(left)
        h = QLabel("记忆目录")
        h.setObjectName("heading")
        ll.addWidget(h)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["年份 / 日期地点", "总 / 已 / 未"])
        self.tree.setColumnWidth(0, 150)
        self.tree.currentItemChanged.connect(self.folder_changed)
        ll.addWidget(self.tree)
        ll.addWidget(button("整个文件夹设置尺寸", self.folder_sizes))
        library_split = QSplitter(Qt.Vertical)

        middle = QWidget()
        ml = QVBoxLayout(middle)
        row = QHBoxLayout()
        h = QLabel("照片库")
        h.setObjectName("heading")
        row.addWidget(h)
        row.addStretch()
        self.sort = QComboBox()
        self.sort.addItems(["按文件名", "按拍摄时间"])
        self.sort.currentIndexChanged.connect(self.refresh_photos)
        row.addWidget(self.sort)
        self.only_unused = QCheckBox("只看未拼版")
        self.only_unused.toggled.connect(self.refresh_photos)
        row.addWidget(self.only_unused)
        ml.addLayout(row)
        self.photos = PhotoList()
        self.photos.setViewMode(QListWidget.IconMode)
        self.photos.setResizeMode(QListWidget.Adjust)
        self.photos.setMovement(QListWidget.Static)
        self.photos.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.photos.setDragEnabled(True)
        self.photos.setWordWrap(True)
        self.photos.setSpacing(7)
        self.photos.itemDoubleClicked.connect(lambda item: self.view_original(item.data(Qt.UserRole)))
        self.photos.itemSelectionChanged.connect(self.selection_info)
        ml.addWidget(self.photos, 1)
        row = QHBoxLayout()
        row.addWidget(QLabel("缩略图"))
        self.thumb_size = QSlider(Qt.Horizontal)
        self.thumb_size.setRange(100, 230)
        self.thumb_size.setValue(120)
        self.thumb_size.valueChanged.connect(self.resize_thumbnails)
        row.addWidget(self.thumb_size)
        row.addWidget(button("全选", self.photos.selectAll))
        ml.addLayout(row)
        row = QHBoxLayout()
        for label, callback in [("设置尺寸", self.set_sizes), ("重要 / 取消", self.toggle_important), ("排除 / 恢复", self.toggle_excluded),
                                ("加入相纸", self.add_selected)]:
            row.addWidget(button(label, callback))
        ml.addLayout(row)
        self.selection_label = QLabel("选择照片后可批量设置；双击查看高清原图")
        self.selection_label.setObjectName("muted")
        self.selection_label.setWordWrap(True)
        ml.addWidget(self.selection_label)
        library_split.addWidget(left)
        library_split.addWidget(middle)
        library_split.setSizes([230, 500])
        self.main_split.addWidget(library_split)

        right = QWidget()
        rl = QVBoxLayout(right)
        h = QLabel("相纸画布 · 实时预览")
        h.setObjectName("heading")
        rl.addWidget(h)
        row = QHBoxLayout()
        self.mode = QComboBox()
        for label, data in [("单张", "1"), ("双图", "2"), ("四图", "4"), ("六图 · 推荐", "6"),
                            ("八图", "8"), ("九图", "9"), ("十二图", "12"), ("自由混合 · 保持尺寸", "free")]:
            self.mode.addItem(label, data)
        self.mode.currentIndexChanged.connect(self.mode_changed)
        row.addWidget(self.mode)
        self.grouping = QComboBox()
        for label, data in [("严格分组", "strict"), ("优先同日期 / 同年补空", "prefer"), ("全局拼版", "global")]:
            self.grouping.addItem(label, data)
        self.grouping.currentIndexChanged.connect(self.mode_changed)
        row.addWidget(self.grouping)
        rl.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(button("全部自动拼版", self.layout_all, True))
        row.addWidget(button("仅拼未排照片", self.layout_remaining))
        rl.addLayout(row)
        self.paper_info = QLabel()
        self.paper_info.setWordWrap(True)
        rl.addWidget(self.paper_info)
        self.canvas = Canvas()
        self.canvas.beginEdit.connect(self.checkpoint)
        self.canvas.liveChanged.connect(self.live_edit)
        self.canvas.endEdit.connect(self.finish_edit)
        self.canvas.photoDropped.connect(self.drop_photo)
        self.canvas.photoSwapRequested.connect(self.swap_by_id)
        self.canvas.cropRequested.connect(self.crop)
        self.canvas.swapMenuRequested.connect(self.swap_selected)
        self.canvas.replaceRequested.connect(self.replace_photo)
        self.canvas.cropEditStarted.connect(lambda: self.placement_info.setText("取景编辑：拖动照片移动裁剪位置；滚轮调整缩放；松开鼠标保存。"))
        self.canvas.scene().selectionChanged.connect(self.canvas_selection)
        rl.addWidget(self.canvas, 1)
        self.validation = QLabel()
        self.validation.setWordWrap(True)
        rl.addWidget(self.validation)
        self.placement_info = QLabel("点击相纸中的照片选择；拖动右下角等比例缩放")
        self.placement_info.setWordWrap(True)
        rl.addWidget(self.placement_info)
        self.main_split.addWidget(right)
        self.main_split.addWidget(self.build_editor_panel())
        self.main_split.setSizes([360, 720, 400])

        bottom = QWidget()
        bl = QVBoxLayout(bottom)
        row = QHBoxLayout()
        h = QLabel("冲洗相纸")
        h.setObjectName("heading")
        row.addWidget(h)
        row.addStretch()
        for label, cb in [("上一张", lambda: self.step_sheet(-1)), ("下一张", lambda: self.step_sheet(1)),
                          ("新建空白", self.new_sheet), ("删除当前", self.delete_sheet), ("重新生成当前", self.regenerate),
                          ("前移", lambda: self.reorder(-1)), ("后移", lambda: self.reorder(1))]:
            row.addWidget(button(label, cb))
        bl.addLayout(row)
        self.sheets = QListWidget()
        self.sheets.setViewMode(QListWidget.IconMode)
        self.sheets.setFlow(QListWidget.LeftToRight)
        self.sheets.setWrapping(False)
        self.sheets.setMovement(QListWidget.Static)
        self.sheets.setIconSize(QSize(144, 96))
        self.sheets.setGridSize(QSize(170, 130))
        self.sheets.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.sheets.currentRowChanged.connect(self.change_sheet)
        bl.addWidget(self.sheets)
        self.vertical_split.addWidget(bottom)
        self.vertical_split.setSizes([690, 180])
        self.statusBar().showMessage("完全离线 · 原图只读 · 毫米级布局")
        self.resize_thumbnails()

    def build_editor_panel(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        self.editor_tabs = QTabWidget()
        layout.addWidget(self.editor_tabs)
        paper_page = QWidget()
        paper_layout = QVBoxLayout(paper_page)
        form = QFormLayout()
        self.paper_preset = QComboBox()
        self.paper_preset.addItems([*PAPER_PRESETS, "自定义"])
        form.addRow("相纸规格", self.paper_preset)
        self.paper_orientation = QComboBox()
        self.paper_orientation.addItems(["横向", "纵向"])
        form.addRow("相纸方向", self.paper_orientation)
        self.paper_width = QDoubleSpinBox()
        self.paper_height = QDoubleSpinBox()
        for spin in (self.paper_width, self.paper_height):
            spin.setRange(20, 1000)
            spin.setDecimals(2)
            spin.setSuffix(" mm")
        form.addRow("宽度", self.paper_width)
        form.addRow("高度", self.paper_height)
        self.paper_dpi = QSpinBox()
        self.paper_dpi.setRange(72, 1200)
        form.addRow("输出 DPI", self.paper_dpi)
        self.paper_margin = QDoubleSpinBox()
        self.paper_gap = QDoubleSpinBox()
        for spin in (self.paper_margin, self.paper_gap):
            spin.setRange(0, 50)
            spin.setDecimals(2)
            spin.setSingleStep(.25)
            spin.setSuffix(" mm")
        self.margin_slider = QSlider(Qt.Horizontal)
        self.margin_slider.setRange(0, 200)
        self.gap_slider = QSlider(Qt.Horizontal)
        self.gap_slider.setRange(0, 200)
        form.addRow("安全边距", self.paper_margin)
        form.addRow("拖动边距", self.margin_slider)
        form.addRow("照片间距", self.paper_gap)
        form.addRow("拖动间距", self.gap_slider)
        self.paper_pixels = QLabel()
        self.paper_pixels.setWordWrap(True)
        form.addRow("输出尺寸", self.paper_pixels)
        self.paper_price = QDoubleSpinBox()
        self.paper_price.setRange(0, 1000)
        self.paper_price.setDecimals(3)
        self.paper_price.setSuffix(" 元 / 张")
        form.addRow("冲洗单价", self.paper_price)
        paper_layout.addLayout(form)
        self.paper_scope = QComboBox()
        self.paper_scope.addItems(["当前相纸", "选中相纸", "全部相纸", "设为新相纸默认"])
        paper_layout.addWidget(self.paper_scope)
        paper_layout.addWidget(button("应用以上相纸设置", self.apply_paper_controls, True))
        paper_hint = QLabel("切换规格或方向会立即应用到当前相纸；已有照片放不下时会先询问。")
        paper_hint.setWordWrap(True)
        paper_layout.addWidget(paper_hint)
        paper_layout.addStretch()
        self.editor_tabs.addTab(self.scroll_page(paper_page), "相纸设置")

        templates_page = QWidget()
        tl = QVBoxLayout(templates_page)
        self.template_count = QSpinBox()
        self.template_count.setRange(1, 12)
        tl.addWidget(QLabel("模板照片数量"))
        tl.addWidget(self.template_count)
        self.template_category = QComboBox()
        self.template_category.addItems(["全部模板", "经典宫格", "大小混合", "横竖混合"])
        tl.addWidget(self.template_category)
        self.template_list = QListWidget()
        self.template_list.setViewMode(QListWidget.IconMode)
        self.template_list.setResizeMode(QListWidget.Adjust)
        self.template_list.setMovement(QListWidget.Static)
        self.template_list.setIconSize(QSize(110, 76))
        self.template_list.setGridSize(QSize(132, 104))
        self.template_list.setSpacing(2)
        tl.addWidget(self.template_list, 1)
        tl.addWidget(button("恢复当前模板布局", self.reset_template))
        self.editor_tabs.addTab(templates_page, "拼图模板")

        photo_page = QWidget()
        pl = QVBoxLayout(photo_page)
        photo_hint = QLabel("先点击画布中的一张照片，再调整填充与取景。")
        photo_hint.setWordWrap(True)
        pl.addWidget(photo_hint)
        self.fill_mode = QComboBox()
        self.fill_mode.addItem("完整显示 · 保留全部内容", "contain")
        self.fill_mode.addItem("填满图框 · 允许裁剪", "cover")
        pl.addWidget(self.fill_mode)
        pl.addWidget(button("应用填充方式", self.apply_fill))
        pl.addWidget(QLabel("填满图框后的取景缩放"))
        self.cover_zoom = QSlider(Qt.Horizontal)
        self.cover_zoom.setRange(100, 400)
        self.cover_zoom.setValue(100)
        pl.addWidget(self.cover_zoom)
        pl.addWidget(QLabel("取景水平位置"))
        self.focus_x = QSlider(Qt.Horizontal)
        self.focus_x.setRange(0, 100)
        self.focus_x.setValue(50)
        pl.addWidget(self.focus_x)
        pl.addWidget(QLabel("取景垂直位置"))
        self.focus_y = QSlider(Qt.Horizontal)
        self.focus_y.setRange(0, 100)
        self.focus_y.setValue(50)
        pl.addWidget(self.focus_y)
        pl.addWidget(button("应用取景", self.apply_focus))
        pl.addWidget(button("交换模板照片位置…", self.swap_selected))
        for label, callback in [("旋转 90°", self.rotate), ("移出相纸", self.remove_placements),
                                ("移动到…", self.move_placements), ("替换照片", self.replace_photo),
                                ("裁剪照片", self.crop), ("左边缘对齐", lambda: self.align("left")),
                                ("上边缘对齐", lambda: self.align("top")), ("均匀间隙…", self.distribute)]:
            pl.addWidget(button(label, callback))
        pl.addWidget(button("适合窗口", self.canvas.fit))
        pl.addWidget(button("放大画布", lambda: self.canvas.scale(1.2, 1.2)))
        pl.addWidget(button("缩小画布", lambda: self.canvas.scale(1 / 1.2, 1 / 1.2)))
        pl.addStretch()
        self.editor_tabs.addTab(self.scroll_page(photo_page), "照片调整")
        self.paper_preset.activated.connect(self.preset_activated)
        self.paper_orientation.activated.connect(self.orientation_activated)
        for spin in (self.paper_width, self.paper_height, self.paper_dpi, self.paper_margin, self.paper_gap, self.paper_price):
            spin.editingFinished.connect(self.apply_paper_controls)
        self.margin_slider.valueChanged.connect(lambda n: self.paper_margin.setValue(n / 10))
        self.gap_slider.valueChanged.connect(lambda n: self.paper_gap.setValue(n / 10))
        self.margin_slider.sliderReleased.connect(self.apply_paper_controls)
        self.gap_slider.sliderReleased.connect(self.apply_paper_controls)
        self.template_count.valueChanged.connect(self.refresh_template_list)
        self.template_category.currentIndexChanged.connect(self.refresh_template_list)
        self.template_list.itemClicked.connect(self.template_clicked)
        return panel

    @staticmethod
    def scroll_page(widget):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(widget)
        return scroll

    def message(self, text, title="拾光"):
        QMessageBox.information(self, title, text)

    def selected_photos(self):
        by_id = self.project.by_id
        return [by_id[i.data(Qt.UserRole)] for i in self.photos.selectedItems()]

    def checkpoint(self):
        self.undo_stack.append(self.project.data())
        self.undo_stack = self.undo_stack[-40:]
        self.redo_stack.clear()
        self.mark_dirty()

    def mark_dirty(self):
        self.dirty = True
        name = Path(self.project_path).name if self.project_path else "未命名项目"
        self.setWindowTitle(f"{APP_TITLE} — {name} *")
        self.actions["撤销"].setEnabled(bool(self.undo_stack))
        self.actions["恢复"].setEnabled(bool(self.redo_stack))

    def undo(self):
        if self.undo_stack:
            self.redo_stack.append(self.project.data())
            self.project = Project.from_data(self.undo_stack.pop())
            self.mark_dirty()
            self.refresh()

    def redo(self):
        if self.redo_stack:
            self.undo_stack.append(self.project.data())
            self.project = Project.from_data(self.redo_stack.pop())
            self.mark_dirty()
            self.refresh()

    def run_job(self, title, function, callback, cancel_message=None):
        if self.job:
            return
        self.central.setEnabled(False)
        self.toolbar.setEnabled(False)
        self.menuBar().setEnabled(False)
        dialog = QProgressDialog(title, "取消", 0, 100, self)
        dialog.setWindowTitle(title)
        dialog.setWindowModality(Qt.WindowModal)
        dialog.setMinimumDuration(0)
        dialog.setAutoClose(False)
        dialog.setAutoReset(False)
        self.job = Job(function, self)
        job = self.job
        dialog.canceled.connect(job.stop.set)
        job.progress.connect(lambda n, total, text: (dialog.setValue(round(n / max(1, total) * 100)), dialog.setLabelText(text)))
        outcome = {}
        job.result.connect(lambda r: outcome.update(result=r))
        job.failed.connect(lambda e: outcome.update(error=e))
        job.cancelled.connect(lambda: outcome.update(cancelled=True))
        def finished():
            dialog.close()
            self.job = None
            self.central.setEnabled(True)
            self.toolbar.setEnabled(True)
            self.menuBar().setEnabled(True)
            if "error" in outcome:
                exc, details = outcome["error"]
                logging.error(details)
                log_path = data_dir() / "memory-layout.log"
                QMessageBox.warning(self, "操作未完成", f"{exc}\n\n详细诊断日志：{log_path}")
            elif "cancelled" in outcome:
                if cancel_message:
                    QMessageBox.information(self, "已取消导出", cancel_message)
                else:
                    self.statusBar().showMessage("已取消操作，项目未改变。", 5000)
            elif "result" in outcome:
                try:
                    callback(outcome["result"])
                except Exception:
                    import traceback
                    show_report(self, "操作结果处理失败", traceback.format_exc())
            job.deleteLater()
        job.finished.connect(finished)
        dialog.show()
        job.start()

    def ask_save(self):
        if not self.dirty:
            return True
        box = QMessageBox(self)
        box.setWindowTitle("保存当前项目")
        box.setText("当前编辑尚未保存。是否先保存？")
        save_b = box.addButton("保存", QMessageBox.AcceptRole)
        discard_b = box.addButton("不保存", QMessageBox.DestructiveRole)
        box.addButton("取消", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() == save_b:
            return self.save()
        return box.clickedButton() == discard_b

    def new_project(self):
        if self.ask_save():
            self.project = Project()
            self.project_path = None
            self.undo_stack.clear()
            self.redo_stack.clear()
            self.dirty = False
            self.setWindowTitle(APP_TITLE)
            self.refresh()

    def import_folder(self):
        root = QFileDialog.getExistingDirectory(self, "选择照片根目录", self.project.root or str(Path.home()))
        if not root or not self.ask_save():
            return
        settings = copy.deepcopy(self.project.settings)
        def scan(progress, cancel):
            photos, errors = scan_folder(root, progress, cancel)
            return Project(root=root, photos=photos, settings=settings, import_errors=errors)
        def imported(project):
            self.project = project
            self.project_path = None
            self.undo_stack.clear()
            self.redo_stack.clear()
            self.mark_dirty()
            self.refresh()
            self.autosave()
            self.message(f"已导入 {len(project.photos)} 张照片。\n跳过 {len(project.import_errors)} 个无法读取的文件。"
                         + ("\n详细原因可在“项目 → 查看导入报告”中查看。" if project.import_errors else ""))
        self.run_job("正在读取照片", scan, imported)

    def open_project(self, path=None):
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, "打开项目", "", "拾光项目 (*.json)")
        if not path or not self.ask_save():
            return
        try:
            project = load_project(path)
        except Exception as e:
            self.message(str(e), "无法打开项目")
            return
        self.project = project
        legacy = getattr(project, "loaded_schema_version", 2) == 1
        self.project_path = None if legacy else str(path)
        self.dirty = legacy
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.setWindowTitle(f"{APP_TITLE} — {Path(path).name}" + (" · 请另存新版 *" if legacy else ""))
        self.refresh()
        if legacy:
            self.message("已按原项目保存的实际相纸尺寸读取 V1.0.0 项目。原文件保持不变；首次保存请另存为新版项目。", "旧项目兼容")
        missing = sum(not project.path(p).exists() for p in project.photos)
        if missing:
            self.message(f"有 {missing} 张原图未找到。请通过“项目 → 重新定位照片根目录”恢复关联。")

    def save(self, force=False):
        path = self.project_path
        if force or not path:
            path, _ = QFileDialog.getSaveFileName(self, "保存项目", path or "拾光项目.json", "拾光项目 (*.json)")
        if not path:
            return False
        try:
            save_project(self.project, path)
        except Exception as e:
            self.message(str(e), "保存失败")
            return False
        self.project_path = path
        self.dirty = False
        self.setWindowTitle(f"{APP_TITLE} — {Path(path).name}")
        self.statusBar().showMessage("项目已保存", 4000)
        return True

    def autosave(self):
        if self.dirty and self.project.photos and not self.job:
            try:
                save_project(self.project, data_dir() / "autosave.json")
                self.statusBar().showMessage("已自动保存恢复副本 · " + datetime.now().strftime("%H:%M:%S"), 4000)
            except Exception as e:
                logging.exception("自动保存失败")
                self.statusBar().showMessage("自动保存失败：" + str(e))

    def offer_recovery(self):
        p = data_dir() / "autosave.json"
        if p.exists() and QMessageBox.question(self, "恢复编辑", "检测到本机自动保存副本。是否恢复？", QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
            self.recover()

    def recover(self):
        p = data_dir() / "autosave.json"
        if not p.exists():
            self.message("尚无自动保存副本。")
            return
        self.open_project(str(p))
        if self.project_path == str(p):
            self.project_path = None
            self.mark_dirty()

    def relocate(self):
        root = QFileDialog.getExistingDirectory(self, "选择移动后的原照片根目录", self.project.root)
        if not root:
            return
        candidate = copy.deepcopy(self.project)
        candidate.root = root
        missing = [p.relative_path for p in candidate.photos if not candidate.path(p).exists()]
        if missing:
            self.message(f"此目录仍缺少 {len(missing)} 张照片，例如：\n" + "\n".join(missing[:8]), "无法恢复完整关联")
            return
        self.checkpoint()
        self.project.root = root
        self.refresh()

    def folder_changed(self, item, previous=None):
        if item:
            self.project.selected_folder = item.data(0, Qt.UserRole) or ""
            self.refresh_photos()

    def folder_photos(self):
        folder = self.project.selected_folder
        return [p for p in self.project.photos if not folder or p.folder == folder or p.folder.startswith(folder + "/")]

    def refresh_tree(self):
        self.tree.blockSignals(True)
        self.tree.clear()
        used = self.project.used
        nodes = {}
        root = QTreeWidgetItem([Path(self.project.root).name if self.project.root else "尚未导入照片", ""])
        root.setData(0, Qt.UserRole, "")
        self.tree.addTopLevelItem(root)
        nodes[""] = root
        counts = {}
        for p in self.project.photos:
            parts = Path(p.folder).parts if p.folder else []
            key, parent = "", root
            keys = [""]
            for part in parts:
                key = key + "/" + part if key else part
                if key not in nodes:
                    child = QTreeWidgetItem([part, ""])
                    child.setData(0, Qt.UserRole, key)
                    parent.addChild(child)
                    nodes[key] = child
                parent = nodes[key]
                keys.append(key)
            for key in keys:
                total, done, remain = counts.get(key, (0, 0, 0))
                counts[key] = total + 1, done + (p.id in used), remain + (p.id not in used and not p.excluded)
        for key, node in nodes.items():
            count = counts.get(key, (0, 0, 0))
            node.setText(1, " / ".join(map(str, count)))
            children = node.takeChildren()
            node.addChildren(sorted(children, key=lambda c: natural_key(c.text(0))))
        self.tree.expandToDepth(1)
        self.tree.setCurrentItem(nodes.get(self.project.selected_folder, root))
        self.tree.blockSignals(False)

    def refresh_photos(self, *args):
        selected = {i.data(Qt.UserRole) for i in self.photos.selectedItems()}
        self.generation += 1
        self.photos.clear()
        self.items_by_id.clear()
        self.icon_rows.clear()
        used = self.project.used
        placed = {q.photo_id: q for s in self.project.sheets for q in s.placements}
        photos = self.folder_photos()
        photos.sort(key=lambda p: (p.taken or "9999", natural_key(p.relative_path)) if self.sort.currentIndex() else natural_key(p.relative_path))
        for p in photos:
            if self.only_unused.isChecked() and (p.id in used or p.excluded):
                continue
            w, h = p.size(self.project.settings.levels)
            q = placed.get(p.id)
            size = f"实际 {q.w:.1f}×{q.h:.1f} mm" if q else f"目标 {w:.1f}×{h:.1f} mm"
            state = "已排除" if p.excluded else "已拼版" if q else "未拼版"
            orientation = "横图" if p.width > p.height else "竖图" if p.width < p.height else "方图"
            text = f"{'★ ' if p.important else ''}{Path(p.relative_path).name}\n{p.width}×{p.height} · {orientation}\n{p.level} · {size}\n{state}"
            item = QListWidgetItem(text)
            item.setData(Qt.UserRole, p.id)
            item.setToolTip(p.relative_path + "\n" + text)
            if p.excluded:
                item.setForeground(Qt.gray)
            self.photos.addItem(item)
            self.items_by_id[p.id] = item
            item.setSelected(p.id in selected)
        self.selection_info()

    def resize_thumbnails(self):
        size = self.thumb_size.value()
        self.photos.setIconSize(QSize(size, size))
        self.photos.setGridSize(QSize(size + 30, size + 100))

    def load_visible_thumbnails(self):
        if self.thumb_busy or self.job or not self.project.photos:
            return
        viewport = self.photos.viewport().rect().adjusted(0, -200, 0, 200)
        visible = set()
        requests = []
        by_id = self.project.by_id
        for row in range(self.photos.count()):
            item = self.photos.item(row)
            if self.photos.visualItemRect(item).intersects(viewport):
                visible.add(row)
                if item.icon().isNull() and not item.data(Qt.UserRole + 1):
                    requests.append((item.data(Qt.UserRole), copy.deepcopy(by_id[item.data(Qt.UserRole)])))
        for row in self.icon_rows - visible:
            if row < self.photos.count():
                self.photos.item(row).setIcon(QIcon())
        self.icon_rows = visible
        if not requests:
            return
        requests = requests[:12]
        generation, root = self.generation, self.project.root
        self.thumb_busy = True
        def work():
            project = Project(root=root)
            results = []
            for photo_id, p in requests:
                try:
                    results.append((photo_id, str(thumbnail(project, p, 384)), None))
                except Exception as e:
                    results.append((photo_id, None, str(e)))
            return results
        def done(result):
            self.thumb_busy = False
            if generation != self.generation or isinstance(result, Exception):
                return
            for photo_id, path, error in result:
                item = self.items_by_id.get(photo_id)
                if item:
                    if path:
                        item.setIcon(QIcon(path))
                    else:
                        item.setData(Qt.UserRole + 1, True)
                        item.setToolTip(item.toolTip() + "\n缩略图读取失败：" + error)
        self.start_task(work, done)

    def refresh_sheets(self):
        self.sheets.blockSignals(True)
        self.sheets.clear()
        for i, sheet in enumerate(self.project.sheets):
            paper = self.project.paper_for(sheet)
            item = QListWidgetItem(f"{i + 1:03d}｜{paper.preset}{paper.orientation}｜{len(sheet.placements)} 张")
            self.sheets.addItem(item)
        self.project.current_sheet = max(0, min(self.project.current_sheet, len(self.project.sheets) - 1))
        self.sheets.setCurrentRow(self.project.current_sheet if self.project.sheets else -1)
        self.sheets.blockSignals(False)

    def load_sheet_thumbnail(self):
        if self.sheet_thumb_busy or self.job or not self.project.sheets:
            return
        visible = self.sheets.viewport().rect().adjusted(-170, 0, 170, 0)
        for i in range(self.sheets.count()):
            item = self.sheets.item(i)
            if not self.sheets.visualItemRect(item).intersects(visible):
                if not item.icon().isNull():
                    item.setIcon(QIcon())
                continue
            if item.icon().isNull() and not item.data(Qt.UserRole + 1):
                ticket = self.preview_ticket
                project = copy.deepcopy(self.project)
                self.sheet_thumb_busy = True
                def work():
                    return pil_image(render_sheet(project, project.sheets[i], i, preview_width=300))
                def done(result, idx=i, expected=ticket):
                    self.sheet_thumb_busy = False
                    if expected != self.preview_ticket or idx >= self.sheets.count():
                        return
                    if isinstance(result, Exception):
                        self.sheets.item(idx).setData(Qt.UserRole + 1, True)
                    else:
                        self.sheets.item(idx).setIcon(QIcon(QPixmap.fromImage(result)))
                self.start_task(work, done)
                break

    def start_task(self, work, callback):
        task = Task(work, lambda result: self.finish_task(task, callback, result))
        self.tasks.add(task)
        self.pool.start(task)

    def finish_task(self, task, callback, result):
        try:
            callback(result)
        finally:
            self.tasks.discard(task)

    def refresh(self):
        self.mode.blockSignals(True)
        self.grouping.blockSignals(True)
        self.mode.setCurrentIndex(self.mode.findData(self.project.settings.mode))
        self.grouping.setCurrentIndex(self.grouping.findData(self.project.settings.grouping))
        self.mode.blockSignals(False)
        self.grouping.blockSignals(False)
        self.refresh_tree()
        self.refresh_photos()
        self.refresh_sheets()
        self.sync_paper_controls()
        self.refresh_template_list()
        self.update_stats()
        self.request_preview()
        self.actions["撤销"].setEnabled(bool(self.undo_stack))
        self.actions["恢复"].setEnabled(bool(self.redo_stack))

    def current_sheet(self):
        i = self.project.current_sheet
        return self.project.sheets[i] if 0 <= i < len(self.project.sheets) else None

    def request_preview(self):
        self.preview_ticket += 1
        if self.preview_busy:
            self.preview_pending = True
            return
        sheet = self.current_sheet()
        if sheet is None:
            self.canvas.scene().clear()
            self.canvas.photo_items = []
            self.paper_info.setText("导入照片并自动拼版，或新建一张空白相纸。")
            self.validation.setText("")
            return
        self.update_paper_info()
        self.preview_busy = True
        self.canvas.setEnabled(False)
        ticket = self.preview_ticket
        project = copy.deepcopy(self.project)
        i = self.project.current_sheet
        def work():
            return pil_image(render_sheet(project, project.sheets[i], i, preview_width=1000))
        def done(result):
            self.preview_busy = False
            if ticket == self.preview_ticket:
                if isinstance(result, Exception):
                    self.canvas.scene().clear()
                    self.validation.setText("预览失败：" + str(result))
                else:
                    self.canvas.display(result, self.project, self.current_sheet())
                    self.canvas.setEnabled(True)
                    self.live_edit()
            if self.preview_pending:
                self.preview_pending = False
                self.request_preview()
        self.start_task(work, done)

    def update_paper_info(self):
        sh = self.current_sheet()
        if sh is None:
            return
        s = self.project.settings_for(sh)
        paper = self.project.paper_for(sh)
        util = sum(p.w * p.h for p in sh.placements) / (s.width_mm * s.height_mm)
        self.paper_info.setText(f"相纸 {self.project.current_sheet + 1:03d} / {len(self.project.sheets)}  ·  {paper.preset}{paper.orientation}  ·  {len(sh.placements)} 张  ·  利用率 {util:.1%}\n"
                               f"{s.width_mm:g} × {s.height_mm:g} mm  ·  {s.pixels[0]} × {s.pixels[1]} px / {s.dpi} DPI  ·  边距 {s.margin:g} mm  ·  间隙 {s.gap:g} mm")

    def update_stats(self):
        r = statistics(self.project)
        text = (f"已导入 {r['total']} 张   ·   待打印 {r['active']} 张   ·   已排 {r['used']} 张   ·   未排 {r['remaining']} 张   |   "
                f"相纸 {r['sheets']} 张   ·   平均 {r['average']:.1f} 图/张   ·   利用率 {r['utilization']:.1%}   ·   预计 ¥{r['cost']:.2f}\n"
                + "   ".join(f"{k}：{r['levels'].get(k, 0)}" for k in self.project.settings.levels))
        if r['sheets'] > self.project.settings.target:
            text += f"    超过目标 {self.project.settings.target} 张：可将部分非重要照片改为 S/XS、使用全局拼版或增加预算。尺寸不会自动修改。"
        self.stats.setText(text)

    def selection_info(self):
        if hasattr(self, "selection_label"):
            self.selection_label.setText(f"已选择 {len(self.photos.selectedItems())} 张 / 当前显示 {self.photos.count()} 张 · Ctrl 多选，Shift 连选，空白处拖动框选")

    def canvas_selection(self):
        if not hasattr(self, "placement_info"):
            return
        selected = self.canvas.selected()
        if selected:
            p = self.project.by_id.get(selected[0].photo_id)
            q = selected[0]
            self.placement_info.setText(f"选中 {len(selected)} 张 · {Path(p.relative_path).name if p else ''}\n实际 {q.w:.2f} × {q.h:.2f} mm · 坐标 {q.x:.2f}, {q.y:.2f} mm · 旋转 {q.rotation}°")
            if hasattr(self, "fill_mode"):
                self.fill_mode.setCurrentIndex(self.fill_mode.findData(q.fill))
                self.cover_zoom.setValue(round(q.zoom * 100))
                self.focus_x.setValue(round(q.focus_x * 100))
                self.focus_y.setValue(round(q.focus_y * 100))
        else:
            self.placement_info.setText("点击照片选择；Ctrl 多选；拖动右下角等比例缩放")

    def live_edit(self):
        sh = self.current_sheet()
        if sh is None:
            return
        local = Project(root=self.project.root, photos=self.project.photos, sheets=[sh], settings=self.project.settings)
        errors, warnings = validate_layout(local, require_all=False)
        self.validation.setStyleSheet("color: #b33b2b; font-weight: bold;" if errors else "color: #55784b;")
        self.validation.setText("⚠ 无法导出：" + errors[0] if errors else "布局边界与间隙检查通过" + (f" · {len(warnings)} 条清晰度/空白提醒" if warnings else ""))
        self.update_paper_info()
        self.canvas_selection()

    def finish_edit(self):
        self.mark_dirty()
        self.refresh()

    def mode_changed(self):
        self.checkpoint()
        self.project.settings.mode = self.mode.currentData()
        self.project.settings.grouping = self.grouping.currentData()

    def settings(self):
        d = SettingsDialog(self.project.settings, self)
        if d.exec() == QDialog.Accepted:
            self.checkpoint()
            self.project.settings = d.value
            self.refresh()

    def album(self):
        d = AlbumDialog(self.project, self)
        if d.exec() == QDialog.Accepted:
            self.checkpoint()
            self.project.album = d.project.album

    def folder_sizes(self):
        self.set_sizes(self.folder_photos())

    def set_sizes(self, photos=None):
        photos = photos if photos is not None else self.selected_photos()
        if not photos:
            self.message("请先选择照片，或使用左侧“整个文件夹设置尺寸”。")
            return
        d = SizeDialog(photos, self.project.settings, self)
        if d.exec() == QDialog.Accepted:
            self.checkpoint()
            d.apply(photos, self.project.settings)
            ids = {p.id for p in photos}
            for sh in self.project.sheets:
                if sh.paper and sh.paper.template_id and any(q.photo_id in ids for q in sh.placements):
                    detach_template(self.project, sh)
                sh.placements = [q for q in sh.placements if q.photo_id not in ids]
            self.project.sheets = [s for s in self.project.sheets if s.placements]
            self.refresh()

    def toggle_important(self):
        photos = self.selected_photos()
        if photos:
            self.checkpoint()
            value = not all(p.important for p in photos)
            for p in photos:
                p.important = value
            self.refresh_photos()

    def toggle_excluded(self):
        photos = self.selected_photos()
        if photos:
            self.checkpoint()
            value = not all(p.excluded for p in photos)
            ids = {p.id for p in photos}
            for p in photos:
                p.excluded = value
            if value:
                for s in self.project.sheets:
                    if s.paper and s.paper.template_id and any(q.photo_id in ids for q in s.placements):
                        detach_template(self.project, s)
                    s.placements = [q for q in s.placements if q.photo_id not in ids]
                self.project.sheets = [s for s in self.project.sheets if s.placements]
            self.refresh()

    def layout_all(self):
        if self.project.sheets:
            if QMessageBox.question(self, "重新自动拼版", "将重新排列全部待打印照片，替换当前手动布局；可以撤销。是否继续？", QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
                return
        self.start_layout(None, False)

    def layout_remaining(self):
        self.start_layout({p.id for p in self.project.photos if not p.excluded and p.id not in self.project.used}, True)

    def start_layout(self, ids, append):
        project = copy.deepcopy(self.project)
        if not any(not p.excluded and (ids is None or p.id in ids) for p in project.photos):
            self.message("没有需要拼版的照片。")
            return
        def work(progress, cancel):
            sheets = auto_layout(project, ids, progress, cancel)
            candidate = copy.deepcopy(project)
            candidate.sheets = (candidate.sheets if append else []) + sheets
            errors, _ = validate_layout(candidate)
            if errors:
                raise ValueError("拼版校验失败：\n" + "\n".join(errors[:30]))
            return candidate.sheets
        def done(sheets):
            self.checkpoint()
            self.project.sheets = sheets
            self.project.current_sheet = 0
            self.refresh()
            self.autosave()
        self.run_job("正在自动拼版并校验", work, done)

    def change_sheet(self, row):
        if row >= 0:
            self.project.current_sheet = row
            self.sync_paper_controls()
            self.refresh_template_list()
            self.request_preview()

    def sync_paper_controls(self):
        sh = self.current_sheet()
        paper = self.project.paper_for(sh) if sh else PaperSpec.from_settings(self.project.settings)
        controls = (self.paper_preset, self.paper_orientation, self.paper_width, self.paper_height,
                    self.paper_dpi, self.paper_margin, self.paper_gap, self.paper_price, self.margin_slider, self.gap_slider)
        for control in controls:
            control.blockSignals(True)
        self.paper_preset.setCurrentText(paper.preset)
        self.paper_orientation.setCurrentText(paper.orientation)
        for control, value in ((self.paper_width, paper.width_mm), (self.paper_height, paper.height_mm),
                               (self.paper_dpi, paper.dpi), (self.paper_margin, paper.margin),
                               (self.paper_gap, paper.gap), (self.paper_price, self.project.price_for(sh) if sh else self.project.settings.price),
                               (self.margin_slider, round(paper.margin * 10)),
                               (self.gap_slider, round(paper.gap * 10))):
            control.setValue(value)
        for control in controls:
            control.blockSignals(False)
        self.paper_pixels.setText(f"{paper.pixels[0]} × {paper.pixels[1]} px · {paper.width_mm:g} × {paper.height_mm:g} mm")
        self.template_count.blockSignals(True)
        self.template_count.setValue(max(1, min(12, len(sh.placements))) if sh else 4)
        self.template_count.blockSignals(False)

    def preset_activated(self):
        preset = self.paper_preset.currentText()
        if preset in PAPER_PRESETS:
            w, h = PAPER_PRESETS[preset]
            if self.paper_orientation.currentText() == "纵向":
                w, h = h, w
            self.paper_width.setValue(w)
            self.paper_height.setValue(h)
        self.apply_paper_controls()

    def orientation_activated(self):
        preset = self.paper_preset.currentText()
        if preset in PAPER_PRESETS:
            w, h = PAPER_PRESETS[preset]
            if self.paper_orientation.currentText() == "纵向":
                w, h = h, w
        else:
            w, h = self.paper_height.value(), self.paper_width.value()
        self.paper_width.setValue(w)
        self.paper_height.setValue(h)
        self.apply_paper_controls()

    def paper_from_controls(self):
        preset = self.paper_preset.currentText()
        w, h = self.paper_width.value(), self.paper_height.value()
        if preset in PAPER_PRESETS:
            expected = PAPER_PRESETS[preset]
            if self.paper_orientation.currentText() == "纵向":
                expected = expected[::-1]
            if abs(w - expected[0]) > .001 or abs(h - expected[1]) > .001:
                preset = "自定义"
        sh = self.current_sheet()
        paper = copy.deepcopy(self.project.paper_for(sh)) if sh else PaperSpec.from_settings(self.project.settings)
        paper.preset, paper.width_mm, paper.height_mm = preset, w, h
        paper.orientation = self.paper_orientation.currentText()
        paper.dpi, paper.margin, paper.gap = self.paper_dpi.value(), self.paper_margin.value(), self.paper_gap.value()
        paper.validate()
        return paper

    def apply_paper_controls(self, *args):
        try:
            paper = self.paper_from_controls()
        except ValueError as e:
            self.message(str(e), "相纸参数无效")
            self.sync_paper_controls()
            return
        scope = self.paper_scope.currentIndex()
        new_price = self.paper_price.value()
        if scope == 3 or not self.project.sheets:
            self.checkpoint()
            s = self.project.settings
            s.width_mm, s.height_mm, s.dpi = paper.width_mm, paper.height_mm, paper.dpi
            s.margin, s.gap = paper.margin, paper.gap
            s.prices[paper.price_key] = new_price
            self.refresh()
            return
        if scope == 0:
            indices = [self.project.current_sheet]
        elif scope == 1:
            indices = sorted({self.sheets.row(item) for item in self.sheets.selectedItems()})
            if not indices:
                self.message("请先在底部相纸列表中选择至少一张相纸。")
                return
        else:
            indices = list(range(len(self.project.sheets)))
        candidate = copy.deepcopy(self.project)
        for i in sorted(indices, reverse=True):
            sheet = candidate.sheets[i]
            new_paper = copy.deepcopy(paper)
            new_paper.mode = sheet.paper.mode if sheet.paper else candidate.settings.mode
            new_paper.template_id = sheet.paper.template_id if sheet.paper else ""
            sheet.paper = new_paper
            if new_paper.template_id:
                try:
                    previous = {q.photo_id: q for q in sheet.placements}
                    sheet.placements = apply_template(candidate, sheet, new_paper.template_id)
                    for q in sheet.placements:
                        old = previous[q.photo_id]
                        q.fill, q.focus_x, q.focus_y, q.zoom = old.fill, old.focus_x, old.focus_y, old.zoom
                        refit_placement(candidate, q)
                except ValueError as e:
                    self.message(str(e), "无法适配模板")
                    self.sync_paper_controls()
                    return
            local = Project(root=candidate.root, photos=candidate.photos, sheets=[sheet], settings=candidate.settings)
            errors, _ = validate_layout(local, require_all=False)
            if errors:
                answer = QMessageBox.question(self, "相纸尺寸无法容纳原布局",
                    f"相纸 {i + 1:03d}：{errors[0]}\n\n是否按现有照片目标尺寸重新排版？可能增加相纸，原照片不会删除。选择“否”则取消修改。",
                    QMessageBox.Yes | QMessageBox.No)
                if answer != QMessageBox.Yes:
                    self.sync_paper_controls()
                    return
                try:
                    new_paper.template_id = ""
                    new_paper.mode = "free"
                    result = auto_layout(candidate, {q.photo_id for q in sheet.placements}, paper=new_paper)
                except ValueError as e:
                    self.message(str(e), "无法重新排版")
                    self.sync_paper_controls()
                    return
                candidate.sheets[i:i + 1] = result
        self.checkpoint()
        self.project.sheets = candidate.sheets
        self.project.settings.prices[paper.price_key] = new_price
        self.project.current_sheet = min(self.project.current_sheet, len(candidate.sheets) - 1)
        self.refresh()

    def template_icon(self, template):
        pix = QPixmap(122, 82)
        pix.fill(QColor("#fffaf4"))
        painter = QPainter(pix)
        painter.setPen(QPen(QColor("#c89972"), 1))
        for j, (x, y, w, h) in enumerate(template.frames):
            painter.setBrush(QColor("#e7b58d" if j == template.hero else "#e9d8c7"))
            painter.drawRect(round(4 + x * 114), round(4 + y * 74),
                             max(1, round(w * 114 - 2)), max(1, round(h * 74 - 2)))
        painter.end()
        return QIcon(pix)

    def refresh_template_list(self, *args):
        sh = self.current_sheet()
        current_id = self.project.paper_for(sh).template_id if sh else ""
        count = self.template_count.value()
        category = self.template_category.currentText()
        self.template_list.blockSignals(True)
        self.template_list.clear()
        for template in TEMPLATES.values():
            if template.count != count or category not in ("全部模板", template.category):
                continue
            item = QListWidgetItem(self.template_icon(template), template.name)
            item.setData(Qt.UserRole, template.id)
            item.setToolTip(f"{template.name} · {template.count} 张 · {template.category}")
            self.template_list.addItem(item)
            if template.id == current_id:
                self.template_list.setCurrentItem(item)
        self.template_list.blockSignals(False)

    def template_clicked(self, item):
        sh = self.current_sheet()
        if sh is None:
            self.message("请先新建相纸并加入照片。")
            return
        template_id = item.data(Qt.UserRole)
        try:
            placements = apply_template(self.project, sh, template_id)
        except ValueError as e:
            self.message(str(e), "模板照片数量不匹配")
            self.refresh_template_list()
            return
        self.checkpoint()
        sh.placements = placements
        sh.paper = copy.deepcopy(self.project.paper_for(sh))
        sh.paper.mode, sh.paper.template_id = "template", template_id
        self.refresh()

    def reset_template(self):
        sh = self.current_sheet()
        if not sh or not self.project.paper_for(sh).template_id:
            self.message("当前相纸未使用模板。")
            return
        if QMessageBox.question(self, "恢复模板布局", "将重置当前相纸的图框比例、填充方式和取景位置；所有照片仍保留。是否继续？",
                                QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        placements = apply_template(self.project, sh, self.project.paper_for(sh).template_id)
        self.checkpoint()
        sh.placements = placements
        self.refresh()

    def apply_fill(self):
        selected = self.canvas.selected()
        if len(selected) != 1 or not selected[0].frame:
            self.message("请在模板相纸中选中一张照片。")
            return
        self.checkpoint()
        q = selected[0]
        q.fill = self.fill_mode.currentData()
        q.focus_x = q.focus_y = .5
        q.zoom = 1
        refit_placement(self.project, q)
        self.refresh()

    def apply_focus(self):
        selected = self.canvas.selected()
        if len(selected) != 1 or not selected[0].frame or selected[0].fill != "cover":
            self.message("请先选中一张采用“填满图框”的照片。")
            return
        self.checkpoint()
        q = selected[0]
        q.zoom = self.cover_zoom.value() / 100
        q.focus_x, q.focus_y = self.focus_x.value() / 100, self.focus_y.value() / 100
        self.refresh()

    def swap_selected(self):
        sh = self.current_sheet()
        selected = self.canvas.selected()
        if not sh or not self.project.paper_for(sh).template_id or len(selected) != 1:
            self.message("请在模板相纸中选中一张照片。")
            return
        first = selected[0]
        choices = [(f"{i + 1:02d} · {self.project.by_id[q.photo_id].relative_path}", q)
                   for i, q in enumerate(sh.placements) if q is not first]
        label, ok = QInputDialog.getItem(self, "交换照片位置", "目标图框", [v[0] for v in choices], 0, False)
        if ok:
            self.swap_placements(first, dict(choices)[label])

    def swap_placements(self, first, second):
        if first is second or not first.frame or not second.frame:
            return
        self.checkpoint()
        fields = ("photo_id", "rotation", "fill", "focus_x", "focus_y", "zoom")
        values = [getattr(first, key) for key in fields]
        for key in fields:
            setattr(first, key, getattr(second, key))
        for key, value in zip(fields, values):
            setattr(second, key, value)
        refit_placement(self.project, first)
        refit_placement(self.project, second)
        self.refresh()

    def swap_by_id(self, first_id, second_id):
        sh = self.current_sheet()
        if sh:
            first = next((q for q in sh.placements if q.photo_id == first_id), None)
            second = next((q for q in sh.placements if q.photo_id == second_id), None)
            if first and second:
                self.swap_placements(first, second)

    def step_sheet(self, delta):
        n = len(self.project.sheets)
        if n:
            self.sheets.setCurrentRow(max(0, min(n - 1, self.project.current_sheet + delta)))

    def new_sheet(self):
        self.checkpoint()
        self.project.sheets.append(Sheet(paper=PaperSpec.from_settings(self.project.settings)))
        self.project.current_sheet = len(self.project.sheets) - 1
        self.refresh()

    def delete_sheet(self):
        if self.current_sheet() is not None:
            self.checkpoint()
            self.project.sheets.pop(self.project.current_sheet)
            self.refresh()

    def reorder(self, delta):
        i, j = self.project.current_sheet, self.project.current_sheet + delta
        if 0 <= j < len(self.project.sheets):
            self.checkpoint()
            self.project.sheets[i], self.project.sheets[j] = self.project.sheets[j], self.project.sheets[i]
            self.project.current_sheet = j
            self.refresh()

    def regenerate(self):
        sh = self.current_sheet()
        if sh is None or not sh.placements:
            return
        project, i = copy.deepcopy(self.project), self.project.current_sheet
        ids = {q.photo_id for q in sh.placements}
        paper = copy.deepcopy(self.project.paper_for(sh))
        paper.template_id = ""
        paper.mode = "free" if paper.mode == "template" else paper.mode
        def work(progress, cancel):
            return auto_layout(project, ids, progress, cancel, paper=paper)
        def done(sheets):
            self.checkpoint()
            self.project.sheets[i:i + 1] = sheets
            self.refresh()
        self.run_job("重新生成当前相纸", work, done)

    def add_selected(self):
        photos = self.selected_photos()
        if not photos:
            self.message("请在照片库中选择尚未拼版的照片。")
            return
        candidate = copy.deepcopy(self.current_sheet()) if self.current_sheet() else Sheet(paper=PaperSpec.from_settings(self.project.settings))
        if candidate.paper and candidate.paper.template_id:
            detach_template(self.project, candidate)
        try:
            for p in photos:
                if p.excluded or p.id in self.project.used:
                    raise ValueError(f"{p.relative_path} 已排除或已拼版。移动已排照片请使用“移动到”。")
                candidate.placements.append(find_slot(candidate, p, self.project.settings_for(candidate)))
        except ValueError as e:
            self.message(str(e))
            return
        self.checkpoint()
        if self.current_sheet() is None:
            self.project.sheets.append(candidate)
            self.project.current_sheet = len(self.project.sheets) - 1
        else:
            self.project.sheets[self.project.current_sheet] = candidate
        self.refresh()

    def drop_photo(self, photo_id, x, y):
        p = self.project.by_id.get(photo_id)
        if p is None or p.excluded or p.id in self.project.used:
            self.message("只能拖入未排除、未拼版的照片。")
            return
        self.checkpoint()
        if self.current_sheet() is None:
            self.project.sheets.append(Sheet(paper=PaperSpec.from_settings(self.project.settings)))
            self.project.current_sheet = len(self.project.sheets) - 1
        if self.project.paper_for(self.current_sheet()).template_id:
            detach_template(self.project, self.current_sheet())
        w, h = p.size(self.project.settings.levels)
        self.current_sheet().placements.append(Placement(p.id, x, y, w, h, source="manual"))
        self.refresh()

    def rotate(self):
        selected = self.canvas.selected()
        if selected:
            self.checkpoint()
            for q in selected:
                q.rotation = (q.rotation + 90) % 360
                if q.frame:
                    refit_placement(self.project, q)
                else:
                    cx, cy = q.x + q.w / 2, q.y + q.h / 2
                    q.w, q.h = q.h, q.w
                    q.x, q.y = cx - q.w / 2, cy - q.h / 2
            self.refresh()

    def remove_placements(self):
        ids = {q.photo_id for q in self.canvas.selected()}
        if ids:
            self.checkpoint()
            self.current_sheet().placements = [q for q in self.current_sheet().placements if q.photo_id not in ids]
            if self.project.paper_for(self.current_sheet()).template_id:
                detach_template(self.project, self.current_sheet())
            self.refresh()

    def move_placements(self):
        selected = self.canvas.selected()
        if not selected:
            self.message("请先选择相纸中的照片。")
            return
        target, ok = QInputDialog.getInt(self, "移动照片", "目标相纸编号（末尾 +1 可新建）", len(self.project.sheets) + 1, 1, len(self.project.sheets) + 1)
        if not ok or target - 1 == self.project.current_sheet:
            return
        dest = copy.deepcopy(self.project.sheets[target - 1]) if target <= len(self.project.sheets) else Sheet(paper=PaperSpec.from_settings(self.project.settings))
        if dest.paper and dest.paper.template_id:
            detach_template(self.project, dest)
        try:
            for q in selected:
                p = copy.deepcopy(self.project.by_id[q.photo_id])
                p.custom_long = max(q.w, q.h)
                moved = find_slot(dest, p, self.project.settings_for(dest))
                moved.source = q.source
                dest.placements.append(moved)
        except ValueError as e:
            self.message(str(e))
            return
        self.checkpoint()
        ids = {q.photo_id for q in selected}
        self.current_sheet().placements = [q for q in self.current_sheet().placements if q.photo_id not in ids]
        if self.project.paper_for(self.current_sheet()).template_id:
            detach_template(self.project, self.current_sheet())
        if target > len(self.project.sheets):
            self.project.sheets.append(dest)
        else:
            self.project.sheets[target - 1] = dest
        self.project.current_sheet = target - 1
        self.refresh()

    def replace_photo(self):
        selected, photos = self.canvas.selected(), self.selected_photos()
        if len(selected) != 1 or len(photos) != 1:
            self.message("在相纸中选中一张照片，同时在照片库中选中一张未拼版照片，然后点“替换照片”。")
            return
        p, q = photos[0], selected[0]
        if p.id in self.project.used or p.excluded:
            self.message("替换照片必须尚未拼版且未被排除。")
            return
        self.checkpoint()
        q.photo_id = p.id
        if q.frame:
            refit_placement(self.project, q)
        else:
            w, h = p.size(self.project.settings.levels)
            if q.rotation % 180:
                w, h = h, w
            q.w, q.h, q.source = w, h, "free"
        self.refresh()

    def align(self, edge):
        selected = self.canvas.selected()
        if len(selected) < 2:
            self.message("请按 Ctrl 选中多张相纸照片后对齐。")
            return
        self.checkpoint()
        val = min(q.x if edge == "left" else q.y for q in selected)
        for q in selected:
            if edge == "left":
                q.x = val
            else:
                q.y = val
        self.refresh()

    def distribute(self):
        selected = self.canvas.selected()
        if len(selected) < 2:
            self.message("请先选中至少两张相纸照片。")
            return
        axis, ok = QInputDialog.getItem(self, "均匀排列", "排列方向", ["横向", "纵向"], 0, False)
        if not ok:
            return
        current_gap = self.project.paper_for(self.current_sheet()).gap
        gap, ok = QInputDialog.getDouble(self, "照片间隙", "间隙 mm（不得小于相纸最小值）", current_gap, current_gap, 100, 2)
        if not ok:
            return
        self.checkpoint()
        selected.sort(key=lambda q: q.x if axis == "横向" else q.y)
        for before, after in zip(selected, selected[1:]):
            if axis == "横向":
                after.x = before.x + before.w + gap
            else:
                after.y = before.y + before.h + gap
        self.refresh()

    def crop(self):
        selected = self.canvas.selected()
        photos = self.selected_photos()
        p = self.project.by_id[selected[0].photo_id] if len(selected) == 1 else photos[0] if len(photos) == 1 else None
        if p is None:
            self.message("请选择一张照片进行非破坏性裁剪。")
            return
        photo_id = p.id
        path = self.project.path(p)
        def loaded(image):
            d = CropDialog(image, p, self)
            if d.exec() == QDialog.Accepted:
                self.checkpoint()
                p.crop = None if d.canvas.box == [0., 0., 1., 1.] else list(d.canvas.box)
                for sh in self.project.sheets:
                    for q in sh.placements:
                        if q.photo_id == photo_id:
                            if q.frame:
                                refit_placement(self.project, q)
                            else:
                                temp = copy.deepcopy(p)
                                temp.custom_long = max(q.w, q.h)
                                w, h = temp.size(self.project.settings.levels)
                                q.w, q.h = (h, w) if q.rotation % 180 else (w, h)
                                q.source = "manual"
                self.refresh()
        self.run_job("读取裁剪预览", lambda progress, cancel: pil_image(open_photo(path, limit=650)), loaded)

    def view_original(self, photo_id):
        p = self.project.by_id[photo_id]
        def loaded(image):
            d = QDialog(self)
            d.setWindowTitle("高清原图 · " + p.relative_path)
            d.resize(1100, 800)
            layout = QVBoxLayout(d)
            layout.addWidget(QLabel(f"{p.width} × {p.height} px · 鼠标滚轮缩放；拖动平移 · 此处显示未裁剪原图"))
            view = ZoomView()
            scene = QGraphicsScene(view)
            scene.addPixmap(QPixmap.fromImage(image))
            view.setScene(scene)
            view.setDragMode(ZoomView.ScrollHandDrag)
            layout.addWidget(view)
            row = QHBoxLayout()
            row.addWidget(button("适合窗口", lambda: view.fitInView(scene.sceneRect(), Qt.KeepAspectRatio)))
            row.addWidget(button("100% 原始像素", view.resetTransform))
            row.addWidget(button("关闭", d.accept))
            layout.addLayout(row)
            QTimer.singleShot(0, lambda: view.fitInView(scene.sceneRect(), Qt.KeepAspectRatio))
            d.exec()
        self.run_job("读取高清原图", lambda progress, cancel: pil_image(open_photo(self.project.path(p))), loaded)

    def check(self):
        project = copy.deepcopy(self.project)
        self.run_job("检查完整性与原图", lambda progress, cancel: validate_layout(project, check_files=True, cancel=cancel),
                     lambda r: show_report(self, "导出前检查", f"错误 {len(r[0])} 条；提醒 {len(r[1])} 条。\n\n"
                                           + ("\n".join(r[0]) or "没有遗漏、重复、比例改变、重叠或越界。") + "\n\n提醒：\n" + "\n".join(r[1])))

    def export(self):
        errors, warnings = validate_layout(self.project, check_files=True)
        if errors or not self.project.sheets or any(not s.placements for s in self.project.sheets):
            show_report(self, "尚不能导出", "请修复下列问题，并删除空白相纸：\n\n" + "\n".join(errors))
            return
        if warnings and QMessageBox.question(self, "导出提醒", f"有 {len(warnings)} 条提醒（主要为清晰度不足）。\n" + "\n".join(warnings[:5]) + "\n\n仍然导出？", QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        parent = QFileDialog.getExistingDirectory(self, "选择导出结果的上级目录")
        if not parent:
            return
        name, ok = QInputDialog.getText(self, "导出文件夹", "新文件夹名；继续未完成导出时输入原文件夹名", text="恋爱手账_冲洗版_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
        if not ok or not name.strip():
            return
        if any(ch in name for ch in '\\/:*?"<>|') or name in (".", ".."):
            self.message("文件夹名称包含无效字符。")
            return
        destination = Path(parent) / name.strip()
        project = copy.deepcopy(self.project)
        self.run_job("从原图高清导出", lambda progress, cancel: export_project(project, destination, progress, cancel),
                     lambda path: self.message("导出完成：\n" + path + "\n\n只将“冲洗照片”内的 JPG 发给商家。建议先试印一张并实测尺寸。"),
                     cancel_message=f"已生成的照片保留在：\n{destination}\n\n再次选择相同的上级目录和文件夹名，即可继续导出。")

    def help(self):
        show_report(self, f"拾光 V{__version__} · 快速说明",
                    "1. 导入照片根目录；在左侧按年份与数字日期浏览。照片库可 Ctrl/Shift 多选，M 默认长边 60 mm。\n"
                    "2. 右侧“相纸设置”可选 3–10 寸、A4 或自定义规格，切换横纵方向，调整边距、间隙和 DPI。默认 6 寸横向。\n"
                    "3. 批量照片用“全部自动拼版”：六图默认按格子等比例调整，自由混合尽量保留目标尺寸。\n"
                    "4. 精修当前相纸时打开“拼图模板”，按照片数量选择图形缩略图。模板默认完整显示；主动选择“填满图框”才裁剪。\n"
                    "5. 模板照片可拖动交换；填满图框的照片双击后拖动取景，滚轮缩放。自由照片可拖动与右下角缩放。\n"
                    "6. 可在一个项目中混用规格；底部多选相纸后，在右侧选择“选中相纸”并应用。\n"
                    "7. 保存 JSON 项目，检查完整性，再批量导出。JPG 按相纸规格分类；CSV 与索引供裁剪核对。\n"
                    "8. V1.0.0 项目首次打开会要求另存新文件，不覆盖原项目。项目不包含原始照片，请另行备份。\n"
                    "9. 冲洗前先向商家确认纸张实际尺寸、白边及自动裁切方式，试印一张。\n\n"
                    "本机离线处理；缓存和日志位于：" + str(data_dir()))

    def about(self):
        self.message(f"拾光 · 照片拼版工具 V{__version__}\nMemory Layout\n\n本地离线照片拼版；原始照片只读。\n"
                     "项目内可混用多种相纸规格，并使用矩形拼图模板。", "关于拾光")

    def closeEvent(self, event):
        if self.job:
            self.message("请先等待后台操作完成，或在进度框中取消。")
            event.ignore()
            return
        if not self.ask_save():
            event.ignore()
            return
        self.autosave_timer.stop()
        self.thumb_timer.stop()
        self.sheet_timer.stop()
        self.pool.clear()
        self.pool.waitForDone()
        event.accept()


def main():
    log_options = dict(encoding="utf-8", level=logging.INFO,
                       format="%(asctime)s %(levelname)s %(message)s")
    try:
        logging.basicConfig(filename=data_dir() / "memory-layout.log", **log_options)
    except PermissionError:
        # Windows can deny a second process access to the first process's log.
        logging.basicConfig(filename=data_dir() / f"memory-layout-{os.getpid()}.log", **log_options)
    app = QApplication(sys.argv)
    app.setApplicationName("拾光 · 照片拼版工具")
    app.setOrganizationName("MemoryLayout")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    QPixmapCache.setCacheLimit(65536)
    # Qt's standard dialog buttons are translated by our local translator when available.
    from PySide6.QtCore import QTranslator, QLibraryInfo
    translator = QTranslator(app)
    translator.load("qtbase_zh_CN", QLibraryInfo.path(QLibraryInfo.TranslationsPath))
    app.installTranslator(translator)
    window = MainWindow(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].endswith(".json") else None)
    def exception_hook(kind, value, trace):
        import traceback
        details = "".join(traceback.format_exception(kind, value, trace))
        logging.error(details)
        window.autosave()
        show_report(window, "发生错误 · 项目已尝试自动保存", details)
    sys.excepthook = exception_hook
    window.show()
    return app.exec()
