# 拾光 · 照片拼版工具（MemoryLayout）

把手机里的横竖照片拼成可直接冲洗的相纸，打印、裁开，就能贴进纪念册。**Windows 本地离线处理，原图只读。**

**[⬇ 下载 Windows 便携版（V1.1.0 · x64）](https://github.com/1a178/shiguang-photo-layout/releases/download/v1.1.0/MemoryLayout-v1.1.0-Windows-x64.zip)** · [跟着示例做第一张拼版](docs/第一张六寸冲洗图.md) · [查看原尺寸六寸成品](示例/成品/六寸六图_1800x1200.jpg)

![六张原创演示图片与软件实际导出的六寸冲洗图](示例/成品/六张原图到六寸冲洗图.png)

**6 张原图 → 1 张六寸冲洗图。**左侧有横图、竖图和方图；右侧是拾光从原图实际导出的 JPG，不是界面概念图。[点开 1800 × 1200 像素原图](示例/成品/六寸六图_1800x1200.jpg)。

## 第一次使用

1. 下载 **Windows-x64.zip** 附件并完整解压。GitHub 自动生成的 **Source code** ZIP 是源码，不能代替便携版。
2. 在解压后的文件夹双击 `MemoryLayout.exe`，保留旁边的 `_internal` 文件夹。
3. 点击 **导入文件夹**，选择软件内附的 **示例照片**；保持 **六图 · 推荐** 和 **6寸横向**，点击 **全部自动拼版**。
4. 点击 **批量导出**；到新输出目录的 `冲洗照片/6寸/` 找到可送印的高清 JPG。[完整图文步骤](docs/第一张六寸冲洗图.md)。

V1.1.0 附件 SHA-256：`CD3E1C6AA2F82BD9D7CFED287BB4FB94E96749867F59CFEA4AE2F69F5C7CEFB6`。

最初为了制作一本四年纪念册，作者用拾光把 **603 张照片拼成了 102 张六寸相纸**。这里展示和提供的演示素材均为原创非私人插画，不包含那批真实照片。

## 看看不同成品

| 六寸六图 | 五寸竖版一大三小 | 六寸自由混合 |
|---|---|---|
| [![六寸六图](示例/成品/六寸六图_1800x1200.jpg)](示例/成品/六寸六图_1800x1200.jpg) | [![五寸竖版](示例/成品/五寸纵向一大三小_1050x1500.jpg)](示例/成品/五寸纵向一大三小_1050x1500.jpg) | [![自由混合](示例/成品/六寸自由混合_1800x1200.jpg)](示例/成品/六寸自由混合_1800x1200.jpg) |
| 日常照片成组冲洗 | 突出一张重要照片 | 横竖照片按原比例排版 |

![拾光 V1.1.0 实际主界面，使用非私人演示图片](文档/截图V1.1/主界面.png)

## 功能与开发

当前源码版本 **1.1.0**。支持 3～10 寸、A4 与自定义相纸，横向/纵向、同项目混合规格、批量自动拼版、45 款矩形模板、完整显示与主动填满裁剪、手动编辑、项目保存恢复及分类高清导出。适用于 Windows 10/11 x64；正式便携版无需安装 Python。

开发者在仓库根目录运行：

```powershell
git clone https://github.com/1a178/shiguang-photo-layout.git
cd shiguang-photo-layout
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe main.py
.\.venv\Scripts\python.exe -m pytest -q tests
```

`main.py` 是入口，`memory_layout/` 是程序，`tests/` 是测试，`MemoryLayout.spec` 是 PyInstaller 配置，`scripts/release.py` 与 `一键发布.bat` 负责本机测试及便携包构建。项目源码已包含第三方声明；本项目自身尚未选定开源许可证，公开可见不等于授予任意再分发许可。

遇到问题或有建议，请[新建 Issue](https://github.com/1a178/shiguang-photo-layout/issues/new/choose)。优先使用[示例照片](示例/示例照片)复现；无需上传私人原图、项目或含隐私的日志。
