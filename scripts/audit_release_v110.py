"""Check the finished portable folder and ZIP without reading private projects."""
from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "拾光照片拼版工具_v1.1.0_便携版"
FOLDER = ROOT / "release" / NAME
ZIP = ROOT / "release" / (NAME + ".zip")


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main():
    expected = json.loads((FOLDER / "SHA256校验.json").read_text(encoding="utf-8"))
    actual = {p.relative_to(FOLDER).as_posix(): digest(p)
              for p in FOLDER.rglob("*") if p.is_file() and p.name != "SHA256校验.json"}
    assert actual == expected, "文件夹 SHA256 清单与实际内容不一致"
    forbidden = {".venv", ".runtime-data", ".test-data", "tests", "project.json", "main.py"}
    assert not any(set(Path(path).parts) & forbidden for path in actual), "发布包混入开发或项目文件"
    demo = [path for path in actual if Path(path).suffix.lower() in
            {".jpg", ".jpeg", ".png", ".webp", ".heic"}]
    assert len(demo) == 6 and all(path.startswith("示例照片/") for path in demo), "发布包照片清单异常"
    with zipfile.ZipFile(ZIP) as archive:
        assert archive.testzip() is None, "ZIP CRC 校验失败"
        names = {name.removeprefix(NAME + "/") for name in archive.namelist()}
        assert names == set(actual) | {"SHA256校验.json"}, "ZIP 与正式目录文件清单不一致"
    print(json.dumps({"version": "1.1.0", "file_count": len(actual) + 1,
                      "zip_bytes": ZIP.stat().st_size, "sha256": digest(ZIP),
                      "public_demo_photo_count": 6, "private_photo_count": 0,
                      "development_file_count": 0},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
