# 使用说明 · 1.0

## 安装与快速试用

把整个目录保持原样。脚本只访问本地文件。Python 3.10+，核心 OOXML 使用标准库；建议预装 lxml 4.9+ 以保留复杂扩展的命名空间，Pillow 9+ 处理 JPEG、裁图和像素检查。普通 PNG 可直接嵌入。需要实际导出时优先使用 LibreOffice Impress 7+、Poppler 的 pdftotext、pdftoppm、pdffonts 以及 fontconfig。Linux 可用系统包 libreoffice-impress、poppler-utils、fontconfig、fonts-noto-cjk，按模板许可预装字体。PDF 文本备选 PyMuPDF 1.23+ 或 pypdfium2 4+，PDF 预览备选 PyMuPDF。仅示例依赖 python-pptx 1.0.2。可在允许联网的准备环境用 `python -m pip install lxml Pillow python-pptx==1.0.2`。安装包来自 PyPI 或系统发行版。正式运行先探测现有程序，无需在线服务。对不可信文件在隔离环境中处理，不执行宏或外链。

以下均为**合成示例**。从 Skill 根目录运行，在空工作目录生成旧稿、目标模板、模拟论文、输入合同、ledger 和 plan。示例用源文件第 1 页的单次时长对照和第 2 页的重复性限制，演示从宽屏旧稿迁入 4:3 模板。

```sh
K="$PWD"
mkdir -p /tmp/template-trial && cd /tmp/template-trial
python "$K/examples/demo.py"
python "$K/scripts/intake.py" . --out intake
python "$K/scripts/talk.py" --case case.json --out out
```

如只有 PowerPoint，加 `--draft` 先得到 PPTX，用 PowerPoint 导出本轮 PDF，再运行 `python "$K/scripts/talk.py" --case case.json --out out --verify-pdf out/presentation.pdf`。不要在中间修改源、计划或幻灯片；外部导出记录软件版本。另可在空目录运行 `python "$K/examples/regression.py"` 检查异常处理。

示例输出节选（复核前）：

```json
{"case_id":"example-only","status":"partial","editable_source":"presentation.pptx","export_artifact":"presentation.pdf","audience":"lab group","issues":["pending visual and scientific review"]}
```

## 最小计划

以下是独立的单页合成输入，可配合示例的 ledger 与 case.json，写为 single.json，运行 `python "$K/scripts/talk.py" --case case.json --plan single.json --out single`。相对路径从工作目录解析。正式案例从真实输入重写。

```json
{
  "template":"target.pptx","mode":"generate","filename":"talk.pptx",
  "constraints":{"count":1,"seconds":30,"audience":"lab group","full_source":true},
  "coverage":{"S1":{"read":[1,2],"finding":"Single trial. No repeats."}},
  "thesis":"Only the observed ordering is known.","changes":["Condensed comparison and caveat."],
  "uncertainty":["Unknown variability"],"fields":{"audience":"lab group"},
  "slides":[{
    "title":"B took less time in one run","role":"result","claim":"12 s versus 18 s in one simulation",
    "seconds":30,"blocks":[{"text":"Route A took 18 s and route B took 12 s.\nRepeatability remains unknown."}],
    "notes":"Compare the elapsed times in seconds. This one run cannot establish a stable ranking.",
    "evidence":[
      {"source":"S1","page":1,"locator":"Simulation","quote":"elapsed time in seconds was A: 18 and B: 12.","supports":"route times"},
      {"source":"S1","page":2,"locator":"Limitations","quote":"No replicate runs were recorded.","supports":"uncertainty"}
    ]
  }]
}
```

