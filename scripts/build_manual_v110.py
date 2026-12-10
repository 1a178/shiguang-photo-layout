"""Build the V1.1.0 Chinese handbook from verified code and real Qt screenshots."""
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from build_manual import body, heading, step, table, figure, add_page_field

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "文档"
SHOTS = OUT / "截图V1.1"
DEST = OUT / "拾光照片拼版工具V1.1.0用户使用手册.docx"


def main():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.top_margin, sec.bottom_margin = Cm(1.8), Cm(1.7)
    sec.left_margin, sec.right_margin = Cm(2.1), Cm(2.1)
    for name in ("Normal", "Title", "Heading 1", "Heading 2", "Caption"):
        style = doc.styles[name]
        style.font.name = "Microsoft YaHei"
        style._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.color.rgb = RGBColor(35, 31, 27)
    doc.styles["Normal"].font.size = Pt(10)
    doc.styles["Normal"].paragraph_format.line_spacing = 1.2
    doc.styles["Heading 1"].font.size = Pt(15)
    doc.styles["Heading 1"].font.bold = True
    doc.styles["Heading 1"].paragraph_format.keep_with_next = True
    doc.styles["Heading 2"].font.size = Pt(12)
    doc.styles["Heading 2"].font.bold = True
    doc.styles["Heading 2"].paragraph_format.keep_with_next = True
    doc.styles["Title"].font.size = Pt(24)
    title_border = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "nil")
    title_border.append(bottom)
    doc.styles["Title"]._element.get_or_add_pPr().append(title_border)
    doc.styles["Caption"].font.size = Pt(8.5)
    sec.footer.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    sec.footer.paragraphs[0].add_run("拾光·照片拼版工具 V1.1.0  |  ")
    add_page_field(sec.footer.paragraphs[0])

    for _ in range(4):
        doc.add_paragraph()
    p = doc.add_paragraph(style="Title")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run("拾光 照片拼版工具 V1.1.0 用户使用手册")
    p = doc.add_paragraph("Windows 便携版  ·  多规格相纸与拼图模板")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph()
    body(doc, "本手册帮助普通 Windows 用户把照片导入本地软件，选择相纸规格，自动或按模板拼版，保存项目，并导出可冲洗的高清 JPG。所有截图来自 V1.1.0 实际运行窗口，使用本机生成的演示图形，不包含私人照片。")
    body(doc, "建议先读“快速流程”和“相纸与模板”，再按“完整操作案例”实际做一遍。需要继续旧项目时，先读“保存与迁移”。")
    body(doc, "版本日期：2026 年 11 月 26 日")
    doc.add_page_break()

    heading(doc, "目录")
    for i, title in enumerate(["快速流程与安装", "主界面", "照片导入和尺寸", "多规格相纸", "批量自动拼版", "拼图模板库",
                               "图框填充与手动编辑", "项目保存和旧版兼容", "相册容量与冲洗费用", "检查、导出与冲洗", "完整操作案例", "常见问题"], 1):
        body(doc, f"{i:02d}  {title}")
    doc.add_page_break()

    heading(doc, "1 快速流程与安装")
    body(doc, "拾光将横图、竖图和不同长宽比的照片排在实体相纸上。冲洗后沿白色间隙裁剪并贴入纪念册。软件在本机读取和处理照片，无需账号、网络或管理员权限，且不会修改原始照片。")
    for line in ["完整解压便携版 ZIP；MemoryLayout.exe 和 _internal 文件夹必须保持在同一目录。",
                 "双击 MemoryLayout.exe 或“启动拾光.bat”。便携版不需要安装 Python。",
                 "导入照片根目录，在照片库批量设置尺寸和重要照片标记。",
                 "选择自动拼版，或给单张相纸选模板；查看毫米尺寸、边距、间隙和完整性提示。",
                 "保存 JSON 项目，点击批量导出，将“冲洗照片”各规格子目录内的 JPG 交给商家。"]:
        step(doc, 1, line)
    body(doc, "复制到其他电脑时，复制整个便携版文件夹或 ZIP；不要只复制 EXE。调试 BAT 可记录启动错误。项目 JSON 只记录照片关联和布局，迁移未完成项目时还要复制原图目录。")

    heading(doc, "2 主界面")
    figure(doc, SHOTS / "主界面.png", "图 1 真实主界面：顶部工具栏、左侧目录与照片库、中央相纸画布、右侧设置页、底部相纸列表。", 16.5)
    table(doc, ["区域", "用途"], [("顶部工具栏", "导入、保存、自动拼版、检查、导出、撤销与恢复"),
                                 ("左侧目录和照片库", "按年份、日期地点浏览；多选和调整照片"),
                                 ("中央画布", "预览与编辑当前相纸，显示实际尺寸及布局校验"),
                                 ("右侧三个标签", "相纸设置、可视化拼图模板、单张照片填充与取景")], [4.2, 12.5])

    heading(doc, "3 照片导入和尺寸")
    body(doc, "点击“导入文件夹”选择照片根目录。建议按“年份/日期地点/照片”整理；软件会递归读取 JPG、JPEG、PNG、WEBP、HEIC/HEIF、TIFF 和 BMP，并纠正手机 EXIF 方向。损坏或无法读取的图片会被跳过，原因可在“项目→查看导入报告”中查看。")
    body(doc, "照片库中单击选中，Ctrl 多选、Shift 连选，空白处拖动框选；可按文件名或拍摄时间排序，勾选“只看未拼版”找遗漏。双击缩略图查看原图。")
    table(doc, ["等级", "默认目标长边", "常见用途"], [("XL", "120 mm", "重点合照"), ("L", "80 mm", "重要人物照片"),
                                                       ("M", "60 mm", "普通人物与合照，默认"), ("S", "45 mm", "美食、风景和日常"),
                                                       ("XS", "30 mm", "小装饰")], [2.2, 4, 10.5])
    body(doc, "在照片库选一张或多张后点“设置尺寸”，可选等级、自定义长边、宽或高；照片始终按原比例计算另一边。若勾选“锁定目标打印尺寸”，模板放不下时会拒绝应用。调整已排照片的尺寸会将其移回待排列表，以免沿用旧布局。")

    heading(doc, "4 多规格相纸")
    body(doc, "右侧“相纸设置”直接显示规格、横纵方向、宽高、DPI、安全边距、照片间距和预计像素。选中当前相纸后切换预设或方向会立即更新；修改宽高可做自定义规格。滑块和毫米输入都可调整边距与间距。")
    table(doc, ["规格", "横向物理尺寸", "300 DPI 像素"], [
        ("3寸", "76.2 × 50.8 mm", "900 × 600"), ("4寸", "101.6 × 76.2 mm", "1200 × 900"),
        ("5寸", "127 × 88.9 mm", "1500 × 1050"), ("6寸，默认", "152.4 × 101.6 mm", "1800 × 1200"),
        ("7寸", "177.8 × 127 mm", "2100 × 1500"), ("8寸", "203.2 × 152.4 mm", "2400 × 1800"),
        ("10寸", "254 × 203.2 mm", "3000 × 2400"), ("A4", "297 × 210 mm", "3508 × 2480")], [3.2, 6.3, 7.2])
    body(doc, "纵向会交换宽高及输出像素，例如 6 寸纵向为 101.6 × 152.4 mm、1200 × 1800 像素。自定义规格按“毫米 ÷ 25.4 × DPI”计算像素，并限制异常大图。可将设置应用到当前相纸、底部多选的相纸、全部相纸，或设为后续新相纸默认。")
    body(doc, "改变规格若导致原布局越界，软件会先询问是否按原照片目标尺寸重新排版；选择取消则不改。模板相纸会按新纸张重新计算图框，同时保留当前照片的填充与取景设置。不同相纸可混用 4 寸、5 寸、6 寸等规格。")
    figure(doc, SHOTS / "5寸纵向.png", "图 2 5 寸纵向相纸；中央画布与输出像素同步变为纵向。", 14.8)

    heading(doc, "5 批量自动拼版")
    body(doc, "顶部“自动拼版”或中央“全部自动拼版”沿用原有固定数量与自由混合算法。模式有单图、双图、四图、六图、八图、九图、十二图及自由混合；默认六图。固定数量模式按格子等比例调整照片，实际打印尺寸在照片库和选中信息中可见。自由混合模式尽量保持指定物理尺寸，放不下时增加相纸或提示调整。")
    body(doc, "分组可选严格分组、优先同日期且同年补空、全局拼版；默认优先分组。允许自动旋转时，照片可为提高利用率旋转 90°，裁下后可转回。目标相纸数量默认 100 张，仅作成本规划，不会强制缩小照片。")
    body(doc, "先在右侧把纸张设为后续新相纸默认规格，再执行批量自动拼版。已有布局重新自动拼版前会提示；“仅拼未排照片”则保留现有相纸。右侧模板可对自动生成的某一张相纸单独精修，其他相纸不会受影响。")

    heading(doc, "6 拼图模板库")
    body(doc, "点击右侧“拼图模板”标签，按当前相纸照片数量自动显示可用模板；也可切换 1–12 张和“经典宫格、大小混合、横竖混合”分类。库内有 45 款矩形模板。点击图形缩略图即可把当前照片应用到真实画布，并可 Ctrl+Z 撤销。")
    body(doc, "四张照片可选四宫格、左一右三、左三右一、上一下三、上三下一及四条横幅等。切换同数量模板保留照片身份和来源；选择不同数量模板不会丢弃照片，而是提示先补充或移出。模板默认完整显示，不强制裁剪。")
    figure(doc, SHOTS / "四图大小混合模板.png", "图 3 四图一大三小模板，右侧为真正可点击的两列缩略图。", 16.5)
    figure(doc, SHOTS / "六图大小混合.png", "图 4 六图大小混合模板在 5 寸纵向相纸上的实际效果。", 14.8)

    heading(doc, "7 图框填充与手动编辑")
    body(doc, "模板照片默认“完整显示”：全部内容按比例缩入图框，白色留白保留，适合实体裁剪。“填满图框”须由用户主动选择；软件按原比例裁切超出部分，不拉伸。右侧“照片调整”可设置缩放及水平、垂直取景；双击已填满的照片后可拖动取景并用滚轮缩放。右键菜单可交换、替换或进入裁剪。")
    body(doc, "模板模式下拖动一张照片到另一张照片可交换位置，目标会高亮；也可在“照片调整”中选择“交换模板照片位置”。替换时先在画布选一张、照片库选一张未排照片，再点“替换照片”；原照片回到待排列表。旋转 90°、裁剪照片、撤销与恢复同样可用。")
    body(doc, "自由拼版保留拖动位置、右下角等比例缩放、对齐和均匀间隙。模板照片与自由照片的操作不同：模板中的拖动用于交换，填满图框的取景编辑需先双击；自由照片的拖动用于移动。画布选中边框和图框编辑线不会进入最终 JPG。")
    figure(doc, SHOTS / "混合规格和自由拼版.png", "图 5 底部同时列出 4 寸、5 寸、6 寸相纸；当前第三张仍为自由拼版。", 16.5)

    heading(doc, "8 项目保存和旧版兼容")
    body(doc, "点击“保存项目”保存 JSON；每分钟还会在本机保存恢复副本。JSON 记录照片相对路径、尺寸、重要标记、裁剪、逐张相纸规格、模板和取景参数，但不包含原始照片像素。请单独备份原图。")
    body(doc, "V1.0.0 项目可打开，程序会以旧 JSON 中保存的实际相纸宽高、DPI、边距和间隙建立逐张规格；原项目文件不会自动覆盖。首次保存新版项目时需选择新 JSON 文件。跨电脑继续编辑要一起复制项目 JSON 与原图目录；路径变化后用“项目→重新定位照片根目录”。")

    heading(doc, "9 相册容量与冲洗费用")
    body(doc, "“相册容量”可填写可用面数、实测内页可粘贴宽高和照片面积比例。默认参考 80 面、预计 600 张、照片面积占 60%。统计栏给出已排/未排、相纸数量、利用率和费用。右侧“相纸设置”可为不同规格设冲洗单价。面积估算只供规划，不能保证实体页面一定摆得下。")

    heading(doc, "10 检查、导出与冲洗")
    body(doc, "点击“检查完整性”检查遗漏、重复、越界、重叠、间隙、比例、锁定尺寸和源文件变化；红色错误必须修复才能导出。低清晰度等提醒可由用户判断。")
    body(doc, "点击“批量导出”选择上级目录并输入独立结果文件夹名。软件从原始高清照片重新渲染，按相纸规格分类至“冲洗照片/4寸、5寸、6寸……”；自定义纸张按实际毫米宽高和 DPI 再细分。输出 JPG 有 sRGB 与 DPI 信息，项目 JSON、按年份索引、CSV 明细及统计 TXT 在结果根目录。")
    body(doc, "文件名按相纸顺序编号并标明规格和方向。CSV 每行对应一张照片，记录原路径、所属年份、实际毫米尺寸、坐标、旋转、模板和填充方式。若导出中断，已完成文件会保留；再次选择同名文件夹即可校验并继续，不能把带未完成标记的目录交给商家。")
    body(doc, "标准 6 寸横向为 1800 × 1200 像素、300 DPI，对应 152.4 × 101.6 mm。不同冲洗厂家的实际纸张和自动裁切策略可能不同；正式批量冲洗前，先确认纸张尺寸、是否保留白边及是否自动放大，试印一张并实测。")
    figure(doc, SHOTS / "4寸横向.png", "图 6 4 寸横向的画布与 1200 × 900 像素输出提示。", 14.8)

    heading(doc, "11 完整操作案例")
    body(doc, "以下用本机生成的 12 张演示图形，不涉及私人照片。")
    for line in ["在顶部点“导入文件夹”选演示根目录，核对左侧 2026 年和照片库数量。",
                 "选前四张照片加入空白相纸，右侧保持 6 寸横向，打开“拼图模板”选四宫格。",
                 "连续尝试左一右三等模板；选中照片可见实际毫米尺寸，必要时调整填充与取景。",
                 "在“相纸设置”把当前纸张切为 5 寸纵向、4 寸横向；观察画布和像素变化。",
                 "再新建两张相纸分别加入六张和两张照片，使项目混合 4、5、6 寸；六图可选大小混合模板。",
                 "修改边距与间隙，点击“检查完整性”，保存项目 JSON，关闭并重开确认恢复。",
                 "点击“批量导出”，打开“冲洗照片”各规格子目录，核对高清 JPG 数量、像素与 DPI。"]:
        step(doc, 1, line)

    heading(doc, "12 常见问题")
    table(doc, ["表现", "处理方法"], [
        ("EXE、BAT 无法启动或缺少 _internal", "完整解压便携文件夹；使用调试 BAT 查看日志。不要单独复制 EXE。"),
        ("QtCore DLL 加载失败", "不要混用旧版 _internal；重新解压同版本整套便携包，不要自行下载 DLL。"),
        ("安全软件提示或中文路径异常", "先核对发布包来源与校验清单，直接启动 EXE，并用调试 BAT 留存日志。"),
        ("图片读取失败或方向不对", "看导入报告；检查原图是否完整及 EXIF 信息，保留问题样本。"),
        ("模板无法应用", "确认照片数量相同；检查锁定尺寸、边距和间隙是否使图框过小。"),
        ("相纸过多、利用率偏低", "检查照片目标尺寸与分组，必要时选自由混合或全局分组。"),
        ("导出失败或 Windows 拒绝访问", "关闭占用目标文件的软件，检查空间；对未完成目录输入同名继续。"),
        ("项目照片丢失、旧项目无法恢复", "在项目菜单重新定位原图根目录；V1.0.0 文件首次升级应另存。"),
        ("冲洗尺寸偏差", "确认商家纸张实际规格、自动裁切和白边策略，先试印。")], [5.4, 11.3])
    body(doc, "更多故障排查步骤见便携版“常见问题.txt”。")
    doc.core_properties.title = "拾光 照片拼版工具 V1.1.0 用户使用手册"
    doc.save(DEST)
    print(DEST)


if __name__ == "__main__":
    main()
