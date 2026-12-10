from __future__ import annotations

from PySide6.QtCore import Qt, QRectF, QPointF, Signal, QMimeData
from PySide6.QtGui import QColor, QPen, QPixmap, QPainter, QDrag
from PySide6.QtWidgets import QGraphicsView, QGraphicsScene, QGraphicsObject, QGraphicsItem, QListWidget, QMenu
from PIL import Image

from .dialogs import pil_image
from .imaging import cover_crop, thumbnail

MIME = "application/x-memory-layout-photo"


class PhotoList(QListWidget):
    def startDrag(self, actions):
        selected = self.selectedItems()
        if not selected:
            return
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(MIME, selected[0].data(Qt.UserRole).encode())
        drag.setMimeData(mime)
        drag.exec(Qt.CopyAction)


class PhotoItem(QGraphicsObject):
    def __init__(self, placement, pixmap, canvas):
        super().__init__()
        self.q = placement
        self.pixmap = pixmap
        self.canvas = canvas
        self.resizing = False
        self.start_dims = None
        self.swap_target = None
        self.crop_edit_mode = False
        self.crop_source = None
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable | QGraphicsItem.ItemSendsGeometryChanges)
        self.setPos(placement.x, placement.y)
        self.setCursor(Qt.SizeAllCursor)
        self.setAcceptHoverEvents(True)
        if placement.frame:
            self.setFlag(QGraphicsItem.ItemIsMovable, False)

    def boundingRect(self):
        return QRectF(0, 0, self.q.w, self.q.h)

    def paint(self, painter, option, widget):
        painter.drawPixmap(self.boundingRect(), self.pixmap, QRectF(self.pixmap.rect()))
        if self.isSelected() or self.swap_target:
            pen = QPen(QColor("#e58142"), 0)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.drawRect(self.boundingRect())
            painter.fillRect(QRectF(self.q.w - 2, self.q.h - 2, 2, 2), QColor("#e58142"))

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange and self.scene() is not None and not self.canvas.loading:
            snap = self.canvas.snap
            if snap:
                value = QPointF(round(value.x() / snap) * snap, round(value.y() / snap) * snap)
            return value
        if change == QGraphicsItem.ItemPositionHasChanged and self.scene() is not None and not self.canvas.loading:
            self.q.x, self.q.y = self.pos().x(), self.pos().y()
            self.canvas.liveChanged.emit()
        return super().itemChange(change, value)

    def mousePressEvent(self, event):
        if self.crop_edit_mode:
            self.canvas.beginEdit.emit()
            self.crop_start = (event.scenePos(), self.q.focus_x, self.q.focus_y)
            event.accept()
            return
        if not self.q.frame:
            self.canvas.beginEdit.emit()
        self.resizing = event.pos().x() > self.q.w - 4 and event.pos().y() > self.q.h - 4
        self.start_dims = (self.q.w, self.q.h)
        if self.resizing:
            self.setSelected(True)
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.crop_edit_mode:
            start, fx, fy = self.crop_start
            self.q.focus_x = max(0, min(1, fx - (event.scenePos().x() - start.x()) / max(1, self.q.w)))
            self.q.focus_y = max(0, min(1, fy - (event.scenePos().y() - start.y()) / max(1, self.q.h)))
            self.update_crop_preview()
            self.canvas.liveChanged.emit()
            event.accept()
            return
        if self.q.frame:
            target = next((i for i in self.scene().items(event.scenePos())
                           if isinstance(i, PhotoItem) and i is not self and i.q.frame), None)
            if target is not self.swap_target:
                if self.swap_target:
                    self.swap_target.swap_target = False
                    self.swap_target.update()
                self.swap_target = target
                if target:
                    target.swap_target = True
                    target.update()
            event.accept()
            return
        if self.resizing:
            w, h = self.start_dims
            scale = max(.05, min(event.pos().x() / w, event.pos().y() / h))
            self.prepareGeometryChange()
            self.q.w, self.q.h = w * scale, h * scale
            self.q.source = "manual"
            self.update()
            self.canvas.liveChanged.emit()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.crop_edit_mode:
            self.canvas.endEdit.emit()
            event.accept()
            return
        if self.q.frame:
            target = self.swap_target
            if target:
                target.swap_target = False
                target.update()
                self.canvas.photoSwapRequested.emit(self.q.photo_id, target.q.photo_id)
            self.swap_target = None
            super().mouseReleaseEvent(event)
            return
        if not self.resizing:
            super().mouseReleaseEvent(event)
        self.resizing = False
        self.canvas.endEdit.emit()

    def mouseDoubleClickEvent(self, event):
        self.setSelected(True)
        if self.q.frame and self.q.fill == "cover":
            photo = self.canvas.project.by_id[self.q.photo_id]
            with Image.open(thumbnail(self.canvas.project, photo, 700)) as source:
                self.crop_source = source.copy()
            if self.q.rotation % 360:
                rotated = self.crop_source.rotate(-self.q.rotation, expand=True)
                self.crop_source.close()
                self.crop_source = rotated
            self.crop_edit_mode = True
            self.setCursor(Qt.ClosedHandCursor)
            self.canvas.cropEditStarted.emit()
        else:
            self.canvas.cropRequested.emit()
        event.accept()

    def update_crop_preview(self):
        if self.crop_source is None:
            return
        cropped = cover_crop(self.crop_source, self.q)
        scaled = cropped.resize((max(1, self.pixmap.width()), max(1, self.pixmap.height())), Image.Resampling.LANCZOS)
        self.pixmap = QPixmap.fromImage(pil_image(scaled))
        cropped.close()
        scaled.close()
        self.update()

    def wheelEvent(self, event):
        if self.crop_edit_mode:
            self.canvas.beginEdit.emit()
            self.q.zoom = max(1, min(8, self.q.zoom * (1.1 if event.delta() > 0 else 1 / 1.1)))
            self.update_crop_preview()
            self.canvas.liveChanged.emit()
            self.canvas.endEdit.emit()
            event.accept()
        else:
            super().wheelEvent(event)


