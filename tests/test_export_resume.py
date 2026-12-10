import copy
import csv
from pathlib import Path

import pytest
from PIL import Image

from memory_layout import exporting
from memory_layout.imaging import scan_folder
from memory_layout.model import Project, Settings
from memory_layout.packing import auto_layout


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "中文照片 & 空格" / "2026" / "11.7武汉"
    root.mkdir(parents=True)
    for i in range(9):
        Image.new("RGB", (1200, 800), (i * 20, 90, 130)).save(root / f"第{i:02d}张.jpg")
    ps, errors = scan_folder(root.parent.parent)
    assert not errors
    p = Project(root=str(root.parent.parent), photos=ps, settings=Settings(mode="6"))
    p.sheets = auto_layout(p)
    return p


def test_resumes_without_rerendering_completed_jpg(project, tmp_path, monkeypatch):
    target = tmp_path / "桌面目录" / "新建导出文件夹"
    original = exporting.render_sheet
    calls = []
    def render(*args, **kwargs):
        calls.append(args[2])
        if args[2] == 1:
            raise PermissionError(5, "模拟文件占用")
        return original(*args, **kwargs)
    monkeypatch.setattr(exporting, "render_sheet", render)
    with pytest.raises(exporting.ExportError, match="保留"):
        exporting.export_project(project, target)
    first = target / "冲洗照片" / exporting.print_relative(project, project.sheets[0], 0)
    assert first.is_file()
    before = first.stat().st_mtime_ns
    assert (target / exporting.MARKER).is_file()
    monkeypatch.setattr(exporting, "render_sheet", original)
    project.current_sheet = 1  # UI navigation must not prevent resume.
    exporting.export_project(project, target)
    assert first.stat().st_mtime_ns == before
    assert len(list((target / "冲洗照片").rglob("*.jpg"))) == 2
    assert (target / exporting.COMPLETE).is_file()
    assert not (target / exporting.MARKER).exists()


def test_directory_rename_failure_is_irrelevant(project, tmp_path, monkeypatch):
    monkeypatch.setattr(exporting.os, "rename", lambda *args: (_ for _ in ()).throw(PermissionError(5, "locked")))
    target = tmp_path / "中文目录" / "结果"
    exporting.export_project(project, target)
    assert (target / "冲洗照片" / exporting.print_relative(project, project.sheets[0], 0)).is_file()


def test_file_sharing_violation_retries(project, tmp_path, monkeypatch):
    original = exporting.os.replace
    attempted = []
    def replacement(src, dst):
        if str(dst).endswith("001_6寸_横向.jpg") and not attempted:
            attempted.append(True)
            raise PermissionError(5, "sharing violation")
        return original(src, dst)
    monkeypatch.setattr(exporting.os, "replace", replacement)
    target = tmp_path / "桌面" / "结果"
    exporting.export_project(project, target)
    assert attempted
    assert len(list((target / "冲洗照片").rglob("*.jpg"))) == 2


def test_conflict_never_overwrites(project, tmp_path):
    target = tmp_path / "已有目录"
    target.mkdir()
    existing = target / "用户文件.txt"
    existing.write_text("do not alter", encoding="utf-8")
    with pytest.raises(exporting.ExportError, match="已存在"):
        exporting.export_project(project, target)
    assert existing.read_text(encoding="utf-8") == "do not alter"


def test_complete_output_counts_and_dpi(project, tmp_path):
    target = tmp_path / "中文桌面" / "相纸结果"
    exporting.export_project(project, target)
    prints = list((target / "冲洗照片").rglob("*.jpg"))
    assert len(prints) == len(project.sheets)
    for path in prints:
        with Image.open(path) as im:
            assert im.size == (1800, 1200)
            assert im.info["dpi"] == (300, 300)
            im.verify()
    with (target / "拼版明细.csv").open(encoding="utf-8-sig", newline="") as f:
        assert len(list(csv.DictReader(f))) == len(project.photos)
    # Pillow's generated sRGB profile bytes can differ across processes.
    monkey_profile = exporting.SRGB_BYTES
    exporting.SRGB_BYTES = b"different generation of the same built-in profile"
    try:
        assert exporting._jpeg_ok(prints[0], (1800, 1200), 300, icc=True)
    finally:
        exporting.SRGB_BYTES = monkey_profile


def test_real_windows_file_lock_retry(tmp_path):
    import os
    import sys
    import threading
    import time
    if sys.platform != "win32":
        pytest.skip("Windows CreateFile sharing semantics")
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                   wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    old = tmp_path / "destination.txt"
    new = tmp_path / "source.txt"
    old.write_text("old")
    new.write_text("new")
    handle = kernel.CreateFileW(str(old), 0x80000000, 1, None, 3, 0, None)  # no FILE_SHARE_DELETE
    assert handle != wintypes.HANDLE(-1).value
    release = threading.Timer(.25, kernel.CloseHandle, args=(handle,))
    release.start()
    try:
        exporting._replace_with_retry(new, old, attempts=5, delay=.12)
    finally:
        release.join()
    assert old.read_text() == "new"


def test_copy_fallback_after_persistent_rename_denial(tmp_path, monkeypatch):
    source = tmp_path / "temporary.part"
    target = tmp_path / "new.jpg"
    source.write_bytes(b"complete bytes")
    monkeypatch.setattr(exporting.os, "replace", lambda *_: (_ for _ in ()).throw(PermissionError(5, "rename denied")))
    exporting._replace_with_retry(source, target, attempts=2, delay=.001)
    assert target.read_bytes() == b"complete bytes"
    assert not source.exists()
