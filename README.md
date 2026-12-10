# 拾光 · 照片拼版工具

**MemoryLayout｜把手机里的照片，做成一本可以翻的纪念册。**

为了做一本四年纪念册，我用拾光把 603 张照片拼成了 102 张六寸相纸。选好照片，交给拾光排版，导出 JPG 就能送去冲洗。拿回来，沿着留白裁开，再写上那天的故事。

**[⬇ 下载 Windows 便携版](https://github.com/1a178/shiguang-photo-layout/releases/download/v1.1.0/MemoryLayout-v1.1.0-Windows-x64.zip)** · **[查看实际冲洗 JPG](examples/seaside/prints/six-inch-six-up.jpg)** · **[第一次使用](docs/第一张六寸冲洗图.md)**

![打开的海边旅行纪念册，贴有照片与手写记录的场景](docs/images/seaside-scrapbook-hero.jpg)

<sub>海边旅行纪念册 · 裁剪粘贴效果示意（AI 生成）</sub>

## 同一次旅行，怎么拼成一张六寸相纸？

周末去看海：日落、小巷、渔船、早餐、石阶和海边小花。六张照片有横图、竖图和方图，拾光将它们按原比例排到一张六寸相纸上，保留方便裁剪的白色间隙。

![上方为六张旅行原片，下方为拾光实际导出的六寸相纸](docs/images/seaside-six-to-one.jpg)

**这一天拍的 6 张照片，冲洗 1 张就够了。** [打开原尺寸六寸冲洗 JPG（1800 × 1200 px，300 DPI）](examples/seaside/prints/six-inch-six-up.jpg)。照片与冲洗图没有经过事后旋转或重绘；冲洗 JPG 由拾光 V1.1.0 从原片直接导出。

## 如果只想突出一张照片

同一组照片里，选小巷背影做主图，让读者先看到走向海边的人，再看到渔船、窗边早餐和路旁的小花。下面是拾光现有四图模板导出的 **五寸纵向一大三小** 成品。

[![五寸纵向相纸，小巷背影为左侧主图，右侧依次为渔船、早餐和小花](examples/seaside/prints/five-inch-portrait-hero.jpg)](examples/seaside/prints/five-inch-portrait-hero.jpg)

[打开原尺寸五寸冲洗 JPG（1050 × 1500 px，300 DPI）](examples/seaside/prints/five-inch-portrait-hero.jpg)。这六张旅行照片均为 [AI 生成的公开演示素材](examples/seaside/README.md)，可从 [案例原片文件夹](examples/seaside/photos) 下载复现；不含私人照片。便携包内附的 **示例照片** 是另一套几何插画，用于新手教程。

## 第一次使用

1. 下载上方 **Windows 便携版 ZIP** 并完整解压。GitHub 自动提供的 **Source code** ZIP 只是源码，不能代替软件安装包。
2. 在解压后的文件夹双击 `MemoryLayout.exe`；请保留同目录的 `_internal` 文件夹。
3. 点击 **导入文件夹**，选择便携包内的 **示例照片**；保持 **六图 · 推荐、6寸横向**，点击 **全部自动拼版**。
4. 点击 **批量导出**，到输出目录的 `冲洗照片/6寸/` 找到可直接交给冲洗店的高清 JPG。操作截图和核对方法见 [《第一张六寸冲洗图》图文指南](docs/第一张六寸冲洗图.md)。

## 看看软件界面

下图是拾光 V1.1.0 运行时的实际界面，使用公开演示图片。

![拾光 V1.1.0 实际主界面](文档/截图V1.1/主界面.png)

## 更多功能

拾光在 Windows 10/11 x64 本地离线运行，原图只读。支持 3～10 寸、A4 与自定义相纸，同一项目混合规格，横向与纵向切换，批量自动拼版、45 款矩形模板、手动编辑、项目保存恢复及分类高清导出。默认“完整显示”保留整张照片；主动选择“填满图框”时可能裁去边缘。这里的案例均以完整显示导出。

## 开发与反馈

当前源码版本为 **1.1.0**。开发者可在仓库根目录运行：

```powershell
git clone https://github.com/1a178/shiguang-photo-layout.git
cd shiguang-photo-layout
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe main.py
.\.venv\Scripts\python.exe -m pytest -q tests
```

`main.py` 是入口，`memory_layout/` 是程序，`tests/` 是测试，`MemoryLayout.spec` 是 PyInstaller 配置，`scripts/release.py` 与 `一键发布.bat` 负责测试及便携包构建。首页旅行案例可以用 `.\.venv\Scripts\python.exe scripts\export_seaside_showcase.py` 重新导出。[报告问题或提出建议](https://github.com/1a178/shiguang-photo-layout/issues/new/choose)时，可使用公开示例复现，无需上传私人照片或项目。

<details>
<summary>版本与校验</summary>

当前 Windows 正式便携包为 V1.1.0：`MemoryLayout-v1.1.0-Windows-x64.zip`。

SHA-256：`CD3E1C6AA2F82BD9D7CFED287BB4FB94E96749867F59CFEA4AE2F69F5C7CEFB6`

仓库本身尚未选定开源许可证。公开可见不代表授予任意再分发许可；演示素材与第三方依赖各有相应声明。

</details>