class Canvas(QGraphicsView):
    beginEdit = Signal()
    liveChanged = Signal()
    endEdit = Signal()
    photoDropped = Signal(str, float, float)
    photoSwapRequested = Signal(str, str)
    cropRequested = Signal()
    swapMenuRequested = Signal()
    replaceRequested = Signal()
    cropEditStarted = Signal()

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        self.setBackgroundBrush(QColor("#e9e3db"))
        self.setDragMode(QGraphicsView.RubberBandDrag)
        self.setAcceptDrops(True)
        self.loading = False
        self.snap = 1
        self.photo_items = []
        self.setMinimumSize(340, 230)

    def display(self, image, project, sheet):
        self.loading = True
        self.project = project
        self.scene().clear()
        self.photo_items = []
        s = project.settings_for(sheet)
        self.snap = s.snap
        self.scene().setSceneRect(0, 0, s.width_mm, s.height_mm)
        # Separate original render into the photo items and a guide-only background.
        # Together they reconstruct the exact render; edits don't leave old photo ghosts.
        background = image.copy()
        painter = QPainter(background)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(s.background))
        from .imaging import pixel_box
        parts = []
        for q in sheet.placements:
            x0, y0, x1, y1 = pixel_box(q, s, image.width(), image.height())
            parts.append((q, QPixmap.fromImage(image.copy(x0, y0, x1 - x0, y1 - y0))))
            painter.drawRect(x0, y0, x1 - x0, y1 - y0)
        painter.end()
        bg = self.scene().addPixmap(QPixmap.fromImage(background))
        bg.setTransform(__import__("PySide6.QtGui", fromlist=["QTransform"]).QTransform.fromScale(s.width_mm / image.width(), s.height_mm / image.height()))
        bg.setZValue(-10)
        for q, pixmap in parts:
            if q.frame:
                fx, fy, fw, fh = q.frame
                frame_item = self.scene().addRect(fx, fy, fw, fh, QPen(QColor("#a98b72"), 0))
                frame_item.setZValue(-1)
            item = PhotoItem(q, pixmap, self)
            p = project.by_id[q.photo_id]
            item.setToolTip(f"{p.relative_path}\n{q.w:.2f} × {q.h:.2f} mm · {q.rotation}°\n"
                            + ("拖到其他照片可交换位置" if q.frame else "拖动移动；拖动右下角等比例缩放"))
            self.scene().addItem(item)
            self.photo_items.append(item)
        self.loading = False
        self.fit()

    def selected(self):
        return [i.q for i in self.scene().selectedItems() if isinstance(i, PhotoItem)]

    def fit(self):
        if not self.scene().sceneRect().isEmpty():
            self.fitInView(self.scene().sceneRect().adjusted(-3, -3, 3, 3), Qt.KeepAspectRatio)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(MIME):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasFormat(MIME):
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasFormat(MIME):
            pos = self.mapToScene(event.position().toPoint())
            self.photoDropped.emit(bytes(event.mimeData().data(MIME)).decode(), pos.x(), pos.y())
            event.acceptProposedAction()

    def contextMenuEvent(self, event):
        item = self.itemAt(event.pos())
        if not isinstance(item, PhotoItem):
            return super().contextMenuEvent(event)
        item.setSelected(True)
        menu = QMenu(self)
        swap = menu.addAction("交换位置…") if item.q.frame else None
        replace = menu.addAction("从照片库替换")
        crop = menu.addAction("裁剪照片")
        chosen = menu.exec(event.globalPos())
        if chosen == swap:
            self.swapMenuRequested.emit()
        elif chosen == replace:
            self.replaceRequested.emit()
        elif chosen == crop:
            self.cropRequested.emit()


class ZoomView(QGraphicsView):
    def wheelEvent(self, event):
        factor = 1.2 if event.angleDelta().y() > 0 else 1 / 1.2
        if .01 < self.transform().m11() * factor < 20:
            self.scale(factor, factor)
