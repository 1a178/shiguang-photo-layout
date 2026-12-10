"""Capture real Qt windows at requested sizes; report per-process Qt scale simulation."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from memory_layout.app import MainWindow, STYLE

size = tuple(map(int, sys.argv[1:3])) if len(sys.argv) >= 3 else (1366, 768)
scale = os.environ.get("QT_SCALE_FACTOR", "1")
output = ROOT / "文档" / "截图V1.1" / "尺寸适配"
output.mkdir(parents=True, exist_ok=True)
os.environ["MEMORY_LAYOUT_DATA"] = str(ROOT / ".runtime-data" / "v110-layout-app")
project = ROOT / ".runtime-data" / "v110-gui-acceptance" / "V1.1.0_GUI验收项目.json"
app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(STYLE)
window = MainWindow(str(project))
window.resize(*size)
window.show()
end = time.monotonic() + 15
while time.monotonic() < end and (window.project_path != str(project) or window.preview_busy or window.preview_pending):
    QApplication.processEvents()
    time.sleep(.03)
QApplication.processEvents()
assert window.project_path == str(project)
assert window.editor_tabs.isVisible() and window.paper_preset.isVisible()
assert window.canvas.width() >= 280 and window.canvas.height() >= 200
assert window.toolbar.width() <= window.width()
for action in window.actions.values():
    widget = window.toolbar.widgetForAction(action)
    assert widget.isVisible() and widget.geometry().right() < window.toolbar.width(), action.text()
window.editor_tabs.setCurrentIndex(1)
QApplication.processEvents()
assert window.template_list.count() >= 2
first = window.template_list.visualItemRect(window.template_list.item(0))
second = window.template_list.visualItemRect(window.template_list.item(1))
assert first.top() == second.top(), "模板缩略图未保持两列"
window.editor_tabs.setCurrentIndex(0)
QApplication.processEvents()
filename = f"{size[0]}x{size[1]}_scale{scale}.png"
assert window.grab().save(str(output / filename))
report = {"requested": size, "actual": (window.width(), window.height()), "scale": scale,
          "screen": app.primaryScreen().availableGeometry().getRect(), "device_pixel_ratio": app.primaryScreen().devicePixelRatio(),
          "canvas": (window.canvas.width(), window.canvas.height()), "paper_panel": window.editor_tabs.width(),
          "template_two_columns": True, "screenshot": str(output / filename)}
print(json.dumps(report, ensure_ascii=False))
window.close()
