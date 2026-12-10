"""Exercise actual Qt widgets with public mouse/keyboard events and capture the running UI."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox, QPushButton

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from memory_layout.app import MainWindow, STYLE
from memory_layout.model import load_project

WORK = ROOT / ".runtime-data" / "v110-gui-acceptance"
PHOTOS = WORK / "演示照片" / "2026" / "11.26演示"
SHOTS = WORK / "实际界面截图"
WORK.mkdir(parents=True, exist_ok=True)
PHOTOS.mkdir(parents=True, exist_ok=True)
SHOTS.mkdir(parents=True, exist_ok=True)
os.environ["MEMORY_LAYOUT_DATA"] = str(WORK / "app-data")

for i in range(12):
    size = [(1400, 900), (900, 1400), (1000, 1000), (1600, 800)][i % 4]
    path = PHOTOS / f"演示照片_{i + 1:02d}.jpg"
    if not path.exists():
        image = Image.new("RGB", size, (244 - i * 11, 215 - i * 5, 180 + i * 5))
        draw = ImageDraw.Draw(image)
        draw.rectangle((size[0] // 5, size[1] // 5, size[0] * 4 // 5, size[1] * 4 // 5),
                       outline=(126, 83, 55), width=16)
        draw.text((size[0] // 3, size[1] // 2), f"DEMO {i + 1:02d}", fill=(85, 60, 40))
        image.save(path, quality=95)
        image.close()

app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(STYLE)
window = MainWindow()
window.resize(1366, 768)
window.show()


def dismiss_messages():
    for widget in QApplication.topLevelWidgets():
        if isinstance(widget, QMessageBox) and widget.isVisible():
            if "导出完成" in widget.text():
                widget.grab().save(str(SHOTS / "09_批量导出成功提示.png"))
            widget.done(QMessageBox.Yes)


timer = QTimer()
timer.timeout.connect(dismiss_messages)
timer.start(150)


def wait_until(predicate, label, timeout=15):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QApplication.processEvents()
        if predicate():
            return
        QTest.qWait(50)
    raise AssertionError(f"GUI 操作超时：{label}")


def click_button(text):
    found = [b for b in window.findChildren(QPushButton) if b.text() == text and b.isVisible()]
    assert found, f"按钮不可见：{text}"
    QTest.mouseClick(found[0], Qt.LeftButton)
    QApplication.processEvents()


def tab(index):
    bar = window.editor_tabs.tabBar()
    QTest.mouseClick(bar, Qt.LeftButton, pos=bar.tabRect(index).center())
    assert window.editor_tabs.currentIndex() == index


def screenshot(name):
    if window.current_sheet():
        wait_until(lambda: (not window.preview_busy and not window.preview_pending and window.canvas.isEnabled()
                            and len(window.canvas.photo_items) == len(window.current_sheet().placements)),
                   "画布刷新", timeout=20)
    QApplication.processEvents()
    QTest.qWait(200)
    path = SHOTS / (name + ".png")
    assert window.grab().save(str(path))
    return path


def select_photo_rows(rows):
    assert rows and max(rows) < window.photos.count(), (rows, window.photos.count())
    window.photos.clearSelection()
    first = window.photos.item(rows[0])
    window.photos.scrollToItem(first)
    QTest.qWait(100)
    QTest.mouseClick(window.photos.viewport(), Qt.LeftButton,
                     pos=window.photos.visualItemRect(first).center())
    for row in rows[1:]:
        item = window.photos.item(row)
        window.photos.scrollToItem(item)
        QTest.qWait(100)
        QTest.mouseClick(window.photos.viewport(), Qt.LeftButton,
                         Qt.ControlModifier, window.photos.visualItemRect(item).center())
    selected = {window.photos.row(item) for item in window.photos.selectedItems()}
    assert selected == set(rows), (rows, selected, window.photos.count())


def select_combo(combo, text):
    combo.setFocus()
    QTest.keyClick(combo, Qt.Key_Home)
    index = combo.findText(text)
    assert index >= 0
    for _ in range(index):
        QTest.keyClick(combo, Qt.Key_Down)
    QTest.keyClick(combo, Qt.Key_Return)
    assert combo.currentText() == text


def choose_template(template_id):
    tab(1)
    item = next((window.template_list.item(i) for i in range(window.template_list.count())
                 if window.template_list.item(i).data(Qt.UserRole) == template_id), None)
    assert item is not None, (f"模板不可见：{template_id}", window.template_count.value(),
                              len(window.current_sheet().placements), window.template_category.currentText(),
                              [window.template_list.item(i).data(Qt.UserRole) for i in range(window.template_list.count())])
    window.template_list.scrollToItem(item)
    QApplication.processEvents()
    QTest.mouseClick(window.template_list.viewport(), Qt.LeftButton,
                     pos=window.template_list.visualItemRect(item).center())
    wait_until(lambda: window.current_sheet().paper.template_id == template_id, template_id)


QFileDialog.getExistingDirectory = staticmethod(lambda *args, **kwargs: str(PHOTOS.parent.parent))
QTest.mouseClick(window.toolbar.widgetForAction(window.actions["导入文件夹"]), Qt.LeftButton)
wait_until(lambda: len(window.project.photos) == 12 and window.job is None, "导入 12 张演示照片")
screenshot("01_新版主界面")

click_button("新建空白")
select_photo_rows([0, 1, 2, 3])
click_button("加入相纸")
wait_until(lambda: len(window.current_sheet().placements) == 4, "添加四张照片")
choose_template("four_grid")
screenshot("02_四图经典宫格_6寸横向")
wait_until(lambda: not window.preview_busy and window.canvas.isEnabled() and len(window.canvas.photo_items) == 4,
           "交换前画布")
before_swap = [q.photo_id for q in window.current_sheet().placements]
source_point = window.canvas.mapFromScene(window.canvas.photo_items[0].sceneBoundingRect().center())
target_point = window.canvas.mapFromScene(window.canvas.photo_items[1].sceneBoundingRect().center())
QTest.mousePress(window.canvas.viewport(), Qt.LeftButton, pos=source_point)
QTest.mouseMove(window.canvas.viewport(), target_point)
QTest.mouseRelease(window.canvas.viewport(), Qt.LeftButton, pos=target_point)
wait_until(lambda: [q.photo_id for q in window.current_sheet().placements[:2]] == before_swap[:2][::-1],
           "拖动交换模板照片")
QTest.mouseClick(window.toolbar.widgetForAction(window.actions["撤销"]), Qt.LeftButton)
assert [q.photo_id for q in window.current_sheet().placements] == before_swap
wait_until(lambda: not window.preview_busy and window.canvas.isEnabled() and len(window.canvas.photo_items) == 4,
           "替换前画布")
source_point = window.canvas.mapFromScene(window.canvas.photo_items[0].sceneBoundingRect().center())
QTest.mouseClick(window.canvas.viewport(), Qt.LeftButton, pos=source_point)
select_photo_rows([4])
tab(2)
click_button("替换照片")
assert window.current_sheet().placements[0].photo_id != before_swap[0]
assert before_swap[0] not in window.project.used
QTest.mouseClick(window.toolbar.widgetForAction(window.actions["撤销"]), Qt.LeftButton)
assert [q.photo_id for q in window.current_sheet().placements] == before_swap
for template in ("four_left", "four_right", "four_top", "four_bottom", "four_stripes"):
    choose_template(template)
    if template == "four_left":
        screenshot("03_四图一大三小")
screenshot("03b_模板库多样布局")

tab(0)
select_combo(window.paper_preset, "5寸")
wait_until(lambda: window.current_sheet().paper.preset == "5寸", "切换 5 寸")
select_combo(window.paper_orientation, "纵向")
wait_until(lambda: window.current_sheet().paper.orientation == "纵向", "切换纵向")
screenshot("04_5寸纵向")
select_combo(window.paper_preset, "4寸")
wait_until(lambda: window.current_sheet().paper.preset == "4寸", "切换 4 寸")
select_combo(window.paper_orientation, "横向")
screenshot("05_4寸横向")

choose_template("four_grid")
tab(2)
wait_until(lambda: not window.preview_busy and not window.preview_pending and window.canvas.isEnabled()
           and len(window.canvas.photo_items) == 4, "模板照片显示")
first = window.canvas.photo_items[0]
point = window.canvas.mapFromScene(first.sceneBoundingRect().center())
QTest.mouseClick(window.canvas.viewport(), Qt.LeftButton, pos=point)
assert len(window.canvas.selected()) == 1, (point, window.canvas.isEnabled(), first.sceneBoundingRect())
select_combo(window.fill_mode, "填满图框 · 允许裁剪")
click_button("应用填充方式")
assert window.current_sheet().placements[0].fill == "cover"
window.cover_zoom.setValue(120)
window.focus_x.setValue(35)
click_button("应用取景")
assert window.current_sheet().placements[0].zoom == 1.2
wait_until(lambda: not window.preview_busy and window.canvas.isEnabled() and len(window.canvas.photo_items) == 4,
           "取景照片刷新")
first = window.canvas.photo_items[0]
point = window.canvas.mapFromScene(first.sceneBoundingRect().center())
QTest.mouseDClick(window.canvas.viewport(), Qt.LeftButton, pos=point)
assert first.crop_edit_mode
old_focus = first.q.focus_x
QTest.mousePress(window.canvas.viewport(), Qt.LeftButton, pos=point)
QTest.mouseMove(window.canvas.viewport(), point + __import__("PySide6.QtCore", fromlist=["QPoint"]).QPoint(18, 0))
QTest.mouseRelease(window.canvas.viewport(), Qt.LeftButton, pos=point + __import__("PySide6.QtCore", fromlist=["QPoint"]).QPoint(18, 0))
assert first.q.focus_x != old_focus

tab(0)
window.paper_margin.setFocus()
QTest.keyClick(window.paper_margin, Qt.Key_A, Qt.ControlModifier)
QTest.keyClicks(window.paper_margin, "3")
QTest.keyClick(window.paper_margin, Qt.Key_Return)
assert window.current_sheet().paper.margin == 3
window.paper_gap.setFocus()
QTest.keyClick(window.paper_gap, Qt.Key_A, Qt.ControlModifier)
QTest.keyClicks(window.paper_gap, "2")
QTest.keyClick(window.paper_gap, Qt.Key_Return)
assert window.current_sheet().paper.gap == 2

PROJECT = WORK / "V1.1.0_GUI验收项目.json"
QFileDialog.getSaveFileName = staticmethod(lambda *args, **kwargs: (str(PROJECT), ""))
QTest.mouseClick(window.toolbar.widgetForAction(window.actions["保存项目"]), Qt.LeftButton)
assert PROJECT.is_file()
assert load_project(PROJECT).sheets[0].paper.preset == "4寸"
screenshot("06_模板库与编辑")
window.close()

reopened = MainWindow(str(PROJECT))
reopened.resize(1366, 768)
reopened.show()
wait_until(lambda: reopened.project_path == str(PROJECT), "恢复项目")
assert reopened.current_sheet().paper.template_id == "four_grid"
assert reopened.current_sheet().placements[0].fill == "cover"
window = reopened
click_button("新建空白")
tab(0)
select_combo(window.paper_preset, "10寸")
select_photo_rows(list(range(4, 10)))
click_button("加入相纸")
choose_template("six_hero")
tab(0)
select_combo(window.paper_preset, "5寸")
select_combo(window.paper_orientation, "纵向")
screenshot("07_六图大小混合_5寸纵向")
click_button("新建空白")
select_photo_rows([10, 11])
click_button("加入相纸")
screenshot("08_自由拼版与多规格混合项目")
assert len(window.project.sheets) == 3
assert {s.paper.preset for s in window.project.sheets} == {"4寸", "5寸", "6寸"}
QTest.mouseClick(window.toolbar.widgetForAction(window.actions["保存项目"]), Qt.LeftButton)
assert load_project(PROJECT).sheets[1].paper.preset == "5寸"

EXPORT = WORK / f"V1.1.0_GUI导出_{time.time_ns()}"
QFileDialog.getExistingDirectory = staticmethod(lambda *args, **kwargs: str(WORK))
QInputDialog.getText = staticmethod(lambda *args, **kwargs: (EXPORT.name, True))
QTest.mouseClick(window.toolbar.widgetForAction(window.actions["批量导出"]), Qt.LeftButton)
wait_until(lambda: (EXPORT / ".memory-layout-complete.json").exists(), "多规格高清导出", timeout=30)
from memory_layout.exporting import print_relative
for i, sheet in enumerate(window.project.sheets):
    output = EXPORT / "冲洗照片" / print_relative(window.project, sheet, i)
    assert output.is_file(), output
    with Image.open(output) as image:
        assert image.size == sheet.paper.pixels
        assert tuple(round(v) for v in image.info["dpi"]) == (sheet.paper.dpi,) * 2
window.close()
print(f"GUI 验收完成；截图：{SHOTS}；项目：{PROJECT}")
