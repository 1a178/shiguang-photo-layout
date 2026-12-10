import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import time
import pytest
from PIL import Image
from PySide6.QtCore import Qt, QPointF
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox
from PySide6.QtTest import QTest

from memory_layout.app import MainWindow, STYLE
from memory_layout.model import Project, Sheet
from memory_layout.imaging import scan_folder
from memory_layout.packing import auto_layout, validate_layout
from memory_layout.dialogs import SettingsDialog, SizeDialog, CropDialog, AlbumDialog, pil_image


@pytest.fixture(scope="module")
def app():
    qapp = QApplication.instance() or QApplication([])
    qapp.setStyleSheet(STYLE)
    return qapp


def settle(app, w, timeout=15):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if not w.preview_busy and not w.job and w.pool.activeThreadCount() == 0:
            return
        QTest.qWait(20)
    raise AssertionError("GUI background tasks did not complete")


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    monkeypatch.setenv("MEMORY_LAYOUT_DATA", str(tmp_path / "app-data"))
    root = tmp_path / "照片" / "2026" / "2.28武汉"
    root.mkdir(parents=True)
    for i in range(10):
        Image.new("RGB", (600, 400), (50 + i * 10, 90, 130)).save(root / f"照片{i}.jpg")
    ps, errors = scan_folder(root.parent.parent)
    w = MainWindow()
    w.thumb_timer.stop()
    w.sheet_timer.stop()
    w.project = Project(root=str(root.parent.parent), photos=ps)
    w.project.sheets = auto_layout(w.project)
    w.show()
    w.refresh()
    settle(app, w)
    yield w
    w.dirty = False
    settle(app, w)
    w.close()
    app.processEvents()


def test_ui_edit_undo_and_redo(app, window):
    w = window
    assert w.photos.count() == 10
    assert w.sheets.count() == 2
    assert len(w.canvas.photo_items) == 6
    item = w.canvas.photo_items[0]
    item.setSelected(True)
    original = w.project.data()
    w.rotate()
    settle(app, w)
    assert w.project.sheets[0].placements[0].rotation != original["sheets"][0]["placements"][0]["rotation"]
    w.undo()
    settle(app, w)
    assert w.project.data() == original
    w.redo()
    settle(app, w)
    assert w.project.sheets[0].placements[0].rotation != original["sheets"][0]["placements"][0]["rotation"]


def test_ui_mouse_drag_resize_validation(app, window):
    w = window
    item = w.canvas.photo_items[0]
    before = item.q.x
    start = w.canvas.mapFromScene(item.sceneBoundingRect().center())
    end = start + __import__("PySide6.QtCore", fromlist=["QPoint"]).QPoint(40, 0)
    QTest.mousePress(w.canvas.viewport(), Qt.LeftButton, Qt.NoModifier, start)
    QTest.mouseMove(w.canvas.viewport(), end, 20)
    QTest.mouseRelease(w.canvas.viewport(), Qt.LeftButton, Qt.NoModifier, end)
    settle(app, w)
    assert w.project.sheets[0].placements[0].x != before
    assert w.undo_stack
    w.undo()
    settle(app, w)
    item = w.canvas.photo_items[0]
    width = item.q.w
    point = w.canvas.mapFromScene(item.mapToScene(QPointF(item.q.w - .5, item.q.h - .5)))
    endpoint = point - __import__("PySide6.QtCore", fromlist=["QPoint"]).QPoint(15, 12)
    QTest.mousePress(w.canvas.viewport(), Qt.LeftButton, Qt.NoModifier, point)
    QTest.mouseMove(w.canvas.viewport(), endpoint, 20)
    QTest.mouseRelease(w.canvas.viewport(), Qt.LeftButton, Qt.NoModifier, endpoint)
    settle(app, w)
    assert w.project.sheets[0].placements[0].w < width
    assert w.project.sheets[0].placements[0].source == "manual"


def test_ui_sheet_and_photo_operations(app, window):
    w = window
    w.photos.item(0).setSelected(True)
    w.toggle_important()
    assert w.project.photos[0].important
    w.toggle_excluded()
    settle(app, w)
    assert w.project.photos[0].excluded
    assert w.project.photos[0].id not in w.project.used
    w.toggle_excluded()
    settle(app, w)
    w.new_sheet()
    settle(app, w)
    assert w.project.current_sheet == 2
    w.add_selected()
    settle(app, w)
    assert len(w.current_sheet().placements) == 1
    w.reorder(-1)
    settle(app, w)
    assert w.project.current_sheet == 1
    w.delete_sheet()
    settle(app, w)
    assert w.project.photos[0].id not in w.project.used


def test_dialogs(app, window):
    w = window
    d = SettingsDialog(w.project.settings)
    d.fields["gap"].setValue(2)
    d.accept()
    assert d.value.gap == 2
    d = SizeDialog(w.project.photos[:2], w.project.settings)
    d.mode.setCurrentIndex(2)
    d.value.setValue(50)
    d.apply(w.project.photos[:2], w.project.settings)
    assert w.project.photos[0].size(w.project.settings.levels)[0] == pytest.approx(50)
    d = CropDialog(pil_image(Image.new("RGB", (600, 400))), w.project.photos[0])
    d.set_ratio(1)
    a, b, c, e = d.canvas.box
    assert (c - a) * 600 == pytest.approx((e - b) * 400)
    d.reset()
    assert d.canvas.box == [0, 0, 1, 1]
    d = AlbumDialog(w.project)
    d.fields["inside_w"].setValue(200)
    d.fields["inside_h"].setValue(250)
    assert "照片占" in d.report.text()