- 计划须记录受众 audience、总时长 seconds、页数或范围，以及 thesis、uncertainty 和 changes。工单未规定的限制应明确标为自定目标。每页给 role、title、claim、seconds、notes、evidence。
- `fields` 填实际合同的附加或特殊结构，不能覆盖真实问题或编造通过状态。`constraints` 可设 min/max 或 count、总秒数上限 seconds、full_source、preserve_all。脚本计时为计划值，按实际口播复核。`workorder`、`material` 可传文件路径保留哈希。`partial:true` 锁定部分交付，`exceptions` 记录影响与补救。
- 迁移必须带 starting，每页加 reason。`{"take":[2,7]}` 读取旧稿第 2 页对象 id 7，保留文本内容、无裁切的 PNG/JPEG 或无合并的原生表格，重新采用目标风格。其余重排用 `"from_pages":[2,3]`，遗漏旧页在顶层 `"omitted":{"4":"工单要求去掉备份页"}` 逐项解释。preserve_all 为真时遗漏会报警。比较 changes.json 中旧页原文与新稿，不能靠填页号证明完整。图表工作簿、组合图、SmartArt、动画和公式不做跨模板盲拷。必要时保留原稿对象或根据有据可查的原数据重建，不能保证可编辑性时明确部分完成。
- `role` 通常为 cover、section、method、result、limit、conclusion 等。`blocks` 按阅读顺序给 0–4 项，标题由 title 自动生成。脚本按形状语义联合匹配，比较可用空间、占位符专用程度、标题容量、阅读顺序与剩余空槽，记录前三个候选 [启发式分值,版式编号]。可按版式文件 slideLayoutN.xml 指定 `"layout":N`，绝非 UI 索引；`"master":"slideMaster1.xml"` 可限定品牌。slot 是占位符 idx，区别于旧页 shape id。模板缺槽时在安全区分栏，核实无冲突后写 fallback_reason 或指定 area。若目标有特殊竖排、纹理或图形遮挡，显式选版式并手工指定位置，检查所有页。
- 文本块 `{"text":"两行\n文字","pt":22,"bold":true,"color":"tx1"}`。默认继承主题字体和文字色，字号按可用宽高、全角/半角估计取阶梯，正文 24/22/20/18 pt，标题 34/32/30/28/26，表格 18/16/14，图注 15/14。按实际模板设置，例如 `"style":{"sizes":{"body":[22,20],"title":[32,30]},"colors":{"title":"dk1"},"check_fonts":["Noto Sans CJK SC"],"contrast":[["dk1","lt1"]],"min_contrast":4.5,"min_ppi":100,"number":true,"footer":"项目名称"}`。contrast 仅检查声明的主题原色或六位 RGB，需另看实际背景、色调和打印效果。font 强制同一字体；通常留空继承拉丁与东亚主题，核对 fc-match、PDF 字体和字形再决定。自动页码为可编辑静态文本，重排后需重建。cover_footer 默认关闭。无页脚槽可用 footer_box、number_box。尺寸单位为点，box 和 area 为 [左,上,宽,高]，左上原点。
- 图片块 `{"image":"fig.png","alt":"原图含义与来源","caption":"图 2b  实验条件","caption_h":38}`，按容器等比居中，页内加 `"figures":[{"label":"图 2b","original":"Fig. 2b","evidence":1}]`。label 必须出现在页内，original 必须在对应证据 locator 中。纯装饰用 decorative 说明。原矢量需保留原件和转换参数，若允许可高分辨率栅格化，详情勿丢。不同图片分块，过宽时用显式横向框。
- `python "$K/scripts/sources.py" paper.pdf --page 3 --rect 0.08 0.2 0.84 0.4 --dpi 240 --out fig.png`。区域为旋转后页面左上原点的 x,y,w,h 比例。先看整页再定边界，核对图例。纯图像证据用 `"region":[0.08,0.2,0.84,0.4],"visual_check":"实际所见与不确定之处"` 代替 quote，记录真实判断。扫描稿可另用 Tesseract 对全页 PNG 识别，数字回看原图，不能把 OCR 当原始文本。可搜索原句采用 NFKC 和去空白匹配，不能证明语义蕴含。
- 表格块 `{"rows":[["Group","Time (s)"],["A","18"]],"weights":[1,2],"bindings":[[2,2,1,"A"]]}`。bindings 按行、列、证据序号、唯一前缀核对原句中紧跟前缀的值，均从 1 开始。CSV 用 `{"csv":{"source":"S2","rows":[1,3],"cols":[1,4]}}`，含标题行，直接取单元格。逐项对照行列和单位。`derived` 是页内对象数组，字段 inputs、formula、value，记录可复算推导；`nondata` 仅列确非研究数字的 value 与 reason。数值检查为差集提示，不能取代配对检验。
- 精细模式用 `"layout":2,"items":[{"slot":0,"text":"标题","pt":30},{"slot":1,"text":"正文","pt":22}]` 替代 blocks，必须包含可见标题。新加自由对象需 box。局部编辑用 `"reuse":1,"items":[{"id":3,"replace":["旧词","新词"]},{"id":7,"cells":[[2,1,"原值","更正值"]]}]`，原文须唯一位于同一 run，单元格原值必须相符。保留备注需 keep_notes=true 并给原 notes 全文。未修改对象保留。每个旧页仅复用一次。

## 核验、恢复和记录

审核 audit.json、实际 PPTX 和同版 PDF/PNG。核对全部页后写 review.json。下列字段说明必须换成实际观察，render 数量等于页数。仅在可以真实查看预览时完成视觉复核。

```json
{"deck_sha256":"当前 audit 中的值","pdf_sha256":"当前 audit 中的值","science":"逐条复核的数字、来源和限制","template":"母版链、占位符、改动和例外","contract":"输入标识、预算、文件及字段核对","render":["本页文字、图表、字体和边界检查结果"],"unresolved":[]}
```

带相同 --case、--index、--plan、--out 参数再加 `--finalize review.json`，不会重新生成文件。默认目录见 SKILL.md。源、计划、预览或成品改变须重建重查。失败时先读 issues 和对应页号，修正原始输入、槽号、占位冲突、裁切或字体，重建，不得直接清空告警。若 PDF 抽取顺序造成误报，保留原告警、附目视记录。导出失败可换隔离配置重试，或验证另行导出的当轮 PDF。缺工具时保留可编辑稿和诊断，不能用自绘预览代替。

产物还包括 notes.md、timing.json、evidence.json、changes.json、versions.json、plan.json。用原输入及相同索引顺序重跑，检查模板部件、图像哈希、各页对象及证据差异；ZIP 时间戳和 PDF 元数据可能改变。工作目录保留上次构建，输出目录只用于同一案例。原材料按授权留存，凭 ID、路径和哈希定位。版本对比关注内容与版式，记录脚本耗时及人工复核，正式增益需平台同条件比较。
