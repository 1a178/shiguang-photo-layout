"""Fail-closed, allowlist-only portable release builder."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "release"


def run(*args):
    print("执行：", " ".join(map(str, args)), flush=True)
    subprocess.run([str(a) for a in args], cwd=ROOT, check=True)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    sys.path.insert(0, str(ROOT))
    from memory_layout import __version__

    if not (ROOT / "MemoryLayout.spec").exists():
        raise RuntimeError("缺少打包配置")
    for module in ("PySide6", "PIL", "pillow_heif", "PyInstaller", "pytest"):
        __import__(module)
    docs = ROOT / "文档"
    manual = f"拾光照片拼版工具V{__version__}用户使用手册"
    manual_pdf = docs / f"{manual}.pdf"
    required = [ROOT / "快速上手.txt", ROOT / "常见问题.txt", ROOT / "版本更新记录.txt"]
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        raise RuntimeError("发布文档缺失：" + "；".join(missing))

    # Tests and packaging finish before any existing release path is touched.
    run(sys.executable, "-m", "pytest", "-q", "tests")
    RELEASE.mkdir(exist_ok=True)
    stage = RELEASE / (".build-" + uuid.uuid4().hex)
    stage.mkdir()
    try:
        run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
            "--distpath", stage / "dist", "--workpath", stage / "work",
            ROOT / "MemoryLayout.spec")
        packed = stage / "dist" / "MemoryLayout"
        for item in (packed / "MemoryLayout.exe", packed / "MemoryLayoutDebug.exe", packed / "_internal"):
            if not item.exists():
                raise RuntimeError(f"打包结果缺失：{item}")

        folder_name = f"拾光照片拼版工具_v{__version__}_便携版"
        target = RELEASE / folder_name
        archive = RELEASE / (folder_name + ".zip")
        if target.exists() or archive.exists():
            from datetime import datetime
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            folder_name += "_" + stamp
            target = RELEASE / folder_name
            archive = RELEASE / (folder_name + ".zip")
            if target.exists() or archive.exists():
                raise RuntimeError("发布目录已存在；请稍后重试")

        portable = stage / folder_name
        shutil.copytree(packed, portable)
        for name in ("启动拾光.bat", "启动拾光_调试模式.bat", "快速上手.txt",
                     "常见问题.txt", "版本更新记录.txt"):
            shutil.copy2(ROOT / name, portable / name)
        if manual_pdf.is_file():
            shutil.copy2(manual_pdf, portable / "使用说明.pdf")
        demo = ROOT / "示例" / "示例照片"
        if demo.is_dir():
            shutil.copytree(demo, portable / "示例照片")
        licenses = ROOT / "文档" / "第三方许可证"
        shutil.copytree(licenses, portable / "第三方许可证")

        forbidden = {".venv", "main.py", "tests", "project.json", "开发环境启动.bat"}
        if any((portable / p).exists() for p in forbidden):
            raise RuntimeError("发布包包含开发或私人文件")
        files = sorted(p for p in portable.rglob("*") if p.is_file())
        checksums = {p.relative_to(portable).as_posix(): digest(p) for p in files}
        (portable / "SHA256校验.json").write_text(json.dumps(checksums, ensure_ascii=False, indent=2), encoding="utf-8")
        for rel, expected in checksums.items():
            if digest(portable / rel) != expected:
                raise RuntimeError("文件校验失败：" + rel)

        staged_zip = stage / (folder_name + ".zip")
        with zipfile.ZipFile(staged_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for file in portable.rglob("*"):
                if file.is_file():
                    z.write(file, f"{folder_name}/{file.relative_to(portable).as_posix()}")
        with zipfile.ZipFile(staged_zip) as z:
            bad = z.testzip()
            if bad:
                raise RuntimeError("ZIP 校验失败：" + bad)
            if len(z.namelist()) != len(files) + 1:
                raise RuntimeError("ZIP 文件数量不一致")
        portable.rename(target)
        try:
            staged_zip.rename(archive)
        except Exception:
            # Keep the complete folder if only ZIP promotion fails.
            raise
        print(f"正式便携版：{target}\nZIP：{archive}")
    finally:
        if stage.resolve().is_relative_to(RELEASE.resolve()):
            shutil.rmtree(stage, ignore_errors=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"发布失败，既有正式版未覆盖：{e}", file=sys.stderr)
        raise SystemExit(1)
